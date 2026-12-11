"""RPTTS session 39 (experimental AMD): runs Kokoro's ONNX model on the graphics card through DirectML.

Runs in .venv-directml (onnxruntime-directml + numpy, no PyTorch), set up by setup_amd.ps1 -Engine kokoro. DirectML is
Windows' own machine-learning layer over DirectX 12, so it works on any DirectX 12 card (AMD's included, the reason it
is here; NVIDIA and Intel cards too). RPTTS keeps everything else of Kokoro (reading the text into phonemes, voices,
splitting long messages) in its own process and sends only the model's inputs here (rptts_dml.DmlSession stands in for
onnxruntime's InferenceSession), so the speech is made from exactly the same inputs as on the processor.

It talks over stdin / stdout only (the framing of tts_worker/worker.py, through rtts_tts.TTSWorker); nothing listens
on the network; message text never comes here (only token numbers) and nothing is written to the log about it.

Commands: hello, load {model, device_id, providers?}, run {inputs: [{name, dtype, shape, nbytes}]} + the arrays'
bytes one after another (reply: {outputs: [...]} + theirs), stats, quit.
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
if HERE not in sys.path:                  # (started with -I: its own folder isn't on the path)
    sys.path.insert(0, HERE)

PROTOCOL = 2          # must equal rtts_tts.PROTOCOL: RTTS talks to this worker through rtts_tts.TTSWorker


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
        if size < 0 or size > 1 << 27:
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
    """This process's private memory (MB), or None."""
    if sys.platform != "win32":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        class PMC(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD)] + [
                (n, ctypes.c_size_t) for n in ("PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage",
                                               "QuotaPagedPoolUsage", "QuotaPeakNonPagedPoolUsage",
                                               "QuotaNonPagedPoolUsage", "PagefileUsage", "PeakPagefileUsage",
                                               "PrivateUsage")]
        k32, psapi = ctypes.WinDLL("kernel32"), ctypes.WinDLL("psapi")
        k32.GetCurrentProcess.restype = wintypes.HANDLE
        c = PMC()
        c.cb = ctypes.sizeof(c)
        if psapi.GetProcessMemoryInfo(k32.GetCurrentProcess(), ctypes.byref(c), c.cb):
            return round(c.PrivateUsage / 2 ** 20)
    except Exception:
        pass
    return None


class Worker:
    def __init__(self):
        self.sess = None            # the session on the graphics card (the whole model, or its part after the split)
        self.first = None           # with the split: the processor's part (the recurrent layers and what feeds them)
        self.boundary = []
        self.output_names = []
        self.provider = None
        self.runs = 0
        self.run_s = 0.0
        self.first_s = 0.0

    def hello(self, req):
        import onnxruntime as rt
        return {"protocol": PROTOCOL, "pid": os.getpid(), "python": sys.version.split()[0], "ort": rt.__version__,
                "providers": rt.get_available_providers(), "backend": "directml"}

    def load(self, req):
        import onnxruntime as rt
        rt.set_default_logger_severity(4)     # (its own log lines are UTF-16 on Windows; errors come back as text)
        path = req.get("model") or ""
        if not os.path.isfile(path):
            raise UserError("The voice model file is missing: %s" % path)
        want = req.get("providers") or ["DmlExecutionProvider", "CPUExecutionProvider"]
        have = rt.get_available_providers()
        providers = []
        for p in want:
            if p not in have:
                continue
            if p == "DmlExecutionProvider":
                providers.append((p, {"device_id": int(req.get("device_id") or 0)}))
            else:
                providers.append(p)
        if not providers:
            raise UserError("onnxruntime here has none of %s (it has %s)" % (want, have))
        dml = isinstance(providers[0], tuple)
        threads = int(req.get("threads") or 2)
        opts = rt.SessionOptions()
        # DirectML runs best with ONNX Runtime's memory pattern off and sequential execution (Microsoft's guidance
        # for the DirectML provider); the processor fallback for any unsupported operator keeps 2 threads
        opts.enable_mem_pattern = False
        opts.execution_mode = rt.ExecutionMode.ORT_SEQUENTIAL
        opts.intra_op_num_threads = threads
        opts.log_severity_level = 3
        if dml:
            # ONNX Runtime's extended fusions (attention, GELU, layer norm...) ran DirectML kernels that lost
            # precision on Kokoro's text encoder (its LSTM outputs off by 1.8e-2; measured 2026-12-10, the same with
            # metacommands off); the basic level kept every layer within ~6e-5 of the processor and was no slower.
            # "optimization": "all" in the request brings them back (tests).
            opts.graph_optimization_level = {"all": rt.GraphOptimizationLevel.ORT_ENABLE_ALL,
                                             "extended": rt.GraphOptimizationLevel.ORT_ENABLE_EXTENDED,
                                             "none": rt.GraphOptimizationLevel.ORT_DISABLE_ALL}.get(
                req.get("optimization"), rt.GraphOptimizationLevel.ORT_ENABLE_BASIC)
        t = time.perf_counter()
        model, rewritten, parts = path, 0, None
        if dml and req.get("fix", True):
            # what DirectML gets wrong or refuses in Kokoro's model, as the same arithmetic it runs (dml_fix), and the
            # split: DirectML compiles each LSTM for one sequence length only (every other message recompiled them,
            # ~0.7 s), so the recurrent layers and everything they depend on (the text encoder, the durations) run on
            # the processor in a session of their own and the rest (the generator) on the card. The durations then
            # come out exactly as on RPTTS's processor path.
            import onnx
            import dml_fix
            m = onnx.load(path)
            m, rewritten = dml_fix.rewrite(m)
            if req.get("split", True):
                try:
                    parts = dml_fix.split(m)
                except Exception:
                    log("Splitting the model failed; all of it runs on the graphics card:\n" + traceback.format_exc())
                    parts = None
            model = m.SerializeToString() if parts is None else None
            self.output_names = [o.name for o in m.graph.output]
            graph_inputs = [i.name for i in m.graph.input if i.name not in {x.name for x in m.graph.initializer}]
            del m
        if parts is not None:
            first, second, self.boundary = parts
            cpu_opts = rt.SessionOptions()      # (the processor part as kokoro-onnx's own session has it, 2 threads)
            cpu_opts.intra_op_num_threads = threads
            cpu_opts.log_severity_level = 3
            self.first = rt.InferenceSession(first.SerializeToString(), sess_options=cpu_opts,
                                             providers=["CPUExecutionProvider"])
            self.sess = rt.InferenceSession(second.SerializeToString(), sess_options=opts, providers=providers)
            del first, second
            args = {a.name: a for a in list(self.first.get_inputs()) + list(self.sess.get_inputs())}
            inputs = [args[n] for n in graph_inputs if n in args]
        else:
            self.first, self.boundary = None, []
            self.sess = rt.InferenceSession(model, sess_options=opts, providers=providers)
            inputs = list(self.sess.get_inputs())
            self.output_names = [o.name for o in self.sess.get_outputs()]
        del model
        load_s = time.perf_counter() - t
        self.provider = self.sess.get_providers()[0]
        meta = self.sess.get_modelmeta()
        info = {"inputs": [[i.name, i.type, list(i.shape)] for i in inputs], "outputs": list(self.output_names),
                "metadata": dict(meta.custom_metadata_map or {}), "provider": self.provider,
                "providers": self.sess.get_providers(), "load_seconds": load_s, "private_mb": memory_mb(),
                "rewritten": rewritten, "split": len(self.boundary)}
        log("Loaded %s on %s in %.2f s (providers %s, %d nodes rewritten for DirectML, %s)" % (
            os.path.basename(path), self.provider, load_s, self.sess.get_providers(), rewritten,
            "recurrent part on the processor (%d tensors between)" % len(self.boundary) if self.first is not None
            else "not split"))
        return info

    def run(self, req, payload):
        import numpy as np
        if self.sess is None:
            raise UserError("No model is loaded.")
        feed, pos = {}, 0
        for spec in req.get("inputs") or []:
            n = int(spec["nbytes"])
            arr = np.frombuffer(payload[pos:pos + n], dtype=np.dtype(spec["dtype"]))
            feed[spec["name"]] = arr.reshape(spec["shape"])
            pos += n
        t = time.perf_counter()
        first_s = 0.0
        if self.first is not None:
            names = [o.name for o in self.first.get_outputs()]
            got = dict(zip(names, self.first.run(None, {i.name: feed[i.name] for i in self.first.get_inputs()})))
            first_s = time.perf_counter() - t
            outs = dict(zip([o.name for o in self.sess.get_outputs()],
                            self.sess.run(None, {i.name: got[i.name] if i.name in got else feed[i.name]
                                                 for i in self.sess.get_inputs()})))
            outs = [outs[n] if n in outs else got[n] for n in self.output_names]
        else:
            outs = self.sess.run(None, feed)
        took = time.perf_counter() - t
        self.runs += 1
        self.run_s += took
        self.first_s += first_s
        meta, chunks = [], []
        for name, arr in zip(self.output_names, outs):
            arr = np.ascontiguousarray(arr)
            b = arr.tobytes()
            meta.append({"name": name, "dtype": arr.dtype.str, "shape": list(arr.shape), "nbytes": len(b)})
            chunks.append(b)
        return {"outputs": meta, "ms": round(took * 1000, 1), "cpu_ms": round(first_s * 1000, 1)}, b"".join(chunks)

    def stats(self, req):
        return {"runs": self.runs, "run_s": round(self.run_s, 3), "cpu_s": round(self.first_s, 3),
                "private_mb": memory_mb(), "provider": self.provider}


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
    """The request pipe, for the reader thread only; standard input becomes NUL (as in the TTS worker: on Windows a
    DLL loading its C runtime can block on a pipe another thread is reading)."""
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
    log("DirectML worker started (Python %s, pid %d)" % (sys.version.split()[0], os.getpid()))
    requests = queue.Queue()
    threading.Thread(target=reader, args=(chan, requests), daemon=True).start()
    while True:
        item = requests.get()
        if item is None:
            return 0
        req, payload = item
        rid, cmd = req.get("id"), req.get("cmd")
        if cmd == "quit":
            chan.write({"id": rid, "ok": True})
            return 0
        try:
            if cmd == "run":
                head, data = w.run(req, payload)
                chan.write(dict(head, id=rid, ok=True), data)
            elif cmd in ("hello", "load", "stats"):
                chan.write(dict(getattr(w, cmd)(req), id=rid, ok=True))
            else:
                raise UserError("unknown command %r" % cmd)
        except Exception as e:
            user = isinstance(e, (UserError, ValueError))
            if not user:
                log("Error in %s: %s\n%s" % (cmd, e.__class__.__name__, "".join(traceback.format_tb(e.__traceback__))))
            chan.write({"id": rid, "ok": False, "error": str(e) or e.__class__.__name__,
                        "kind": "user" if user else "internal", "etype": e.__class__.__name__})


if __name__ == "__main__":
    sys.exit(main())
