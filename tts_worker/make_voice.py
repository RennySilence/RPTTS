"""Make a voice for Chatterbox Turbo / Nano from a reference recording (RTTS Custom).

    .venv-chatterbox\\Scripts\\python.exe -I tts_worker\\make_voice.py --wav ref.wav --id serena ^
        --label "Serena (from Qwen3-TTS)"

Writes models\\chatterbox-voices\\<id>.pt (the voice's conditioning, ~170 KB), <id>.json (label, source) and a copy
of the reference as <id>.wav. The worker lists every voice there next to the built-in one; picking it in RTTS's
voice menu makes Chatterbox speak with that voice (Turbo's sound tags still work).

The same steps as Resemble's ChatterboxTurboTTS.prepare_conditionals, on the processor, with the model files RTTS
already has: loudness to -27 LUFS, the decoder's reference = the first 10 s (24 kHz), T3's speech prompt = the first
15 s (16 kHz, 375 tokens), speaker embedding from the voice encoder. The reference must be at least 15.5 s, so the
voice's prompt has the built-in voice's exact size (the worker's CUDA graphs are sized for it). Use clean speech
from one speaker, no music; a recording of another TTS voice works (e.g. a Qwen3-TTS or Orpheus voice).
Only make voices from recordings you have the right to use.
"""
import argparse
import json
import os
import shutil
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--wav", required=True)
    ap.add_argument("--id", required=True, help="file name: letters, digits, - and _")
    ap.add_argument("--label", default="")
    ap.add_argument("--source", default="", help="where the recording came from (kept in the .json)")
    ap.add_argument("--models", default=os.path.join(ROOT, "models"))
    a = ap.parse_args()
    if not all(c.isalnum() or c in "-_" for c in a.id):
        sys.exit("--id: letters, digits, - and _ only")
    import librosa
    import torch
    from safetensors.torch import load_file
    from chatterbox.models.s3gen import S3GEN_SR, S3Gen
    from chatterbox.models.s3tokenizer import S3_SR
    from chatterbox.models.t3.modules.cond_enc import T3Cond
    from chatterbox.models.voice_encoder import VoiceEncoder
    from chatterbox.tts_turbo import Conditionals
    common = os.path.join(a.models, "chatterbox-common")
    t0 = time.perf_counter()
    wav, sr = librosa.load(a.wav, sr=S3GEN_SR)
    if len(wav) / sr < 15.5:
        sys.exit("The reference is %.1f s; it must be at least 15.5 s." % (len(wav) / sr))
    try:
        import pyloudnorm as ln
        meter = ln.Meter(sr)
        gain = 10.0 ** ((-27.0 - meter.integrated_loudness(wav)) / 20.0)
        if gain > 0 and gain < 100:
            wav = (wav * gain).astype("float32")          # (a numpy float64 gain would make it float64)
    except Exception as e:                  # (Resemble's code also goes on without it)
        print("loudness not normalised: %s" % e)
    ref16 = librosa.resample(wav, orig_sr=S3GEN_SR, target_sr=S3_SR).astype("float32")
    with torch.inference_mode():
        s3gen = S3Gen(meanflow=True)
        s3gen.load_state_dict(load_file(os.path.join(common, "s3gen_meanflow.safetensors")), strict=True)
        s3gen.eval()
        ve = VoiceEncoder()
        ve.load_state_dict(load_file(os.path.join(common, "ve.safetensors")))
        ve.eval()
        gen = s3gen.embed_ref(wav[:10 * S3GEN_SR], S3GEN_SR, device="cpu")
        tokens, _ = s3gen.tokenizer.forward([ref16[:15 * S3_SR]], max_len=375)
        tokens = torch.atleast_2d(tokens)
        emb = torch.from_numpy(ve.embeds_from_wavs([ref16], sample_rate=S3_SR)).mean(axis=0, keepdim=True)
        t3 = T3Cond(speaker_emb=emb, cond_prompt_speech_tokens=tokens, emotion_adv=0.5 * torch.ones(1, 1, 1))
        conds = Conditionals(t3, {k: (v.cpu() if torch.is_tensor(v) else v) for k, v in gen.items()})
    ref = torch.load(os.path.join(common, "conds.pt"), map_location="cpu", weights_only=True)
    for part, key in (("t3", "cond_prompt_speech_tokens"), ("gen", "prompt_feat"), ("gen", "prompt_token")):
        mine = getattr(conds.t3, key) if part == "t3" else conds.gen[key]
        if tuple(mine.shape) != tuple(ref[part][key].shape):
            print("note: %s.%s is %s, the built-in voice's %s" % (part, key, tuple(mine.shape),
                                                                  tuple(ref[part][key].shape)))
    out = os.path.join(a.models, "chatterbox-voices")
    os.makedirs(out, exist_ok=True)
    conds.save(os.path.join(out, a.id + ".pt"))
    if os.path.abspath(a.wav) != os.path.abspath(os.path.join(out, a.id + ".wav")):
        shutil.copyfile(a.wav, os.path.join(out, a.id + ".wav"))
    with open(os.path.join(out, a.id + ".json"), "w", encoding="utf-8") as f:
        json.dump({"label": a.label or a.id, "source": a.source or os.path.basename(a.wav),
                   "made": time.strftime("%Y-%m-%d %H:%M:%S"), "reference_s": round(len(wav) / sr, 2)}, f, indent=1)
    print("voice %s written to %s in %.1f s" % (a.id, out, time.perf_counter() - t0))


if __name__ == "__main__":
    main()
