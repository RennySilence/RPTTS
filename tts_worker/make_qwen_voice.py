"""Make a Qwen3-TTS voice from reference recordings (RTTS Custom).

    .venv-qwen3tts\\Scripts\\python.exe -I tts_worker\\make_qwen_voice.py --id turbo ^
        --label "Turbo (from Chatterbox, female)" --gender female --fx default ref1.wav ref2.wav ...

Writes models\\qwen3-voices\\<id>.json (label, source, measures) with <id>.1b7.npy (and <id>.0b6.npy when the 0.6B
encoder is there): the speaker embedding ("x-vector") that Qwen3-TTS's Base models compute from a recording, and a
copy of the (silence-shortened) reference as <id>.wav. The Qwen3-TTS worker adds every voice there to the built-in
nine: it writes the embedding into an unused row of the codec embedding table and registers it as a speaker, so the
CustomVoice model speaks with it exactly as with a built-in speaker (same prompt slot, streaming, CUDA graphs, style
instructions, int8 weights unchanged). Made once; the worker only reads the 8 KB file.

Only the Base model's speaker encoder (ECAPA-TDNN, 12 M weights) is needed, not the Base model: fetch it with
    python -I benchmarks\\checks\\fetch_models.py models qwen3-speaker-encoder-1.7b
(22.9 MB of the 3.86 GB checkpoint). It runs here on the processor in float32 (a few seconds); no TTS model loads.

Why it works (measured 2026-12-01): the embedding of each built-in speaker's own speech, made with this encoder, is
closest to that speaker's row in CustomVoice's table (Serena / Vivian / Ono Anna cosine 0.96): CustomVoice's speakers
are embeddings in this encoder's space. Same processing as Qwen's extract_speaker_embedding: 24 kHz, 128-band log mel
(n_fft 1024, hop 256, 0-12 kHz). Pauses longer than 0.25 s are shortened to 0.25 s first (the pooling then sees
speech, not room tone). Use clean speech from one speaker (another TTS voice works); 30-90 s is plenty.
Only make voices from recordings you have the right to use.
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
os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
SR = 24000
SIZES = {"1b7": "1.7b", "0b6": "0.6b"}          # file tag -> speaker encoder folder


def read_wav(path):
    import librosa
    y, sr = librosa.load(path, sr=SR, mono=True)
    return y.astype(np.float32)


def shorten_pauses(x, keep=0.25, level_db=-45.0):
    """The speech with every quiet stretch (10 ms frames under level_db below the loudest frame) longer than `keep`
    seconds cut down to `keep` (half before, half after), and the quiet ends trimmed to keep / 2."""
    n = SR // 100
    k = len(x) // n
    if k == 0:
        return x
    rms = np.sqrt(np.mean(x[:k * n].reshape(k, n).astype(np.float64) ** 2, axis=1))
    db = 20 * np.log10(np.maximum(rms, 1e-9))
    loud = db > db.max() + level_db
    if not loud.any():
        return x
    keep_f = max(1, int(keep * 100))
    out, i = [], 0
    while i < k:
        j = i
        while j < k and loud[j] == loud[i]:
            j += 1
        if loud[i]:
            out.append(x[i * n:j * n])
        else:
            edge = i == 0 or j == k
            m = keep_f // 2 if edge else keep_f
            if j - i <= m:
                out.append(x[i * n:j * n])
            elif edge:
                out.append(x[(j - m) * n:j * n] if i == 0 else x[i * n:(i + m) * n])
            else:
                h = m // 2
                out.append(np.concatenate([x[i * n:(i + h) * n], x[(j - (m - h)) * n:j * n]]))
        i = j
    return np.concatenate(out).astype(np.float32)


class SpeakerEncoder:
    """Qwen3-TTS Base's speaker encoder alone (models\\qwen3-tts-speaker-encoder\\<size>), float32 on the processor."""

    def __init__(self, folder):
        import torch
        from safetensors.torch import load_file
        from qwen_tts.core.models.configuration_qwen3_tts import Qwen3TTSSpeakerEncoderConfig
        from qwen_tts.core.models.modeling_qwen3_tts import Qwen3TTSSpeakerEncoder, mel_spectrogram
        self.torch, self.mel = torch, mel_spectrogram
        meta = json.load(open(os.path.join(folder, "config.json")))
        self.config = meta["speaker_encoder_config"]
        self.source = meta.get("source", {})
        self.net = Qwen3TTSSpeakerEncoder(Qwen3TTSSpeakerEncoderConfig(**self.config))
        state = {k: v.float() for k, v in load_file(os.path.join(folder, "model.safetensors")).items()}
        self.net.load_state_dict(state, strict=True)
        self.net.eval()

    def __call__(self, x):
        torch = self.torch
        mels = self.mel(torch.from_numpy(np.ascontiguousarray(x, np.float32)).unsqueeze(0), n_fft=1024, num_mels=128,
                        sampling_rate=SR, hop_size=256, win_size=1024, fmin=0, fmax=12000).transpose(1, 2)
        with torch.inference_mode():
            return self.net(mels)[0].float().numpy()


def cosine(a, b):
    return float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-12))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("wavs", nargs="+")
    ap.add_argument("--id", required=True, help="voice id: lower-case letters, digits and _")
    ap.add_argument("--label", default="")
    ap.add_argument("--gender", default="", choices=["", "female", "male"])
    ap.add_argument("--fx", default="", help="models\\vocal-fx folder for its [laugh] / [sigh] ... recordings")
    ap.add_argument("--source", default="", help="where the recordings came from (kept in the .json)")
    ap.add_argument("--models", default=os.path.join(ROOT, "models"))
    a = ap.parse_args()
    if not a.id or not all(c.islower() or c.isdigit() or c == "_" for c in a.id):
        sys.exit("--id: lower-case letters, digits and _ only")
    t0 = time.perf_counter()
    clips = [shorten_pauses(read_wav(p)) for p in a.wavs]
    ref = np.concatenate(clips)
    if ref.size < 5 * SR:
        sys.exit("Only %.1f s of speech; use at least 5 s (30-90 s recommended)." % (ref.size / SR))
    out_dir = os.path.join(a.models, "qwen3-voices")
    os.makedirs(out_dir, exist_ok=True)
    meta = {"id": a.id, "label": a.label or a.id, "gender": a.gender, "fx": a.fx, "source": a.source,
            "made": time.strftime("%Y-%m-%d %H:%M:%S"), "reference_s": round(ref.size / SR, 1),
            "files": [os.path.basename(p) for p in a.wavs], "embeddings": {}}
    for tag, folder in SIZES.items():
        enc_dir = os.path.join(a.models, "qwen3-tts-speaker-encoder", folder)
        if not os.path.isfile(os.path.join(enc_dir, "model.safetensors")):
            continue
        enc = SpeakerEncoder(enc_dir)
        vec = enc(ref)
        per_clip = [enc(c) for c in clips if c.size >= 3 * SR]
        np.save(os.path.join(out_dir, "%s.%s.npy" % (a.id, tag)), vec.astype(np.float32), allow_pickle=False)
        meta["embeddings"][tag] = {
            "file": "%s.%s.npy" % (a.id, tag), "dim": int(vec.size), "norm": round(float(np.linalg.norm(vec)), 3),
            # how consistent the recordings are: each clip's own embedding against the one made from all of them
            "clip_cosine_min": round(min(cosine(v, vec) for v in per_clip), 4) if per_clip else None,
            "encoder": enc.source}
        print("%s: %d values, norm %.2f, clips vs all: cosine >= %s" % (
            tag, vec.size, np.linalg.norm(vec), meta["embeddings"][tag]["clip_cosine_min"]), flush=True)
    if not meta["embeddings"]:
        sys.exit("No speaker encoder in %s: run  python -I benchmarks\\checks\\fetch_models.py models "
                 "qwen3-speaker-encoder-1.7b" % os.path.join(a.models, "qwen3-tts-speaker-encoder"))
    pcm = (np.clip(ref, -1, 1) * 32767).astype("<i2")
    with wave.open(os.path.join(out_dir, a.id + ".wav"), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())
    with open(os.path.join(out_dir, a.id + ".json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=1)
    print("Made %s (%s) from %.1f s of speech in %.1f s -> %s" % (a.id, meta["label"], ref.size / SR,
                                                                 time.perf_counter() - t0, out_dir))


if __name__ == "__main__":
    main()
