"""RTTS Custom: optional session diagnostics (Settings > General > Diagnostics, or start RTTS with --diagnostics).

While it is on, RTTS writes one JSON line per record to %APPDATA%\\RTTS-Custom\\diagnostics\\session-<date>-<time>.jsonl:

    session  once: versions, graphics card and driver, the settings that change speed
    msg      one per chat message: where its time went (waiting in the queue, the voice engine, the character
             voice, the start buffer, playback), how fast it was made, underruns, the helpers' memory. Never the
             text: only its length, the tag names RTTS knows ([laugh], [whispering] ...) and a hash that only
             matches an exact repeat within the same session (the salt is random per session and not saved)
    gpu      every 5 s: the graphics card (memory, load, clocks, power state, temperature, power) and memory per
             process from Windows' own counters (on the card / spilled to system RAM) for RTTS, its helpers and
             the game, plus RTTS's RAM, handles and threads
    event    model loads and switches, helper restarts, character voice loads, Stop, errors

Cost: about 1-3 ms of processor time per message and per 5 s sample (NVML and Windows' performance counters,
through ctypes), nothing on the graphics card. Roblox is never opened or touched: its numbers come from Windows'
performance counters and the process list only. benchmarks\\session_report.py turns a file into a report.
"""

import ctypes
import hashlib
import json
import os
import re
import sys
import threading
import time
from pathlib import Path

SCHEMA = 1
SAMPLE_S = 5.0                 # like the nvidia-smi log the user ran (-l 5)
KEEP_FILES = 40                # older session files are deleted when a new session starts
GAME_EXES = ("robloxplayerbeta.exe", "windows10universal.exe")   # Roblox (Microsoft Store build: the second)
KNOWN_TAGS = set()             # set by RTTS: tag names it knows (anything else in brackets is recorded as "other")
TAG_LENGTHS = {"short", "quick", "brief", "long", "longer", "prolonged", "fit", "uncontrolled", "hysterical",
               "native"}
_TAG = re.compile(r"[\[<]([^\]>]{1,24})[\]>]")

_lock = threading.Lock()
_current = None


def current():
    return _current


def enabled():
    return _current is not None


def iso(wall):
    lt = time.localtime(wall)
    return time.strftime("%Y-%m-%dT%H:%M:%S", lt) + ".%03d" % int((wall % 1) * 1000)


# ------------------------------------------------------------------------------------------------ the recorder
def start(folder, info=None, pids_fn=None, sample_s=SAMPLE_S):
    """Start recording (or keep the running recorder). Returns it, or None if it couldn't start."""
    global _current
    with _lock:
        if _current is not None:
            return _current
        try:
            _current = Diagnostics(Path(folder), info or {}, pids_fn, sample_s)
        except Exception:
            _current = None
        return _current


def stop(reason="stopped"):
    global _current
    with _lock:
        d, _current = _current, None
    if d is not None:
        d.close(reason)


def event(name, **fields):
    d = _current
    if d is not None:
        d.write(dict(fields, k="event", e=name))


def message(src, text, **fields):
    """A Trace for one message (a no-op object when diagnostics are off)."""
    d = _current
    if d is None:
        return NULL
    try:
        return Trace(d, src, text, fields)
    except Exception:
        return NULL


def gpu_brief():
    """{gr, mem, ps, util, used} of the card now (or {}): cheap enough per message."""
    d = _current
    if d is None or d.nvml is None:
        return {}
    try:
        return d.nvml.brief()
    except Exception:
        return {}


def card_reader():
    """The graphics card's numbers: NVML on an NVIDIA card, else (session 39) Windows' counters for an AMD card
    (rptts_gpu.DxgiCard: memory only), else None. RPTTS_GUARD_SAMPLER=dxgi reads Windows' even on an NVIDIA card."""
    if (os.environ.get("RPTTS_GUARD_SAMPLER") or "").strip().lower() != "dxgi":
        n = Nvml.open()
        if n is not None:
            return n
    try:
        import rptts_gpu
        return rptts_gpu.DxgiCard.open()
    except Exception:
        return None


class Diagnostics:
    def __init__(self, folder, info, pids_fn, sample_s):
        folder.mkdir(parents=True, exist_ok=True)
        _prune(folder)
        self.folder = folder
        self.path = folder / time.strftime("session-%Y%m%d-%H%M%S.jsonl")
        self.f = open(self.path, "a", encoding="utf-8", buffering=1)
        self.wlock = threading.Lock()
        self.salt = os.urandom(16)
        self.n = 0
        self.t0 = time.perf_counter()
        self.pids_fn = pids_fn
        self.sample_s = float(sample_s)
        self.nvml = card_reader()            # (session 39: an AMD card's numbers come from Windows' counters)
        self.pdh = None
        try:
            self.pdh = GpuCounters()
        except Exception:
            self.pdh = None
        self.cpu_prev = {}
        self.table_at, self.table = 0.0, {}
        rec = {"k": "session", "schema": SCHEMA, "start": iso(time.time()), "tz": time.strftime("%z"),
               "python": sys.version.split()[0], "pid": os.getpid(), "sample_s": self.sample_s}
        if self.nvml is not None:
            rec["gpu"] = self.nvml.static()
        rec.update(info)
        self.write(rec)
        self._stop = threading.Event()
        self.thread = threading.Thread(target=self._sampler, name="rtts-diagnostics", daemon=True)
        self.thread.start()

    def next_id(self):
        with self.wlock:
            self.n += 1
            return self.n

    def write(self, rec):
        try:
            now = time.time()
            line = json.dumps(dict(rec, t=iso(now), up=round(time.perf_counter() - self.t0, 3)),
                              separators=(",", ":"), default=str)
            with self.wlock:
                if self.f is not None:
                    self.f.write(line + "\n")
        except Exception:
            pass

    def close(self, reason="stopped"):
        self._stop.set()
        try:
            self.thread.join(2.0)
        except Exception:
            pass
        self.write({"k": "event", "e": "diagnostics_off", "reason": reason, "messages": self.n})
        with self.wlock:
            f, self.f = self.f, None
        try:
            f.close()
        except Exception:
            pass
        for x in (self.pdh, self.nvml):
            try:
                if x is not None:
                    x.close()
            except Exception:
                pass

    # -------------------------------------------------------------------------------------- 5 s samples
    def _sampler(self):
        while not self._stop.wait(self.sample_s):
            try:
                self.write(self.sample())
            except Exception:
                pass

    def sample(self):
        t = time.perf_counter()
        rec = {"k": "gpu"}
        if self.nvml is not None:
            try:
                rec.update(self.nvml.sample())
            except Exception:
                pass
        pids = {}
        try:
            pids = {k: int(v) for k, v in (self.pids_fn() if self.pids_fn else {"app": os.getpid()}).items() if v}
        except Exception:
            pids = {"app": os.getpid()}
        if time.time() - self.table_at > 30:                 # the game's pid (a process list: nothing opened)
            self.table_at, self.table = time.time(), process_table()
        game = [p for p, (_pp, exe, _n) in self.table.items() if exe.lower() in GAME_EXES]
        if game:
            pids["game"] = game[0]
        procs = {name: {} for name in pids}
        if self.pdh is not None:
            try:
                mem, eng = self.pdh.read()
                ours = set(pids.values())
                for name, pid in pids.items():
                    m = mem.get(pid, {})
                    procs[name].update(ded=round(m.get("ded", 0.0)), shr=round(m.get("shr", 0.0)),
                                       gpu=round(sum(eng.get(pid, {}).values()), 1))
                rec["ded_others"] = round(sum(v.get("ded", 0.0) for p, v in mem.items() if p not in ours))
                rec["gpu_others"] = round(sum(sum(v.values()) for p, v in eng.items() if p not in ours), 1)
            except Exception:
                pass
        now = time.perf_counter()
        for name, pid in pids.items():
            if name == "game":
                continue                                   # never open the game's process
            st = proc_stats(pid)
            if st:
                cpu = st.pop("cpu_s")
                prev = self.cpu_prev.get(pid)
                if prev is not None and now > prev[1]:
                    st["cores"] = round((cpu - prev[0]) / (now - prev[1]), 2)
                self.cpu_prev[pid] = (cpu, now)
                st["threads"] = self.table.get(pid, (0, "", None))[2]
                procs[name].update(st)
        rec["proc"] = procs
        rec["py_threads"] = threading.active_count()
        rec["ram_avail_mb"] = ram_available_mb()
        rec["cost_ms"] = round(1000 * (time.perf_counter() - t), 2)
        return rec


def _prune(folder):
    try:
        files = sorted(folder.glob("session-*.jsonl"), key=lambda p: p.stat().st_mtime)
        for p in files[:max(0, len(files) - (KEEP_FILES - 1))]:
            p.unlink()
    except Exception:
        pass


# ------------------------------------------------------------------------------------------------ per message
def describe(text, salt):
    """What a message looks like without what it says."""
    text = text or ""
    tags = []
    for raw in _TAG.findall(text):
        name, _, length = raw.strip().lower().partition(":")
        name = re.sub(r"\s+", " ", name.strip())
        if name not in KNOWN_TAGS and name.replace(" ", "") not in KNOWN_TAGS:
            tags.append("other")
            continue
        length = re.sub(r"[^a-z]", "", length)
        tags.append(name + (":" + length if length in TAG_LENGTHS else ""))
    plain = _TAG.sub(" ", text)
    wide = sum(1 for c in plain if 0x2E80 <= ord(c) <= 0x9FFF or 0xAC00 <= ord(c) <= 0xD7AF)
    return {"chars": len(text), "words": len(plain.split()), "wide": wide, "tags": tags,
            "hash": hashlib.sha256(salt + text.encode("utf-8", "replace")).hexdigest()[:10]}


class Trace:
    """One message's timeline. mark(name) keeps the first time a step was reached (seconds since the message was
    sent); set() / incr() add numbers; finish() writes the record once."""

    def __init__(self, diag, src, text, fields):
        self.d = diag
        self.t0 = time.perf_counter()
        self.wall = time.time()
        self.f = {"k": "msg", "id": diag.next_id(), "src": src, "sent": iso(self.wall)}
        self.f.update(describe(text, diag.salt))
        self.f.update(fields)
        self.m = {}
        self.done = False
        self.lock = threading.Lock()

    def __bool__(self):
        return True

    def now(self):
        return time.perf_counter() - self.t0

    def mark(self, name, at=None):
        """First time only. at: a perf_counter() time instead of now."""
        with self.lock:
            if name not in self.m:
                self.m[name] = round((at if at is not None else time.perf_counter()) - self.t0, 4)

    def at(self, name):
        return self.m.get(name)

    def set(self, **kw):
        with self.lock:
            self.f.update(kw)

    def incr(self, key, v=1):
        with self.lock:
            self.f[key] = round(self.f.get(key, 0) + v, 4)

    def peak(self, key, v):
        with self.lock:
            if v is not None and v > self.f.get(key, float("-inf")):
                self.f[key] = round(v, 4)

    def finish(self, outcome="ok", **kw):
        with self.lock:
            if self.done:
                return
            self.done = True
            self.m.setdefault("end", round(time.perf_counter() - self.t0, 4))
            self.f.update(kw)
            self.f.setdefault("outcome", outcome)
            rec = dict(self.f, marks=dict(self.m))
        self.d.write(rec)


class _Null:
    """Diagnostics off: every call does nothing."""

    def __bool__(self):
        return False

    def now(self):
        return 0.0

    def mark(self, *a, **k):
        pass

    def at(self, name):
        return None

    def set(self, **kw):
        pass

    def incr(self, *a, **k):
        pass

    def peak(self, *a, **k):
        pass

    def finish(self, *a, **k):
        pass


NULL = _Null()


# ------------------------------------------------------------------------------------------------ NVML (ctypes)
class _Mem1(ctypes.Structure):
    _fields_ = [("total", ctypes.c_ulonglong), ("free", ctypes.c_ulonglong), ("used", ctypes.c_ulonglong)]


class _Mem2(ctypes.Structure):
    _fields_ = [("version", ctypes.c_uint), ("total", ctypes.c_ulonglong), ("reserved", ctypes.c_ulonglong),
                ("free", ctypes.c_ulonglong), ("used", ctypes.c_ulonglong)]


class _Util(ctypes.Structure):
    _fields_ = [("gpu", ctypes.c_uint), ("memory", ctypes.c_uint)]


class Nvml:
    """The few NVML calls nvidia-smi's log uses, straight from the driver's nvml.dll (no Python package)."""

    @classmethod
    def open(cls):
        if sys.platform != "win32":
            return None
        for path in ("nvml.dll", os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"),
                                              "NVIDIA Corporation", "NVSMI", "nvml.dll")):
            try:
                return cls(ctypes.CDLL(path))
            except Exception:
                continue
        return None

    def __init__(self, lib):
        self.lib = lib
        if lib.nvmlInit_v2() != 0:
            raise OSError("nvmlInit failed")
        self.h = ctypes.c_void_p()
        if lib.nvmlDeviceGetHandleByIndex_v2(0, ctypes.byref(self.h)) != 0:
            raise OSError("no NVIDIA device")
        self.v2 = hasattr(lib, "nvmlDeviceGetMemoryInfo_v2")
        self.throttle = getattr(lib, "nvmlDeviceGetCurrentClocksEventReasons", None) or \
            getattr(lib, "nvmlDeviceGetCurrentClocksThrottleReasons", None)

    def _uint(self, fn, *args):
        v = ctypes.c_uint()
        return v.value if fn(self.h, *args, ctypes.byref(v)) == 0 else None

    def memory(self):
        if self.v2:
            m = _Mem2()
            m.version = ctypes.sizeof(_Mem2) | (2 << 24)
            if self.lib.nvmlDeviceGetMemoryInfo_v2(self.h, ctypes.byref(m)) == 0:
                return m.total >> 20, m.used >> 20, m.free >> 20, m.reserved >> 20
        m = _Mem1()
        if self.lib.nvmlDeviceGetMemoryInfo(self.h, ctypes.byref(m)) == 0:
            return m.total >> 20, m.used >> 20, m.free >> 20, None
        return None, None, None, None

    def pstate(self):
        v = ctypes.c_int()
        return ("P%d" % v.value) if self.lib.nvmlDeviceGetPerformanceState(self.h, ctypes.byref(v)) == 0 else None

    def brief(self):
        _total, used, _free, _res = self.memory()
        u = _Util()
        util = u.gpu if self.lib.nvmlDeviceGetUtilizationRates(self.h, ctypes.byref(u)) == 0 else None
        return {"gr": self._uint(self.lib.nvmlDeviceGetClockInfo, 0), "mem": self._uint(self.lib.nvmlDeviceGetClockInfo, 2),
                "ps": self.pstate(), "util": util, "used": used}

    def sample(self):
        total, used, free, reserved = self.memory()
        u = _Util()
        ok = self.lib.nvmlDeviceGetUtilizationRates(self.h, ctypes.byref(u)) == 0
        mw = self._uint(self.lib.nvmlDeviceGetPowerUsage)
        out = {"used": used, "free": free, "total": total, "reserved": reserved,
               "util": u.gpu if ok else None, "mutil": u.memory if ok else None,
               "temp": self._uint(self.lib.nvmlDeviceGetTemperature, 0),
               "power": round(mw / 1000.0, 2) if mw is not None else None,
               "gr": self._uint(self.lib.nvmlDeviceGetClockInfo, 0), "mem": self._uint(self.lib.nvmlDeviceGetClockInfo, 2),
               "ps": self.pstate()}
        if self.throttle is not None:
            r = ctypes.c_ulonglong()
            if self.throttle(self.h, ctypes.byref(r)) == 0:
                out["throttle"] = int(r.value)
        return out

    def static(self):
        name = ctypes.create_string_buffer(96)
        drv = ctypes.create_string_buffer(80)
        out = {}
        if self.lib.nvmlDeviceGetName(self.h, name, 96) == 0:
            out["name"] = name.value.decode("utf-8", "replace")
        if self.lib.nvmlSystemGetDriverVersion(drv, 80) == 0:
            out["driver"] = drv.value.decode("utf-8", "replace")
        total = self.memory()[0]
        if total:
            out["total_mb"] = total
        return out

    def close(self):
        try:
            self.lib.nvmlShutdown()
        except Exception:
            pass


# ------------------------------------------------------------------------------------------------ Windows counters
if sys.platform == "win32":
    from ctypes import wintypes

    class _PdhItem(ctypes.Structure):
        _fields_ = [("name", wintypes.LPWSTR), ("status", wintypes.DWORD), ("value", ctypes.c_double)]

    class _PMC(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD)] + [
            (n, ctypes.c_size_t) for n in ("PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage",
                                           "QuotaPagedPoolUsage", "QuotaPeakNonPagedPoolUsage",
                                           "QuotaNonPagedPoolUsage", "PagefileUsage", "PeakPagefileUsage",
                                           "PrivateUsage")]

    class _FT(ctypes.Structure):
        _fields_ = [("lo", wintypes.DWORD), ("hi", wintypes.DWORD)]

    class _MEMSTATUS(ctypes.Structure):
        _fields_ = [("dwLength", wintypes.DWORD), ("dwMemoryLoad", wintypes.DWORD)] + [
            (n, ctypes.c_ulonglong) for n in ("ullTotalPhys", "ullAvailPhys", "ullTotalPageFile", "ullAvailPageFile",
                                              "ullTotalVirtual", "ullAvailVirtual", "ullAvailExtendedVirtual")]

    class _PE32(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
                    ("th32DefaultHeapID", ctypes.c_void_p), ("th32ModuleID", wintypes.DWORD),
                    ("cntThreads", wintypes.DWORD), ("th32ParentProcessID", wintypes.DWORD),
                    ("pcPriClassBase", ctypes.c_long), ("dwFlags", wintypes.DWORD),
                    ("szExeFile", ctypes.c_wchar * 260)]

    _k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _psapi = ctypes.WinDLL("psapi", use_last_error=True)
    _k32.OpenProcess.restype = wintypes.HANDLE
    _k32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    _k32.CloseHandle.argtypes = (wintypes.HANDLE,)
    _k32.GetProcessTimes.argtypes = (wintypes.HANDLE,) + (ctypes.POINTER(_FT),) * 4
    _k32.GetProcessHandleCount.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
    _k32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    _k32.CreateToolhelp32Snapshot.argtypes = (wintypes.DWORD, wintypes.DWORD)
    _k32.Process32FirstW.argtypes = (wintypes.HANDLE, ctypes.POINTER(_PE32))
    _k32.Process32NextW.argtypes = (wintypes.HANDLE, ctypes.POINTER(_PE32))
    _psapi.GetProcessMemoryInfo.argtypes = (wintypes.HANDLE, ctypes.POINTER(_PMC), wintypes.DWORD)

    class GpuCounters:
        """Windows' per-process graphics counters (what Task Manager shows): \\GPU Process Memory(*) dedicated
        (on the card) / shared (put in system RAM when the card is full: everything using it gets much slower) and
        \\GPU Engine(*) utilization, summed per pid. One PdhCollectQueryData per sample (~1-3 ms)."""

        MORE = 0x800007D2

        def __init__(self):
            self.pdh = ctypes.WinDLL("pdh")
            self.q = wintypes.HANDLE()
            if self.pdh.PdhOpenQueryW(None, None, ctypes.byref(self.q)):
                raise OSError("PdhOpenQuery failed")
            self.c = {}
            for key, path in (("ded", r"\GPU Process Memory(*)\Dedicated Usage"),
                              ("shr", r"\GPU Process Memory(*)\Shared Usage"),
                              ("eng", r"\GPU Engine(*)\Utilization Percentage")):
                h = wintypes.HANDLE()
                if self.pdh.PdhAddEnglishCounterW(self.q, path, None, ctypes.byref(h)) == 0:
                    self.c[key] = h
            if not self.c:
                raise OSError("no GPU counters")
            self.pdh.PdhCollectQueryData(self.q)          # rates (utilization) need two collections

        def _array(self, h):
            size, count = wintypes.DWORD(0), wintypes.DWORD(0)
            rc = self.pdh.PdhGetFormattedCounterArrayW(h, 0x200, ctypes.byref(size), ctypes.byref(count), None)
            if (rc & 0xFFFFFFFF) != self.MORE:
                return
            buf = (ctypes.c_byte * size.value)()
            if self.pdh.PdhGetFormattedCounterArrayW(h, 0x200, ctypes.byref(size), ctypes.byref(count), buf):
                return
            items = ctypes.cast(buf, ctypes.POINTER(_PdhItem))
            for i in range(count.value):
                yield items[i].name or "", items[i].value

        def read(self):
            """({pid: {"ded": MB, "shr": MB}}, {pid: {engine type: %}})"""
            self.pdh.PdhCollectQueryData(self.q)
            mem, eng = {}, {}
            for key in ("ded", "shr"):
                if key in self.c:
                    for name, value in self._array(self.c[key]):
                        m = re.match(r"pid_(\d+)_", name)
                        if m:
                            d = mem.setdefault(int(m.group(1)), {})
                            d[key] = d.get(key, 0.0) + value / 2 ** 20
            if "eng" in self.c:
                for name, value in self._array(self.c["eng"]):
                    m = re.match(r"pid_(\d+)_.*engtype_(\w+)", name)
                    if m and value > 0:
                        d = eng.setdefault(int(m.group(1)), {})
                        d[m.group(2)] = d.get(m.group(2), 0.0) + value
            return mem, eng

        def close(self):
            self.pdh.PdhCloseQuery(self.q)

    def proc_stats(pid):
        """RAM, commit, handles and processor seconds of one of RTTS's own processes (never the game's)."""
        h = _k32.OpenProcess(0x1000 | 0x0010, False, int(pid))      # query limited information + read counters
        if not h:
            return None
        try:
            out = {}
            m = _PMC()
            m.cb = ctypes.sizeof(m)
            if _psapi.GetProcessMemoryInfo(h, ctypes.byref(m), m.cb):
                out["rss"] = round(m.WorkingSetSize / 2 ** 20)
                out["priv"] = round(m.PrivateUsage / 2 ** 20)
            n = wintypes.DWORD()
            if _k32.GetProcessHandleCount(h, ctypes.byref(n)):
                out["handles"] = n.value
            c, e, k, u = _FT(), _FT(), _FT(), _FT()
            _k32.GetProcessTimes(h, ctypes.byref(c), ctypes.byref(e), ctypes.byref(k), ctypes.byref(u))
            out["cpu_s"] = (((k.hi << 32) | k.lo) + ((u.hi << 32) | u.lo)) / 1e7
            return out
        finally:
            _k32.CloseHandle(h)

    def process_table():
        """{pid: (parent pid, exe, threads)} from a process snapshot (opens no process)."""
        snap = _k32.CreateToolhelp32Snapshot(0x2, 0)
        out = {}
        if not snap or snap == wintypes.HANDLE(-1).value:
            return out
        try:
            e = _PE32()
            e.dwSize = ctypes.sizeof(e)
            ok = _k32.Process32FirstW(snap, ctypes.byref(e))
            while ok:
                out[e.th32ProcessID] = (e.th32ParentProcessID, e.szExeFile, e.cntThreads)
                ok = _k32.Process32NextW(snap, ctypes.byref(e))
        finally:
            _k32.CloseHandle(snap)
        return out

    def ram_available_mb():
        m = _MEMSTATUS()
        m.dwLength = ctypes.sizeof(m)
        _k32.GlobalMemoryStatusEx(ctypes.byref(m))
        return round(m.ullAvailPhys / 2 ** 20)
else:                                                    # (RTTS is Windows-only; keeps the module importable)
    class GpuCounters:
        def __init__(self):
            raise OSError("Windows only")

    def proc_stats(pid):
        return None

    def process_table():
        return {}

    def ram_available_mb():
        return None


def child_pid(pid):
    """The real worker behind a venv's python.exe launcher (its child), or pid itself."""
    try:
        kids = [p for p, (pp, _e, _n) in process_table().items() if pp == int(pid)]
        return kids[0] if kids else int(pid)
    except Exception:
        return pid


if __name__ == "__main__":             # python rtts_diag.py: one sample, to check the counters work here
    d = Diagnostics(Path(os.environ.get("TEMP", ".")) / "rtts-diag-probe", {"probe": True}, None, 3600)
    t = time.perf_counter()
    s = d.sample()
    print(json.dumps(s, indent=1))
    print("sample took %.1f ms; brief: %s" % (1000 * (time.perf_counter() - t), d.nvml.brief() if d.nvml else None))
    d.close("probe")
    print("wrote", d.path)
