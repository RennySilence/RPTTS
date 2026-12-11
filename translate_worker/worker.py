"""RTTS Custom: the translation worker ("Translate my speech", session 6).

Runs in .venv-translate (CTranslate2 + SentencePiece, no PyTorch). RTTS starts it when translation is switched on and
ends it when it is switched off, so all of its memory goes back when translation is off. It talks over stdin / stdout
only (the same framing as tts_worker/worker.py); nothing listens on the network; models are read from disk; the device
is always the processor (CUDA is never initialised, nothing goes to the graphics card). Only the model of the language
that is picked is loaded. Message text is never written to the log.

Commands: hello, load {model_dir, threads, warm, prefix, suffix}, unload, translate {texts, prefix, suffix, beam,
max_ratio}, convert {recipe,
src_dir, out_dir, model_id}, stats, quit.
"""

import json
import os
import queue
import struct
import sys
import threading
import time
import traceback

PROTOCOL = 2          # must equal rtts_tts.PROTOCOL: RTTS talks to this worker through rtts_tts.TTSWorker
# Intel OpenMP (CTranslate2's thread pool) keeps its threads spinning for 200 ms after every parallel region by
# default: after each translation that would keep processor cores busy for nothing while a game runs. RTTS sets
# KMP_BLOCKTIME=1 (ms; measured: rtts_translate.WORKER_ENV); this default only applies when started by hand.
os.environ.setdefault("KMP_BLOCKTIME", "1")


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


def process_stats():
    """This process's memory (working set / private bytes, MB), threads and processor time (s). Windows only."""
    out = {"pid": os.getpid()}
    if sys.platform != "win32":
        return out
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
        k32.GetCurrentProcess.restype = wintypes.HANDLE        # (a pseudo handle: -1 needs the full width)
        psapi.GetProcessMemoryInfo.argtypes = (wintypes.HANDLE, ctypes.POINTER(PMC), wintypes.DWORD)
        k32.GetProcessTimes.argtypes = (wintypes.HANDLE,) + (ctypes.POINTER(wintypes.FILETIME),) * 4
        h = k32.GetCurrentProcess()
        pmc = PMC()
        pmc.cb = ctypes.sizeof(PMC)
        if psapi.GetProcessMemoryInfo(h, ctypes.byref(pmc), pmc.cb):
            out.update(ws_mb=round(pmc.WorkingSetSize / 2 ** 20, 1),
                       peak_ws_mb=round(pmc.PeakWorkingSetSize / 2 ** 20, 1),
                       private_mb=round(pmc.PrivateUsage / 2 ** 20, 1))
        ft = [wintypes.FILETIME() for _ in range(4)]
        if k32.GetProcessTimes(h, *[ctypes.byref(f) for f in ft]):
            def secs(f):
                return ((f.dwHighDateTime << 32) | f.dwLowDateTime) / 1e7
            out.update(cpu_s=round(secs(ft[2]) + secs(ft[3]), 3))
    except Exception:
        pass
    try:
        out["threads"] = threading.active_count()
        import ctypes
        TH32CS_SNAPTHREAD = 0x4

        class TE32(ctypes.Structure):
            _fields_ = [("dwSize", ctypes.c_ulong), ("cntUsage", ctypes.c_ulong), ("th32ThreadID", ctypes.c_ulong),
                        ("th32OwnerProcessID", ctypes.c_ulong), ("tpBasePri", ctypes.c_long),
                        ("tpDeltaPri", ctypes.c_long), ("dwFlags", ctypes.c_ulong)]
        k32 = ctypes.windll.kernel32
        snap = k32.CreateToolhelp32Snapshot(TH32CS_SNAPTHREAD, 0)
        te = TE32()
        te.dwSize = ctypes.sizeof(TE32)
        n, pid = 0, os.getpid()
        ok = k32.Thread32First(snap, ctypes.byref(te))
        while ok:
            if te.th32OwnerProcessID == pid:
                n += 1
            ok = k32.Thread32Next(snap, ctypes.byref(te))
        k32.CloseHandle(snap)
        out["os_threads"] = n
    except Exception:
        pass
    return out


class Worker:
    def __init__(self):
        self.translator = None
        self.sp_src = self.sp_tgt = None
        self.meta = {}
        self.model_dir = None
        self.threads = 2
        self.count = 0

    def hello(self, req):
        import ctranslate2
        import sentencepiece
        return {"protocol": PROTOCOL, "pid": os.getpid(), "python": sys.version.split()[0],
                "ctranslate2": ctranslate2.__version__, "sentencepiece": sentencepiece.__version__,
                "kmp_blocktime": os.environ.get("KMP_BLOCKTIME"), "stats": process_stats()}

    def load(self, req):
        import ctranslate2
        import sentencepiece as spm
        folder = req.get("model_dir")
        threads = max(1, min(16, int(req.get("threads") or 2)))
        if not folder or not os.path.isfile(os.path.join(folder, "model.bin")):
            raise UserError("The translation model isn't installed (%s)." % folder)
        if self.translator is not None and self.model_dir == folder and self.threads == threads:
            return {"ms": 0.0, "reused": True, "meta": self.meta, "stats": process_stats()}
        self.unload({})
        t = time.perf_counter()
        with open(os.path.join(folder, "rtts-model.json"), encoding="utf-8") as f:
            self.meta = json.load(f)
        # device "cpu" only: CUDA is never touched (no context, no graphics memory)
        self.translator = ctranslate2.Translator(folder, device="cpu", compute_type="int8", inter_threads=1,
                                                 intra_threads=threads)
        self.sp_src = spm.SentencePieceProcessor(model_file=os.path.join(folder, "source.spm"))
        self.sp_tgt = spm.SentencePieceProcessor(model_file=os.path.join(folder, "target.spm"))
        self.model_dir, self.threads = folder, threads
        load_ms = (time.perf_counter() - t) * 1000
        warm_ms = None
        if req.get("warm", True):                   # first-use setup now, not on the first chat message
            t = time.perf_counter()
            self._translate(["Hello there."], str(req.get("prefix") or ""), 1, 3.0, suffix=str(req.get("suffix") or ""))
            warm_ms = (time.perf_counter() - t) * 1000
        log("Loaded %s (%d threads) in %.0f ms, warm-up %s ms" % (self.meta.get("id"), threads, load_ms,
                                                                  "-" if warm_ms is None else "%.0f" % warm_ms))
        return {"ms": round(load_ms, 1), "warm_ms": None if warm_ms is None else round(warm_ms, 1),
                "meta": self.meta, "stats": process_stats()}

    def unload(self, req):
        had = self.translator is not None
        if had:
            try:
                self.translator.unload_model()
            except Exception:
                pass
        self.translator = self.sp_src = self.sp_tgt = None
        self.model_dir = None
        if had:
            import gc
            gc.collect()
            log("Model unloaded")
        return {"unloaded": had, "stats": process_stats()}

    def _translate(self, texts, prefix, beam, max_ratio, max_tokens=256, length_penalty=1.0, repetition_penalty=1.0,
                   no_repeat_ngram_size=0, suffix=""):
        batch, limits = [], []
        for text in texts:
            pieces = self.sp_src.encode(text, out_type=str)
            if prefix:
                # (RPTTS 0.9.3) several pieces separated by spaces: MADLAD-400's tokenizer gives "▁ <2es_419>", and
                # without the lone "▁" the model's output fell apart (measured, session 27)
                pieces = prefix.split(" ") + pieces
            if suffix:                              # (RPTTS 0.9.3) a T5 model's end token (MADLAD-400: "</s>")
                pieces = pieces + [suffix]
            batch.append(pieces)
            limits.append(min(max_tokens, int(len(pieces) * max_ratio) + 10))
        # (no replace_unknowns: it copied raw source pieces such as "▁state" into Chinese output; measured)
        # (max_input_length: FuguMT has 512 positions; one "sentence" that long can only come from the Test box)
        res = self.translator.translate_batch(
            batch, beam_size=beam, max_decoding_length=max(limits) if limits else 16, length_penalty=length_penalty,
            repetition_penalty=repetition_penalty, no_repeat_ngram_size=no_repeat_ngram_size, return_scores=True,
            max_batch_size=0, max_input_length=400)
        outs, n_out, hit = [], [], []
        for r, limit in zip(res, limits):
            hyp = r.hypotheses[0] if r.hypotheses else []
            over = len(hyp) >= limit
            if over:
                hyp = hyp[:limit]
            text = self.sp_tgt.decode(hyp).replace("\u2047", "").strip()     # (any unknown left: dropped)
            outs.append(text)
            n_out.append(len(hyp))
            hit.append(over)
        return outs, [len(b) for b in batch], n_out, hit

    def translate(self, req):
        if self.translator is None:
            raise UserError("No translation model is loaded.")
        texts = [str(t) for t in (req.get("texts") or [])]
        if not texts:
            return {"outputs": [], "ms": 0.0}
        t = time.perf_counter()
        cpu0 = time.process_time()
        outs, n_in, n_out, hit = self._translate(texts, str(req.get("prefix") or ""), int(req.get("beam") or 4),
                                                 float(req.get("max_ratio") or 3.0),
                                                 int(req.get("max_tokens") or 256),
                                                 float(req.get("length_penalty") or 1.0),
                                                 float(req.get("repetition_penalty") or 1.0),
                                                 int(req.get("no_repeat_ngram_size") or 0),
                                                 str(req.get("suffix") or ""))
        self.count += 1
        return {"outputs": outs, "ms": round((time.perf_counter() - t) * 1000, 2),
                "cpu_ms": round((time.process_time() - cpu0) * 1000, 1), "tok_in": n_in, "tok_out": n_out,
                "limit": hit, "n": self.count}

    def convert(self, req):
        import convert as conv
        meta = conv.convert(req["recipe"], req["src_dir"], req["out_dir"], req["model_id"],
                            quantization=req.get("quantization") or "int8", extra=req.get("extra"), log=log)
        return {"meta": meta}

    def stats(self, req):
        return {"stats": process_stats(), "loaded": self.meta.get("id") if self.translator else None,
                "threads": self.threads, "count": self.count}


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
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))   # convert.py (isolated mode leaves it out)
    chan = Channel(private_stdin(), out)
    w = Worker()
    log("Translation worker started (Python %s, pid %d, KMP_BLOCKTIME %s)" % (
        sys.version.split()[0], os.getpid(), os.environ.get("KMP_BLOCKTIME")))
    requests = queue.Queue()
    threading.Thread(target=reader, args=(chan, requests), daemon=True).start()
    handlers = {"hello": w.hello, "load": w.load, "unload": w.unload, "translate": w.translate,
                "convert": w.convert, "stats": w.stats}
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
            if not user:
                log("Error in %s:\n%s" % (cmd, traceback.format_exc()))
            chan.write({"id": rid, "ok": False, "error": str(e) or e.__class__.__name__,
                        "kind": "user" if user else "internal"})


if __name__ == "__main__":
    sys.exit(main())
