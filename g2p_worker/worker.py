"""RPTTS 0.9.1: Kokoro's Japanese and Mandarin readers (grapheme to phoneme).

Runs in .venv-languages (misaki 0.9.4 and its dictionaries, no PyTorch, no models). Kokoro itself runs in RPTTS; it
reads most languages with eSpeak, but its Japanese and Mandarin voices were made with misaki's readings, which need
Python packages RPTTS doesn't bundle. RPTTS starts this worker when Kokoro speaks Japanese or Mandarin and ends it
with the voice engine. It talks over stdin / stdout only (the same framing as tts_worker/worker.py, through
rtts_tts.TTSWorker); nothing listens on the network; nothing goes to the graphics card; message text is never
written to the log.

The readings are the ones Kokoro v1.0's voices were made with (misaki's own pipeline for them):
- Japanese: misaki's cutlet reader (MeCab through fugashi, with the UniDic-lite dictionary). misaki.ja itself is
  not imported: it needs pyopenjtalk at import time, for a mode Kokoro v1.0 doesn't use.
- Mandarin: misaki.zh.ZHG2P without a version (jieba words, pypinyin tones, misaki's pinyin-to-IPA table).
Words in Latin letters are passed through as they are; RPTTS reads them with eSpeak's English before they get here.

Commands: hello, prepare {langs}, g2p {lang, texts}, stats, quit.
"""

import json
import os
import queue
import struct
import sys
import threading
import time
import traceback
import warnings

PROTOCOL = 2          # must equal rtts_tts.PROTOCOL: RTTS talks to this worker through rtts_tts.TTSWorker
LANGS = ("ja", "zh")
# jieba 0.42.1 has regular expressions written as plain strings: Python 3.12 warns about each one every start
warnings.filterwarnings("ignore", category=SyntaxWarning)


def log(*parts):
    try:
        sys.stderr.write("[%s] %s\n" % (time.strftime("%H:%M:%S"), " ".join(str(p) for p in parts)))
        sys.stderr.flush()
    except Exception:
        pass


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
        if n > 1 << 22:
            raise ValueError("header too large")
        head = json.loads(self._read_exact(n).decode("utf-8"))
        size = int(head.get("nbytes") or 0)
        if size < 0 or size > 1 << 24:
            raise ValueError("payload too large")
        return head, (self._read_exact(size) if size else b"")

    def write(self, head, payload=b""):
        data = json.dumps(dict(head, nbytes=len(payload)), ensure_ascii=False).encode("utf-8")
        with self.wlock:
            self.w.write(struct.pack("<I", len(data)) + data + payload)
            self.w.flush()


class UserError(Exception):
    """A problem to report as it is (not a crash)."""


def memory_mb():
    """This process's private memory in MB (Windows), else None."""
    if sys.platform != "win32":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        class PMC(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                        ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                        ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t),
                        ("PrivateUsage", ctypes.c_size_t)]
        k32 = ctypes.WinDLL("kernel32")
        psapi = ctypes.WinDLL("psapi")
        k32.GetCurrentProcess.restype = wintypes.HANDLE
        psapi.GetProcessMemoryInfo.argtypes = (wintypes.HANDLE, ctypes.POINTER(PMC), wintypes.DWORD)
        pmc = PMC()
        pmc.cb = ctypes.sizeof(PMC)
        if psapi.GetProcessMemoryInfo(k32.GetCurrentProcess(), ctypes.byref(pmc), pmc.cb):
            return round(pmc.PrivateUsage / 2 ** 20, 1)
    except Exception:
        pass
    return None


class Worker:
    def __init__(self):
        self.readers = {}
        self.count = 0

    def hello(self, req):
        import misaki
        return {"protocol": PROTOCOL, "pid": os.getpid(), "python": sys.version.split()[0],
                "misaki": misaki.__version__, "langs": list(LANGS)}

    def _reader(self, lang):
        r = self.readers.get(lang)
        if r is not None:
            return r
        t = time.perf_counter()
        if lang == "ja":
            from misaki.cutlet import Cutlet
            r = Cutlet()
            r("こんにちは")                 # (MeCab's dictionary opens now, not on the first message)
        elif lang == "zh":
            import jieba
            jieba.setLogLevel(30)            # (its "building prefix dict" lines say nothing useful here)
            from misaki.zh import ZHG2P
            r = ZHG2P()                      # no version: the reading Kokoro v1.0's Mandarin voices were made with
            r("你好")                        # (jieba's dictionary loads now: about 0.5 s)
        else:
            raise UserError("There is no reader for %r here." % lang)
        self.readers[lang] = r
        log("Reader %s ready in %.2f s" % (lang, time.perf_counter() - t))
        return r

    def prepare(self, req):
        t = time.perf_counter()
        for lang in req.get("langs") or ():
            self._reader(str(lang))
        return {"ms": round((time.perf_counter() - t) * 1000, 1), "loaded": sorted(self.readers),
                "private_mb": memory_mb()}

    def g2p(self, req):
        lang = str(req.get("lang") or "")
        texts = [str(x) for x in req.get("texts") or []]
        reader = self._reader(lang)
        t = time.perf_counter()
        out = [reader(x)[0] if x.strip() else "" for x in texts]
        self.count += 1
        return {"phonemes": out, "ms": round((time.perf_counter() - t) * 1000, 2), "n": self.count}

    def stats(self, req):
        return {"pid": os.getpid(), "loaded": sorted(self.readers), "count": self.count, "private_mb": memory_mb()}


def reader(chan, requests):
    try:
        while True:
            requests.put(chan.read())
    except EOFError:
        log("RTTS closed the connection; exiting")
    except Exception:
        log("Reading a request failed:\n" + traceback.format_exc())
    requests.put(None)


def private_stdin():
    """The request pipe, for the reader thread only; the process's standard input becomes NUL (as in the TTS worker:
    on Windows a DLL loading its C runtime can block on a pipe another thread is reading)."""
    fd = os.dup(0)
    nul = os.open(os.devnull, os.O_RDWR)
    os.dup2(nul, 0)
    os.close(nul)
    if sys.platform == "win32":
        try:
            import ctypes
            import msvcrt
            ctypes.windll.kernel32.SetStdHandle(-10, ctypes.c_void_p(msvcrt.get_osfhandle(0)))
        except Exception:
            pass
    sys.stdin = open(os.devnull, "r")
    return os.fdopen(fd, "rb")


def main():
    out = os.fdopen(os.dup(1), "wb")              # stdout is the message channel; everything else goes to the log
    os.dup2(2, 1)
    sys.stdout = sys.stderr
    chan = Channel(private_stdin(), out)
    w = Worker()
    log("Reader worker started (Python %s, pid %d)" % (sys.version.split()[0], os.getpid()))
    requests = queue.Queue()
    threading.Thread(target=reader, args=(chan, requests), daemon=True).start()
    handlers = {"hello": w.hello, "prepare": w.prepare, "g2p": w.g2p, "stats": w.stats}
    while True:
        item = requests.get()
        if item is None:
            return 0
        req, _payload = item
        rid, cmd = req.get("id"), req.get("cmd")
        if cmd == "quit":
            chan.write({"id": rid, "ok": True})
            return 0
        try:
            fn = handlers.get(cmd)
            if fn is None:
                raise UserError("unknown command %r" % cmd)
            chan.write(dict(fn(req), id=rid, ok=True))
        except Exception as e:
            user = isinstance(e, (UserError, ValueError))
            if not user:          # (where it failed, without the error's own text: that can quote the message)
                log("Error in %s: %s\n%s" % (cmd, e.__class__.__name__, "".join(traceback.format_tb(e.__traceback__))))
            chan.write({"id": rid, "ok": False, "error": str(e) or e.__class__.__name__,
                        "kind": "user" if user else "internal", "etype": e.__class__.__name__})


if __name__ == "__main__":
    sys.exit(main())
