"""RTTS-Custom: the voice engines that need PyTorch (Chatterbox, Pocket TTS, Qwen3-TTS), the app side.

Like the RVC character voices (rtts_rvc.py), each of these runs in a worker process (tts_worker/worker.py) with
its own Python environment, so their libraries can't clash with RTTS's, with each other or with the RVC worker:

    .venv-chatterbox   Chatterbox, Chatterbox Turbo, Chatterbox Nano   (PyTorch 2.14.1 CUDA, Python 3.13)
    .venv-pocket       Pocket TTS                                       (PyTorch 2.14.1 processor-only)
    .venv-qwen3tts     Qwen3-TTS 0.6B / 1.7B with faster-qwen3-tts      (PyTorch 2.14.1 CUDA, Python 3.12)

Only the model that is picked is loaded: RTTS starts that engine's worker when the model is chosen and ends it when
another model is picked (or RTTS closes; a Windows job object ends it even if RTTS crashes), which frees all of its
memory. The two talk over stdin / stdout pipes only. This file has no PyTorch in it.
"""

import json
import os
import queue
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path

from rtts_rvc import popen_outside_bundle, set_priority, set_priority_pid
from rtts_install import setup_pending

PROTOCOL = 2       # 2 (RPTTS 0.9.1): "progress" replies, "etype" in errors; tts_worker and translate_worker match
START_TIMEOUT = 180            # the first start imports torch and CUDA, which can be slow on a cold disk
LOAD_TIMEOUT = 600             # loading a model the first time after boot (several GB from disk)
PIECE_TIMEOUT = 60             # one streamed piece of audio
MAX_LOG_BYTES = 5 * 1000 * 1000

# engine id -> (environment folder, what the setup script installs it as). "translate" is the translation worker
# (rtts_translate.py, translate_worker/worker.py: same pipe protocol, no PyTorch); "languages" (RPTTS 0.9.1) Kokoro's
# Japanese and Mandarin readers (RTTS.KokoroReaders, g2p_worker/worker.py, set up by setup_languages.ps1)
ENVIRONMENTS = {"chatterbox": ".venv-chatterbox", "pocket": ".venv-pocket", "qwen3": ".venv-qwen3tts",
                "translate": ".venv-translate", "languages": ".venv-languages",
                # RPTTS session 39 (experimental AMD, setup_amd.ps1): PyTorch built for ROCm, and Kokoro's DirectML
                # worker (ort_worker/worker.py, rptts_dml.py). The character voices' one is in rtts_rvc.
                "chatterbox-amd": ".venv-chatterbox-rocm", "qwen3-amd": ".venv-qwen3tts-rocm",
                "kokoro-amd": ".venv-directml"}
SETUP_SCRIPTS = {"languages": "setup_languages.ps1"}      # (the others: setup_engines.ps1 -Engine <id>)
ROCM_ENVIRONMENTS = {"chatterbox-amd", "qwen3-amd"}
AMD_SETUP = {"chatterbox-amd": "chatterbox", "qwen3-amd": "qwen3", "kokoro-amd": "kokoro"}   # setup_amd.ps1 -Engine
# engine -> the engine id whose environment runs it instead (session 39: "chatterbox" -> "chatterbox-amd" on a PC
# whose AMD card RPTTS uses); filled by RTTS (RTTS.apply_amd_choice), empty = every engine in its own environment
ENV_CHOICE = {}
ROCM_ENV = {}                  # more environment for a ROCm worker (MIOpen's cache folder ...), set by RTTS


class TTSError(Exception):
    """Something the user should see (engine not set up, model failed to load, worker stopped). etype: the worker's
    exception class ("FileNotFoundError", "OutOfMemoryError" ...) when it reported one, so RPTTS can say what kind of
    problem it was (RTTS.classify_engine_error)."""

    def __init__(self, text, etype=None, kind=None):
        super().__init__(text)
        self.etype = etype
        self.kind = kind


class TTSCancelled(Exception):
    """The load was given up (another model was picked meanwhile); the worker was stopped."""


class TTSWorker:
    """One running worker process with one engine loaded."""

    def __init__(self, app_dir, engine, log_path, job_fn=None):
        self.app_dir = Path(app_dir)
        self.engine = engine
        self.env_key = ENV_CHOICE.get(engine) or engine        # session 39: the AMD build's environment, if chosen
        self.python_exe = self.app_dir / ENVIRONMENTS[self.env_key] / "Scripts" / "python.exe"
        self.script = self.app_dir / "tts_worker" / "worker.py"
        self.log_path = Path(log_path)
        self.job_fn = job_fn
        self.proc = None
        self.job = None
        self.log = None
        self.lock = threading.Lock()        # one request (or stream) at a time
        self.wlock = threading.Lock()       # writes to the pipe (a cancel can be sent during a stream)
        self.replies = queue.Queue()
        self.next_id = 0
        self.info = {}
        self.pid = None                     # the real worker process (the venv's python.exe is a launcher)
        self.extra_env = {}                 # more environment for the worker (the translation worker's OpenMP)
        if self.env_key in ROCM_ENVIRONMENTS:
            self.extra_env.update(ROCM_ENV, RPTTS_BACKEND="rocm")
        self.stream_rid = None              # RTTS Custom (session 7): the stream being made, and when anything of it
        self.stream_last = 0.0              # last arrived (the reader thread): stall_s() for Resource Protection

    def missing(self):
        """What this PC lacks to run the worker: "environment" (the engine was never set up), "worker" (RPTTS's own
        files are incomplete) or None."""
        if not self.python_exe.is_file() or setup_pending(self.python_exe):
            return "environment"
        if not self.script.is_file():
            return "worker"
        return None

    def setup_problem(self):
        """Why the worker can't start here (a sentence for the error log and the self-test), or None. RTTS shows the
        player its own message for each case (RTTS.worker_problem)."""
        what = self.missing()
        if what == "environment" and self.engine == "languages":
            return ("Kokoro's Japanese and Mandarin reader isn't set up yet: use Start menu > RPTTS > Set up Japanese "
                    "and Mandarin for Kokoro (from the source code: setup_languages.ps1).")
        if what == "environment" and self.env_key in AMD_SETUP:
            return ("The AMD build of this voice engine isn't set up yet: install it in Settings > Models and "
                    "Languages > Show: Voice engines (from the source code: setup_amd.ps1 -Engine %s)."
                    % AMD_SETUP[self.env_key])
        if what == "environment":
            return ("This voice engine isn't set up yet: use Start menu > RPTTS > Set up voice engines (from the "
                    "source code: setup_engines.ps1 -Engine %s)." % self.engine)
        if what == "worker":
            try:
                name = self.script.relative_to(self.app_dir)
            except ValueError:
                name = self.script
            return "RPTTS's files are incomplete (%s is missing): run the RPTTS installer again." % name
        return None

    def alive(self):
        return self.proc is not None and self.proc.poll() is None

    def start(self):
        if self.alive():
            return self.info
        self.stop()
        problem = self.setup_problem()
        if problem:
            raise TTSError(problem)
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            if self.log_path.stat().st_size > MAX_LOG_BYTES:
                self.log_path.unlink()
        except OSError:
            pass
        self.log = open(self.log_path, "a", encoding="utf-8", errors="replace")
        self.log.write("\n==== %s RTTS started the %s worker ====\n" % (time.strftime("%Y-%m-%d %H:%M:%S"),
                                                                       self.engine))
        self.log.flush()
        env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "PYTHONHOME", "PYTHONSTARTUP")}
        env.update(PYTHONIOENCODING="utf-8", PYTHONNOUSERSITE="1", PYTHONDONTWRITEBYTECODE="1",
                   HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1")
        env.update(self.extra_env)
        # -I: isolated mode, so nothing from the current folder, PYTHONPATH or the user's site-packages is loaded
        self.proc = popen_outside_bundle([str(self.python_exe), "-I", str(self.script)], env,
                                         cwd=str(self.script.parent), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                         stderr=self.log,
                                         creationflags=0x08000000 if sys.platform == "win32" else 0)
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
            raise TTSError("The voice engine helper is from another RPTTS version: run the RPTTS installer again.")
        self.pid = self.info.get("pid")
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
                if self.stream_rid is not None and head.get("id") == self.stream_rid:
                    self.stream_last = time.time()      # (as it arrives, not when the caller reads it)
                    if not head.get("more"):
                        self.stream_rid = None
        except Exception:
            self.stream_rid = None
            replies.put(None)                      # the worker ended (or wrote garbage): wake the waiter

    def _send(self, head, payload=b""):
        data = json.dumps(dict(head, nbytes=len(payload))).encode("utf-8")
        with self.wlock:
            try:
                self.proc.stdin.write(struct.pack("<I", len(data)) + data + payload)
                self.proc.stdin.flush()
            except (OSError, AttributeError) as e:
                raise TTSError("The voice engine stopped (%s). Details are in %s" % (e, self.log_path))

    def _wait(self, rid, timeout, cancelled=None, progress=None):
        deadline = time.time() + timeout
        while True:
            try:
                wait = max(0.05, deadline - time.time())
                item = self.replies.get(timeout=min(wait, 0.25) if cancelled else wait)
            except queue.Empty:
                if cancelled is not None and cancelled():
                    self.stop(polite=False, why="load cancelled")
                    raise TTSCancelled()
                if time.time() < deadline:
                    continue
                self.stop(polite=False, why="no answer in %d s" % timeout)
                raise TTSError("The voice engine didn't answer in %d s, so it was stopped." % timeout)
            if item is None:
                code = self.proc.poll() if self.proc else None
                self.stop(polite=False, why="the reply channel closed (exit code %s)" % code)
                raise TTSError("The voice engine stopped (code %s). Details are in %s" % (code, self.log_path))
            reply, data = item
            if reply.get("id") != rid:
                continue                           # a late reply to a request that timed out
            if "progress" in reply and reply.get("more"):
                if progress is not None:           # (RPTTS 0.9.1) a step of a long load: "model", "warmup" ...
                    try:
                        progress(reply["progress"])
                    except Exception:
                        pass
                continue
            if not reply.get("ok"):
                raise TTSError(reply.get("error") or "The voice engine reported an error.", reply.get("etype"),
                               reply.get("kind"))
            return reply, data

    def request(self, head, payload=b"", timeout=60, cancelled=None, progress=None):
        """Send one request and wait for its reply. Returns (reply header, reply payload). With cancelled(), the
        wait gives up (and stops the worker, raising TTSCancelled) once it returns True. progress(step) is called for
        the steps a long request reports on the way (a model load)."""
        with self.lock:
            if not self.alive():
                raise TTSError("The voice engine isn't running.")
            self.next_id += 1
            rid = self.next_id
            self._send(dict(head, id=rid), payload)
            return self._wait(rid, timeout, cancelled, progress)

    def stream(self, head, cancelled=lambda: False, timeout=PIECE_TIMEOUT):
        """Send a stream request; yield (reply header, float32 audio bytes) for each piece as it arrives, then the
        final reply (whose header has "more": False and no audio). cancelled() is checked between pieces: once it
        is true the worker is told to stop, and the remaining replies are read and dropped."""
        with self.lock:
            if not self.alive():
                raise TTSError("The voice engine isn't running.")
            self.next_id += 1
            rid = self.next_id
            self.stream_last = time.time()
            self.stream_rid = rid
            told = False
            ended = False                       # the final reply has been read
            try:
                self._send(dict(head, id=rid, cmd="stream"))
                while True:
                    if not told and cancelled():
                        self._send({"cmd": "cancel", "target": rid, "id": 0})
                        told = True
                    reply, data = self._wait(rid, timeout)
                    ended = not reply.get("more")
                    if not told:
                        yield reply, data
                    if ended:
                        return
            except GeneratorExit:
                # the caller stopped reading before the end (cancelled, or an error further on): stop the worker
                # too, and read what it still sends so the next request starts clean. (After the final reply there
                # is nothing more to read: waiting for it would block the next message.)
                if self.alive() and not ended:
                    try:
                        if not told:
                            self._send({"cmd": "cancel", "target": rid, "id": 0})
                        while True:
                            reply, _ = self._wait(rid, timeout)
                            if not reply.get("more"):
                                break
                    except TTSError:
                        pass
                raise
            finally:
                if self.stream_rid == rid:
                    self.stream_rid = None

    def stall_s(self):
        """RTTS Custom (session 7): seconds since the message being made last sent anything (0 when none is being
        made). Read by Resource Protection on its own thread: two attribute reads, never the request lock."""
        if self.stream_rid is None:
            return 0.0
        return max(0.0, time.time() - self.stream_last)

    def stop(self, polite=True, why=""):
        p, self.proc = self.proc, None
        if p is not None and p.poll() is None and self.log is not None and (why or not polite):
            try:
                self.log.write("[%s] RTTS is ending the worker (%s)\n" % (time.strftime("%H:%M:%S"),
                                                                        why or "not answering"))
                self.log.flush()
            except Exception:
                pass
        if p is not None and p.poll() is None:
            if polite:
                try:
                    data = json.dumps({"cmd": "quit", "id": 0, "nbytes": 0}).encode("utf-8")
                    with self.wlock:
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

    def set_priority(self, level):
        """Windows priority of the launcher and of the real worker (its child, known by the pid it reported).

        Set directly, not by asking the worker: a request waits for the request lock, which a message holds while it
        is made, and this is called on RTTS's window thread (after a model loads, or a character is picked), so the
        window could freeze until the message was made."""
        set_priority(self.proc, level)
        if self.alive():
            set_priority_pid(self.pid, level)


def load_engine(worker, variant, model_dir, device="auto", threads=0, options=None, timeout=LOAD_TIMEOUT,
                cancelled=None, progress=None):
    """Start the worker (if needed) and load the model. Returns the load reply (voices, timings, memory).
    progress(step) hears the load's steps as the worker reports them ("device", "code", "model", "warmup")."""
    worker.start()
    if cancelled is not None and cancelled():
        worker.stop()
        raise TTSCancelled()
    return worker.request({"cmd": "load", "engine": worker.engine, "variant": variant, "model_dir": str(model_dir),
                           "device": device, "threads": threads, "options": options or {}}, timeout=timeout,
                          cancelled=cancelled, progress=progress)[0]
