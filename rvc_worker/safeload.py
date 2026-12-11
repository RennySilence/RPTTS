"""Opening model files without running code from them, and checking that they are what they claim to be.

.pth / .pt files are Python pickles, and a pickle can run any code while it loads. So:
  1. only the zip format that torch has written since 1.6 is accepted (every current RVC trainer writes it);
  2. before anything is unpickled, the pickle's opcodes are listed with pickletools (which only parses them) and
     the file is refused if it names anything but tensors, storages and OrderedDict;
  3. it is then loaded with torch.load(weights_only=True), torch's restricted unpickler.
A model that passes is checked against the RVC layout (config, version, pitch, sample rate, layer shapes) and
saved as .safetensors (plain arrays, no code possible), which is all the worker ever loads afterwards.

.index files are faiss indexes (a binary format, not a pickle). They are read from memory (no file path goes to
faiss's C++ code) and checked for the vector size the model needs; the worker runs in its own process, so even
a damaged index that crashed faiss could not take RTTS down with it.
"""

import hashlib
import json
import math
import pickletools
import zipfile

import numpy as np
import torch

MAX_MODEL_BYTES = 1 << 30            # RVC voice models are 50-110 MB; training checkpoints are bigger and refused
MAX_INDEX_BYTES = 4 << 30

# Everything a plain checkpoint of tensors needs. Nothing here can run code.
TENSOR_GLOBALS = {
    "collections.OrderedDict", "torch._utils._rebuild_tensor_v2", "torch._utils._rebuild_parameter",
    "torch.HalfStorage", "torch.FloatStorage", "torch.BFloat16Storage", "torch.DoubleStorage",
    "torch.LongStorage", "torch.IntStorage", "torch.ShortStorage", "torch.CharStorage", "torch.ByteStorage",
    "torch.BoolStorage",
}
FAISS_MAGICS = {b"IwFl", b"IwFL", b"IxF2", b"IxFI", b"IwPQ", b"IwSq", b"IvFl", b"IvPQ", b"IxPQ", b"IxSQ",
                b"IHNf", b"IwRF"}


class ModelError(Exception):
    """The file isn't a usable RVC model / index. The message is meant for the user."""


class _Inert:
    """Stands in for a class a checkpoint names but RTTS doesn't need (e.g. fairseq's Dictionary): it only keeps
    the values it is given, so loading it can't run anything."""

    def __init__(self, *args, **kwargs):
        self._args = args

    def __setstate__(self, state):
        self._state = state


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def pickle_globals(path):
    """The module.name of every global a zip-format torch file's pickle refers to (parsed, never executed)."""
    try:
        with zipfile.ZipFile(path) as z:
            pkls = [n for n in z.namelist() if n.endswith("/data.pkl") or n == "data.pkl"]
            if len(pkls) != 1:
                raise ModelError("This isn't a PyTorch model file (no single data.pkl inside).")
            data = z.read(pkls[0])
    except zipfile.BadZipFile:
        raise ModelError("This model file is in PyTorch's old format, which can't be opened safely. Re-save it "
                         "with a recent RVC / Applio, or export it again.")
    names = set()
    recent = []                          # the last two opcodes, to read STACK_GLOBAL's module and name
    pushes = ("SHORT_BINUNICODE", "BINUNICODE", "UNICODE", "BINUNICODE8")
    try:
        for op, arg, _pos in pickletools.genops(data):
            if op.name == "GLOBAL":
                names.add(arg.replace(" ", "."))
            elif op.name == "STACK_GLOBAL":
                # module and name must be the two strings pushed right before it (a memo lookup can't be
                # followed here, so it counts as unknown and the file is refused)
                if len(recent) == 2 and all(r[0] in pushes for r in recent):
                    names.add("%s.%s" % (recent[0][1], recent[1][1]))
                else:
                    names.add("<unknown>")
            elif op.name in ("INST", "OBJ"):
                names.add("<%s>" % op.name)
            if op.name not in ("MEMOIZE", "BINPUT", "LONG_BINPUT", "PUT"):
                recent.append((op.name, arg))
                del recent[:-2]
    except Exception as e:
        raise ModelError("The model file is damaged (%s)." % e)
    return names


def safe_torch_load(path, inert=()):
    """torch.load for a file that must hold only tensors (plus the class names in `inert`, which load as _Inert)."""
    with open(path, "rb") as f:
        if f.read(4) != b"PK\x03\x04":
            raise ModelError("This model file is in PyTorch's old format, which can't be opened safely.")
    unknown = pickle_globals(path) - TENSOR_GLOBALS - set(inert)
    if unknown:
        raise ModelError("The model file contains code or objects RPTTS doesn't load (%s), so it was refused."
                         % ", ".join(sorted(unknown)[:5]))
    stubs = [(_Inert, name) for name in inert]
    try:
        with torch.serialization.safe_globals(stubs):
            return torch.load(path, map_location="cpu", weights_only=True)
    except ModelError:
        raise
    except Exception as e:
        raise ModelError("The model file couldn't be read: %s" % e)


def fold_weight_norm(sd):
    """Turn weight-norm pairs into plain weights: old style (X.weight_g + X.weight_v) and new style
    (X.parametrizations.weight.original0 / original1). RVC applies weight norm over dim 0."""
    out = {}
    pairs = {}
    for k, v in sd.items():
        if k.endswith(".weight_g"):
            pairs.setdefault(k[:-9], {})["g"] = v
        elif k.endswith(".weight_v"):
            pairs.setdefault(k[:-9], {})["v"] = v
        elif k.endswith(".parametrizations.weight.original0"):
            pairs.setdefault(k[:-34], {})["g"] = v
        elif k.endswith(".parametrizations.weight.original1"):
            pairs.setdefault(k[:-34], {})["v"] = v
        else:
            out[k] = v
    for base, gv in pairs.items():
        if "g" not in gv or "v" not in gv:
            raise ModelError("The model's weights are incomplete (%s)." % base)
        g, v = gv["g"].float(), gv["v"].float()
        if g.dim() != v.dim() or g.shape[0] != v.shape[0] or any(s != 1 for s in g.shape[1:]):
            raise ModelError("The model's weights have an unexpected shape (%s)." % base)
        norm = v.reshape(v.shape[0], -1).norm(dim=1).clamp_min(1e-12).reshape(g.shape)
        out[base + ".weight"] = (v * (g / norm)).to(gv["v"].dtype)
    return out


def _sr_value(sr):
    if isinstance(sr, str):
        return {"32k": 32000, "40k": 40000, "48k": 48000}.get(sr.strip().lower())
    return int(sr) if isinstance(sr, (int, float)) else None


def read_rvc_model(path):
    """Open and check an RVC .pth voice model. Returns (state_dict with plain weights, metadata dict)."""
    import os
    size = os.path.getsize(path)
    if size > MAX_MODEL_BYTES:
        raise ModelError("This file is %d MB. RVC voice models are about 50-110 MB; this is probably a training "
                         "checkpoint (G_*.pth). Use the small .pth from the model's weights / logs folder."
                         % (size // 1000000))
    cpt = safe_torch_load(path)
    if not isinstance(cpt, dict):
        raise ModelError("This isn't an RVC voice model.")
    if "weight" not in cpt and "model" in cpt and "optimizer" in cpt:
        raise ModelError("This is a training checkpoint, not a voice model. Use the small .pth from the model's "
                         "weights folder.")
    weight, config = cpt.get("weight"), cpt.get("config")
    if not isinstance(weight, dict) or not isinstance(config, (list, tuple)) or len(config) != 18:
        raise ModelError("This isn't an RVC voice model (no weights / config).")
    for k, v in weight.items():
        if not isinstance(k, str) or not torch.is_tensor(v) or not v.is_floating_point():
            raise ModelError("The model's weights are in an unexpected format.")
    vocoder = str(cpt.get("vocoder") or "HiFi-GAN")
    if vocoder.lower().replace("-", "") not in ("hifigan",):
        raise ModelError("This model uses the %s vocoder, which RPTTS doesn't support yet (only HiFi-GAN)." % vocoder)
    emb = weight.get("enc_p.emb_phone.weight")
    if emb is None or emb.dim() != 2:
        raise ModelError("This isn't an RVC voice model (no content encoder).")
    dim = int(emb.shape[1])
    version = str(cpt.get("version") or ("v2" if dim == 768 else "v1"))
    if (version, dim) not in (("v1", 256), ("v2", 768)):
        raise ModelError("The model says it is RVC %s but its layers are for %d-dim features." % (version, dim))
    f0 = int(cpt.get("f0", 1))
    if bool(f0) != ("enc_p.emb_pitch.weight" in weight):
        raise ModelError("The model's pitch setting doesn't match its layers.")
    config = list(config)
    sr = _sr_value(config[-1]) or _sr_value(cpt.get("sr"))
    if sr not in (32000, 40000, 48000):
        raise ModelError("Unsupported sample rate %r (RVC models are 32, 40 or 48 kHz)." % (config[-1],))
    config[-1] = sr
    if "emb_g.weight" not in weight:
        raise ModelError("This isn't an RVC voice model (no speaker embedding).")
    config[-3] = int(weight["emb_g.weight"].shape[0])            # speakers in the model (as RVC does)
    try:
        upsample = [int(u) for u in config[12]]
        if math.prod(upsample) * 100 != sr:                     # 100 frames per second, as RVC's pipeline needs
            raise ValueError("upsample rates %r don't fit %d Hz" % (upsample, sr))
    except (TypeError, ValueError) as e:
        raise ModelError("The model's config isn't one RPTTS understands (%s)." % e)

    sd = fold_weight_norm({k: v for k, v in weight.items() if not k.startswith("enc_q.")})
    for k, v in sd.items():
        if not torch.isfinite(v.float()).all():
            raise ModelError("The model's weights are damaged (%s holds NaN / infinity)." % k)

    # Build the network and load the weights: every layer it has must be in the file, with the right shape.
    from synth import Synthesizer
    net = Synthesizer(config, version=version, f0=bool(f0))
    expected = net.state_dict()
    missing = [k for k in expected if k not in sd]
    extra = [k for k in sd if k not in expected]
    if missing or extra:
        raise ModelError("The model's layers don't match RVC %s (%d missing, %d unexpected, e.g. %s)."
                         % (version, len(missing), len(extra), (missing or extra)[0]))
    for k, v in expected.items():
        if tuple(sd[k].shape) != tuple(v.shape):
            raise ModelError("Layer %s has shape %s, expected %s." % (k, tuple(sd[k].shape), tuple(v.shape)))
    info = {k: cpt.get(k) for k in ("model_name", "epoch", "step", "info", "author", "embedder_model",
                                    "creation_date", "dataset_lenght") if isinstance(cpt.get(k), (str, int, float))}
    embedder = str(cpt.get("embedder_model") or "contentvec").lower()
    if embedder not in ("contentvec", "hubert_base", "hubert"):
        raise ModelError("This model was trained with the %r embedder; RPTTS only has ContentVec / HuBERT base."
                         % embedder)
    meta = {"version": version, "f0": bool(f0), "sr": sr, "config": config, "speakers": config[-3],
            "dtype": str(next(iter(sd.values())).dtype).replace("torch.", ""), "info": info}
    return {k: v.contiguous() for k, v in sd.items()}, meta


def read_index(data, expected_dim):
    """Check a faiss .index (bytes) for an RVC model with expected_dim-sized features. Returns the index."""
    import faiss
    if len(data) > MAX_INDEX_BYTES:
        raise ModelError("The .index file is too large.")
    if len(data) < 64 or data[:4] not in FAISS_MAGICS:
        raise ModelError("This isn't a faiss .index file.")
    if int.from_bytes(data[4:8], "little") != expected_dim:
        raise ModelError("This .index is for %d-dim features, but the model needs %d (is it from another model "
                         "or RVC version?)." % (int.from_bytes(data[4:8], "little"), expected_dim))
    try:
        index = faiss.deserialize_index(np.frombuffer(data, dtype=np.uint8))
    except Exception as e:
        raise ModelError("The .index file is damaged (%s)." % e)
    if index.d != expected_dim:
        raise ModelError("The .index holds %d-dim features, but the model needs %d." % (index.d, expected_dim))
    if index.ntotal <= 0:
        raise ModelError("This .index is empty. Use the \"added_...\" index, not the \"trained_...\" one.")
    return index


def save_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
