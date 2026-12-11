"""The RVC worker: a separate process that RTTS starts and stops by itself (in its own Python environment).

It keeps HuBERT, RMVPE and the chosen character voice loaded, so each chat message only pays for the conversion.
RTTS talks to it over stdin / stdout; nothing listens on the network. Each message is
    4-byte little-endian length | that many bytes of UTF-8 JSON | header["nbytes"] bytes of float32 audio
Requests carry "id" and "cmd"; every reply carries the same "id" and "ok" (with "error" when not ok).
Anything printed (by this file, torch or faiss) goes to stderr, which RTTS writes to rvc-worker.log.

Commands: hello, init {base_dir, device}, load_voice {folder, stream?, snac?, threads?}, convert {sr, pitch,
index_rate, protect, rms_mix_rate} + audio, import_voice {pth, index, dest, name}, unload_voice, quit.

Streaming (see stream.py): stream_begin {pitch, index_rate, protect, source: "snac" | "audio", stream?},
stream_push + int32 SNAC codes (7 per frame) or float32 24 kHz audio, stream_finish, stream_abort, warm.
stream_push / stream_finish reply with the converted audio that is ready (possibly none).
"""

import json
import os
import platform
import re
import struct
import sys
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
PROTOCOL = 1

# Idle OpenMP threads (faiss, PyTorch) sleep instead of spinning: spinning kept 3 processor cores busy while
# converting, which the game needs. Set before anything that loads OpenMP is imported.
os.environ.setdefault("OMP_WAIT_POLICY", "PASSIVE")
os.environ.setdefault("KMP_BLOCKTIME", "0")
# RPTTS session 39 (experimental AMD): in .venv-rvc-rocm (PyTorch built for ROCm) MIOpen looks its tuning results up
# instead of searching again (RTTS sets where they are kept); see tts_worker/worker.py
ROCM = os.environ.get("RPTTS_BACKEND") == "rocm" or sys.prefix.lower().rstrip("\\/").endswith("-rocm")
if ROCM:
    os.environ.setdefault("MIOPEN_FIND_MODE", "FAST")
    os.environ.setdefault("MIOPEN_LOG_LEVEL", "3")


def log(*parts):
    print(time.strftime("[%H:%M:%S]"), *parts, file=sys.stderr, flush=True)


def hip_runtime():
    """RPTTS session 39: the HIP runtime DLL (amdhip64_*.dll) a ROCm build of PyTorch has loaded (this process's
    modules, else TheRock's wheel folders); None if there is none. Same as tts_worker/worker.py's."""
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


def blocking_cuda_waits():
    """CUDA by default spins a processor core while it waits for the graphics card. Sleep instead (same speed).
    Must run before CUDA is first used. Best effort. RPTTS session 39: a ROCm build gives HIP the same flag."""
    try:
        import ctypes
        import torch
        lib = os.path.join(os.path.dirname(torch.__file__), "lib")
        name = next((n for n in os.listdir(lib) if n.lower().startswith("cudart64")), None) if \
            os.path.isdir(lib) else None
        if name:
            ctypes.CDLL(os.path.join(lib, name)).cudaSetDeviceFlags(4)     # cudaDeviceScheduleBlockingSync
        elif getattr(torch.version, "hip", None):
            path = hip_runtime()
            rc = ctypes.CDLL(path).hipSetDeviceFlags(ctypes.c_uint(4)) if path else "amdhip64 not found"
            if rc:
                log("HIP will busy-wait (%s)" % rc)
    except Exception as e:
        log("CUDA will busy-wait (%s)" % e)


def gpu_build():
    """"rocm" (AMD), "cuda" (NVIDIA) or "cpu": what this environment's PyTorch was built for."""
    import torch
    if getattr(torch.version, "hip", None):
        return "rocm"
    return "cuda" if torch.version.cuda else "cpu"


def hip_device(torch):
    """The AMD card to use (RPTTS_GPU_INDEX, else one this build has kernels for, most memory first), made current:
    (index, architecture). A Ryzen's integrated graphics is never picked over a supported Radeon card."""
    count = torch.cuda.device_count()
    want = os.environ.get("RPTTS_GPU_INDEX", "").strip()
    built = set(torch.cuda.get_arch_list() or [])
    cards = []
    for i in range(count):
        p = torch.cuda.get_device_properties(i)
        arch = (getattr(p, "gcnArchName", "") or "").split(":")[0]
        cards.append((arch in built, p.total_memory, -i, i, arch))
    pick = next((c for c in cards if c[3] == int(want)), max(cards)) if want.isdigit() else max(cards)
    torch.cuda.set_device(pick[3])
    GPU_INFO["arch_built"] = bool(pick[0])
    if not pick[0]:
        log("This PyTorch build has no kernels for %s (it has %s): set up its AMD build again for this card."
            % (pick[4] or "this card", ", ".join(sorted(built)) or "none"))
    return pick[3], pick[4]


GPU_INFO = {}


class Channel:
    def __init__(self, rfile, wfile):
        self.r, self.w = rfile, wfile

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
        if size < 0 or size > 1 << 30:
            raise ValueError("payload too large")
        return head, (self._read_exact(size) if size else b"")

    def write(self, head, payload=b""):
        head = dict(head, nbytes=len(payload))
        data = json.dumps(head).encode("utf-8")
        self.w.write(struct.pack("<I", len(data)) + data + payload)
        self.w.flush()


def fp32_only(name):
    """GPUs whose half precision is slow or broken in RVC (the same list RVC uses, matched more strictly)."""
    n = name.upper()
    return bool(re.search(r"GTX 16\d\d|\bP40\b|\bP10\d?\b|1060|1070|1080|\bT4\b", n))


def pick_device(pref):
    """(torch.device, half, description). CUDA when it works, else the processor."""
    import torch
    blocking_cuda_waits()
    pref = (os.environ.get("RTTS_RVC_DEVICE") or pref or "auto").lower()
    build = gpu_build()
    GPU_INFO.clear()
    GPU_INFO.update(backend="cpu", build=build)
    if pref in ("auto", "cuda") and torch.cuda.is_available():
        try:
            if os.environ.get("RPTTS_GPU_FAULT") == "init":          # tests: a card that fails its test
                raise RuntimeError("RPTTS_GPU_FAULT=init: simulated graphics card failure")
            index, arch = hip_device(torch) if build == "rocm" else (0, "")
            dev = torch.device("cuda", index)
            (torch.ones(8, device=dev) * 2).sum().item()          # make sure the driver really runs it
            name = torch.cuda.get_device_name(index)
            cap = torch.cuda.get_device_capability(index)
            half = cap >= (7, 0) and not fp32_only(name)
            mem = torch.cuda.get_device_properties(index).total_memory / 1024 ** 3
            GPU_INFO.update(backend=build, gpu_index=index, gpu_count=torch.cuda.device_count())
            if build == "rocm":            # (an AMD card: HIP behind the same "cuda" device type; never says "CPU")
                GPU_INFO.update(arch=arch, hip=torch.version.hip)
                return dev, half, "%s (ROCm %s, %s, %.0f GB, %s, experimental)" % (
                    name, torch.version.hip, arch, mem, "fp16" if half else "fp32")
            return dev, half, "%s (CUDA %s, %.0f GB, %s)" % (name, torch.version.cuda, mem, "fp16" if half else "fp32")
        except Exception:
            log("CUDA is available but failed a test, using the processor:\n" + traceback.format_exc())
            GPU_INFO["backend"] = "cpu-fallback"
    elif pref in ("auto", "cuda"):
        log("No CUDA GPU available to torch %s (CUDA build: %s); using the processor." % (torch.__version__,
                                                                                         torch.version.cuda))
    torch.set_num_threads(max(2, min(8, (os.cpu_count() or 4) // 2)))
    return torch.device("cpu"), False, "%s (CPU, %d threads)" % (platform.processor() or "processor",
                                                                 torch.get_num_threads())


class Worker:
    def __init__(self):
        self.conv = None
        self.device_text = ""
        self.snac = None
        self.engine = None              # stream.StreamEngine for the loaded voice
        self.utterance = None           # stream.Utterance being converted

    def hello(self, req):
        import torch
        blocking_cuda_waits()
        return {"protocol": PROTOCOL,"python": sys.version.split()[0], "torch": torch.__version__,
                "cuda_build": torch.version.cuda, "cuda_available": bool(torch.cuda.is_available()),
                "stream": True, "pid": os.getpid(), "backend": gpu_build(),
                "hip_build": getattr(torch.version, "hip", None)}

    def init(self, req):
        import basemodels
        from pipeline import Converter
        base_dir = req["base_dir"]
        if not basemodels.ready(base_dir):
            raise UserError("The character voice base models are missing: use Start menu > RPTTS > Set up "
                            "character voices again (from the source code: setup_rvc.ps1).")
        dev, half, text = pick_device(req.get("device"))
        if self.conv is None or self.conv.device != dev or self.conv.half != half:
            self._drop_stream()
            self.conv = self.snac = None
            self.conv = Converter(base_dir, dev, half)
        self.device_text = text
        log("Base models loaded on %s in %.2f s" % (text, self.conv.load_seconds))
        return dict(GPU_INFO, device=dev.type, half=half, device_text=text, load_seconds=self.conv.load_seconds)

    def load_voice(self, req):
        import numpy as np
        if self.conv is None:
            raise UserError("The RVC worker isn't ready yet.")
        self._drop_stream()                         # the old voice's graphs go with it
        self._set_threads(req.get("threads"))
        t = time.perf_counter()
        v = self.conv.load_voice(req["folder"])
        load_s = time.perf_counter() - t
        # warm-up: the first conversion on a GPU sets up its kernels, so do it now instead of on a chat message
        sr = 24000
        tt = np.arange(int(sr * 1.2)) / sr
        test = (0.25 * np.sin(2 * np.pi * 180 * tt) * (1 + 0.3 * np.sin(2 * np.pi * 3 * tt))).astype(np.float32)
        t = time.perf_counter()
        self.conv.convert(test, sr)
        warm_s = time.perf_counter() - t
        log("Voice %s loaded in %.2f s, warm-up %.2f s" % (req["folder"], load_s, warm_s))
        info = {"sr": v.tgt_sr, "version": v.version, "f0": v.f0, "index": v.index is not None,
                "index_vectors": int(v.index.ntotal) if v.index is not None else 0,
                "load_seconds": load_s, "warmup_seconds": warm_s, "device_text": self.device_text}
        if req.get("stream") is not None:
            try:
                info["stream_seconds"] = self._prepare_stream(req["stream"], req.get("snac"))
                info["stream"] = True
            except Exception as e:                  # streaming is optional: whole messages still work
                log("Streaming can't be used:\n" + traceback.format_exc())
                self._drop_stream()
                info["stream"] = False
                info["stream_error"] = str(e) or e.__class__.__name__
        return info

    def priority(self, req):
        """This process's Windows priority class ("normal", "above" or "below"). It has to be set from inside: the
        venv's python.exe RTTS starts is only a launcher, and the worker is its child."""
        if sys.platform != "win32":
            return {}
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.WinDLL("kernel32")
        k32.GetCurrentProcess.restype = wintypes.HANDLE
        k32.SetPriorityClass.argtypes = (wintypes.HANDLE, wintypes.DWORD)
        k32.SetPriorityClass(k32.GetCurrentProcess(), {"above": 0x8000, "below": 0x4000}.get(req.get("level"), 0x20))
        return {"pid": os.getpid()}

    # ---------------------------------------------------------------- streaming
    def _set_threads(self, threads):
        """CPU threads for the parts that run on the processor (faiss index search, CPU models)."""
        if not threads:
            return
        import faiss
        import torch
        n = max(1, min(int(threads), os.cpu_count() or 4))
        torch.set_num_threads(n)
        faiss.omp_set_num_threads(n)

    def _drop_stream(self):
        had = self.engine is not None
        self.engine = self.utterance = None
        if had:
            import gc
            import torch
            # the old voice's StreamEngine is in reference cycles (each CUDA graph holds a bound method of it), so
            # dropping it frees nothing until Python's collector runs. In practice the collector already ran during
            # the next load (measured 2026-11-30: one engine alive after every reload, old code and new), so this
            # only makes it certain that its graphs' memory pools are free when the cache is handed back
            gc.collect()
            if torch.cuda.is_available():
                torch.cuda.empty_cache()

    def _prepare_stream(self, params, snac_path):
        import snac as snac_mod
        import stream
        if self.conv is None or self.conv.voice is None:
            raise UserError("No character voice is loaded.")
        if self.conv.device.type != "cuda":
            raise UserError("Streaming needs a graphics card (on the processor it is slower than real time).")
        if self.snac is None and snac_path:
            self.snac = snac_mod.load(snac_path, self.conv.device, self.conv.half)
        self.engine = None
        self.engine = stream.StreamEngine(self.conv, self.conv.voice, params, snac=self.snac, log=log)
        self.engine_params = dict(params or {})
        log("Streaming ready in %.2f s %s" % (self.engine.prepare_seconds, json.dumps(self.engine.params)))
        return self.engine.prepare_seconds

    def stream_begin(self, req):
        import stream
        params = req.get("stream")
        if self.engine is None or (params is not None and dict(params) != self.engine_params):
            self._prepare_stream(params if params is not None else {}, req.get("snac"))
        source = req.get("source", "snac")
        if source == "snac" and self.engine.snac is None:
            raise UserError("The SNAC decoder isn't loaded.")
        self.utterance = stream.Utterance(
            self.engine, pitch=float(req.get("pitch", 0)),
            index_rate=min(1.0, max(0.0, float(req.get("index_rate", 0.75)))),
            protect=min(0.5, max(0.0, float(req.get("protect", 0.33)))), source=source,
            first_hop=req.get("first_hop"), hop=req.get("hop"))
        return {"sr": self.conv.voice.tgt_sr, "first_hop": self.utterance.first_hop, "hop": self.utterance.hop}

    def _reply_audio(self, audio, started, extra=None):
        u = self.utterance
        head = {"sr": self.conv.voice.tgt_sr, "consumed": u.consumed24(), "ms": 1000 * (time.perf_counter() - started)}
        head.update(extra or {})
        return head, audio.astype("float32").tobytes()

    def stream_push(self, req, payload):
        import numpy as np
        if self.utterance is None:
            raise UserError("No streamed message has been started.")
        t = time.perf_counter()
        self.utterance.set_hop(req.get("hop"))
        if self.utterance.source == "snac":
            codes = np.frombuffer(payload, dtype=np.int32)
            if codes.size % 7 or (codes.size and not (0 <= codes.min() and codes.max() < 4096)):
                raise UserError("Bad sound codes.")
            out = self.utterance.push_codes(codes.reshape(-1, 7).astype(np.int64).tolist())
        else:
            out = self.utterance.push_audio(np.frombuffer(payload, dtype=np.float32))
        return self._reply_audio(out, t)

    def stream_finish(self, req, payload):
        if self.utterance is None:
            raise UserError("No streamed message has been started.")
        t = time.perf_counter()
        out = self.utterance.finish()
        st = self.utterance.stats
        extra = {"stats": st, "trimmed": self.utterance.trimmed, "out_samples": self.utterance.out_samples}
        try:                                    # for RTTS's diagnostics: this process's video memory now
            import torch
            if torch.cuda.is_initialized():
                extra["mem"] = {"alloc_mb": round(torch.cuda.memory_allocated() / 2 ** 20),
                                "reserved_mb": round(torch.cuda.memory_reserved() / 2 ** 20)}
        except Exception:
            pass
        reply = self._reply_audio(out, t, extra)
        self.utterance = None
        return reply

    def stream_abort(self, req):
        self.utterance = None
        return {}

    def warm(self, req):
        """Wake the graphics card (it slows down when idle, which delays the next message)."""
        t = time.perf_counter()
        if self.engine is not None and self.utterance is None:
            self.engine.warm()
        return {"ms": 1000 * (time.perf_counter() - t)}

    def convert(self, req, payload):
        import numpy as np
        if self.conv is None or self.conv.voice is None:
            raise UserError("No character voice is loaded.")
        audio = np.frombuffer(payload, dtype=np.float32)
        out, sr, times = self.conv.convert(
            audio, int(req["sr"]), f0_up_key=float(req.get("pitch", 0)),
            index_rate=min(1.0, max(0.0, float(req.get("index_rate", 0.75)))),
            protect=min(0.5, max(0.0, float(req.get("protect", 0.33)))),
            rms_mix_rate=min(1.0, max(0.0, float(req.get("rms_mix_rate", 1.0)))))
        return {"sr": sr, "times": times}, out.astype(np.float32).tobytes()

    def import_voice(self, req):
        """Check a .pth (+ .index) and save it as an RTTS voice folder: model.safetensors, model.json, index."""
        import shutil
        from pathlib import Path
        from safetensors.torch import save_file
        from safeload import read_index, read_rvc_model, save_json, sha256_of
        dest = Path(req["dest"])
        tmp = dest.with_name(dest.name + ".importing")
        shutil.rmtree(tmp, ignore_errors=True)
        sd, meta = read_rvc_model(req["pth"])
        index_name = None
        index_info = {}
        if req.get("index"):
            data = Path(req["index"]).read_bytes()
            idx = read_index(data, 768 if meta["version"] == "v2" else 256)
            index_info = {"vectors": int(idx.ntotal), "type": data[:4].decode("ascii", "replace")}
            del idx
        tmp.mkdir(parents=True)
        try:
            save_file(sd, str(tmp / "model.safetensors"), metadata={"format": "rtts-rvc-1"})
            if req.get("index"):
                index_name = "voice.index"
                (tmp / index_name).write_bytes(data)
            meta.update({
                "format": 1, "name": req.get("name") or Path(req["pth"]).stem, "index": index_name,
                "index_info": index_info, "imported": time.strftime("%Y-%m-%d %H:%M:%S"),
                "source": {"pth": os.path.basename(req["pth"]), "pth_sha256": sha256_of(req["pth"]),
                           "index": os.path.basename(req["index"]) if req.get("index") else None,
                           "index_sha256": sha256_of(req["index"]) if req.get("index") else None},
            })
            save_json(tmp / "model.json", meta)
            if dest.exists():
                shutil.rmtree(dest)
            os.replace(tmp, dest)
        except BaseException:
            shutil.rmtree(tmp, ignore_errors=True)
            raise
        log("Imported %s -> %s" % (req["pth"], dest))
        return {"meta": meta}

    def unload_voice(self, req):
        self._drop_stream()
        if self.conv is not None:
            self.conv.voice = None
        return {}

    def stats(self, req):
        """Diagnostics (benchmarks): graphics card memory of this process, and how many StreamEngines are alive.
        gc=True runs the garbage collector first (and returns the cache) to tell cycles apart from real use."""
        import gc
        import torch
        out = {"pid": os.getpid()}
        if req.get("gc"):
            out["collected"] = gc.collect()
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        if torch.cuda.is_available() and torch.cuda.is_initialized():
            out.update(allocated_mb=round(torch.cuda.memory_allocated() / 2 ** 20),
                       reserved_mb=round(torch.cuda.memory_reserved() / 2 ** 20))
        if req.get("count"):
            import stream
            out["engines_alive"] = sum(1 for o in gc.get_objects() if isinstance(o, stream.StreamEngine))
        return out


class UserError(Exception):
    """A problem to show the user as it is (not a crash)."""


def main():
    # stdout is the message channel: keep it for that, and send everything else written to fd 1 (prints, C++
    # libraries) to stderr so it can't corrupt a message
    out = os.fdopen(os.dup(1), "wb")
    os.dup2(2, 1)
    sys.stdout = sys.stderr
    chan = Channel(sys.stdin.buffer, out)
    w = Worker()
    log("RVC worker started (Python %s, pid %d)" % (sys.version.split()[0], os.getpid()))
    handlers = {"hello": w.hello, "init": w.init, "load_voice": w.load_voice, "import_voice": w.import_voice,
                "unload_voice": w.unload_voice, "stream_begin": w.stream_begin, "stream_abort": w.stream_abort,
                "warm": w.warm, "priority": w.priority, "stats": w.stats}
    audio_handlers = {"convert": w.convert, "stream_push": w.stream_push, "stream_finish": w.stream_finish}
    while True:
        try:
            req, payload = chan.read()
        except EOFError:
            log("RTTS closed the connection; exiting")
            return 0
        rid, cmd = req.get("id"), req.get("cmd")
        if cmd == "quit":
            chan.write({"id": rid, "ok": True})
            return 0
        try:
            if cmd in audio_handlers:
                head, data = audio_handlers[cmd](req, payload)
                chan.write(dict(head, id=rid, ok=True), data)
                continue
            fn = handlers.get(cmd)
            if fn is None:
                raise UserError("unknown command %r" % cmd)
            chan.write(dict(fn(req), id=rid, ok=True))
        except Exception as e:
            from safeload import ModelError
            user = isinstance(e, (UserError, ModelError, ValueError))
            if not user:
                log("Error in %s:\n%s" % (cmd, traceback.format_exc()))
            chan.write({"id": rid, "ok": False, "error": str(e) or e.__class__.__name__,
                        "kind": "user" if user else "internal"})


if __name__ == "__main__":
    sys.exit(main())
