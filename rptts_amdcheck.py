"""RPTTS session 39: the AMD testers' check. RPTTS.exe --amd-check [report.json] (Start menu > RPTTS > Check the AMD
graphics card; from the source code: .venv\\Scripts\\python.exe RTTS.py --amd-check).

It opens no main window and plays nothing. It finds the graphics card, then for each AMD build that is installed and
each of its models that is already downloaded (it never downloads anything) it loads the model, makes three short
fixed sentences and measures the load time, the time to the first audio, the speed (seconds of speech made per
second) and the card memory in use. Kokoro on the processor is measured too, as the yardstick.

The report (default: RPTTS's data folder, amd-check-<date>.json; the folder opens at the end) holds the card's model,
its driver version, the numbers, error messages and the helpers' log lines written during the check, with the home
folder and the Windows user name taken out. Nothing typed by the player is ever in it.
"""
import json
import os
import platform
import re
import subprocess
import sys
import threading
import time
import traceback

import numpy as np

import rptts_gpu

SENTENCES = ("Hello there, this is a short test of my graphics card.",
             "The quick brown fox jumps over the lazy dog.",
             "Does this voice sound clear and natural to you?")
WORKER_MODELS = ("chatterbox-turbo", "chatterbox-nano", "chatterbox", "qwen3-1.7b-int8", "qwen3-1.7b")


def scrub(text):
    """The home folder and the Windows user name out of a log line or an error."""
    home = os.path.expanduser("~")
    if home and home != "~":
        text = re.sub(re.escape(home), "~", text, flags=re.IGNORECASE)
    user = os.environ.get("USERNAME") or ""
    if len(user) >= 3:
        text = re.sub(r"\b%s\b" % re.escape(user), "<user>", text, flags=re.IGNORECASE)
    return text


class LogTail:
    """The lines a helper's log got while a step ran (only those: the log also holds other sessions' lines)."""

    def __init__(self, path):
        self.path = str(path)
        try:
            self.start = os.path.getsize(self.path)
        except OSError:
            self.start = 0

    def lines(self, most=60):
        try:
            with open(self.path, "rb") as f:
                f.seek(self.start)
                data = f.read().decode("utf-8", "replace")
        except OSError:
            return []
        return [scrub(x) for x in data.splitlines() if x.strip()][-most:]


class CardPeak:
    """The card memory in use (MB, Windows' counters) before a step and its peak while the step runs."""

    def __init__(self):
        self.card = None
        try:
            a = rptts_gpu.best_amd() or rptts_gpu.best()
            self.card = rptts_gpu.CardMemory(a) if a is not None else None
        except Exception:
            self.card = None
        self.base = self.peak = None
        self.stop = threading.Event()
        self.thread = None

    def used(self):
        try:
            return self.card.memory()[1] if self.card is not None else None
        except Exception:
            return None

    def __enter__(self):
        self.base = self.peak = self.used()
        self.stop.clear()

        def run():
            while not self.stop.wait(0.25):
                u = self.used()
                if u is not None and (self.peak is None or u > self.peak):
                    self.peak = u

        self.thread = threading.Thread(target=run, daemon=True)
        self.thread.start()
        return self

    def __exit__(self, *_exc):
        self.stop.set()
        self.thread.join(2)
        return False

    def result(self):
        return {"card_used_before_mb": self.base, "card_peak_mb": self.peak}


def audio_facts(audio, sr, seconds, first_s=None):
    a = np.asarray(audio, dtype=np.float32)
    out = {"audio_s": round(len(a) / float(sr), 2), "made_s": round(seconds, 3),
           "speed_x": round(len(a) / float(sr) / max(seconds, 1e-6), 2),
           "peak": round(float(np.max(np.abs(a))) if a.size else 0.0, 3), "finite": bool(np.isfinite(a).all())}
    if first_s is not None:
        out["first_audio_s"] = round(first_s, 3)
    out["ok"] = out["finite"] and out["peak"] > 0.01 and out["audio_s"] > 0.3
    return out


def run(R, report_path=None):
    """R: the RTTS module (its engines, catalog and AMD choice). Returns 0 when every step that ran worked."""
    t_start = time.time()
    path = report_path or str(R.DATA_DIR / time.strftime("amd-check-%Y%m%d-%H%M%S.json"))
    rep = {"kind": "rptts-amd-check", "version": R.CURRENT_VERSION, "frozen": R.FROZEN,
           "windows": platform.version(), "started": time.strftime("%Y-%m-%d %H:%M:%S"), "steps": {}}
    try:
        R.apply_amd_choice(True)              # as with the setting on (RPTTS_GPU_BACKEND still applies)
        card = R.AMD.get("card")
        rep["gpu"] = rptts_gpu.summary()
        rep["card"] = dict(card.as_dict(), **rptts_gpu.driver_info(card.name)) if card is not None else None
        rep["choice"] = {"use": R.AMD.get("use"), "rocm": R.AMD.get("rocm"), "why": R.AMD.get("why"),
                         "envs": dict(R.AMD.get("envs") or {}), "override": R.gpu_backend_override()}
        rep["installed"] = {k: R.amd_env_ready(k) for k in R.AMD_SETUP}
    except Exception as e:
        rep["error"] = R.error_text(e)
        card = None
    log = R.DATA_DIR / "tts-worker.log"

    def step(name, fn):
        tail = LogTail(log)
        t = time.perf_counter()
        print("[amd-check] %s ..." % name, flush=True)
        try:
            with CardPeak() as peak:
                got = fn()
            if got is None:
                return
            got.update(peak.result())
            got.setdefault("ok", True)
        except Exception as e:
            got = {"ok": False, "error": R.error_text(e),
                   "where": scrub("".join(traceback.format_exception_only(type(e), e)).strip())[:400]}
            R.log_error(traceback.format_exc())
        got["seconds"] = round(time.perf_counter() - t, 2)
        lines = tail.lines()
        if lines:
            got["log"] = lines
        rep["steps"][name] = got
        print("[amd-check] %s: %s" % (name, "ok" if got.get("ok") else "skipped (%s)" % got["skipped"]
                                      if got.get("skipped") else got.get("error", "failed")), flush=True)

    made = {}

    def kokoro(entry, gpu):
        paths = [R.MODEL_DIR / r.name for r in entry["files"]]
        if not R.files_ready(entry["files"]):
            return None
        t = time.perf_counter()
        eng = R.KokoroEngine(paths[1], paths[0], gpu=gpu)
        out = {"load_s": round(time.perf_counter() - t, 2), "runs_on": "directml" if eng.dml is not None else "cpu"}
        if gpu is not None and eng.dml is None:
            out.update(ok=False, error=eng.gpu_note)
        if eng.dml is not None:
            out["provider"] = eng.dml.provider
            out["dml_load_s"] = eng.dml.info.get("load_seconds")
        try:
            out["sentences"] = []
            for text in SENTENCES:
                t = time.perf_counter()
                audio, sr = eng.speak(text, R.DEFAULT_VOICE, 1.0)
                out["sentences"].append(audio_facts(audio, sr, time.perf_counter() - t))
                made.setdefault("audio", (audio, sr))
            if eng.dml is None and gpu is not None:
                out["ok"] = False
            else:
                out["ok"] = out.get("ok", True) and all(s["ok"] for s in out["sentences"])
        finally:
            eng.close()
        return out

    def worker(entry):
        engine = entry["engine"]
        key = R.rptts_models.AMD_FOR[engine]
        if not R.amd_env_ready(key):
            return {"ok": None, "skipped": "%s isn't installed" % key}
        if R.rtts_tts.ENV_CHOICE.get(engine) != key:
            return {"ok": None, "skipped": "the AMD choice doesn't run %s on the card (%s)" % (engine, R.AMD["why"])}
        voice = next((v for v, _l in R.catalog_voices(entry, "en")), None) or entry["voices"][0][0]
        if not R.files_ready(R.entry_files(entry, voice)):
            return None
        t = time.perf_counter()
        eng = R.WorkerEngine(entry, lambda _t: None, lambda: False, voice)
        info = getattr(eng, "info", {}) or {}
        out = {"load_s": round(time.perf_counter() - t, 2),
               "info": {k: info.get(k) for k in ("device", "backend", "build", "arch", "arch_built", "hip", "gpu_index",
                                                 "gpu_count", "weights", "int8_path", "load_seconds", "warmup_seconds",
                                                 "vram_allocated_mb", "vram_reserved_mb", "vram_peak_mb",
                                                 "decoder_graphs") if k in info}}
        try:
            out["sentences"] = []
            for text in SENTENCES:
                t = time.perf_counter()
                first, pieces = None, []
                for piece in eng.stream(text, voice, 1.0):
                    if first is None:
                        first = time.perf_counter() - t
                    pieces.append(np.asarray(piece, dtype=np.float32))
                audio = np.concatenate(pieces) if pieces else np.zeros(0, np.float32)
                out["sentences"].append(audio_facts(audio, eng.RATE, time.perf_counter() - t, first))
            out["ok"] = all(s["ok"] for s in out["sentences"])
        finally:
            eng.close()
        return out

    def character():
        if not R.amd_env_ready("rvc-amd"):
            return {"ok": None, "skipped": "rvc-amd isn't installed"}
        ch = R.CharacterVoice(R.APP_DIR, R.MODEL_DIR, R.DATA_DIR, job_fn=R.end_with_rtts)
        ch.use_environment("rvc-amd", R.rocm_env())
        problem = ch.setup_problem()
        if problem:
            return {"ok": False, "error": problem}
        try:
            voices = ch.library.voices()
            t = time.perf_counter()
            if not voices or "audio" not in made:
                ch._ensure_worker("auto")         # the base models on the card, no voice to convert with
                return {"init_s": round(time.perf_counter() - t, 2), "device": ch.device_text,
                        "note": "no character voice imported: only the start was checked"}
            info = ch.activate(voices[0]["id"], "auto")
            out = {"load_s": round(time.perf_counter() - t, 2), "device": info.get("device_text")}
            audio, sr = made["audio"]
            runs = []
            for _ in range(3):
                t = time.perf_counter()
                conv, csr = ch.convert(audio, sr, voices[0]["id"], index_rate=0.75)
                runs.append(audio_facts(conv, csr, time.perf_counter() - t))
            out["conversions"] = runs
            out["ok"] = all(r["ok"] for r in runs) and "CPU" not in str(out["device"])
            return out
        finally:
            ch.close()

    best = R.CATALOG_BY_ID["kokoro-best"]
    fast = R.CATALOG_BY_ID["kokoro-fast"]
    base = best if R.files_ready(best["files"]) else fast
    step("kokoro_cpu", lambda: kokoro(base, None))
    gpu = R.kokoro_gpu()
    if gpu is not None:
        for entry in (fast, best):
            step("kokoro_directml_" + entry["id"].split("-")[1], lambda e=entry: kokoro(e, gpu))
    else:
        rep["steps"]["kokoro_directml"] = {"ok": None, "skipped": "kokoro-amd isn't installed or no card to use"}
    for mid in WORKER_MODELS:
        step(mid, lambda e=R.CATALOG_BY_ID[mid]: worker(e))
    step("character_voice", character)

    ran = [s for s in rep["steps"].values() if s.get("ok") is not None]
    rep["ok"] = bool(ran) and all(s["ok"] for s in ran)
    rep["minutes"] = round((time.time() - t_start) / 60.0, 1)
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(rep, f, indent=1)
    good = sum(1 for s in ran if s["ok"])
    text = ("The AMD check is done: %d of %d steps worked.\n\nThe report is in the folder that opens now. Please send "
            "it with your feedback (it holds your graphics card's model and driver version, the measurements and "
            "error messages; nothing you typed)." % (good, len(ran)))
    print(text.replace("\n\n", " "), path, flush=True)
    if R.FROZEN:
        try:
            subprocess.Popen(["explorer", "/select,", path])
            R.messagebox.showinfo("RPTTS AMD check", text)
        except Exception:
            pass
    return 0 if rep["ok"] else 1
