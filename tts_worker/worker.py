"""The TTS worker: runs ONE of RTTS Custom's PyTorch voice engines (Chatterbox, Pocket TTS, Qwen3-TTS) in its own
process and Python environment, so their libraries can't clash with RTTS's, with each other or with the RVC worker.

RTTS starts it with the engine's environment (.venv-chatterbox, .venv-pocket or .venv-qwen3tts) when one of those
voices is picked, and ends it when another model is picked or RTTS closes, which frees all of its memory (RAM and
video memory). The two talk over stdin / stdout only; nothing listens on the network, and the models are read from
RTTS's models folder (Hugging Face is put in offline mode, so nothing is downloaded or sent from here).

Each message, both ways:
    4-byte little-endian length | that many bytes of UTF-8 JSON | header["nbytes"] bytes of float32 audio
Requests carry "id" and "cmd"; every reply carries the same "id" and "ok" (with "error" when not ok).

Commands: hello, load {engine, variant, model_dir, device, threads, options}, synth {text, voice, options},
stream {text, voice, options}, warm, priority {level}, quit. A stream request gets several replies: audio pieces
with "more": true as they are made, then one with "more": false and the timings. cancel {target} (no reply) stops a
stream early; it is read on its own thread, so it works while a message is being made.
Anything printed goes to stderr, which RTTS writes to tts-worker.log.
"""

import json
import os
import queue
import struct
import sys
import threading
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
PROTOCOL = 2                   # must equal rtts_tts.PROTOCOL (2: load progress replies, etype in errors)
SR = 24000                     # every engine here makes 24 kHz audio (what RTTS's streaming and RVC expect)

# Idle OpenMP threads sleep instead of spinning (spinning keeps processor cores busy that the game needs), and
# Hugging Face libraries never go online: models come from RTTS's models folder. Set before anything imports them.
os.environ.setdefault("OMP_WAIT_POLICY", "PASSIVE")
os.environ.setdefault("KMP_BLOCKTIME", "0")
for _k in ("HF_HUB_OFFLINE", "TRANSFORMERS_OFFLINE", "HF_DATASETS_OFFLINE", "HF_HUB_DISABLE_TELEMETRY",
           "DO_NOT_TRACK", "HF_HUB_DISABLE_PROGRESS_BARS", "TOKENIZERS_PARALLELISM"):
    os.environ.setdefault(_k, "false" if _k == "TOKENIZERS_PARALLELISM" else "1")
# PyTorch's allocator grows its segments instead of adding new ones. Chatterbox's flow encoder asks for a little more
# memory every chunk of a message; with fixed segments the freed smaller blocks couldn't be reused and the cache grew
# with every long message (Turbo: 5.0 GB of video memory after a few 14 s messages; with this, 3.8 GB, flat).
# Measured bit-identical audio with and without it for Chatterbox and Qwen3-TTS (2026-11-30).
# RPTTS session 39 (experimental AMD): an AMD environment (.venv-*-rocm, PyTorch built for ROCm) keeps PyTorch's own
# allocator settings: expandable segments are unverified on Windows HIP. RPTTS_ROCM_ALLOC_CONF tries others (testers).
# MIOpen (AMD's cuDNN) keeps its tuning results in RPTTS's data folder (RTTS sets the paths) and looks them up instead
# of searching again (FAST: a missed shape uses its immediate-mode solver; Windows had a bug that re-tuned every call).
ROCM = os.environ.get("RPTTS_BACKEND") == "rocm" or sys.prefix.lower().rstrip("\\/").endswith("-rocm")
if ROCM:
    os.environ.pop("PYTORCH_CUDA_ALLOC_CONF", None)
    if os.environ.get("RPTTS_ROCM_ALLOC_CONF"):
        os.environ["PYTORCH_HIP_ALLOC_CONF"] = os.environ["RPTTS_ROCM_ALLOC_CONF"]
    os.environ.setdefault("MIOPEN_FIND_MODE", "FAST")
    os.environ.setdefault("MIOPEN_LOG_LEVEL", "3")
else:
    os.environ.setdefault("PYTORCH_CUDA_ALLOC_CONF", "expandable_segments:True")
# unused cached video memory goes back to Windows (and a game) after this long idle; RTTS_TTS_IDLE_RELEASE=0 keeps it
IDLE_RELEASE_S = float(os.environ.get("RTTS_TTS_IDLE_RELEASE") or 20.0)


if os.environ.get("RTTS_TTS_HANGDUMP"):            # diagnostics: dump every thread's stack every N seconds
    import faulthandler
    faulthandler.dump_traceback_later(int(os.environ["RTTS_TTS_HANGDUMP"]), repeat=True)


def log(*parts):
    print(time.strftime("[%H:%M:%S]"), *parts, file=sys.stderr, flush=True)


class Stats:
    """What happened in this process between messages, for RTTS's diagnostics (each message's final reply carries a
    "diag" block): garbage-collector pauses, the idle release of cached video memory, keep-alive steps. Counting
    costs a few microseconds; nothing here touches the graphics card."""

    def __init__(self):
        import gc
        self.gc_s = 0.0
        self.gc_runs = 0
        self._gc_t = None
        self.released_at = None        # last idle release (perf_counter)
        self.releases = 0
        self.wake_at = None            # last keep-alive / warm step
        self.wakes = 0
        self.last_end = None           # when the last message ended
        gc.callbacks.append(self._gc)

    def _gc(self, phase, info):
        if phase == "start":
            self._gc_t = time.perf_counter()
        elif self._gc_t is not None:
            self.gc_s += time.perf_counter() - self._gc_t
            self.gc_runs += 1
            self._gc_t = None

    def woke(self):
        self.wake_at = time.perf_counter()
        self.wakes += 1


STATS = Stats()


def cuda_broken(e):
    """A CUDA error this process can't recover from (a device-side assert, an illegal memory access): every later
    call fails with it, so the worker should end and RTTS start a fresh one. Running out of memory is not one."""
    text = str(e)
    if type(e).__name__ == "OutOfMemoryError" or "out of memory" in text:
        return False
    return type(e).__name__ == "AcceleratorError" or any(s in text for s in (
        "device-side assert", "illegal memory access", "unspecified launch failure", "CUDA error: misaligned",
        "HIP error: misaligned", "hipErrorIllegalAddress", "hipErrorLaunchFailure"))


def cuda_memory(reset=False):
    """The PyTorch allocator's numbers in MB (allocated / reserved / peak since the last reset) and its counters
    (allocation retries mean the cache was full and had to be emptied mid-message; device allocs / frees count
    cudaMalloc or segment-mapping calls, which are slow on Windows)."""
    try:
        import torch
        if not torch.cuda.is_initialized():
            return {}
        s = torch.cuda.memory_stats()
        out = {"alloc_mb": round(s.get("allocated_bytes.all.current", 0) / 2 ** 20),
               "reserved_mb": round(s.get("reserved_bytes.all.current", 0) / 2 ** 20),
               "peak_mb": round(s.get("allocated_bytes.all.peak", 0) / 2 ** 20),
               "inactive_split_mb": round(s.get("inactive_split_bytes.all.current", 0) / 2 ** 20),
               "alloc_retries": int(s.get("num_alloc_retries", 0)), "ooms": int(s.get("num_ooms", 0)),
               "device_allocs": int(s.get("num_device_alloc", 0)), "device_frees": int(s.get("num_device_free", 0))}
        if reset:
            torch.cuda.reset_peak_memory_stats()
        return out
    except Exception:
        return {}


SYNC_FLAGS = {"auto": 0, "spin": 1, "yield": 2, "block": 4}     # cudaDeviceSchedule*
# "yield" for the voice engines: measured on Qwen3-TTS 0.6B (RTX 4060 Ti), the first piece comes 45-90 ms sooner than
# with "block" (0.19 s instead of 0.24 s), for about one core while a message is made, which other threads (a game)
# get whenever they want it. Nothing waits on the graphics card while idle, so idle costs nothing.
SYNC_MODE = "yield"


def gpu_build():
    """RPTTS session 39: what this environment's PyTorch was built for: "rocm" (AMD), "cuda" (NVIDIA) or "cpu"."""
    import torch
    if getattr(torch.version, "hip", None):
        return "rocm"
    return "cuda" if torch.version.cuda else "cpu"


def hip_runtime():
    """The HIP runtime DLL (amdhip64_*.dll) a ROCm build of PyTorch has loaded: found among this process's modules,
    else in the folders TheRock's wheels put it in. None if there is none."""
    import ctypes
    import glob
    from ctypes import wintypes
    try:
        k32, psapi = ctypes.WinDLL("kernel32"), ctypes.WinDLL("psapi")
        k32.GetCurrentProcess.restype = wintypes.HANDLE
        psapi.EnumProcessModules.argtypes = (wintypes.HANDLE, ctypes.POINTER(ctypes.c_void_p), wintypes.DWORD,
                                             ctypes.POINTER(wintypes.DWORD))
        k32.GetModuleFileNameW.argtypes = (ctypes.c_void_p, wintypes.LPWSTR, wintypes.DWORD)
        mods, need = (ctypes.c_void_p * 1024)(), wintypes.DWORD()
        if psapi.EnumProcessModules(k32.GetCurrentProcess(), mods, ctypes.sizeof(mods), ctypes.byref(need)):
            buf = ctypes.create_unicode_buffer(1024)
            for h in mods[:min(1024, need.value // ctypes.sizeof(ctypes.c_void_p))]:
                if h and k32.GetModuleFileNameW(h, buf, 1024) and \
                        os.path.basename(buf.value).lower().startswith("amdhip64"):
                    return buf.value
    except Exception:
        pass
    import torch
    site = os.path.dirname(os.path.dirname(torch.__file__))
    for folder in (os.path.join(os.path.dirname(torch.__file__), "lib"), os.path.join(site, "_rocm_sdk_core", "bin"),
                   os.path.join(site, "_rocm_sdk_core", "lib")):
        found = sorted(glob.glob(os.path.join(folder, "amdhip64*.dll")))
        if found:
            return found[-1]
    return None


def blocking_cuda_waits(mode=None):
    """How the processor waits for the graphics card. CUDA's default spins a core; "block" sleeps (what the RVC
    worker does: no processor time while waiting), "yield" polls but gives the core to any other thread that wants
    it. Must run before CUDA is first used. Best effort. RPTTS session 39: on a ROCm build the same flags go to HIP
    (hipSetDeviceFlags takes the same values), else HIP would spin a core beside the game."""
    global SYNC_MODE
    mode = (os.environ.get("RTTS_TTS_SYNC") or mode or SYNC_MODE).lower()
    if os.environ.get("RTTS_TTS_SPIN") == "1":
        mode = "spin"
    SYNC_MODE = mode
    try:
        import ctypes
        import torch
        lib = os.path.join(os.path.dirname(torch.__file__), "lib")
        name = next((n for n in os.listdir(lib) if n.lower().startswith("cudart64")), None) if \
            os.path.isdir(lib) else None
        if name:
            ctypes.CDLL(os.path.join(lib, name)).cudaSetDeviceFlags(SYNC_FLAGS.get(mode, 4))
        elif getattr(torch.version, "hip", None):
            path = hip_runtime()
            if not path:
                log("HIP wait mode not set (amdhip64 not found)")
                return
            rc = ctypes.CDLL(path).hipSetDeviceFlags(ctypes.c_uint(SYNC_FLAGS.get(mode, 4)))
            if rc:
                log("HIP wait mode not set (hipSetDeviceFlags returned %s)" % rc)
    except Exception as e:
        log("CUDA wait mode not set (%s)" % e)


def hip_device(torch):
    """RPTTS session 39: the AMD card to use when several are visible (a Radeon card beside a Ryzen's integrated
    graphics): RPTTS_GPU_INDEX if set, else one whose architecture this PyTorch build has kernels for, most memory
    first. Made the current device, so every "cuda" tensor lands on it. (index, architecture)."""
    count = torch.cuda.device_count()
    want = os.environ.get("RPTTS_GPU_INDEX", "").strip()
    built = set(torch.cuda.get_arch_list() or [])
    cards = []
    for i in range(count):
        p = torch.cuda.get_device_properties(i)
        arch = (getattr(p, "gcnArchName", "") or "").split(":")[0]
        cards.append((arch in built, p.total_memory, -i, i, arch))
    if want.isdigit() and int(want) < count:
        pick = next(c for c in cards if c[3] == int(want))
    else:
        pick = max(cards)
    torch.cuda.set_device(pick[3])
    GPU_INFO["arch_built"] = bool(pick[0])
    if not pick[0]:
        log("This PyTorch build has no kernels for %s (it has %s): set up its AMD build again for this card."
            % (pick[4] or "this card", ", ".join(sorted(built)) or "none"))
    return pick[3], pick[4]


GPU_INFO = {}                  # what pick_device found (load replies carry it: backend, arch, gpu index / count)


class Channel:
    def __init__(self, rfile, wfile):
        self.r, self.w = rfile, wfile
        self.wlock = threading.Lock()

    def _read_exact(self, n):
        buf = bytearray()
        while len(buf) < n:
            chunk = self.r.read(n - len(buf))
            if not chunk:
                raise EOFError
            buf += chunk
        return bytes(buf)

    def read(self):
        (n,) = struct.unpack("<I", self._read_exact(4))
        if n > 1 << 20:
            raise ValueError("header too large")
        head = json.loads(self._read_exact(n).decode("utf-8"))
        size = int(head.get("nbytes") or 0)
        if size < 0 or size > 1 << 28:
            raise ValueError("payload too large")
        return head, (self._read_exact(size) if size else b"")

    def write(self, head, payload=b""):
        head = dict(head, nbytes=len(payload))
        data = json.dumps(head).encode("utf-8")
        with self.wlock:
            self.w.write(struct.pack("<I", len(data)) + data + payload)
            self.w.flush()


class UserError(Exception):
    """A problem to show the user as it is (not a crash)."""


def pick_device(pref, sync=None):
    """(device string, description). CUDA when it works and is wanted, else the processor. RPTTS session 39: a ROCm
    build of PyTorch keeps the "cuda" device type for AMD cards (HIP), so everything below is the same for them; the
    description says ROCm and the card's architecture (never "CPU": RTTS reads that word as the processor).
    RPTTS_GPU_FAULT=init (tests) makes the card fail its test, as a broken driver would."""
    import torch
    pref = (pref or "auto").lower()
    build = gpu_build()
    GPU_INFO.clear()
    GPU_INFO.update(backend="cpu", build=build)
    if pref in ("auto", "cuda"):
        blocking_cuda_waits(sync)                     # before CUDA's first use
    if pref in ("auto", "cuda") and torch.cuda.is_available():
        try:
            if os.environ.get("RPTTS_GPU_FAULT") == "init":
                raise RuntimeError("RPTTS_GPU_FAULT=init: simulated graphics card failure")
            index, arch = hip_device(torch) if build == "rocm" else (0, "")
            (torch.ones(8, device="cuda") * 2).sum().item()        # make sure the driver really runs it
            name = torch.cuda.get_device_name(index)
            mem = torch.cuda.get_device_properties(index).total_memory / 1024 ** 3
            GPU_INFO.update(backend=build, gpu_index=index, gpu_count=torch.cuda.device_count())
            if build == "rocm":
                GPU_INFO.update(arch=arch, hip=torch.version.hip)
                return "cuda", "%s (ROCm %s, %s, %.0f GB, experimental)" % (name, torch.version.hip, arch, mem)
            return "cuda", "%s (CUDA %s, %.0f GB)" % (name, torch.version.cuda, mem)
        except Exception:
            log("CUDA is available but failed a test, using the processor:\n" + traceback.format_exc())
            GPU_INFO["backend"] = "cpu-fallback"
    elif pref == "cuda" and build == "rocm":
        raise UserError("This voice needs a graphics card, and PyTorch (ROCm) can't use the AMD card here: update "
                        "the AMD Adrenalin driver, or check that the card is a supported Radeon (RX 7000 / 9000).")
    elif pref == "cuda":
        raise UserError("This voice needs an NVIDIA graphics card (CUDA), and PyTorch can't use one here.")
    if pref == "cuda" and build == "rocm" and GPU_INFO["backend"] == "cpu-fallback":
        raise UserError("This voice needs a graphics card, and the card failed PyTorch's test (see tts-worker.log).")
    import platform
    return "cpu", "%s (processor)" % (platform.processor() or "processor")


ENGINES = {"chatterbox": "engines.chatterbox_engine", "pocket": "engines.pocket_engine",
           "qwen3": "engines.qwen3_engine"}


class LeadTrim:
    """Drops the silence an engine makes before it starts to speak (measured in RTTS's own playback: Qwen3-TTS 0.6B
    0.2-0.5 s, Pocket TTS 0.2-0.3 s, Chatterbox about 0.1 s), keeping `preroll` seconds before the first sound above
    `level` (-46 dBFS: the quiet start of a [sigh] is already above it; the silence before speech is below 0.002)
    with a 5 ms fade-in. Never holds back more than `limit` seconds."""

    def __init__(self, level=0.005, preroll=0.06, limit=2.0):
        import numpy as np
        self.np = np
        self.level, self.pre, self.limit = level, int(preroll * SR), int(limit * SR)
        self.held = []
        self.n = 0
        self.done = False

    def feed(self, piece):
        np = self.np
        if self.done:
            return piece
        self.held.append(piece)
        self.n += piece.size
        audio = np.concatenate(self.held)
        loud = np.flatnonzero(np.abs(audio) > self.level)
        if not loud.size and self.n < self.limit:
            return np.zeros(0, np.float32)
        self.done = True
        self.held = []
        start = max(0, int(loud[0]) - self.pre) if loud.size else 0
        out = audio[start:].copy()
        if start:
            k = min(out.size, SR // 200)
            out[:k] *= np.linspace(0.0, 1.0, k, dtype=np.float32)
        return out

    def flush(self):
        np = self.np
        out = np.concatenate(self.held) if self.held and not self.done else np.zeros(0, np.float32)
        self.held = []
        self.done = True
        return out


def speech_budget(text):
    """The most audio a message can reasonably need, in seconds: about three times what any engine here takes (they
    speak 10-17 characters per second; Chinese / Japanese / Korean characters take longer, a sound tag ~1 s). Past
    it the engine is running away, not speaking: measured 2026-11-30, Qwen3-TTS 1.7B Vivian made 45 s of babble for
    the message "Hmm." (one seed of three; 2.6 s on another), the "unintended Chinese / singing" the user heard."""
    import re
    tag = r"[\[<][^\]>]{1,24}[\]>]"
    found = re.findall(tag, text)
    plain = re.sub(r"\s+", " ", re.sub(tag, " ", text)).strip()
    wide = sum(1 for c in plain if 0x2E80 <= ord(c) <= 0x9FFF or 0xAC00 <= ord(c) <= 0xD7AF or 0xF900 <= ord(c) <= 0xFAFF)
    # a sound asked to last ([laugh:long], [laugh:uncontrolled], [laugh:native]) gets more room, up to MAX_EXTRA_S
    # more per message: long takes are up to ~4 s, fits up to 8 s. An experimental improvisation tag ([random],
    # [jsing], [hum:native] ...) gets its own allowance (base.IMPROV_S, at most 10 s each): ordinary text keeps the
    # same guard
    from engines.base import IMPROV_S, VARIANTS, improv_key
    extra = 0.0
    for t in found:
        inner = re.sub(r"\s+", " ", t[1:-1].strip().lower().replace(";", ":"))
        name, _, word = inner.partition(":")
        word = re.sub(r"[^a-z]", "", word)
        key = improv_key(name.replace("_", " ").replace("-", " ") + (":" + VARIANTS.get(word, word) if word else ""))
        extra += IMPROV_S[key] if key else TAG_EXTRA_S.get(VARIANTS.get(word, ""), 0.0)
    return 2.0 + 0.2 * (len(plain) - wide) + 0.6 * wide + 2.0 * len(found) + min(extra, MAX_EXTRA_S)


TAG_EXTRA_S = {"long": 3.0, "fit": 7.0, "native": 6.0}
MAX_EXTRA_S = 24.0


class KeepAlive:
    """Keeps the graphics card at full clock speed while a chat message is being typed.

    Measured on an RTX 4060 Ti (nvidia-smi every 50 ms): an idle card sits at 210-390 MHz; after work starts it only
    reaches full speed (2565 MHz) about 0.5-1.5 s later, and it drops back about 0.4 s after the work stops. RTTS
    pings about once a second while you type, so on Enter the card was often slow again, and the first piece of the
    message was made before it sped up (0.38 s instead of 0.13 s for Chatterbox Turbo). After each ping the engine's
    own wake-up step is repeated every `period` seconds for `hold` seconds (light bursts, small maths or reading
    weights at 2-35% load, didn't keep the clocks up). The main loop runs the steps between requests, so all
    graphics card work stays on one thread (a second thread replaying the same CUDA graph crashed the process)."""

    def __init__(self):
        self.until = 0.0
        self.due = 0.0
        self.period, self.hold = 0.3, 1.2

    def ping(self, period=None, hold=None):
        if period is not None:
            self.period = max(0.05, float(period))
        if hold is not None:
            self.hold = max(0.0, float(hold))
        now = time.perf_counter()
        self.until = now + self.hold
        self.due = now + self.period

    def stop(self):
        self.until = 0.0

    def timeout(self):
        """How long the main loop may wait for a request before the next step is due (None: no steps pending)."""
        now = time.perf_counter()
        if now >= self.until:
            return None
        return max(0.0, self.due - now)

    def run_due(self, engine):
        now = time.perf_counter()
        if engine is None or now >= self.until or now < self.due:
            return
        self.due = now + self.period
        try:
            engine.wake()
            STATS.woke()
        except Exception:
            log("keep-alive step failed:\n" + traceback.format_exc())
            self.until = 0.0


class Worker:
    def __init__(self, chan):
        self.chan = chan
        self.engine = None
        self.cancel_ids = set()
        self.cancel_lock = threading.Lock()
        self.keep = KeepAlive()

    # ---------------------------------------------------------------- commands
    def hello(self, req):
        # CUDA is not touched here: a processor-only engine (Pocket TTS) shouldn't cost any video memory
        import torch
        return {"protocol": PROTOCOL, "python": sys.version.split()[0], "torch": torch.__version__,
                "cuda_build": torch.version.cuda, "pid": os.getpid(), "backend": gpu_build(),
                "hip_build": getattr(torch.version, "hip", None)}

    def load(self, req):
        import importlib
        import torch
        name = req.get("engine")
        if name not in ENGINES:
            raise UserError("Unknown voice engine %r" % name)
        threads = int(req.get("threads") or 0)
        if threads > 0:
            torch.set_num_threads(max(1, min(threads, os.cpu_count() or 4)))
        opts = dict(req.get("options") or {})
        if os.environ.get("RTTS_TTS_OPTIONS"):        # tests / A-B experiments: engine options without editing RTTS
            opts.update(json.loads(os.environ["RTTS_TTS_OPTIONS"]))
            log("Engine options from RTTS_TTS_OPTIONS: %s" % os.environ["RTTS_TTS_OPTIONS"])
        req = dict(req, options=opts)
        self._progress(req, "device")
        device, text = pick_device(req.get("device"), opts.get("cuda_wait"))
        self._progress(req, "code")
        mod = importlib.import_module(ENGINES[name])
        t = time.perf_counter()
        self.engine = None
        if device == "cuda":
            torch.cuda.empty_cache()
            torch.cuda.reset_peak_memory_stats()
        self._progress(req, "model")
        self.engine = mod.Engine(req["model_dir"], req.get("variant") or "", device, req.get("options") or {}, log)
        if threads > 0:                     # again: an engine may set its own when it is imported (Pocket TTS: 1)
            torch.set_num_threads(max(1, min(threads, os.cpu_count() or 4)))
        load_s = time.perf_counter() - t
        t = time.perf_counter()
        self._progress(req, "warmup")
        try:
            self.engine.warm()
        except Exception as e:
            log("Warm-up failed:\n" + traceback.format_exc())
            if cuda_broken(e):                      # this process can't make speech any more: fail the load
                raise
        warm_s = time.perf_counter() - t
        info = {"sr": SR, "voices": self.engine.voices(), "load_seconds": load_s, "warmup_seconds": warm_s, "cuda_wait": SYNC_MODE,
                "device": device, "device_text": text, "threads": torch.get_num_threads()}
        info.update(self.engine.info())
        info.update(GPU_INFO)                       # RPTTS session 39: backend (cuda / rocm / cpu / cpu-fallback), arch
        if device == "cuda":
            info["vram_allocated_mb"] = round(torch.cuda.memory_allocated() / 2 ** 20)
            info["vram_reserved_mb"] = round(torch.cuda.memory_reserved() / 2 ** 20)
            info["vram_peak_mb"] = round(torch.cuda.max_memory_allocated() / 2 ** 20)
        log("Loaded %s %s on %s in %.2f s (warm-up %.2f s)" % (name, req.get("variant") or "", text, load_s, warm_s))
        return info

    def _progress(self, req, step):
        """RPTTS 0.9.1: tell RTTS which step of a load is running (it shows it with the time so far). A reply with
        "progress" and "more" is never the final reply; RTTS reads it and keeps waiting."""
        try:
            self.chan.write({"id": req.get("id"), "ok": True, "more": True, "progress": step})
        except Exception:
            pass

    def _need_engine(self):
        if self.engine is None:
            raise UserError("No voice engine is loaded.")
        return self.engine

    def synth(self, req, payload):
        import numpy as np
        eng = self._need_engine()
        t = time.perf_counter()
        audio = eng.synth(req.get("text") or "", req.get("voice") or "", req.get("options") or {})
        audio = np.ascontiguousarray(audio, dtype=np.float32).reshape(-1)
        return {"sr": SR, "seconds": time.perf_counter() - t, "stats": eng.last_stats()}, audio.tobytes()

    def stream(self, req, rid):
        """Send the audio of one message piece by piece while it is made."""
        import numpy as np
        eng = self._need_engine()
        t0 = time.perf_counter()
        # for RTTS's diagnostics: how long the request waited here (a keep-alive step running), what happened since
        # the last message, and the allocator before / after (peak = this message's own peak)
        diag = {"queue_ms": round(1000 * (t0 - req.get("_rx", t0)), 1),
                "idle_s": round(t0 - STATS.last_end, 2) if STATS.last_end else None,
                "since_release_s": round(t0 - STATS.released_at, 2) if STATS.released_at else None,
                "released": bool(STATS.released_at and (STATS.last_end is None or STATS.released_at > STATS.last_end)),
                "since_wake_s": round(t0 - STATS.wake_at, 2) if STATS.wake_at else None,
                "wakes": STATS.wakes, "gc_runs0": STATS.gc_runs}
        gc0 = STATS.gc_s
        fault = os.environ.get("RTTS_TTS_FAULT_ONCE")   # tests only: a real CUDA device-side assert in this message,
        if fault and os.path.exists(fault):            # once (the marker file is removed), to check the recovery
            os.remove(fault)
            import torch
            torch.zeros(4, device="cuda").index_copy_(0, torch.tensor([9], device="cuda"), torch.ones(1, device="cuda"))
            torch.cuda.synchronize()
        if getattr(eng, "device", "") == "cuda":
            diag["before"] = cuda_memory(reset=True)
        first = None
        n = samples = 0

        def cancelled():
            with self.cancel_lock:
                return rid in self.cancel_ids

        trim = LeadTrim() if req.get("trim", True) else None
        text = req.get("text") or ""
        budget = int(SR * float(req.get("budget_s") or speech_budget(text)))
        limited = False
        eng.stats = {}                                  # (never the previous message's numbers in this reply)
        try:
            for piece in eng.stream(text, req.get("voice") or "", req.get("options") or {}, cancelled):
                if cancelled():
                    break
                piece = np.ascontiguousarray(piece, dtype=np.float32).reshape(-1)
                if trim is not None:
                    piece = trim.feed(piece)
                if not piece.size:
                    continue
                if samples + piece.size > budget:      # running away: end here, with a short fade, and stop it
                    piece = piece[:max(0, budget - samples)].copy()
                    k = min(piece.size, SR // 50)
                    if k:
                        piece[piece.size - k:] *= np.linspace(1.0, 0.0, k, dtype=np.float32)
                    limited = True
                now = time.perf_counter()
                if first is None:
                    first = now - t0
                n += 1
                samples += piece.size
                self.chan.write({"id": rid, "ok": True, "more": True, "seq": n, "t": now - t0}, piece.tobytes())
                if limited:
                    log("Stopped a message at the length limit (%.1f s for %d characters): %r" % (
                        budget / float(SR), len(text), text[:60]))
                    break
            rest = trim.flush() if trim is not None and not cancelled() else np.zeros(0, np.float32)
            if rest.size:                           # a message that never got loud: send what there is
                n += 1
                samples += rest.size
                first = time.perf_counter() - t0 if first is None else first
                self.chan.write({"id": rid, "ok": True, "more": True, "seq": n, "t": time.perf_counter() - t0},
                                rest.tobytes())
        finally:
            with self.cancel_lock:
                was_cancelled = rid in self.cancel_ids
                self.cancel_ids.discard(rid)
        total = time.perf_counter() - t0
        diag["gc_ms"] = round(1000 * (STATS.gc_s - gc0), 2)
        diag["gc_runs"] = STATS.gc_runs - diag.pop("gc_runs0")
        if getattr(eng, "device", "") == "cuda":
            diag["after"] = cuda_memory()
        diag["threads"] = threading.active_count()
        STATS.last_end = time.perf_counter()
        return {"more": False, "cancelled": was_cancelled, "first_s": first, "total_s": total, "pieces": n,
                "audio_s": samples / float(SR), "stats": eng.last_stats(), "limited": limited, "diag": diag}

    def warm(self, req):
        t = time.perf_counter()
        if self.engine is not None:
            if req.get("wake", True):
                self.engine.wake(req.get("ms"))
                STATS.woke()
            if self.engine.device == "cuda" and req.get("keep", True):
                self.keep.ping(req.get("period"), req.get("hold"))
        return {"ms": 1000 * (time.perf_counter() - t)}

    def priority(self, req):
        """This process's Windows priority class. Set from inside: the venv's python.exe is only a launcher."""
        if sys.platform != "win32":
            return {}
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.WinDLL("kernel32")
        k32.GetCurrentProcess.restype = wintypes.HANDLE
        k32.SetPriorityClass.argtypes = (wintypes.HANDLE, wintypes.DWORD)
        k32.SetPriorityClass(k32.GetCurrentProcess(), {"above": 0x8000, "below": 0x4000}.get(req.get("level"), 0x20))
        return {"pid": os.getpid()}

    def release_cache(self):
        """Give PyTorch's unused cached video memory back to Windows (main thread, between messages only)."""
        if self.engine is None or getattr(self.engine, "device", "") != "cuda":
            return
        import torch
        if torch.cuda.is_initialized():
            torch.cuda.empty_cache()
            STATS.released_at = time.perf_counter()
            STATS.releases += 1

    def memory(self, req):
        import torch
        out = {"pid": os.getpid()}
        if torch.cuda.is_initialized():                # (never starts CUDA for a processor-only engine)
            out.update(vram_allocated_mb=round(torch.cuda.memory_allocated() / 2 ** 20),
                       vram_reserved_mb=round(torch.cuda.memory_reserved() / 2 ** 20),
                       vram_peak_mb=round(torch.cuda.max_memory_allocated() / 2 ** 20))
        return out


def reader(chan, worker, requests):
    """Reads requests on its own thread: cancel takes effect at once, everything else waits its turn."""
    try:
        while True:
            req, payload = chan.read()
            if req.get("cmd") == "cancel":
                with worker.cancel_lock:
                    worker.cancel_ids.add(req.get("target"))
                continue
            req["_rx"] = time.perf_counter()        # arrival, for the reply's queue_ms (diagnostics)
            requests.put((req, payload))
    except EOFError:
        log("RTTS closed the connection; exiting")
    except Exception:
        log("Reading a request failed:\n" + traceback.format_exc())
    requests.put(None)


def private_stdin():
    """The request pipe, for the reader thread only; the process's standard input becomes NUL.

    Requests are read on a thread that waits in ReadFile on the pipe. On Windows, while a synchronous read is
    pending on a pipe, anything else touching that pipe blocks, and DLLs that start their own C runtime (numpy's
    OpenBLAS, loaded when torch is imported) look at the standard input handle while they load: the import then
    waits until the next request arrives (measured: forever). Nothing but the reader may see the pipe."""
    fd = os.dup(0)
    nul = os.open(os.devnull, os.O_RDWR)
    os.dup2(nul, 0)                                   # closes the original pipe handle
    os.close(nul)
    if sys.platform == "win32":
        try:
            import ctypes
            import msvcrt
            ctypes.windll.kernel32.SetStdHandle(-10, ctypes.c_void_p(msvcrt.get_osfhandle(0)))  # STD_INPUT
        except Exception:
            pass
    sys.stdin = open(os.devnull, "r")
    return os.fdopen(fd, "rb")


def main():
    # stdout is the message channel: keep it for that, and send everything else written to fd 1 (prints, C++
    # libraries, progress bars) to stderr so it can't corrupt a message
    out = os.fdopen(os.dup(1), "wb")
    os.dup2(2, 1)
    sys.stdout = sys.stderr
    chan = Channel(private_stdin(), out)
    w = Worker(chan)
    log("TTS worker started (Python %s, pid %d)" % (sys.version.split()[0], os.getpid()))
    requests = queue.Queue()
    threading.Thread(target=reader, args=(chan, w, requests), daemon=True).start()
    handlers = {"hello": w.hello, "load": w.load, "warm": w.warm, "priority": w.priority, "memory": w.memory}
    release_at = None                               # when cached video memory goes back (after a quiet spell)
    while True:
        timeout = w.keep.timeout()
        if release_at is not None:
            wait = max(0.0, release_at - time.perf_counter())
            timeout = wait if timeout is None else min(timeout, wait)
        try:
            item = requests.get(timeout=timeout)
        except queue.Empty:                         # nothing asked: a keep-alive step or the idle release is due
            if release_at is not None and time.perf_counter() >= release_at:
                if w.keep.timeout() is None:        # never while a message is being typed
                    try:
                        w.release_cache()
                    except Exception as e:
                        log("Returning cached video memory failed: %s" % e)
                        if cuda_broken(e):
                            log("The graphics card reported an error this worker can't recover from: ending it "
                                "(RPTTS starts a fresh one for the next message)")
                            return 3
                    release_at = None
                else:
                    release_at = time.perf_counter() + IDLE_RELEASE_S
            w.keep.run_due(w.engine)
            continue
        if item is None:
            return 0
        req, payload = item
        rid, cmd = req.get("id"), req.get("cmd")
        if cmd == "quit":
            chan.write({"id": rid, "ok": True})
            return 0
        if cmd in ("synth", "stream", "load"):     # a message: no more keep-alive steps
            w.keep.stop()
        try:
            if cmd == "synth":
                head, data = w.synth(req, payload)
                chan.write(dict(head, id=rid, ok=True), data)
            elif cmd == "stream":
                chan.write(dict(w.stream(req, rid), id=rid, ok=True))
            else:
                fn = handlers.get(cmd)
                if fn is None:
                    raise UserError("unknown command %r" % cmd)
                chan.write(dict(fn(req), id=rid, ok=True))
        except Exception as e:
            user = isinstance(e, (UserError, ValueError))
            if not user:
                log("Error in %s:\n%s" % (cmd, traceback.format_exc()))
            chan.write({"id": rid, "ok": False, "error": str(e) or e.__class__.__name__,
                        "kind": "user" if user else "internal", "etype": e.__class__.__name__, "more": False,
                        "fatal": cuda_broken(e)})
            if not user and cuda_broken(e):         # every later call would fail the same way: start afresh
                log("The graphics card reported an error this worker can't recover from: ending it (RPTTS starts a "
                    "fresh one and tries the message again)")
                return 3
        if cmd in ("synth", "stream", "load") and IDLE_RELEASE_S > 0:
            release_at = time.perf_counter() + IDLE_RELEASE_S
        elif cmd == "warm" and release_at is not None:   # someone is typing: keep the memory a while longer
            release_at = max(release_at, time.perf_counter() + IDLE_RELEASE_S)


if __name__ == "__main__":
    sys.exit(main())
