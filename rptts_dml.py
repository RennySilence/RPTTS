"""RPTTS session 39 (experimental AMD): Kokoro on the graphics card through DirectML, the app side.

kokoro-onnx runs its model through an onnxruntime InferenceSession. DirectML's build of onnxruntime
(onnxruntime-directml, last released as 1.24) can't share a process with RPTTS's own onnxruntime 1.32, so it runs in
ort_worker/worker.py with its own environment (.venv-directml), and DmlSession stands in for the session: kokoro-onnx
keeps reading the text into phonemes, picking the voice and splitting long messages in RPTTS, and only the model's
inputs (token numbers, the voice's style vector, the speed) go to the worker. No PyTorch, nothing heavy imported here.

If the worker can't start or a run fails, RTTS.KokoroEngine goes back to its processor session (and says so in the
status bar); nothing here decides that.
"""
from pathlib import Path

import numpy as np

import rtts_tts

ENGINE_KEY = "kokoro-amd"            # rtts_tts.ENVIRONMENTS: .venv-directml
LOAD_TIMEOUT = 180                    # DirectML compiles the model's operators on the first load (a cold disk too)
RUN_TIMEOUT = 60


class DmlFailed(RuntimeError):
    """A run in the DirectML worker failed (the worker stopped, a driver error): RTTS.KokoroEngine goes back to the
    processor. Errors from kokoro-onnx itself (an unknown voice ...) are never this."""


class _Arg:
    """What InferenceSession.get_inputs() / get_outputs() give: name, type ("tensor(int64)"), shape."""

    def __init__(self, name, type_="", shape=()):
        self.name, self.type, self.shape = name, type_, list(shape)


class _Meta:
    def __init__(self, custom):
        self.custom_metadata_map = dict(custom or {})


class DmlSession:
    """An onnxruntime InferenceSession look-alike whose model runs in the DirectML worker (only what kokoro-onnx uses:
    get_inputs, get_outputs, get_modelmeta, run, _model_path). close() ends the worker."""

    def __init__(self, app_dir, model_path, log_path, job_fn=None, device_id=0, cancelled=None):
        self._model_path = str(model_path)
        self.worker = rtts_tts.TTSWorker(app_dir, ENGINE_KEY, log_path, job_fn=job_fn)
        self.worker.script = Path(app_dir) / "ort_worker" / "worker.py"
        problem = self.worker.setup_problem()
        if problem:
            raise rtts_tts.TTSError(problem, kind="setup")
        self.hello = self.worker.start()
        try:
            self.info, _ = self.worker.request({"cmd": "load", "model": self._model_path, "device_id": int(device_id)},
                                               timeout=LOAD_TIMEOUT, cancelled=cancelled)
        except BaseException:
            self.worker.stop()
            raise
        self.provider = self.info.get("provider") or ""
        self.runs, self.run_ms = 0, 0.0

    def get_inputs(self):
        return [_Arg(n, t, s) for n, t, s in self.info.get("inputs") or []]

    def get_outputs(self):
        return [_Arg(n) for n in self.info.get("outputs") or []]

    def get_modelmeta(self):
        return _Meta(self.info.get("metadata"))

    def get_providers(self):
        return list(self.info.get("providers") or [])

    def run(self, output_names, input_feed, run_options=None):
        specs, chunks = [], []
        for name, value in input_feed.items():
            a = np.ascontiguousarray(value)
            b = a.tobytes()
            specs.append({"name": name, "dtype": a.dtype.str, "shape": list(a.shape), "nbytes": len(b)})
            chunks.append(b)
        try:
            if not self.worker.alive():
                raise rtts_tts.TTSError("The DirectML worker isn't running.")
            reply, data = self.worker.request({"cmd": "run", "inputs": specs}, b"".join(chunks), timeout=RUN_TIMEOUT)
            outs, pos = {}, 0
            for m in reply.get("outputs") or []:
                n = int(m["nbytes"])
                outs[m["name"]] = np.frombuffer(data[pos:pos + n],
                                                dtype=np.dtype(m["dtype"])).reshape(m["shape"]).copy()
                pos += n
            names = list(output_names) if output_names else [o.name for o in self.get_outputs()]
            got = [outs[n] for n in names]
        except Exception as e:
            raise DmlFailed("%s: %s" % (e.__class__.__name__, e)) from e
        self.runs += 1
        self.run_ms += float(reply.get("ms") or 0)
        return got

    def alive(self):
        return self.worker.alive()

    def close(self):
        try:
            self.worker.stop()
        except Exception:
            pass
