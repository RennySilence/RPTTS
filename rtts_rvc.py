"""RTTS-Custom: character voices with RVC, the app side.

RVC needs PyTorch, which is large and would clash with RTTS's own libraries, so it runs in a separate worker
process (rvc_worker/worker.py) inside its own Python environment (.venv-rvc). RTTS starts it when a character
voice is picked, keeps it (and the voice) loaded between messages, and ends it when the voice is turned off or
RTTS closes (a Windows job object ends it even if RTTS crashes). The two talk over stdin / stdout pipes only.

This file has no PyTorch in it: it is imported by RTTS.py in RTTS's own environment.
"""

import json
import os
import queue
import re
import shutil
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path
from rtts_install import setup_pending

PROTOCOL = 1
START_TIMEOUT = 180            # seconds: the first start imports torch and CUDA, which can be slow on a cold disk
INIT_TIMEOUT = 180
CONVERT_TIMEOUT = 120
STREAM_TIMEOUT = 30            # one streamed piece: normally well under 0.1 s
IMPORT_TIMEOUT = 600
MAX_LOG_BYTES = 5 * 1000 * 1000


class RVCError(Exception):
    """Something the user should see (bad model file, worker missing, conversion failed)."""


def popen_outside_bundle(args, env, **kwargs):
    """subprocess.Popen for a program that must not see the exe's own DLLs.

    A PyInstaller exe puts its _internal folder on the DLL search path and child processes inherit that, so the
    worker's Python and PyTorch could pick up the wrong DLLs. Take it off while the child starts."""
    bundle = getattr(sys, "_MEIPASS", None)
    if not bundle or sys.platform != "win32":
        return subprocess.Popen(args, env=env, **kwargs)
    import ctypes
    here = os.path.normcase(os.path.abspath(bundle))
    env = dict(env)
    env["PATH"] = os.pathsep.join(p for p in env.get("PATH", "").split(os.pathsep)
                                  if p and not os.path.normcase(os.path.abspath(p)).startswith(here))
    for name in ("TCL_LIBRARY", "TK_LIBRARY"):
        env.pop(name, None)
    ctypes.windll.kernel32.SetDllDirectoryW(None)
    try:
        return subprocess.Popen(args, env=env, **kwargs)
    finally:
        ctypes.windll.kernel32.SetDllDirectoryW(ctypes.c_wchar_p(bundle))


class WorkerClient:
    """One running worker process and a request / reply channel to it (one request at a time)."""

    def __init__(self, python_exe, script, log_path, job_fn=None):
        self.python_exe = Path(python_exe)
        self.extra_env = {}            # session 39: more environment for the worker (ROCm: MIOpen's cache ...)
        self.script = Path(script)
        self.log_path = Path(log_path)
        self.job_fn = job_fn
        self.proc = None
        self.job = None
        self.log = None
        self.lock = threading.Lock()
        self.replies = queue.Queue()
        self.next_id = 0
        self.info = {}

    def alive(self):
        return self.proc is not None and self.proc.poll() is None

    def start(self):
        if self.alive():
            return self.info
        self.stop()
        if not self.python_exe.is_file():
            raise RVCError("Character voices aren't set up yet: use Start menu > RPTTS > Set up character voices "
                           "(from the source code: setup_rvc.ps1). Missing: %s" % self.python_exe)
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            if self.log_path.stat().st_size > MAX_LOG_BYTES:
                self.log_path.unlink()
        except OSError:
            pass
        self.log = open(self.log_path, "a", encoding="utf-8", errors="replace")
        self.log.write("\n==== %s RTTS started the RVC worker ====\n" % time.strftime("%Y-%m-%d %H:%M:%S"))
        self.log.flush()
        env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "PYTHONHOME", "PYTHONSTARTUP")}
        env.update(PYTHONIOENCODING="utf-8", PYTHONNOUSERSITE="1", PYTHONDONTWRITEBYTECODE="1")
        env.update(self.extra_env)
        # -I: isolated mode, so nothing from the current folder, PYTHONPATH or the user's site-packages is loaded
        self.proc = popen_outside_bundle([str(self.python_exe), "-I", str(self.script)], env,
                                         cwd=str(self.script.parent), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                         stderr=self.log,
                                         creationflags=0x08000000 if sys.platform == "win32" else 0)   # no console
        self.job = self.job_fn(self.proc) if self.job_fn else None
        self.replies = queue.Queue()
        threading.Thread(target=self._reader, args=(self.proc, self.replies), daemon=True).start()
        try:
            self.info = self.request({"cmd": "hello"}, timeout=START_TIMEOUT)[0]
        except BaseException:
            self.stop()
            raise
        if self.info.get("protocol") != PROTOCOL:
            self.stop()
            raise RVCError("The character voice helper is from another RPTTS version: run the RPTTS installer again.")
        return self.info

    @staticmethod
    def _read_exact(f, n):
        buf = bytearray()
        while len(buf) < n:
            chunk = f.read(n - len(buf))
            if not chunk:
                raise EOFError
            buf += chunk
        return bytes(buf)

    def _reader(self, proc, replies):
        try:
            while True:
                (n,) = struct.unpack("<I", self._read_exact(proc.stdout, 4))
                head = json.loads(self._read_exact(proc.stdout, n).decode("utf-8"))
                size = int(head.get("nbytes") or 0)
                replies.put((head, self._read_exact(proc.stdout, size) if size else b""))
        except Exception:
            replies.put(None)                      # the worker ended (or wrote garbage): wake the waiter

    def request(self, head, payload=b"", timeout=60):
        """Send one request and wait for its reply. Returns (reply header, reply payload)."""
        with self.lock:
            if not self.alive():
                raise RVCError("The RVC worker isn't running.")
            self.next_id += 1
            rid = self.next_id
            data = json.dumps(dict(head, id=rid, nbytes=len(payload))).encode("utf-8")
            try:
                self.proc.stdin.write(struct.pack("<I", len(data)) + data + payload)
                self.proc.stdin.flush()
            except OSError as e:
                raise RVCError("The RVC worker stopped (%s). Details are in %s" % (e, self.log_path))
            deadline = time.time() + timeout
            while True:
                try:
                    item = self.replies.get(timeout=max(0.05, deadline - time.time()))
                except queue.Empty:
                    self.stop(polite=False)
                    raise RVCError("The RVC worker didn't answer in %d s, so it was stopped." % timeout)
                if item is None:
                    code = self.proc.poll() if self.proc else None
                    self.stop(polite=False)
                    raise RVCError("The RVC worker stopped (code %s). Details are in %s" % (code, self.log_path))
                reply, data = item
                if reply.get("id") != rid:
                    continue                       # a late reply to a request that timed out
                if not reply.get("ok"):
                    raise RVCError(reply.get("error") or "The RVC worker reported an error.")
                return reply, data

    def stop(self, polite=True):
        """End the worker. polite=False skips asking it to quit (when it may not be reading any more)."""
        p, self.proc = self.proc, None
        if p is not None and p.poll() is None:
            if polite:
                try:
                    data = json.dumps({"cmd": "quit", "id": 0, "nbytes": 0}).encode("utf-8")
                    p.stdin.write(struct.pack("<I", len(data)) + data)
                    p.stdin.flush()
                    p.wait(3)
                except Exception:
                    pass
            if p.poll() is None:
                try:
                    p.kill()
                    p.wait(5)
                except Exception:
                    pass
        if self.job:
            try:
                import ctypes
                ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(self.job))   # also ends the worker if still alive
            except Exception:
                pass
            self.job = None
        if self.log is not None:
            try:
                self.log.close()
            except Exception:
                pass
            self.log = None


def slug(name):
    s = re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-")
    return s[:40] or "voice"


def guess_name(pth_path):
    """A display name from a model file name: "EnaV1_200e_4400s.pth" -> "EnaV1"."""
    stem = Path(pth_path).stem
    stem = re.sub(r"(_e?\d+e?)?_s?\d+s?$", "", stem, flags=re.I)        # _200e_4400s / _e200_s4400
    stem = re.sub(r"[_\-]+", " ", stem).strip()
    return stem or Path(pth_path).stem


# faiss index types an RVC .index can be (the same list as rvc_worker/safeload.py FAISS_MAGICS) and its size limit.
INDEX_MAGICS = {b"IwFl", b"IwFL", b"IxF2", b"IxFI", b"IwPQ", b"IwSq", b"IvFl", b"IvPQ", b"IxPQ", b"IxSQ",
                b"IHNf", b"IwRF"}
MAX_INDEX_BYTES = 4 << 30
INDEX_DIMS = (256, 768)                 # RVC v1 / v2 features


def index_problem(path):
    """Why a .index can't help a voice (a short English reason for tr()), or None when it looks like a valid,
    populated faiss index. Reads only the header (no faiss in RTTS's environment): every faiss index starts with its
    type, the feature size (int32) and the number of vectors (int64). The worker still checks the whole file and the
    feature size against the model when it imports."""
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as f:
            head = f.read(16)
    except OSError:
        return "it can't be read"
    if size > MAX_INDEX_BYTES:
        return "it is too large"
    if size < 64 or len(head) < 16 or head[:4] not in INDEX_MAGICS:
        return "it isn't a faiss .index file"
    if int.from_bytes(head[4:8], "little") not in INDEX_DIMS:
        return "it isn't an RVC voice's index"
    if int.from_bytes(head[8:16], "little", signed=True) <= 0:
        return "it is empty (a \"trained_...\" index: the voice needs the \"added_...\" one)"
    return None


def detect_index(pth_path):
    """The .index files beside a .pth: (best, valid, problems). best = the one that belongs with the model, or None
    if there is none or it isn't clear which; valid = every valid, populated one; problems = [(path, reason)] for
    the empty or invalid ones. Only valid, populated indexes can win (an empty "trained_" one never beats a filled
    one): the only one, else the only "added_" one, else the only one named after the model."""
    folder = Path(pth_path).parent
    found = sorted(p for p in folder.glob("*.index") if p.is_file())
    valid, problems = [], []
    for p in found:
        why = index_problem(p)
        if why is None:
            valid.append(p)
        else:
            problems.append((p, why))
    if len(valid) == 1:
        return valid[0], valid, problems
    best = None
    if valid:
        added = [p for p in valid if p.name.lower().startswith("added")]
        if len(added) == 1:
            best = added[0]
        else:
            key = re.sub(r"[^a-z0-9]", "", guess_name(pth_path).lower())
            named = [p for p in (added or valid) if key and key in re.sub(r"[^a-z0-9]", "", p.stem.lower())]
            best = named[0] if len(named) == 1 else None
    return best, valid, problems


def find_index_file(pth_path):
    """The valid, populated .index that belongs with a .pth in the same folder (detect_index), None if unsure."""
    return detect_index(pth_path)[0]


class VoiceLibrary:
    """Imported voices: models/rvc_voices/<id>/ with model.safetensors, model.json and voice.index."""

    def __init__(self, folder):
        self.folder = Path(folder)

    def voices(self):
        out = []
        if not self.folder.is_dir():
            return out
        for d in sorted(self.folder.iterdir()):
            if not d.is_dir() or d.name.endswith(".importing"):
                continue
            try:
                meta = json.loads((d / "model.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if (d / "model.safetensors").is_file():
                out.append({"id": d.name, "name": str(meta.get("name") or d.name), "meta": meta, "folder": d})
        return sorted(out, key=lambda v: v["name"].lower())

    def get(self, vid):
        return next((v for v in self.voices() if v["id"] == vid), None)

    def new_id(self, name):
        base = slug(name)
        vid, n = base, 2
        while (self.folder / vid).exists():
            vid, n = "%s-%d" % (base, n), n + 1
        return vid

    def remove(self, vid):
        target = (self.folder / vid).resolve()
        if target.parent != self.folder.resolve():      # only ever delete a folder inside the library
            raise RVCError("Refusing to delete %s" % target)
        shutil.rmtree(target)


class Profiles:
    """Saved character voice profiles (Character + pitch + index strength + speed + base voice), one JSON file."""

    def __init__(self, path):
        self.path = Path(path)

    def load(self):
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            profiles = data.get("profiles") if isinstance(data, dict) else None
            return {str(k): v for k, v in (profiles or {}).items() if isinstance(v, dict)}
        except (OSError, ValueError):
            return {}

    def names(self):
        return sorted(self.load(), key=str.lower)

    def get(self, name):
        return self.load().get(name)

    def _write(self, profiles):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text(json.dumps({"version": 1, "profiles": profiles}, indent=2, ensure_ascii=False),
                       encoding="utf-8")
        os.replace(tmp, self.path)

    def save(self, name, profile):
        profiles = self.load()
        profiles[name] = profile
        self._write(profiles)

    def delete(self, name):
        profiles = self.load()
        if profiles.pop(name, None) is not None:
            self._write(profiles)


PRIORITIES = {"normal": 0x20, "above": 0x8000, "below": 0x4000, "idle": 0x40}   # Windows process priority classes


def set_priority(proc, level):
    """Give a child process (subprocess.Popen) a Windows priority class. Best effort."""
    if sys.platform != "win32" or proc is None or proc.poll() is not None:
        return
    try:
        import ctypes
        ctypes.windll.kernel32.SetPriorityClass(ctypes.c_void_p(int(proc._handle)), PRIORITIES.get(level, 0x20))
    except Exception:
        pass


def set_priority_pid(pid, level):
    """The same for a process known by its id (a worker under a venv's launcher). No message to the worker, so it
    never waits for one being made. Best effort."""
    if sys.platform != "win32" or not pid:
        return
    try:
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.WinDLL("kernel32")
        k32.OpenProcess.restype = wintypes.HANDLE
        k32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        k32.SetPriorityClass.argtypes = (wintypes.HANDLE, wintypes.DWORD)
        k32.CloseHandle.argtypes = (wintypes.HANDLE,)
        h = k32.OpenProcess(0x0200 | 0x1000, False, int(pid))     # PROCESS_SET_INFORMATION | QUERY_LIMITED_INFO
        if h:
            try:
                k32.SetPriorityClass(h, PRIORITIES.get(level, 0x20))
            finally:
                k32.CloseHandle(h)
    except Exception:
        pass


class StreamSession:
    """One message converted while it is made. Holds the character voice until close() (a voice change waits)."""

    def __init__(self, owner, sr, info, source="snac"):
        self.owner = owner
        self.sr = sr
        self.info = info
        self.source = source
        self.open = True

    def push(self, codes, hop=None):
        """Orpheus sound-code frames (lists of 7), or 24 kHz float32 audio for source="audio" -> (converted audio
        ready so far, TTS samples covered so far). hop: the largest chunk size to use now (10 ms units)."""
        import numpy as np
        kind = np.int32 if self.source == "snac" else np.float32
        data = np.asarray(codes, dtype=kind).reshape(-1).tobytes()
        reply, out = self.owner.worker.request({"cmd": "stream_push", "hop": hop}, data, timeout=STREAM_TIMEOUT)
        return np.frombuffer(out, dtype=np.float32).copy(), int(reply["consumed"])

    def finish(self):
        """The rest of the message -> (audio, TTS samples covered, reply with timings)."""
        import numpy as np
        reply, out = self.owner.worker.request({"cmd": "stream_finish"}, timeout=CONVERT_TIMEOUT)
        return np.frombuffer(out, dtype=np.float32).copy(), int(reply["consumed"]), reply

    def close(self, abort=False):
        if not self.open:
            return
        self.open = False
        try:
            if abort and self.owner.worker.alive():
                self.owner.worker.request({"cmd": "stream_abort"}, timeout=STREAM_TIMEOUT)
        except RVCError:
            pass
        finally:
            self.owner.lock.release()


ENVIRONMENTS = {"rvc": ".venv-rvc", "rvc-amd": ".venv-rvc-rocm"}     # session 39: the AMD build (setup_amd.ps1)


class CharacterVoice:
    """The character voice stage between the TTS engine and playback: one worker, one loaded voice."""

    def __init__(self, app_dir, model_dir, data_dir, job_fn=None):
        self.app_dir = Path(app_dir)
        self.env_key = "rvc"
        self.restart_env = False             # session 39: the environment changed: the next activate() restarts
        self.python_exe = self.app_dir / ".venv-rvc" / "Scripts" / "python.exe"
        self.script = self.app_dir / "rvc_worker" / "worker.py"
        self.base_dir = Path(model_dir) / "rvc_base"
        self.library = VoiceLibrary(Path(model_dir) / "rvc_voices")
        self.log_path = Path(data_dir) / "rvc-worker.log"
        self.worker = WorkerClient(self.python_exe, self.script, self.log_path, job_fn)
        self.lock = threading.RLock()        # one start / load / convert / import at a time
        self.inited = None                   # the device setting the base models were loaded for
        self.voice_id = None                 # the voice that is loaded in the worker
        self.voice_info = {}
        self.device_text = ""
        self.last_times = None
        self.ready = threading.Event()       # a voice is loaded and conversions can run
        self.state = "off"                   # off / loading / ready / error
        self.error = ""
        self.want = None                     # the voice the user picked last (a newer pick beats an older load)
        self.snac_path = None                # Orpheus's sound decoder, for streaming (set by the app)
        self.stream_config = None            # the streaming settings the loaded voice was prepared with
        self.stream_ready = False            # the loaded voice can convert while speech is being made
        self.stream_error = ""
        self.priority = "normal"
        # the voice engine in use streams plain audio (the PyTorch engines): streaming is prepared for it even when
        # Orpheus's SNAC decoder isn't downloaded (set by the app)
        self.audio_streams = False
        self.stream_tried = False            # the loaded voice was asked to prepare streaming (it may have failed)

    def use_environment(self, key="rvc", extra_env=None):
        """RPTTS session 39: run the worker in ENVIRONMENTS[key] ("rvc-amd": PyTorch built for ROCm, for an AMD
        card). A worker that is running keeps going in its environment; the next start uses this one. Returns
        whether anything changed."""
        exe = self.app_dir / ENVIRONMENTS[key] / "Scripts" / "python.exe"
        extra = dict(extra_env or {})
        if key != "rvc":
            extra["RPTTS_BACKEND"] = "rocm"
        if exe == self.python_exe and extra == self.worker.extra_env:
            return False
        self.env_key = key
        self.python_exe = self.worker.python_exe = exe
        self.worker.extra_env = extra
        self.restart_env = True
        return True

    def _stream_wanted(self, stream):
        """Prepare streaming for this load? (the SNAC decoder file, or None, and whether to)"""
        snac = self.snac_path if self.snac_path and Path(self.snac_path).is_file() else None
        return snac, bool(stream is not None and self.worker.info.get("stream") and (snac or self.audio_streams))

    def setup_problem(self):
        """Why RVC can't run here (a message), or None if it is set up."""
        if not self.python_exe.is_file() or setup_pending(self.python_exe):
            return ("Character voices aren't set up yet: use Start menu > RPTTS > Set up character voices (from the "
                    "source code: setup_rvc.ps1).")
        if not self.script.is_file():
            return "rvc_worker\\worker.py is missing."
        import importlib.util
        spec = importlib.util.spec_from_file_location("rtts_rvc_basemodels", str(self.script.parent / "basemodels.py"))
        basemodels = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(basemodels)            # standard library only (no torch)
        if not basemodels.ready(self.base_dir):
            return ("The character voice base models are missing: use Start menu > RPTTS > Set up character voices "
                    "again (from the source code: setup_rvc.ps1).")
        return None

    def _ensure_worker(self, device):
        self.worker.start()
        self._apply_priority()
        if self.inited != device:
            info = self.worker.request({"cmd": "init", "base_dir": str(self.base_dir), "device": device},
                                       timeout=INIT_TIMEOUT)[0]
            self.inited = device
            self.voice_id = None
            self.device_text = info.get("device_text", "")

    def activate(self, voice_id, device="auto", stream=None):
        """Load voice_id in the worker (starting it if needed). Blocking: call it from a background thread.
        stream: {"params": ..., "threads": n} to also prepare streaming (None = whole messages only).
        Returns the voice info, or raises RVCError."""
        self.want = voice_id
        with self.lock:
            if self.want != voice_id:
                return None                         # the user picked something else while this waited
            v = self.library.get(voice_id)
            if v is None:
                raise RVCError("That character voice isn't in the library any more.")
            if self.worker.alive() and self.inited == device and self.voice_id == voice_id and not self.restart_env \
                    and self.stream_config == stream and (self.stream_tried or not self._stream_wanted(stream)[1]):
                self.ready.set()
                self.state = "ready"
                return self.voice_info
            self.ready.clear()
            self.stream_ready = False
            self.state = "loading"
            self.last_times = None                  # timings of another voice / device would be misleading
            try:
                if self.worker.alive() and (self.restart_env or (self.inited is not None and self.inited != device)):
                    self.worker.stop()              # a new device: a fresh process frees the old one's memory
                self.restart_env = False            # (session 39: or a new environment, which starts it there)
                if not self.worker.alive():
                    self.inited = self.voice_id = None
                self._ensure_worker(device)
                request = {"cmd": "load_voice", "folder": str(v["folder"])}
                snac, wanted = self._stream_wanted(stream)
                if wanted:
                    request.update(stream=stream.get("params") or {}, threads=stream.get("threads"))
                    if snac:
                        request["snac"] = str(snac)
                info = self.worker.request(request, timeout=INIT_TIMEOUT)[0]
                self.stream_tried = wanted
            except RVCError as e:
                self.state, self.error = "error", str(e)
                raise
            self.voice_id = voice_id
            self.voice_info = info
            self.stream_config = stream
            self.stream_ready = bool(info.get("stream"))
            self.stream_error = info.get("stream_error") or ""
            self.state, self.error = "ready", ""
            if self.want == voice_id:
                self.ready.set()
            return info

    def deactivate(self):
        """Turn the character voice off and end the worker (which frees its graphics card memory)."""
        self.want = None
        self.ready.clear()
        with self.lock:
            self.worker.stop()
            self.inited = self.voice_id = None
            self.stream_config, self.stream_ready, self.stream_tried = None, False, False
            self.state, self.error = "off", ""

    def begin_stream(self, voice_id, pitch=0, index_rate=0.75, protect=0.33, first_hop=None, hop=None,
                     source="snac"):
        """Start converting a message while it is made. Returns a StreamSession (close it when done).
        Raises RVCError if streaming can't be used now (then convert the whole message instead)."""
        self.lock.acquire()
        try:
            if self.voice_id != voice_id or not self.worker.alive():
                raise RVCError("The character voice isn't loaded.")
            if not self.stream_ready:
                raise RVCError(self.stream_error or "Streaming isn't ready for this voice.")
            reply = self.worker.request({"cmd": "stream_begin", "pitch": float(pitch), "source": source,
                                         "index_rate": float(index_rate), "protect": float(protect),
                                         "first_hop": first_hop, "hop": hop}, timeout=INIT_TIMEOUT)[0]
        except BaseException:
            self.lock.release()
            raise
        return StreamSession(self, int(reply["sr"]), reply, source)

    def warm(self):
        """Wake the graphics card for the worker (skipped if the worker is busy)."""
        if not self.lock.acquire(blocking=False):
            return
        try:
            if self.ready.is_set() and self.stream_ready and self.worker.alive():
                self.worker.request({"cmd": "warm"}, timeout=STREAM_TIMEOUT)
        except RVCError:
            pass
        finally:
            self.lock.release()

    def set_priority(self, level):
        """The worker's Windows priority, now (if it is free) and for a worker started later."""
        self.priority = level
        if not self.lock.acquire(blocking=False):
            return                                  # loading: activate() applies it
        try:
            self._apply_priority()
        finally:
            self.lock.release()

    def _apply_priority(self):
        if self.worker.alive() and self.worker.info.get("stream"):     # an older worker has no "priority" command
            try:
                self.worker.request({"cmd": "priority", "level": self.priority}, timeout=STREAM_TIMEOUT)
            except RVCError:
                pass

    def convert(self, audio, sr, voice_id, pitch=0, index_rate=0.75, protect=0.33):
        """TTS audio (float32 numpy, sr) -> (converted audio, its sample rate). Raises RVCError."""
        import numpy as np
        with self.lock:
            if self.voice_id != voice_id or not self.worker.alive():
                raise RVCError("The character voice isn't loaded.")
            data = np.ascontiguousarray(audio, dtype=np.float32).tobytes()
            reply, out = self.worker.request({"cmd": "convert", "sr": int(sr), "pitch": float(pitch),
                                              "index_rate": float(index_rate), "protect": float(protect)},
                                             data, timeout=CONVERT_TIMEOUT)
            self.last_times = reply.get("times")
            return np.frombuffer(out, dtype=np.float32).copy(), int(reply["sr"])

    def import_voice(self, pth, index, name):
        """Check and copy a .pth (+ .index) into the library (in the worker: it has torch). Returns the new id."""
        with self.lock:
            self.worker.start()
            vid = self.library.new_id(name)
            self.worker.request({"cmd": "import_voice", "pth": str(pth), "index": str(index) if index else None,
                                 "dest": str(self.library.folder / vid), "name": name}, timeout=IMPORT_TIMEOUT)
            return vid

    def close(self):
        self.want = None
        self.ready.clear()
        self.worker.stop()
