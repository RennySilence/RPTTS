"""RPTTS 0.9.2 phase 2: audio filters (the Filters tab). The finished voice, after the voice engine, the character voice
(RVC) and Output pitch, through up to four effects on the processor while it streams, before the volume:

  Gas Mask      muffled speech through a respirator: a minimum-phase FIR (a low cut, the mask cavity's resonances and
                its hollow notch, a lowpass that falls with the amount, two short enclosure reflections), then a mild
                plastic saturation.
  Robotic       a metallic feedback comb (a 6 ms buzz), ring modulation (a 90 Hz carrier) and reduced bit depth.
  Glitch        digital corruption in 50 ms slots: stutters (the audio just before the slot, repeated), dropouts and
                sample-rate / bit crush bursts; how often grows with the amount; each slot's edges are faded.
  Double Voice  a second, lower voice beside the first: a two-tap delay-line pitch shifter (0.3-5 semitones down,
                8-48 ms behind), mixed in at constant loudness.

Each has an amount 1-100 and any of them can be combined; they always run in the order Double Voice -> Robotic ->
Glitch -> Gas Mask (the mask is the last thing the voice passes through), then a soft limiter (only above 0.8) keeps
combinations from clipping. Every stage is causal and adds no delay: process(piece) returns exactly len(piece) samples
at once and the result doesn't depend on how the audio was cut into pieces (float rounding aside: <= 1e-6,
benchmarks/checks/filters_check.py). flush() returns a short tail (the double voice and the mask's reflections finish,
faded). Numpy only and RPTTS's own code (MIT): nothing new in the app's environment or in RPTTS.exe.

No filter on = no Rack at all: after_voice() returns exactly what rtts_pitch.for_job() returns (the Output pitch shifter
or None), so the audio is untouched and nothing is computed. One Rack per message and sample rate (job["post"]), used
by the message's thread only.
"""

import functools
import math
import os
import time

import numpy as np

import rtts_pitch

FILTERS = (("gasmask", "Gas Mask"), ("robot", "Robotic"), ("glitch", "Glitch"), ("double", "Double Voice"))
KEYS = tuple(k for k, _ in FILTERS)
ORDER = ("double", "robot", "glitch", "gasmask")     # the processing order, whatever order they were ticked in
AMOUNT_MIN, AMOUNT_DEFAULT, AMOUNT_MAX = 1, 50, 100
LIMIT_KNEE = 0.8                                     # soft limiter: untouched below, approaches 1.0 above
TAIL_FADE_S = 0.02


# ---------------- settings ----------------

def defaults():
    return {k: {"on": False, "amount": AMOUNT_DEFAULT} for k in KEYS}


def normalize(cfg):
    """A complete, valid filter setting from anything saved (unknown keys dropped, amounts clamped to 1-100)."""
    out = defaults()
    if isinstance(cfg, dict):
        for k in KEYS:
            v = cfg.get(k)
            if not isinstance(v, dict):
                continue
            out[k]["on"] = bool(v.get("on"))
            try:
                a = float(v.get("amount", AMOUNT_DEFAULT))
            except (TypeError, ValueError, OverflowError):
                a = AMOUNT_DEFAULT
            out[k]["amount"] = int(round(min(AMOUNT_MAX, max(AMOUNT_MIN, a)))) if math.isfinite(a) else AMOUNT_DEFAULT
    return out


def for_message(cfg):
    """The job field: {key: amount 0.01-1.0} for the filters that are on, or None when none is (no processing)."""
    cfg = normalize(cfg)
    on = {k: cfg[k]["amount"] / 100.0 for k in KEYS if cfg[k]["on"]}
    return on or None


def describe(filters):
    """'double:40,gasmask:70' for diagnostics (keys and amounts only)."""
    return ",".join("%s:%d" % (k, round(100 * filters[k])) for k in ORDER if k in (filters or {}))


# ---------------- the job's post-processing (Output pitch, then the filters) ----------------

class Chain:
    """Output pitch (optional) then the filters, with the Shifter's process() / flush() interface."""

    def __init__(self, pitch, rack):
        self.pitch, self.rack = pitch, rack

    def process(self, piece):
        if self.pitch is not None:
            piece = self.pitch.process(piece)
        return self.rack.process(piece)

    def flush(self):
        head = self.rack.process(self.pitch.flush()) if self.pitch is not None else np.zeros(0, np.float32)
        return np.concatenate([head, self.rack.flush()])


def after_voice(job, sr):
    """What the message's audio at `sr` goes through after the voice and the character voice: the Output pitch
    shifter alone (or None) when no filter is on, exactly as before; else a Chain (made once per sample rate)."""
    pitch = rtts_pitch.for_job(job, sr)
    filters = job.get("filters")
    if not filters or not sr:
        return pitch
    cache = job.setdefault("post", {})
    ch = cache.get(sr)
    if ch is None or ch.pitch is not pitch:
        ch = cache[sr] = Chain(pitch, Rack(filters, int(sr)))
    return ch


def after_voice_restart(job, sr):
    """The message plays again from its start (a character voice's fallback): a new shifter and new filters."""
    old = (job.get("post") or {}).pop(sr, None)
    if old is not None:
        job["filter_cpu_s"] = job.get("filter_cpu_s", 0.0) + old.rack.cpu_s
    rtts_pitch.restart(job, sr)
    return after_voice(job, sr)


def note(trace, job):
    """Diagnostics: Output pitch's numbers, and the filters' keys, amounts and processor time (nothing when off)."""
    rtts_pitch.note(trace, job)
    chains = list((job.get("post") or {}).values())
    if trace and chains:
        ms = 1000 * (job.get("filter_cpu_s", 0.0) + sum(c.rack.cpu_s for c in chains))
        trace.set(filters=describe(job.get("filters")), filters_ms=round(ms, 2))


# ---------------- the rack ----------------

class Rack:
    """One message's filters at one sample rate."""

    def __init__(self, filters, sr, seed=None):
        self.sr = sr
        self.filters = {k: min(1.0, max(0.0, float(filters[k]))) for k in ORDER if k in (filters or {})}
        if seed is None:
            seed = int.from_bytes(os.urandom(4), "little")
        make = {"double": DoubleVoice, "robot": Robotic, "glitch": lambda a, s: Glitch(a, s, seed),
                "gasmask": GasMask}
        self.stages = [make[k](a, sr) for k, a in self.filters.items()]
        self.tail = int(round(sr * max([s.tail_s for s in self.stages] + [0.0])))
        self.cpu_s = 0.0

    def process(self, piece):
        t = time.perf_counter()
        x = np.asarray(piece, dtype=np.float32).reshape(-1)
        if len(x):
            for s in self.stages:
                x = s.process(x)
            x = soft_limit(x)
        self.cpu_s += time.perf_counter() - t
        return x

    def flush(self):
        """The double voice / reflections still sounding after the message's last sample, faded out."""
        if not self.tail:
            return np.zeros(0, np.float32)
        y = self.process(np.zeros(self.tail, np.float32))
        e = min(len(y), int(round(TAIL_FADE_S * self.sr)))
        if e:
            y[len(y) - e:] *= np.linspace(1.0, 0.0, e, dtype=np.float32)
        return y


def soft_limit(x):
    """Unchanged up to LIMIT_KNEE; above it a tanh knee that never reaches 1.0."""
    a = np.abs(x)
    over = a > LIMIT_KNEE
    if over.any():
        k, room = LIMIT_KNEE, 1.0 - LIMIT_KNEE
        x = x.copy()
        x[over] = np.sign(x[over]) * (k + room * np.tanh((a[over] - k) / room))
    return x


# ---------------- building blocks ----------------

class Fir:
    """Streaming direct convolution (each output sample is the same sum whatever the piece sizes)."""

    def __init__(self, h):
        self.h = np.ascontiguousarray(h, dtype=np.float32)
        self.hist = np.zeros(len(self.h) - 1, np.float32)

    def process(self, x):
        buf = np.concatenate([self.hist, x])
        y = np.convolve(buf, self.h, mode="valid").astype(np.float32)
        if len(self.hist):
            self.hist = buf[len(buf) - len(self.hist):]
        return y


def min_phase_fir(sr, db_fn, taps, nfft=8192):
    """A minimum-phase FIR whose magnitude follows db_fn(frequencies in Hz) (folded real cepstrum): almost all its
    energy is in the first milliseconds, so it adds no audible delay."""
    f = np.fft.rfftfreq(nfft, 1.0 / sr)
    logmag = np.log(10.0) / 20.0 * np.maximum(db_fn(f), -80.0)
    cep = np.fft.irfft(logmag, nfft)
    fold = np.zeros(nfft)
    fold[0] = 1.0
    fold[1:nfft // 2] = 2.0
    fold[nfft // 2] = 1.0
    h = np.fft.irfft(np.exp(np.fft.rfft(cep * fold, nfft)), nfft)[:taps]
    e = max(4, taps // 8)                       # fade the cut end
    h[-e:] *= 0.5 + 0.5 * np.cos(np.pi * np.arange(1, e + 1) / e)
    return h


def _peak(f, fc, db, octaves):
    with np.errstate(divide="ignore"):
        d = np.log2(np.maximum(f, 1.0) / fc) / octaves
    return db * np.exp(-0.5 * d * d)


# ---------------- Gas Mask ----------------

@functools.lru_cache(maxsize=32)
def _gasmask_ir(amount, sr):
    a = amount
    lp = 7500.0 * (2600.0 / 7500.0) ** a        # lowpass corner: 7.5 kHz at 1 %, 2.6 kHz at 100 %
    hp = 140.0 + 120.0 * a

    def db(f):
        f = np.maximum(f, 1.0)
        out = a * (_peak(f, 950.0, 8.0, 0.35) + _peak(f, 2300.0, 4.5, 0.25) + _peak(f, 1600.0, -5.0, 0.15))
        out = out - 12.0 * np.log2(np.maximum(hp / f, 1.0))           # 12 dB / octave low cut
        out = out - (18.0 + 18.0 * a) * np.log2(np.maximum(f / lp, 1.0))   # 18-36 dB / octave high cut
        return np.maximum(out, -60.0)

    taps = int(round(0.006 * sr))
    h = min_phase_fir(sr, db, taps)
    for delay_s, g in ((0.0011, 0.32 * a), (0.0024, -0.18 * a)):      # the visor and canister reflections
        d = int(round(delay_s * sr))
        h2 = np.zeros(len(h) + d)
        h2[:len(h)] += h
        h2[d:] += g * h
        h = h2
    # loudness: the same level as the dry voice over a speech-like spectrum (falling 6 dB / octave above 500 Hz)
    nfft = 8192
    f = np.fft.rfftfreq(nfft, 1.0 / sr)
    w = np.where((f > 100) & (f < 7000), 1.0 / np.maximum(1.0, f / 500.0) ** 2, 0.0)
    mag2 = np.abs(np.fft.rfft(h, nfft)) ** 2
    h /= math.sqrt(float((w * mag2).sum() / w.sum()))
    return h.astype(np.float32)


class GasMask:
    def __init__(self, amount, sr):
        self.fir = Fir(_gasmask_ir(round(amount, 2), sr))
        self.drive = 1.0 + 1.2 * amount           # mild saturation (the mask's diaphragm)
        self.makeup = 1.0 + 0.25 * amount         # what the muffling takes from loudness (a midpoint of two measured voices)
        self.tail_s = len(self.fir.h) / float(sr)

    def process(self, x):
        y = self.fir.process(x) * self.makeup
        return (np.tanh(self.drive * y) / self.drive).astype(np.float32)


# ---------------- Robotic ----------------

class Robotic:
    CARRIER_HZ = 90.0
    COMB_S = 0.006

    def __init__(self, amount, sr):
        self.sr = sr
        self.d = max(8, int(round(self.COMB_S * sr)))
        self.g = 0.30 + 0.50 * amount            # comb feedback: the metallic ring
        self.norm = 1.55 * (1.0 - 0.75 * self.g)   # (1.55: the level the comb and ring take, measured on voices)
        self.ring = 0.15 + 0.55 * amount         # how much of the voice is ring modulated
        self.levels = 2.0 ** (12.0 - 5.0 * amount)    # 12 bits at 0, 7 bits at 100 %
        self.yhist = np.zeros(self.d, np.float32)
        self.pos = 0
        self.tail_s = 0.05

    def process(self, x):
        n, d = len(x), self.d
        y = np.empty(d + n, np.float32)
        y[:d] = self.yhist
        for i in range(0, n, d):                  # y[t] = x[t] + g * y[t - d], one comb period at a time
            j = min(n, i + d)
            y[d + i:d + j] = x[i:j] + self.g * y[i:j]
        self.yhist = y[n:]
        y = y[d:] * self.norm
        t = (self.pos + np.arange(n, dtype=np.float64)) * (2.0 * math.pi * self.CARRIER_HZ / self.sr)
        self.pos += n
        y = y * (1.0 - self.ring + self.ring * 1.6 * np.sin(t).astype(np.float32))
        return (np.round(y * self.levels) / self.levels).astype(np.float32)


# ---------------- Glitch ----------------

class Glitch:
    SLOT_S = 0.05
    EDGE_S = 0.002

    def __init__(self, amount, sr, seed):
        self.sr, self.seed = sr, int(seed) & 0xFFFFFFFF
        self.L = max(64, int(round(self.SLOT_S * sr)))
        self.p = 0.05 + 0.30 * amount             # chance that a slot is glitched
        self.amount = amount
        self.rmax = int(round(0.045 * sr))
        self.e = max(2, int(round(self.EDGE_S * sr)))
        self.keep = self.L + self.rmax + 64
        self.buf = np.zeros(self.keep, np.float32)    # input from absolute sample b0 (silence before the message)
        self.b0 = -self.keep
        self.pos = 0
        self.events = {}
        self.tail_s = 0.0

    def _event(self, slot):
        ev = self.events.get(slot)
        if ev is None:
            r = np.random.default_rng([self.seed, slot]).random(4)
            if slot < 2 or r[0] >= self.p:        # never in the first 0.1 s (the first word stays clear)
                ev = (0, 0)
            elif r[1] < 0.45:
                ev = (1, int(round((0.020 + 0.025 * r[2]) * self.sr)))         # stutter: repeat length
            elif r[1] < 0.70:
                ev = (2, 0)                                                    # dropout
            else:
                ev = (3, 3 + int(r[2] * (3 + 6 * self.amount)))               # crush: hold factor
            self.events[slot] = ev
            if len(self.events) > 64:
                for s in sorted(self.events)[:32]:
                    del self.events[s]
        return ev

    def process(self, x):
        n = len(x)
        self.buf = np.concatenate([self.buf, x])
        p0, out = self.pos, x.copy()
        s = p0 // self.L
        while s * self.L < p0 + n:
            kind, arg = self._event(s)
            a, b = max(p0, s * self.L), min(p0 + n, (s + 1) * self.L)
            if kind:
                idx = np.arange(a, b, dtype=np.int64)
                k = idx - s * self.L                      # position within the slot
                if kind == 1:                             # stutter: the arg samples before the slot, again and again
                    rep = k % arg
                    wet = self.buf[s * self.L - arg + rep - self.b0]
                    wet = wet * np.minimum(1.0, np.minimum(rep, arg - 1 - rep) / float(self.e)).astype(np.float32)
                elif kind == 2:
                    wet = np.zeros(b - a, np.float32)
                else:                                     # crush: sample and hold, 6 bits
                    wet = self.buf[idx - idx % arg - self.b0]
                    wet = np.round(wet * 32.0) / 32.0
                edge = np.minimum(1.0, np.minimum(k + 1, self.L - k) / float(self.e)).astype(np.float32)
                out[a - p0:b - p0] += edge * (wet - out[a - p0:b - p0])
            s += 1
        self.pos += n
        cut = len(self.buf) - self.keep
        if cut > 0:
            self.buf = self.buf[cut:]
            self.b0 += cut
        return out.astype(np.float32)


# ---------------- Double Voice ----------------

class DoubleVoice:
    WINDOW_S = 0.040
    MIN_DELAY_S = 0.008

    def __init__(self, amount, sr):
        self.sr = sr
        self.semitones = -(0.3 + 4.7 * amount)
        r = rtts_pitch.ratio(self.semitones)
        self.W = self.WINDOW_S * sr
        self.dmin = self.MIN_DELAY_S * sr
        self.rate = (1.0 - r) / self.W            # phase per sample
        self.g = 0.55 + 0.35 * amount
        self.norm = 1.0 / math.sqrt(1.0 + self.g * self.g)
        self.keep = int(self.dmin + self.W) + 4
        self.buf = np.zeros(self.keep, np.float32)
        self.pos = 0
        self.tail_s = (self.dmin + self.W) / sr

    def process(self, x):
        n = len(x)
        buf = np.concatenate([self.buf, x])
        idx = self.pos + np.arange(n, dtype=np.float64)
        ph = np.mod(idx * self.rate, 1.0)
        v = np.zeros(n, np.float32)
        here = np.arange(n, dtype=np.float64) + self.keep      # each sample's place in buf
        for phase in (ph, np.mod(ph + 0.5, 1.0)):
            t = here - (self.dmin + phase * self.W)
            i0 = np.floor(t).astype(np.int64)
            fr = (t - i0).astype(np.float32)
            tap = buf[i0] * (1.0 - fr) + buf[i0 + 1] * fr
            v += tap * np.square(np.sin(np.pi * phase)).astype(np.float32)
        self.buf = buf[len(buf) - self.keep:]
        self.pos += n
        return ((x + self.g * v) * self.norm).astype(np.float32)
