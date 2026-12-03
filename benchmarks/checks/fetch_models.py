"""Download the new engines' model files into RTTS-Custom\\models, pinned to one Hugging Face commit each and checked
by size and SHA-256 (LFS files: the hash Hugging Face publishes; small text files: hashed after download and
recorded in the manifest written next to this script). Usage: python -I fetch_models.py <models dir> <group>..."""
import hashlib
import json
import os
import sys
import time
import urllib.request

HF = "https://huggingface.co/%s/resolve/%s/%s"
CB, CBT, CBN = ("ResembleAI/chatterbox", "5bb1f6ee58e50c3b8d408bc82a6d3740c2db6e18"), \
    ("ResembleAI/chatterbox-turbo", "749d1c1a46eb10492095d68fbcf55691ccf137cd"), \
    ("ResembleAI/chatterbox-nano", "71ccd1d0081b430592cea481f4307e764e07bc64")
PK = ("kyutai/pocket-tts-without-voice-cloning", "a7056f505a4a8ca72d8b5fb1440071d6f1a35739")
PK_TOK = ("kyutai/pocket-tts-without-voice-cloning", "00eac05ed3d16bdc3f6b5d598874019c34a89214")
Q06 = ("Qwen/Qwen3-TTS-12Hz-0.6B-CustomVoice", "85e237c12c027371202489a0ec509ded67b5e4b5")
Q17 = ("Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice", "0c0e3051f131929182e2c023b9537f8b1c68adfe")
TOK_FILES = ["added_tokens.json", "merges.txt", "special_tokens_map.json", "tokenizer_config.json", "vocab.json"]
QWEN_FILES = ["config.json", "generation_config.json", "merges.txt", "model.safetensors", "preprocessor_config.json",
              "tokenizer_config.json", "vocab.json", "speech_tokenizer/config.json",
              "speech_tokenizer/configuration.json", "speech_tokenizer/model.safetensors",
              "speech_tokenizer/preprocessor_config.json"]
POCKET_VOICES = ["alba", "anna", "azelma", "bill_boerst", "caro_davy", "charles", "cosette", "eponine", "eve",
                 "fantine", "george", "jane", "javert", "jean", "marius", "mary", "michael", "paul",
                 "peter_yearsley", "stuart_bell", "vera"]

GROUPS = {
    "chatterbox-common": [(CBT, f, "chatterbox-common/" + f) for f in
                          ["ve.safetensors", "s3gen_meanflow.safetensors", "conds.pt"] + TOK_FILES],
    "chatterbox-turbo": [(CBT, "t3_turbo_v1.safetensors", "chatterbox-turbo/t3_turbo_v1.safetensors")],
    "chatterbox-nano": [(CBN, "t3_nano_v1.safetensors", "chatterbox-nano/t3_nano_v1.safetensors")]
                       + [(CBN, f, "chatterbox-nano/check/" + f) for f in ["conds.pt"] + TOK_FILES],
    "chatterbox": [(CB, f, "chatterbox/" + f) for f in
                   ["t3_cfg.safetensors", "s3gen.safetensors", "tokenizer.json", "conds.pt"]],
    "pocket": [(PK, "languages/english/model.safetensors", "pocket-tts/english/model.safetensors"),
               (PK_TOK, "languages/english/tokenizer.json", "pocket-tts/english/tokenizer.json")]
              + [(PK, "languages/english/embeddings/%s.safetensors" % v,
                  "pocket-tts/english/embeddings/%s.safetensors" % v) for v in POCKET_VOICES],
    "qwen3-0.6b": [(Q06, f, "qwen3-tts-0.6b/" + f) for f in QWEN_FILES],
    "qwen3-1.7b": [(Q17, f, "qwen3-tts-1.7b/" + f) for f in QWEN_FILES if not f.startswith("speech_tokenizer/")],
}


def tree(repo, rev, cache={}):
    key = (repo, rev)
    if key not in cache:
        url = "https://huggingface.co/api/models/%s/tree/%s?recursive=1" % (repo, rev)
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "rtts-custom-bench"}),
                                    timeout=60) as r:
            cache[key] = {f["path"]: f for f in json.load(r) if f.get("type") == "file"}
    return cache[key]


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def fetch(models, repo_rev, path, dest, manifest):
    repo, rev = repo_rev
    meta = tree(repo, rev)[path]
    size = int(meta["size"])
    want = (meta.get("lfs") or {}).get("oid")
    target = os.path.join(models, dest)
    os.makedirs(os.path.dirname(target), exist_ok=True)
    if os.path.isfile(target) and os.path.getsize(target) == size and (not want or sha256(target) == want):
        print("have", dest, flush=True)
    else:
        url = HF % (repo, rev, path)
        part = target + ".part"
        t = time.time()
        req = urllib.request.Request(url, headers={"User-Agent": "rtts-custom-bench"})
        with urllib.request.urlopen(req, timeout=60) as r, open(part, "wb") as out:
            while True:
                b = r.read(1 << 20)
                if not b:
                    break
                out.write(b)
        if os.path.getsize(part) != size:
            raise IOError("%s: size %d != %d" % (dest, os.path.getsize(part), size))
        got = sha256(part)
        if want and got != want:
            raise IOError("%s: sha256 mismatch" % dest)
        os.replace(part, target)
        print("got  %s  %.0f MB in %.0f s" % (dest, size / 1e6, time.time() - t), flush=True)
    manifest[dest] = {"repo": repo, "rev": rev, "path": path, "size": size, "sha256": want or sha256(target),
                      "lfs": bool(want)}


# Only the speaker encoder of Qwen3-TTS Base (ECAPA-TDNN, 76 tensors: 22.9 MB for 1.7B, 16.9 MB for 0.6B, bf16). It
# turns a reference recording into the speaker embedding (x-vector, 2048 / 1024 values) that Base puts in the prompt
# where CustomVoice puts a built-in speaker's embedding row (tools: tts_worker/make_qwen_voice.py). Its tensors are
# the first bytes of Base's model.safetensors (3.86 / 1.83 GB), so two HTTP range requests (header, then that span)
# get them without the rest of the checkpoint. Hugging Face only publishes the whole file's SHA-256, so the span is
# checked against the header (names, shapes, dtypes, exact byte count) and the saved file's hash is recorded here.
B17 = ("Qwen/Qwen3-TTS-12Hz-1.7B-Base", "fd4b254389122332181a7c3db7f27e918eec64e3")
B06 = ("Qwen/Qwen3-TTS-12Hz-0.6B-Base", "5d83992436eae1d760afd27aff78a71d676296fc")
PARTIAL = {"qwen3-speaker-encoder-1.7b": (B17, "speaker_encoder.", "qwen3-tts-speaker-encoder/1.7b"),
           "qwen3-speaker-encoder-0.6b": (B06, "speaker_encoder.", "qwen3-tts-speaker-encoder/0.6b")}


def get_range(url, start, end):
    """Bytes start..end (inclusive) of a file on Hugging Face."""
    req = urllib.request.Request(url, headers={"User-Agent": "rtts-custom-bench", "Range": "bytes=%d-%d" % (start, end)})
    with urllib.request.urlopen(req, timeout=120) as r:
        data = r.read()
    if len(data) != end - start + 1:
        raise IOError("%s: asked for %d bytes, got %d (no range support?)" % (url, end - start + 1, len(data)))
    return data


def fetch_partial(models, repo_rev, prefix, dest_dir, manifest):
    """The tensors whose names start with `prefix` from a repo's model.safetensors, saved as their own safetensors
    file (prefix removed) with the model's config for them next to it."""
    import struct
    repo, rev = repo_rev
    meta = tree(repo, rev)["model.safetensors"]
    url = HF % (repo, rev, "model.safetensors")
    target = os.path.join(models, dest_dir, "model.safetensors")
    dest = dest_dir + "/model.safetensors"
    if os.path.isfile(target) and dest in manifest and sha256(target) == manifest[dest]["sha256"]:
        print("have", dest, flush=True)
        return
    t = time.time()
    (n,) = struct.unpack("<Q", get_range(url, 0, 7))
    if n > 1 << 24:
        raise IOError("header too large")
    head = json.loads(get_range(url, 8, 8 + n - 1).decode("utf-8"))
    head.pop("__metadata__", None)
    picked = {k: v for k, v in head.items() if k.startswith(prefix)}
    if not picked:
        raise IOError("no %s* tensors in %s" % (prefix, repo))
    lo = min(v["data_offsets"][0] for v in picked.values())
    hi = max(v["data_offsets"][1] for v in picked.values())
    if sum(v["data_offsets"][1] - v["data_offsets"][0] for v in picked.values()) != hi - lo:
        raise IOError("the %s* tensors are not one contiguous span" % prefix)
    bpe = {"BF16": 2, "F16": 2, "F32": 4}
    for k, v in picked.items():                     # every tensor's size must agree with its shape and dtype
        count = 1
        for d in v["shape"]:
            count *= d
        if count * bpe[v["dtype"]] != v["data_offsets"][1] - v["data_offsets"][0]:
            raise IOError("%s: size does not match shape %s" % (k, v["shape"]))
    data = get_range(url, 8 + n + lo, 8 + n + hi - 1)
    out = {k[len(prefix):]: {"dtype": v["dtype"], "shape": v["shape"],
                             "data_offsets": [v["data_offsets"][0] - lo, v["data_offsets"][1] - lo]}
           for k, v in sorted(picked.items(), key=lambda kv: kv[1]["data_offsets"][0])}
    out["__metadata__"] = {"source": "%s@%s model.safetensors" % (repo, rev), "prefix": prefix,
                           "bytes": "%d-%d" % (8 + n + lo, 8 + n + hi - 1)}
    blob = json.dumps(out, separators=(",", ":")).encode("utf-8")
    blob += b" " * (-len(blob) % 8)
    os.makedirs(os.path.dirname(target), exist_ok=True)
    with open(target + ".part", "wb") as f:
        f.write(struct.pack("<Q", len(blob)) + blob + data)
    os.replace(target + ".part", target)
    cfg_url = HF % (repo, rev, "config.json")
    with urllib.request.urlopen(urllib.request.Request(cfg_url, headers={"User-Agent": "rtts-custom-bench"}),
                                timeout=60) as r:
        config = json.load(r)
    spk = dict(config.get("speaker_encoder_config") or {})
    with open(os.path.join(models, dest_dir, "config.json"), "w") as f:
        json.dump({"speaker_encoder_config": spk, "tts_model_size": config.get("tts_model_size"),
                   "source": {"repo": repo, "rev": rev, "file": "model.safetensors", "file_size": meta["size"],
                              "file_sha256": (meta.get("lfs") or {}).get("oid"), "prefix": prefix,
                              "bytes": [8 + n + lo, 8 + n + hi - 1], "tensors": len(picked)}}, f, indent=1)
    print("got  %s  %d tensors, %.1f MB (of %.0f MB) in %.0f s" % (dest, len(picked), len(data) / 1e6,
                                                                   meta["size"] / 1e6, time.time() - t), flush=True)
    manifest[dest] = {"repo": repo, "rev": rev, "path": "model.safetensors", "partial": prefix,
                      "size": os.path.getsize(target), "sha256": sha256(target), "lfs": False,
                      "source_sha256": (meta.get("lfs") or {}).get("oid")}


def main():
    models = sys.argv[1]
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "model_manifest.json")
    manifest = json.load(open(out)) if os.path.exists(out) else {}
    for group in sys.argv[2:]:
        if group in PARTIAL:
            fetch_partial(models, *PARTIAL[group], manifest)
            with open(out, "w") as f:
                json.dump(manifest, f, indent=1, sort_keys=True)
            print("GROUP DONE", group, flush=True)
            continue
        for repo_rev, path, dest in GROUPS[group]:
            fetch(models, repo_rev, path, dest, manifest)
            with open(out, "w") as f:
                json.dump(manifest, f, indent=1, sort_keys=True)
        print("GROUP DONE", group, flush=True)


if __name__ == "__main__":
    main()
