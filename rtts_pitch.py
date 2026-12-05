"""RPTTS 0.9.2: Output pitch (Voice Options > Output pitch). The finished voice, after the voice engine and the
character voice (RVC), raised or lowered by up to 12 semitones on the processor, at the same speaking speed, while it
streams. 0 semitones = no processing at all: make() / for_job() return None and every caller skips it.

Method: a WSOLA time stretch by the pitch ratio r = 2 ** (semitones / 12) (Verhelst & Roelands 1993: Hann frames
overlap-added at a fixed hop, each taken within a small tolerance of its nominal place where it best continues the
previous one, so the voice's waveform stays intact), then a windowed-sinc resampler that reads the stretched audio r
times faster. The length comes back to the original's to the sample and every frequency is r times higher, formants
included (a classic pitch shift: higher sounds smaller, lower sounds bigger). Numpy only and RPTTS's own code (MIT):
nothing new in the app's environment or in RPTTS.exe.
Weighed and not used: Rubber Band and Spotify's pedalboard (GPL) and SoundTouch (LGPL), not permissive licences (the
brief for this feature asked for one); librosa (ISC) works on whole recordings and would add scipy, numba and soxr;
Signalsmith Stretch (MIT, higher quality, can keep formants) is C++, so a compiled module would have to be built and
packed for RPTTS.exe.

Streaming: a message gets one Shifter per sample rate (for_job). process(piece) returns what it can finish (each output
sample needs about 40-60 ms of the audio after it), flush() the rest once the message is complete. The result never
depends on how the audio was cut into pieces (benchmarks/checks/pitch_check.py: identical to one call) and is exactly
as long as the input. A Shifter is used by one thread at a time (the message's).
"""

import math
import time

import numpy as np

LIMIT = 12                  # semitones either way
SLIDER_MIN, SLIDER_NEUTRAL, SLIDER_MAX = 1, 50, 100
FRAME_S = 0.030             # WSOLA frame (Hann window); half of it overlaps the next frame
TOLERANCE_S = 0.010         # how far a frame may move from its nominal place (half a period of a 50 Hz voice)
TAPS = 12                   # resampler: zero crossings of the windowed sinc on either side
BETA = 8.0                  # its Kaiser window
PHASES = 1024               # positions between two samples in the sinc table
BLOCK = 8192                # output samples resampled per numpy pass (bounded memory for a whole message)
EDGE_S = 0.005              # raised-cosine fade over a message's first and last output samples: a frame may take its
#                             audio up to TOLERANCE_S from its nominal place, so the first / last samples could
#                             otherwise start or stop mid-wave (measured: pitch down ended at up to 0.1, a click)


def ratio(semitones):
    return 2.0 ** (float(semitones) / 12.0)


def clamp(semitones):
    """Semitones within +-LIMIT; anything unusable is 0 (off)."""
    try:
        s = float(semitones)
    except (TypeError, ValueError, OverflowError):
        return 0.0
    return max(-LIMIT, min(LIMIT, s)) if math.isfinite(s) else 0.0


def slider_to_semitones(value):
    """Map the two sides independently so 1, 50 and 100 land exactly on -12, 0 and +12."""
    delta = value - SLIDER_NEUTRAL
    span = SLIDER_NEUTRAL - SLIDER_MIN if delta < 0 else SLIDER_MAX - SLIDER_NEUTRAL
    return round(clamp(delta * LIMIT / span), 12)


def semitones_to_slider(semitones):
    """Restore a saved pitch without rounding its position to a slider step."""
    st = clamp(semitones)
    span = SLIDER_NEUTRAL - SLIDER_MIN if st < 0 else SLIDER_MAX - SLIDER_NEUTRAL
    return SLIDER_NEUTRAL + st * span / LIMIT


def make(semitones, sr):
    """A Shifter, or None at 0 semitones (bypass)."""
    st = clamp(semitones)
    if not st or not sr:
        return None
    return Shifter(st, int(sr))


def for_job(job, sr):
    """The message's Shifter for audio at `sr` (made on first use), or None when its pitch is 0 (bypass)."""
    st = clamp(job.get("pitch"))
    if not st or not sr:
        return None
    cache = job.setdefault("pitchers", {})
    sh = cache.get(sr)
    if sh is None:
        sh = cache[sr] = Shifter(st, int(sr))
    return sh


def restart(job, sr):
    """A new Shifter for `sr`: the message is played again from its start (a character voice's fallback after the
    streamed audio was dropped unheard)."""
    old = (job.get("pitchers") or {}).pop(sr, None)
    sh = for_job(job, sr)
    if old is not None and sh is not None:
        sh.cpu_s += old.cpu_s              # (the message's diagnostics count both)
    return sh


def run(shifter, audio):
    """All of `audio` through `shifter`, flushed (the rest of a message in one piece); `audio` when shifter is None."""
    if shifter is None:
        return audio
    return np.concatenate([shifter.process(audio), shifter.flush()])


def note(trace, job):
    """Diagnostics: the message's pitch and the processor time it took (nothing when it was off)."""
    shifters = list((job.get("pitchers") or {}).values())
    if trace and shifters:
        trace.set(pitch=clamp(job.get("pitch")), pitch_ms=round(1000 * sum(s.cpu_s for s in shifters), 2))


def _fft_size(n):
    """The smallest 2^a 3^b 5^c >= n (a fast FFT length)."""
    best = 1 << max(0, (n - 1).bit_length())
    f5 = 1
    while f5 < best:
        f35 = f5
        while f35 < best:
            f = f35
            while f < n:
                f *= 2
            best = min(best, f)
            f35 *= 3
        f5 *= 5
    return best


class Shifter:
    """One message's pitch shift at one sample rate. Positions are absolute sample numbers: input sample i, stretched
    sample m (frame k covers m = (k-1)*hs .. (k+1)*hs and its centre maps to input k*hs/r), output sample j (reads the
    stretched audio at j*r, i.e. around input j: no delay is added, the output only waits for the input it needs)."""

    def __init__(self, semitones, sr):
        self.semitones, self.sr = semitones, sr
        self.r = r = ratio(semitones)
        n = max(64, int(round(FRAME_S * sr / 2.0)) * 2)
        self.n, self.hs = n, n // 2
        self.tol = max(8, int(round(TOLERANCE_S * sr)))
        self.win = (0.5 - 0.5 * np.cos(2.0 * np.pi * np.arange(n) / n)).astype(np.float32)   # periodic: sums to 1
        self.nfft = _fft_size(2 * self.tol + n)
        fc = min(1.0, 1.0 / r)              # the sinc's cutoff: pitch up keeps what fits under the new Nyquist
        self.w = w = int(np.ceil(TAPS / fc))
        self.offs = np.arange(-w + 1, w + 1)
        d = (np.arange(PHASES + 1) / float(PHASES))[:, None] - self.offs[None, :]
        k = fc * np.sinc(fc * d) * np.i0(BETA * np.sqrt(np.clip(1.0 - (d / w) ** 2, 0.0, None))) / np.i0(BETA)
        k /= k.sum(axis=1, keepdims=True)   # every position sums to 1: the level never ripples
        self.table = [np.ascontiguousarray(col, dtype=np.float32) for col in k.T]   # per tap, indexed by position
        pad = n + self.hs + 2 * self.tol + 8
        self.x = np.zeros(pad, np.float32)  # input from absolute sample x0 (silence before the first sample)
        self.x0 = -pad
        self.got = 0                        # input samples received
        self.k = 0                          # the next WSOLA frame
        self.prev = None                    # where the previous frame started (input sample)
        self.tail = np.zeros(self.hs, np.float32)    # its second half, waiting for the next frame
        self.s = np.zeros(0, np.float32)    # finished stretched audio from stretched sample s0
        self.s0 = -self.hs
        self.out = 0                        # output samples given so far
        self.cpu_s = 0.0                    # processor time spent (diagnostics)
        e = max(2, int(round(EDGE_S * sr)))
        self.fade = (0.5 - 0.5 * np.cos(np.pi * (np.arange(e) + 0.5) / e)).astype(np.float32)   # 0 -> 1

    def process(self, piece):
        """Add the next piece of the message; returns the output that is finished (may be shorter or empty)."""
        t = time.perf_counter()
        x = np.asarray(piece, dtype=np.float32).reshape(-1)
        if len(x):
            self.x = np.concatenate([self.x, x])
            self.got += len(x)
        self._frames(self.x0 + len(self.x))
        y = self._fade_in(self._resample(self.got))
        self.cpu_s += time.perf_counter() - t
        return y

    def flush(self):
        """The message is complete: the rest of the output (silence is fed in after the last sample)."""
        t = time.perf_counter()
        out = []
        while self.out < self.got:
            self.x = np.concatenate([self.x, np.zeros(self.n, np.float32)])
            self._frames(self.x0 + len(self.x))
            out.append(self._fade_in(self._resample(self.got)))
        y = np.concatenate(out) if out else np.zeros(0, np.float32)
        e = min(len(y), len(self.fade))     # the message's last samples (flush returns at least the lookahead)
        if e:
            y[len(y) - e:] *= self.fade[::-1][len(self.fade) - e:]
        self.cpu_s += time.perf_counter() - t
        return y

    def _fade_in(self, y):
        """The fade over the message's first output samples (y ends at self.out)."""
        start = self.out - len(y)
        if start < len(self.fade) and len(y):
            e = min(len(y), len(self.fade) - start)
            y[:e] *= self.fade[start:start + e]
        return y

    def _span(self, a, b):
        return self.x[a - self.x0:b - self.x0]

    def _frames(self, end):
        """Add every frame whose input is all before absolute input sample `end`."""
        n, hs, tol, r = self.n, self.hs, self.tol, self.r
        done = []
        while True:
            a = int(round(self.k * hs / r)) - hs          # the frame's nominal start
            if self.prev is None:
                if a + n > end:
                    break
                p = a
            else:
                t0 = self.prev + hs                        # what naturally follows the previous frame
                lo = a - tol
                if max(lo + 2 * tol + n, t0 + n) > end:
                    break
                p = lo + self._best(self._span(lo, lo + 2 * tol + n), self._span(t0, t0 + n))
            frame = self._span(p, p + n) * self.win
            done.append(frame[:hs] + self.tail)
            self.tail = frame[hs:]
            self.prev = p
            self.k += 1
        if done:
            self.s = np.concatenate([self.s] + done)
            first = min(int(round(self.k * hs / r)) - hs - tol, self.prev + hs)   # what the next frame may read
            if first > self.x0:
                self.x = self.x[first - self.x0:]
                self.x0 = first

    def _best(self, seg, tmpl):
        """Offset 0..2*tol of the frame in `seg` that best continues `tmpl` (normalised cross-correlation, through
        the FFT); the nominal place (tol) where there is only silence to match."""
        m = 2 * self.tol + 1
        if float(np.dot(tmpl, tmpl)) <= 1e-10 * len(tmpl):
            return self.tol
        c = np.fft.irfft(np.fft.rfft(seg, self.nfft) * np.conj(np.fft.rfft(tmpl, self.nfft)), self.nfft)[:m]
        sq = np.concatenate(([0.0], np.cumsum(np.square(seg, dtype=np.float64))))
        e = sq[self.n:self.n + m] - sq[:m]
        return int(np.argmax(c / np.sqrt(np.maximum(e, 1e-10 * self.n))))

    def _resample(self, limit):
        """Output samples whose sinc taps are all finished stretched audio, up to `limit` samples in all."""
        r, w = self.r, self.w
        last = self.s0 + len(self.s) - 1 - w             # the highest floor(j * r) that can be read
        hi = max(0, int(np.ceil((last + 1) / r)))
        while hi > self.out and np.floor((hi - 1) * r) > last:
            hi -= 1
        while np.floor(hi * r) <= last:
            hi += 1
        hi = min(hi, limit)
        pieces = []
        while self.out < hi:
            j = np.arange(self.out, min(hi, self.out + BLOCK), dtype=np.int64)
            t = j * r
            base = np.floor(t)
            ph = np.rint((t - base) * PHASES).astype(np.intp)
            at = base.astype(np.int64) - self.s0
            y = np.zeros(len(j), np.float32)
            for off, col in zip(self.offs, self.table):  # tap by tap: the same sums whatever the block size
                y += self.s[at + off] * col[ph]
            pieces.append(y)
            self.out = int(j[-1]) + 1
        # stretched audio no later output reads (never more than is there: before the first frame there is none)
        drop = min(int(np.floor(self.out * r)) - w + 1 - self.s0, len(self.s))
        if drop > 0:
            self.s = self.s[drop:]
            self.s0 += drop
        return np.concatenate(pieces) if pieces else np.zeros(0, np.float32)
