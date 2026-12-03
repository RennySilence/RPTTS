"""Make the vocal sounds Qwen3-TTS can't: laughs, sighs, coughs ... recorded once with Chatterbox Turbo (RTTS Custom).

    .venv-chatterbox\\Scripts\\python.exe -I tts_worker\\make_vocal_fx.py [--voices vivian,serena,ono-anna,ryan,default]

Qwen3-TTS has no sound tags: a [laugh] only became a style instruction (measured 2026-11-30: amused speech, not a
laugh; [sigh] / [cough] no event at all), and short sound-only lines could make it babble. Chatterbox Turbo makes
these sounds natively (all 9 measured clear). This asks Turbo for each sound alone, in the Chatterbox voice made
from the matching Qwen speaker (tts_worker\\make_voice.py: vivian, serena, ono-anna, ryan; "default" = the built-in
female voice), keeps the takes that came out as one clean sound, and writes them to
models\\vocal-fx\\<voice>\\<sound>-<n>.wav (24 kHz). The Qwen worker then plays one where the tag is, between the
spoken parts. Through a character voice (RVC) the sound takes the character's voice like the speech does.
"""
import argparse
import json
import os
import sys
import time
import wave

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

SOUNDS = ["laugh", "chuckle", "sigh", "cough", "gasp", "groan", "sniff", "clear throat", "shush"]
LEVEL_DB = -28.0          # mean level of the active 10 ms frames (the Qwen worker matches it to the speech)
# Other lengths of a sound (--lengths): (sound, length) -> (what Turbo is asked for, shortest and longest sound in
# seconds, longest silence allowed inside it). Each take is ONE performance Turbo made at that length (a repeated tag
# makes Turbo carry the sound on: benchmarks/checks/vocal_lengths.py measured which prompts give which lengths and
# still sound like the sound, not words); nothing is looped or stretched. Kept: the takes in the window that score
# most like a vocal sound (NonVerbal), up to --takes.
#
# Measured 2026-12-01 (vocal_lengths.py, Turbo's built-in voice, 6 seeds each; median sound length): [laugh] 0.57 s,
# x3 1.81 s, x8 2.59 s (up to 3.8); [cough] 0.43, x3 1.15, x5 2.24; [chuckle] x3 1.16; [groan] x3 1.44; every take
# scored as a vocal sound. Turbo can't laugh for 4+ s, so the laughing fit is Qwen3-TTS's own laugh (QWEN_FIT): in
# the same test it laughed 3.5-6.6 s (median ~5.3 s) in all four voices tried, every take scoring as a sound.
LENGTHS = {
    ("laugh", "short"): ("[laugh]", 0.25, 0.6, 0.2),
    ("laugh", "long"): (" ".join(["[laugh]"] * 8), 1.8, 4.5, 0.5),
    ("chuckle", "short"): ("[chuckle]", 0.2, 0.42, 0.2),
    ("chuckle", "long"): ("[chuckle] [chuckle] [chuckle]", 1.0, 2.6, 0.5),
    ("sigh", "short"): ("[sigh]", 0.2, 0.5, 0.2),
    ("sigh", "long"): ("[sigh] [sigh] [sigh] [sigh] [sigh]", 0.9, 3.2, 0.5),
    ("cough", "short"): ("[cough]", 0.2, 0.42, 0.2),
    ("cough", "long"): ("[cough] [cough] [cough]", 0.9, 2.2, 0.45),
    ("cough", "fit"): (" ".join(["[cough]"] * 8), 1.8, 5.5, 0.6),
    ("groan", "long"): ("[groan] [groan] [groan]", 0.9, 2.6, 0.55),
}
# The laughing fit ([laugh:uncontrolled] = [laugh:fit]): Qwen3-TTS 1.7B laughing in the folder's own speaker (the
# Chatterbox voices in these folders were made from those Qwen speakers; "default" = the voice imported from Turbo's
# built-in one, models/qwen3-voices/turbo). (text, style instruction, shortest / longest, longest silence inside)
QWEN_FIT = ("Ahahaha, hahaha, ahahahaha!", "Bursting into uncontrollable laughter.", 3.5, 8.0, 0.7)
QWEN_SPEAKER = {"vivian": "vivian", "serena": "serena", "ono-anna": "ono_anna", "ryan": "ryan", "default": "turbo"}
QUIET_FLOOR_DB = -62.0    # length takes: a soft, breathy sound (a long sigh) still counts as sound down to here


class NonVerbal:
    """How much a take sounds like a vocal sound rather than words. Chatterbox's S3 speech tokenizer (trained for
    speech recognition) turns 40 ms frames into tokens; a token model of vocal sounds (the normal takes already in
    models\\vocal-fx: Turbo's lone [laugh], [cough] ... tags, all sounds) against one of plain speech (the voices'
    reference passages) gives the mean log-likelihood ratio per sounding token: > 0 more like the vocal sounds.
    (benchmarks/checks/vocal_lengths.py checks it: leave-one-out AUC between the two kinds.)"""

    def __init__(self, models):
        import glob
        import torch
        from safetensors import safe_open
        from chatterbox.models.s3tokenizer import S3Tokenizer
        self.torch = torch
        self.tok = S3Tokenizer("speech_tokenizer_v2_25hz")
        with safe_open(os.path.join(models, "chatterbox-common", "s3gen_meanflow.safetensors"), "pt") as f:
            self.tok.load_state_dict({k[len("tokenizer."):]: f.get_tensor(k) for k in f.keys()
                                      if k.startswith("tokenizer.")}, strict=False)
        self.tok.eval()                     # on the processor: the worker has the graphics card
        fx = []
        for path in glob.glob(os.path.join(models, "vocal-fx", "*", "fx.json")):
            sounds = json.load(open(path, encoding="utf-8"))["sounds"]
            fx += [os.path.join(os.path.dirname(path), n) for k, names in sounds.items() if ":" not in k
                   for n in names]
        speech = glob.glob(os.path.join(models, "chatterbox-voices", "*.wav")) + \
            glob.glob(os.path.join(models, "qwen3-voices", "*.wav"))
        if len(fx) < 20 or not speech:
            raise RuntimeError("not enough reference takes for the vocal-sound check")
        nv = [self.tokens(*read(p)) for p in fx]
        sp = []
        for p in speech:
            s = self.tokens(*read(p))
            sp += [s[i:i + 50] for i in range(0, max(1, len(s) - 25), 50)]
        self.lnv, self.lsp = unigram(nv), unigram(sp)

    def tokens(self, x, sr):
        import librosa
        x16 = librosa.resample(np.asarray(x, np.float32), orig_sr=sr, target_sr=16000) if sr != 16000 else x
        with self.torch.inference_mode():
            t, n = self.tok([self.torch.from_numpy(np.ascontiguousarray(x16, np.float32))])
        toks = t[0, :int(n[0])].numpy()
        db = frames_db(x16, 16000, ms=40)[:toks.size]
        keep = db > max(-55.0, (db.max() if db.size else 0) - 40)
        return toks[:db.size][keep]

    def __call__(self, x, sr=24000):
        s = self.tokens(x, sr)
        return float(np.mean(self.lnv[s] - self.lsp[s])) if s.size else -9.0


def unigram(seqs, vocab=6561, alpha=0.5):
    c = np.full(vocab, alpha)
    for s in seqs:
        np.add.at(c, np.asarray(s, int), 1)
    return np.log(c / c.sum())


def read(path):
    with wave.open(path) as w:
        return np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float32) / 32768.0, w.getframerate()


def frames_db(x, sr=24000, ms=10):
    n = sr * ms // 1000
    k = len(x) // n
    if k == 0:
        return np.zeros(0)
    rms = np.sqrt(np.mean(x[:k * n].reshape(k, n).astype(np.float64) ** 2, axis=1))
    return 20 * np.log10(np.maximum(rms, 1e-7))


def longest_gap(y, sr=24000, floor_db=-50.0):
    """The longest quiet stretch (10 ms frames 45 dB under the loudest) inside a trimmed take, in seconds."""
    db = frames_db(y, sr)
    quiet = db <= max(floor_db, db.max() - 45) if db.size else np.zeros(0, bool)
    gap = best = 0
    for q in quiet:
        gap = gap + 1 if q else 0
        best = max(best, gap)
    return best / 100.0


def clean(x, sr=24000, lo=0.25, hi=2.6, max_gap=None, floor_db=-46.0):
    """Trim the silence around the sound (floor_db, 20 ms kept), fade the edges, set its level. None if it isn't
    one plausible sound (too short / too long / nearly silent / a silence longer than max_gap inside)."""
    db = frames_db(x, sr)
    if not db.size:
        return None
    loud = np.flatnonzero(db > max(floor_db, db.max() - 45))
    if loud.size < 15:                                    # under 0.15 s of sound
        return None
    a = max(0, (loud[0] - 2) * sr // 100)
    b = min(len(x), (loud[-1] + 3) * sr // 100)
    y = x[a:b].astype(np.float32).copy()
    if not lo <= len(y) / sr <= hi:
        return None
    if max_gap is not None and longest_gap(y, sr, floor_db - 4.0) > max_gap:
        return None
    act = frames_db(y, sr)
    act = act[act > act.max() - 40]
    y *= 10 ** ((LEVEL_DB - float(np.mean(act))) / 20.0)
    peak = float(np.abs(y).max())
    if peak > 0.95:
        y *= 0.95 / peak
    for n, out in ((sr // 200, False), (sr // 50, True)):
        n = min(n, len(y) // 4)
        ramp = 0.5 - 0.5 * np.cos(np.pi * (np.arange(n) + 0.5) / n)
        if out:
            y[len(y) - n:] *= ramp[::-1]
        else:
            y[:n] *= ramp
    return y


def write_take(path, y):
    with wave.open(path, "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(24000)
        f.writeframes((np.clip(y, -1, 1) * 32767).astype("<i2").tobytes())


def make_lengths(w, voice, folder, a, judge):
    """The other lengths of the sounds (LENGTHS) for one voice, added to its fx.json next to the normal takes."""
    meta_path = os.path.join(folder, "fx.json")
    meta = json.load(open(meta_path, encoding="utf-8"))
    meta.setdefault("lengths", {})
    wanted = [k for k in LENGTHS if not a.only or k[0] in a.only.split(",")]
    for li, (sound, length) in enumerate(wanted):
        prompt, lo, hi, gap = LENGTHS[(sound, length)]
        cands = []
        for k in range(a.tries):
            pieces = []
            for head, data in w.stream({"text": prompt, "voice": voice, "budget_s": hi + 6.0,
                                        "options": {"seed": 7700 + 100 * li + k}}, lambda: False):
                if head.get("more"):
                    pieces.append(np.frombuffer(data, dtype=np.float32).copy())
            y = clean(np.concatenate(pieces), lo=lo, hi=hi, max_gap=gap, floor_db=QUIET_FLOOR_DB) if pieces else None
            if y is not None:
                cands.append((judge(y), y))
        keep_takes(folder, meta, voice, sound, length, cands, a, {"engine": "chatterbox-turbo", "prompt": prompt,
                                                                  "window_s": [lo, hi], "made": a.tries})
        with open(meta_path, "w", encoding="utf-8") as f:
            json.dump(meta, f, indent=1)


def keep_takes(folder, meta, voice, sound, length, cands, a, info):
    """Keep the best-scoring candidates [(score, audio)] as <sound>_<length>-<n>.wav and list them in fx.json."""
    key = "%s:%s" % (sound, length)
    good = sorted([c for c in cands if c[0] > a.min_score], key=lambda c: -c[0])[:a.takes]
    for old in meta["sounds"].get(key, []):                # a rerun replaces this length's takes
        try:
            os.remove(os.path.join(folder, old))
        except OSError:
            pass
    names = []
    for n, (_s, y) in enumerate(good):
        name = "%s_%s-%d.wav" % (sound.replace(" ", "_"), length, n)
        write_take(os.path.join(folder, name), y)
        names.append(name)
    if names:
        meta["sounds"][key] = names
    else:
        meta["sounds"].pop(key, None)
    meta.setdefault("lengths", {})[key] = dict(info, in_window=len(cands), kept=len(names),
                                               scores=[round(s, 2) for s, _y in good],
                                               seconds=[round(len(y) / 24000.0, 2) for _s, y in good])
    print("  %s %-14s kept %d of %d in the window (%s)" % (
        voice, key, len(names), len(cands),
        ", ".join("%.2f s / %+.1f" % (len(y) / 24000.0, s) for s, y in good) or "none"), flush=True)


def make_qwen_fits(a, judge, voices):
    """The laughing fit (QWEN_FIT) from Qwen3-TTS 1.7B in each folder's speaker, after Turbo has left the card."""
    import rtts_tts
    text, style, lo, hi, gap = QWEN_FIT
    out_root = os.path.join(a.models, "vocal-fx")
    w = rtts_tts.TTSWorker(ROOT, "qwen3", os.path.join(out_root, "tts-worker.log"))
    try:
        info = rtts_tts.load_engine(w, "1.7b", os.path.join(a.models, "qwen3-tts-1.7b"), "auto", 0,
                                    {"tokenizer_dir": os.path.join(a.models, "qwen3-tts-tokenizer")})
        have = {v[0].split("/")[-1] for v in info["voices"]}
        for voice in voices:
            folder = os.path.join(out_root, voice)
            speaker = QWEN_SPEAKER.get(voice)
            if not os.path.exists(os.path.join(folder, "fx.json")) or speaker not in have:
                print("skip %s: no fx folder or no Qwen speaker %s" % (voice, speaker))
                continue
            meta = json.load(open(os.path.join(folder, "fx.json"), encoding="utf-8"))
            cands = []
            for k in range(a.tries):
                pieces = []
                for head, data in w.stream({"text": text, "voice": "en/" + speaker, "budget_s": hi + 2.0,
                                            "options": {"seed": 9100 + k, "instruct": style, "vocal_fx": False}},
                                           lambda: False):
                    if head.get("more"):
                        pieces.append(np.frombuffer(data, dtype=np.float32).copy())
                y = clean(np.concatenate(pieces), lo=lo, hi=hi, max_gap=gap, floor_db=QUIET_FLOOR_DB) \
                    if pieces else None
                if y is not None:
                    cands.append((judge(y), y))
            keep_takes(folder, meta, voice, "laugh", "fit", cands, a,
                       {"engine": "qwen3-tts-1.7b", "speaker": speaker, "prompt": text, "instruct": style,
                        "window_s": [lo, hi], "made": a.tries})
            with open(os.path.join(folder, "fx.json"), "w", encoding="utf-8") as f:
                json.dump(meta, f, indent=1)
    finally:
        w.stop()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--voices", default="vivian,serena,ono-anna,ryan,default")
    ap.add_argument("--takes", type=int, default=3, help="kept per sound")
    ap.add_argument("--tries", type=int, default=6, help="made per sound")
    ap.add_argument("--lengths", action="store_true", help="make the short / long / fit takes (LENGTHS) and add "
                                                           "them to each voice's fx.json (normal takes untouched)")
    ap.add_argument("--only", default="", help="with --lengths: only these sounds (comma-separated)")
    ap.add_argument("--min-score", type=float, default=0.0, help="with --lengths: the lowest vocal-sound score kept")
    ap.add_argument("--no-qwen", action="store_true", help="with --lengths: skip the Qwen-made laughing fits")
    ap.add_argument("--models", default=os.path.join(ROOT, "models"))
    a = ap.parse_args()
    import rtts_tts
    out_root = os.path.join(a.models, "vocal-fx")
    os.makedirs(out_root, exist_ok=True)
    judge = NonVerbal(a.models) if a.lengths else None
    w = rtts_tts.TTSWorker(ROOT, "chatterbox", os.path.join(out_root, "tts-worker.log"))
    info = rtts_tts.load_engine(w, "turbo", os.path.join(a.models, "chatterbox-turbo"), "auto", 0,
                                {"common_dir": os.path.join(a.models, "chatterbox-common")})
    have = {v[0] for v in info["voices"]}
    t0 = time.perf_counter()
    try:
        for voice in a.voices.split(","):
            if voice not in have:
                print("skip %s: no such Chatterbox voice (make it with make_voice.py)" % voice)
                continue
            folder = os.path.join(out_root, voice)
            if a.lengths:
                if not os.path.exists(os.path.join(folder, "fx.json")):
                    print("skip %s: make its normal takes first" % voice)
                    continue
                make_lengths(w, voice, folder, a, judge)
                continue
            os.makedirs(folder, exist_ok=True)
            meta = {"voice": voice, "level_db": LEVEL_DB, "made": time.strftime("%Y-%m-%d %H:%M:%S"), "sounds": {}}
            for si, sound in enumerate(SOUNDS):
                cands = []
                for k in range(a.tries):
                    pieces = []
                    for head, data in w.stream({"text": "[%s]" % sound, "voice": voice,
                                                "options": {"seed": 4400 + 100 * si + k}}, lambda: False):
                        if head.get("more"):
                            pieces.append(np.frombuffer(data, dtype=np.float32).copy())
                    y = clean(np.concatenate(pieces)) if pieces else None
                    if y is not None:
                        cands.append(y)
                if not cands:
                    print("  %s %s: no usable take" % (voice, sound))
                    continue
                med = np.median([len(c) for c in cands])
                keep = sorted(cands, key=lambda c: abs(len(c) - med))[:a.takes]
                names = []
                for n, y in enumerate(keep):
                    name = "%s-%d.wav" % (sound.replace(" ", "_"), n)
                    with wave.open(os.path.join(folder, name), "wb") as f:
                        f.setnchannels(1)
                        f.setsampwidth(2)
                        f.setframerate(24000)
                        f.writeframes((np.clip(y, -1, 1) * 32767).astype("<i2").tobytes())
                    names.append(name)
                meta["sounds"][sound] = names
                print("  %s %-12s kept %d of %d (%.2f-%.2f s)" % (voice, sound, len(keep), len(cands),
                                                                 min(len(c) for c in keep) / 24000.0,
                                                                 max(len(c) for c in keep) / 24000.0), flush=True)
            with open(os.path.join(folder, "fx.json"), "w", encoding="utf-8") as f:
                json.dump(meta, f, indent=1)
    finally:
        w.stop()
    if a.lengths and not a.no_qwen and (not a.only or "laugh" in a.only.split(",")):
        make_qwen_fits(a, judge, [v for v in a.voices.split(",") if v in have])
    print("done in %.0f s: %s" % (time.perf_counter() - t0, out_root))


if __name__ == "__main__":
    main()
