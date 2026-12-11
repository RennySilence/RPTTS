"""RTTS Custom: Resource Protection ("Warn me when the graphics card is overloaded", Settings > General).

A light watch on the graphics card while RTTS is running. Once a second (about 1-3 ms of processor time, nothing on
the card) it reads:

    NVML       free video memory, and whether the card is slowing itself down (NVML's clock event reasons: hardware
               slowdown, overheating, power brake; the everyday power cap and idle reasons are ignored)
    Windows    how much of the voice engine's and the character voice's graphics memory Windows has moved out of the
               card into system RAM ("shared" in Task Manager), on the adapter that process uses: the sign that the
               card is oversubscribed. On the user's own sessions it rose only during the one real stall
               (68 -> 132 MB, 35 s without sound, 2026-12-02 08:56)
    RTTS       whether a message is being made while the voice engine sends no sound (a stall), from the worker's
               reply channel (not from playback, which can wait on purpose)

The card's load (utilization) is NOT used: a busy card is normal while a game and a voice engine run. Free memory
under 512 MB isn't either (common in healthy play: Windows keeps ~400 MB free by moving memory out); only under
FREE_FLOOR_MB (or 2.5 % of the card) counts.

When at least one sign lasts SUSTAIN_S seconds in a row (brief spikes never count), RTTS is running, and no voice
model or character voice is loading (their own memory peak is expected; also GRACE_S after), RTTS shows one small
notice that never takes the keyboard from the game, with three choices: switch to a lighter voice engine (picked by
recommend(): the voice's language, so translation keeps working, the installed engines, the card's size and what
the character voice and the game already use; the old model leaves before the new one loads, the character voice
and the language never change), pause speech, or continue. No notice again for 30 minutes after "Continue anyway",
10 minutes after any other answer or none; at most MAX_NOTICES per session.

This is a warning, never a guarantee: graphics driver timeouts have causes RTTS can't see (the 2026-12-02 timeout
was on the 3D engine while RTTS was idle).

Tests: benchmarks\\checks\\guard_check.py (the rules, recommendations, the notice window, a replay of diagnostics
files, the cost) and the simulated-pressure part of benchmarks\\ui_check.py (RTTS_GUARD_SIM=<json file>: the guard
reads its numbers from that file instead of the card, so nothing is ever really exhausted).
"""

import ctypes
import json
import os
import re
import sys
import threading
import time

import rtts_diag

TICK_S = 1.0
SUSTAIN_S = 5.0                # every sample critical for this long before a notice
SPILL_MB = 32                  # a helper's memory in system RAM this much above its own usual amount
STALL_S = 4.0                  # a message being made with no sound from the voice engine for this long
FREE_FLOOR_MB = 192            # free video memory under this (or 2.5 % of the card, whichever is more)
FREE_FLOOR_SHARE = 0.025
HW_SLOWDOWN = 0x8 | 0x20 | 0x40 | 0x80     # NVML: hardware slowdown, software thermal, hardware thermal, power brake
WARMUP_S = 10.0                # a helper's first seconds: its usual "shared" amount is still settling
GRACE_S = 20.0                 # after a model / character voice load: the load's own memory peak
COOLDOWN = {"continue": 30 * 60, "ignored": 10 * 60, "pause": 10 * 60, "switch": 10 * 60}
MAX_NOTICES = 3                # per RTTS session
NOTICE_TIMEOUT_S = 120         # an unanswered notice hides itself (counts as "ignored")
RECENT_S = 120                 # RTTS counts as in use while Start is on, while it speaks, and this long after a message

# Approximate card memory of each voice model's worker, MB (RTX 4060 Ti 8 GB, session 2-6 measurements after a few
# messages; 0 = runs on the processor). Only used to compare choices: the current engine's number is read live.
CARD_MB = {"qwen3-1.7b": 4250, "qwen3-1.7b-int8": 2750, "qwen3-0.6b": 2300, "chatterbox": 2600,
           "chatterbox-turbo": 1850, "chatterbox-nano": 1300, "orpheus": 3500, "pocket-tts": 0, "kokoro-best": 0,
           "kokoro-fast": 0, "piper-high": 0, "piper-medium": 0, "piper-low": 0, "espeak": 0}
# From the most to the least natural (the user's own ranking first: Qwen3-TTS 1.7B, then Chatterbox Turbo)
QUALITY = ["qwen3-1.7b", "qwen3-1.7b-int8", "chatterbox-turbo", "chatterbox", "qwen3-0.6b", "chatterbox-nano",
           "orpheus", "kokoro-best", "pocket-tts", "kokoro-fast", "piper-high", "piper-medium", "piper-low", "espeak"]
MIN_SAVING_MB = 400            # a suggestion must free at least this much
HEADROOM_MB = 1024             # ... and should leave this much of the card free (or 12 % of it)
HEADROOM_SHARE = 0.12


# ------------------------------------------------------------------------------------------------ the rules
class PressureMonitor:
    """The decision, from one sample a second. A sample is a dict:

        t         monotonic seconds                   running   RTTS is speaking chat (Start pressed)
        free      free video memory, MB (NVML)        loading   a voice model or character voice is loading
        total     the card's memory, MB               stall_s   seconds without sound while a message is made
        throttle  NVML clock event reasons (bits)     cpu       the voice engine runs on the processor
        pids      {"tts": pid, "rvc": pid}            shr       {"tts": MB, "rvc": MB} in system RAM ("shared")

    update(sample) returns a notice dict when one should be shown (then nothing until answered(...))."""

    def __init__(self, sustain_s=SUSTAIN_S, tick_s=TICK_S):
        self.sustain_s = float(sustain_s)
        self.tick_s = float(tick_s)
        self.need = max(1, int(round(self.sustain_s / self.tick_s)))
        self.base = {}             # (name, pid) -> its usual "shared" MB (the lowest non-zero value seen)
        self.seen = {}             # (name, pid) -> when it first appeared
        self.run = []              # the current run of critical samples: [(t, reasons)]
        self.grace_until = 0.0
        self.cooldown_until = 0.0
        self.notices = 0
        self.showing = False
        self.last_reasons = {}

    def reasons(self, s):
        """The critical signs in one sample: {"free" | "spill_tts" | "spill_rvc" | "stall" | "hw": number}."""
        out = {}
        total, free = s.get("total"), s.get("free")
        if free is not None and total:
            if free < max(FREE_FLOOR_MB, FREE_FLOOR_SHARE * total):
                out["free"] = int(free)
        pids, shr = s.get("pids") or {}, s.get("shr") or {}
        for name in ("tts", "rvc"):
            pid, mb = pids.get(name), shr.get(name)
            if not pid or mb is None:
                continue
            key = (name, int(pid))
            first = self.seen.setdefault(key, s["t"])
            if mb > 0:
                self.base[key] = min(self.base.get(key, mb), mb)
            base = self.base.get(key)
            if base is not None and s["t"] - first >= WARMUP_S and mb >= base + SPILL_MB:
                out["spill_" + name] = int(round(mb - base))
        if (s.get("stall_s") or 0) >= STALL_S and not s.get("cpu"):
            out["stall"] = int(s["stall_s"])
        thr = s.get("throttle")
        if thr and int(thr) & HW_SLOWDOWN:
            out["hw"] = int(thr) & HW_SLOWDOWN
        return out

    def update(self, s):
        now = s["t"]
        r = self.reasons(s)                 # always (keeps the helpers' usual amounts current)
        self.last_reasons = r
        if s.get("loading"):
            self.grace_until = max(self.grace_until, now + GRACE_S)
        if not r or s.get("loading") or now < self.grace_until or not s.get("running", True):
            self.run = []
            return None
        if self.run and now - self.run[-1][0] > 3 * self.tick_s:
            self.run = []                   # a gap in the samples: start counting again
        self.run.append((now, r))
        if len(self.run) < self.need or now - self.run[0][0] < self.sustain_s - self.tick_s - 1e-6:
            return None
        if self.showing or now < self.cooldown_until or self.notices >= MAX_NOTICES:
            return None
        worst = {}
        for _t, rr in self.run:
            for k, v in rr.items():
                worst[k] = min(worst[k], v) if k == "free" and k in worst else max(worst.get(k, v), v)
        self.showing = True
        self.notices += 1
        return {"reasons": worst, "seconds": round(now - self.run[0][0] + self.tick_s, 1), "free": s.get("free"),
                "total": s.get("total"), "used": s.get("used"), "ded": dict(s.get("ded") or {}),
                "shr": dict(shr_of(s)), "number": self.notices}

    def answered(self, choice, now):
        """The notice was answered: "switch", "pause", "continue", or "ignored" (it timed out / was closed)."""
        self.showing = False
        self.run = []
        self.cooldown_until = now + COOLDOWN.get(choice, COOLDOWN["ignored"])


def shr_of(s):
    return s.get("shr") or {}


# ------------------------------------------------------------------------------------------------ the suggestion
def recommend(current_id, current_mb, options, total_mb, used_mb):
    """The voice engine to suggest instead of current_id, or None.

    options: {id: {"name", "voice", "voice_label", "same_voice"}}: the models RTTS could switch to without changing
        the language (they have a voice in it, so translation keeps its target) that are installed (files,
        environment, the int8 kernel), the current one left out. RTTS builds it (RTTS.guard_options).
    current_mb: what the current voice engine holds on the card now (Windows' counter; CARD_MB if unknown).
    total_mb / used_mb: the whole card (NVML). Everything else on it (the game, the character voice, the desktop) is
        used_mb - current_mb, so a character voice on the card leaves less room for the new model.

    Picks the most natural option (QUALITY) that frees at least MIN_SAVING_MB and should fit next to everything else
    with HEADROOM left; if none would fit, the one that frees the most (the most natural of those)."""
    if current_mb is None:
        current_mb = CARD_MB.get(current_id)
    if not current_mb or not options:
        return None
    lighter = [(i, o) for i, o in options.items() if i != current_id and i in CARD_MB
               and CARD_MB[i] <= current_mb - MIN_SAVING_MB]
    if not lighter:
        return None
    rank = lambda i: QUALITY.index(i) if i in QUALITY else len(QUALITY)
    room = None
    if total_mb and used_mb is not None:
        others = max(0, used_mb - current_mb)
        room = total_mb - max(HEADROOM_MB, HEADROOM_SHARE * total_mb) - others
    fits = [(i, o) for i, o in lighter if room is not None and CARD_MB[i] <= room]
    if fits:
        i, o = min(fits, key=lambda io: rank(io[0]))
    else:
        i, o = min(lighter, key=lambda io: (CARD_MB[io[0]], rank(io[0])))
    return dict(o, id=i, est_mb=CARD_MB[i], frees_mb=int(current_mb - CARD_MB[i]), fits=bool(fits))


# ------------------------------------------------------------------------------------------------ the numbers
if sys.platform == "win32":
    from ctypes import wintypes

    class MemCounters(rtts_diag.GpuCounters):
        """Windows' \\GPU Process Memory(*) counters (dedicated = on the card, shared = in system RAM) for a few
        pids, on the adapter where each has the most memory (a laptop's other graphics chip is left out). Only the
        two memory counters: the engine-utilization array rtts_diag also reads is the costly one."""

        def __init__(self):
            self.pdh = ctypes.WinDLL("pdh")
            self.q = wintypes.HANDLE()
            if self.pdh.PdhOpenQueryW(None, None, ctypes.byref(self.q)):
                raise OSError("PdhOpenQuery failed")
            self.c = {}
            for key, path in (("ded", r"\GPU Process Memory(*)\Dedicated Usage"),
                              ("shr", r"\GPU Process Memory(*)\Shared Usage")):
                h = wintypes.HANDLE()
                if self.pdh.PdhAddEnglishCounterW(self.q, path, None, ctypes.byref(h)) == 0:
                    self.c[key] = h
            if len(self.c) < 2:
                self.close()
                raise OSError("no GPU memory counters")

        def read_pids(self, pids):
            """{pid: {"ded": MB, "shr": MB}} for the pids given (missing = no graphics memory)."""
            self.pdh.PdhCollectQueryData(self.q)
            want = {int(p) for p in pids if p}
            per = {}
            for key in ("ded", "shr"):
                for name, value in self._array(self.c[key]):
                    m = re.match(r"pid_(\d+)_luid_(\w+?)_phys", name)
                    if m and int(m.group(1)) in want:
                        d = per.setdefault((int(m.group(1)), m.group(2)), {"ded": 0.0, "shr": 0.0})
                        d[key] += value / 2 ** 20
            out = {}
            for (pid, _luid), d in per.items():
                if pid not in out or d["ded"] > out[pid]["ded"]:
                    out[pid] = d
            return out
else:
    class MemCounters:
        def __init__(self):
            raise OSError("Windows only")


class Sampler:
    """The real numbers: NVML (free memory, slowdown reasons) + Windows' per-process graphics memory counters. Session
    39: on an AMD card the card's memory comes from Windows too (rtts_diag.card_reader, rptts_gpu.DxgiCard: no
    slowdown reasons, so the "hw" sign never shows; the free memory, spill and stall signs work the same)."""

    def __init__(self):
        self.nvml = rtts_diag.card_reader()
        self.mem = None
        try:
            self.mem = MemCounters()
        except Exception:
            self.mem = None

    def ok(self):
        return self.nvml is not None

    def sample(self, pids):
        s = {}
        total, used, free, _reserved = self.nvml.memory()
        s.update(total=total, used=used, free=free)
        if self.nvml.throttle is not None:
            r = ctypes.c_ulonglong()
            if self.nvml.throttle(self.nvml.h, ctypes.byref(r)) == 0:
                s["throttle"] = int(r.value)
        if self.mem is not None and pids:
            try:
                m = self.mem.read_pids(pids.values())
                s["ded"] = {n: round(m.get(int(p), {}).get("ded", 0.0)) for n, p in pids.items() if p}
                s["shr"] = {n: round(m.get(int(p), {}).get("shr", 0.0)) for n, p in pids.items() if p}
            except Exception:
                pass
        return s

    def close(self):
        for x in (self.mem, self.nvml):
            try:
                if x is not None:
                    x.close()
            except Exception:
                pass


class SimSampler:
    """Simulated pressure for tests (RTTS_GUARD_SIM=<file>): every sample reads that JSON file, e.g.
    {"total": 8188, "used": 7000, "free": 900, "throttle": 1, "shr": {"tts": 68, "rvc": 68}, "ded": {...},
    "stall_s": 0}. Missing keys get calm defaults; nothing is read from the card, nothing is ever exhausted."""

    CALM = {"total": 8188, "used": 6000, "free": 1900, "throttle": 1}

    def __init__(self, path):
        self.path = path

    def ok(self):
        return True

    def sample(self, pids):
        s = dict(self.CALM)
        try:
            with open(self.path, encoding="utf-8") as f:
                s.update(json.load(f))
        except (OSError, ValueError):
            pass
        return s

    def close(self):
        pass


def make_sampler():
    """The sampler RTTS uses: simulated when RTTS_GUARD_SIM names a file, else the real counters (None if the card
    can't be read: no NVIDIA driver and no AMD card)."""
    sim = os.environ.get("RTTS_GUARD_SIM")
    if sim:
        return SimSampler(sim)
    try:
        s = Sampler()
    except Exception:
        return None
    if not s.ok():
        s.close()
        return None
    return s


# ------------------------------------------------------------------------------------------------ the thread
class Guard:
    """Runs the monitor once a second on its own thread.

    state_fn() -> {"pids", "stall_s", "loading", "running", "cpu"} is called on the guard's thread: it must only
    read attributes (never wait on a worker's request lock or touch Tk). on_notice(notice) is called on the guard's
    thread too (RTTS posts it to the Tk thread). The simulated sampler's numbers win over state_fn's."""

    def __init__(self, state_fn, on_notice, sampler=None, tick_s=TICK_S, clock=time.monotonic, monitor=None):
        self.state_fn = state_fn
        self.on_notice = on_notice
        self.sampler = sampler
        self.tick_s = float(tick_s)
        self.clock = clock
        self.monitor = monitor or PressureMonitor(tick_s=tick_s)
        self.lock = threading.Lock()
        self.thread = None
        self._stop = threading.Event()
        self.last = {}
        self.cost_ms = []
        self.error = None

    def start(self):
        """Start watching on the guard's own thread. The sampler is made there (opening NVML and Windows' counters
        takes about 0.3 s, too long for the window's thread); if the card can't be read (no NVIDIA driver), the
        thread ends at once and .error says so."""
        if self.thread is not None and self.thread.is_alive():
            return True
        self._stop.clear()
        self.thread = threading.Thread(target=self._run, name="rtts-guard", daemon=True)
        self.thread.start()
        return True

    def stop(self):
        self._stop.set()
        t = self.thread
        if t is not None:
            t.join(3.0)
        self.thread = None
        s, self.sampler = self.sampler, None
        if s is not None:
            s.close()

    def running(self):
        return self.thread is not None and self.thread.is_alive()

    def answered(self, choice):
        with self.lock:
            self.monitor.answered(choice, self.clock())

    def tick(self):
        """One sample and decision (the thread's body; tests call it directly)."""
        t0 = time.perf_counter()
        st = dict(self.state_fn() or {})
        s = dict(st)
        if st.get("running", True) and not st.get("loading"):
            s.update(self.sampler.sample(st.get("pids") or {}))     # (idle or loading: nothing to decide, no cost)
        s["t"] = self.clock()
        with self.lock:
            notice = self.monitor.update(s)
        self.last = s
        self.cost_ms = (self.cost_ms + [1000 * (time.perf_counter() - t0)])[-120:]
        if notice is not None:
            self.on_notice(notice)
        return notice

    def _run(self):
        if self.sampler is None:
            try:
                self.sampler = make_sampler()
            except Exception:
                self.sampler = None
            if self.sampler is None:
                self.error = self.error or "the graphics card can't be read here (no NVIDIA driver)"
                return
        while not self._stop.wait(self.tick_s):
            try:
                self.tick()
            except Exception as e:          # never take RTTS down; keep the first error for the log
                if self.error is None:
                    self.error = "%s: %s" % (e.__class__.__name__, e)


# ------------------------------------------------------------------------------------------------ the notice
def notice_lines(notice, tr):
    """What the notice says happened, in plain words."""
    r = notice.get("reasons") or {}
    out = []
    if "stall" in r:
        out.append(tr("The voice engine made no sound for %d seconds while speaking.") % r["stall"])
    spill = max(r.get("spill_tts", 0), r.get("spill_rvc", 0))
    if spill:
        out.append(tr("Windows is moving RTTS's graphics memory into system RAM (%d MB so far): the card is full, "
                      "which slows everything that uses it.") % spill)
    if "free" in r:
        out.append(tr("Only %d MB of the card's %d MB of video memory is free.") % (r["free"], notice.get("total") or 0))
    if "hw" in r:
        out.append(tr("The graphics card is slowing itself down (heat or power limit)."))
    return out


def suggestion_lines(rec, tr, tone_lost=False):
    """What the Switch button would do, in plain words: the model, roughly how much it frees, what stays the same
    and what doesn't (the base voice when that model hasn't got the same speaker; the speaking tone when that model
    can't take one). rec: recommend()'s result, or None."""
    if not rec:
        return [tr("No lighter voice engine for this language is installed.")]
    out = [tr("Suggested: %s, about %.1f GB less video memory.") % (rec["name"], rec["frees_mb"] / 1024.0)]
    if rec.get("same_voice"):
        out.append(tr("Your character voice and language stay the same, and so does the base voice, %s.")
                   % rec["voice_label"])
    else:
        out.append(tr("Your character voice and language stay the same; the base voice would be %s.")
                   % rec["voice_label"])
    if tone_lost:
        out.append(tr("Speaking tone isn't available with %s.") % rec["name"])
    if not rec.get("fits"):
        out.append(tr("Even then the card may stay quite full next to the game."))
    return out


GWL_EXSTYLE = -20
WS_EX_TOPMOST, WS_EX_TOOLWINDOW, WS_EX_APPWINDOW, WS_EX_NOACTIVATE = 0x8, 0x80, 0x40000, 0x08000000
SWP_NOSIZE, SWP_NOMOVE, SWP_NOACTIVATE, SWP_FRAMECHANGED = 0x1, 0x2, 0x10, 0x20
HWND_TOPMOST = -1


def _user32():
    """A private user32 (its own function objects, so these argtypes never affect RTTS's other ctypes calls)."""
    u = ctypes.WinDLL("user32", use_last_error=True)
    from ctypes import wintypes as w
    u.GetWindowLongPtrW.restype = ctypes.c_ssize_t
    u.GetWindowLongPtrW.argtypes = (w.HWND, ctypes.c_int)
    u.SetWindowLongPtrW.restype = ctypes.c_ssize_t
    u.SetWindowLongPtrW.argtypes = (w.HWND, ctypes.c_int, ctypes.c_ssize_t)
    u.SetWindowPos.argtypes = (w.HWND, w.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_uint)
    u.GetForegroundWindow.restype = w.HWND
    u.IsWindowVisible.argtypes = (w.HWND,)
    u.SystemParametersInfoW.argtypes = (ctypes.c_uint, ctypes.c_uint, ctypes.c_void_p, ctypes.c_uint)
    return u


def work_area():
    """(left, top, right, bottom) of the main screen without the taskbar, or None."""
    if sys.platform != "win32":
        return None
    from ctypes import wintypes as w
    r = w.RECT()
    if _user32().SystemParametersInfoW(0x30, 0, ctypes.byref(r), 0):      # SPI_GETWORKAREA
        return r.left, r.top, r.right, r.bottom
    return None


class Notice:
    """A small window in the corner of the main screen that never takes the keyboard: an override-redirect Tk window
    (Tk shows those without activating them and never focuses them) made WS_EX_NOACTIVATE while still hidden
    (clicking it doesn't activate it either), put on top with SWP_NOACTIVATE, no taskbar button. Tk's own
    "-topmost" attribute is NOT used: it calls SetWindowPos without SWP_NOACTIVATE, which made the notice the
    foreground window (measured: the game would have lost the keyboard). benchmarks\\checks\\guard_check.py checks
    the foreground window before, during and after."""

    def __init__(self, root, title, lines, buttons, footer="", timeout_s=NOTICE_TIMEOUT_S, on_timeout=None,
                 wrap=380):
        import tkinter as tk
        from tkinter import font as tkfont
        from tkinter import ttk
        self.root = root
        self.closed = False
        self.on_timeout = on_timeout
        self.after_id = None
        self.hwnd = None
        top = self.top = tk.Toplevel(root)
        top.withdraw()
        top.overrideredirect(True)
        outer = ttk.Frame(top, padding=14, borderwidth=1, relief="solid")
        outer.pack(fill="both", expand=True)
        self.bold = tkfont.nametofont("TkDefaultFont").copy()
        self.bold.configure(weight="bold", size=self.bold.cget("size") + 1 if self.bold.cget("size") > 0 else -14)
        ttk.Label(outer, text=title, font=self.bold).pack(anchor="w")
        for line in lines:
            ttk.Label(outer, text=line, wraplength=wrap, justify="left").pack(anchor="w", pady=(6, 0))
        if footer:
            ttk.Label(outer, text=footer, wraplength=wrap, justify="left", foreground="#777").pack(anchor="w",
                                                                                                    pady=(8, 0))
        row = ttk.Frame(outer)
        row.pack(anchor="e", pady=(12, 0))
        self.buttons = {}
        for key, label, fn in buttons:
            b = ttk.Button(row, text=label, command=lambda f=fn, k=key: self._choose(k, f), takefocus=False)
            b.pack(side="left", padx=(6, 0))
            self.buttons[key] = b
        top.update_idletasks()
        w, h = top.winfo_reqwidth(), top.winfo_reqheight()
        area = work_area() or (0, 0, root.winfo_screenwidth(), root.winfo_screenheight())
        x, y = area[2] - w - 16, area[3] - h - 16
        top.geometry("%dx%d+%d+%d" % (w, h, x, y))
        top.update_idletasks()
        self.hwnd = self._no_activate()        # on the hidden window (Tk has made it by now)
        top.deiconify()                        # override-redirect: shown without activation, never focused
        top.update_idletasks()
        self._on_top()
        if timeout_s:
            self.after_id = root.after(int(timeout_s * 1000), self._timeout)

    def _no_activate(self):
        if sys.platform != "win32":
            return None
        try:
            u = _user32()
            hwnd = int(self.top.wm_frame(), 16)
            ex = u.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
            u.SetWindowLongPtrW(hwnd, GWL_EXSTYLE, (ex | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW) & ~WS_EX_APPWINDOW)
            return hwnd
        except Exception:
            return None

    def _on_top(self):
        if self.hwnd is None:
            return
        try:
            _user32().SetWindowPos(self.hwnd, HWND_TOPMOST, 0, 0, 0, 0,
                                   SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_FRAMECHANGED)
        except Exception:
            pass

    def ex_style(self):
        if self.hwnd is None:
            return None
        return _user32().GetWindowLongPtrW(self.hwnd, GWL_EXSTYLE)

    def visible(self):
        if self.closed:
            return False
        if self.hwnd is not None:
            return bool(_user32().IsWindowVisible(self.hwnd))
        return bool(self.top.winfo_ismapped())

    def _choose(self, key, fn):
        if self.closed:
            return
        self.close()
        fn()

    def _timeout(self):
        self.after_id = None
        if not self.closed:
            self.close()
            if self.on_timeout is not None:
                self.on_timeout()

    def close(self):
        if self.closed:
            return
        self.closed = True
        if self.after_id is not None:
            try:
                self.root.after_cancel(self.after_id)
            except Exception:
                pass
            self.after_id = None
        try:
            self.top.destroy()
        except Exception:
            pass


def foreground_window():
    """The window that has the keyboard now (a handle), or None off Windows."""
    if sys.platform != "win32":
        return None
    return _user32().GetForegroundWindow()


if __name__ == "__main__":             # python rtts_guard.py: a few real samples, to check the counters work here
    smp = make_sampler()
    if smp is None:
        print("no NVIDIA driver (NVML): Resource Protection can't run here")
        sys.exit(1)
    me = {"app": os.getpid()}
    for _ in range(3):
        t = time.perf_counter()
        print(smp.sample(me), "%.2f ms" % (1000 * (time.perf_counter() - t)))
        time.sleep(1.0)
    smp.close()
