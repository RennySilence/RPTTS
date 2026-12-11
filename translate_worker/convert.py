"""One-time conversion of a downloaded translation model into a CTranslate2 int8 model (runs in .venv-translate:
numpy + ctranslate2 only, no PyTorch).

Three recipes ("ct2", RPTTS 0.9.3: a model published already converted to CTranslate2, MADLAD-400; checked and
linked, nothing converted: prebuilt()):
  "opus-mt"    an OPUS-MT / Tatoeba-MT Marian release (.npz + vocab.yml + decoder.yml): CTranslate2's own converter.
               (np.load without pickles: a .npz is plain arrays.) Session 37: a release with separate source and
               target vocabularies in Marian's plain-text format ("sepvoc", one token per line, the line number is the
               id: eng-kor transformer-big) is read by marian_text_vocab (CTranslate2's reader expects YAML and splits
               a token at its last colon: 382 English tokens have one).
  "hf-marian"  a Marian model in Hugging Face's format (FuguMT). Its weights are a PyTorch pickle
               (pytorch_model.bin), and a pickle can run code while it loads. So it is never unpickled by Python's
               normal loader: the pickle's globals are listed first (pickletools only parses) and the file is refused
               if it names anything but tensors, storages and OrderedDict, then a restricted unpickler builds numpy
               arrays straight from the stored bytes (bounds checked). The weights go into CTranslate2's Transformer
               spec exactly the way CTranslate2's MarianMTLoader maps them (ctranslate2/converters/transformers.py).
               Both of PyTorch's file formats: zip (FuguMT) and, session 36, the legacy one (opus-mt-en-es, 2020).

The output folder gets model.bin + the vocabularies (CTranslate2), the SentencePiece models, the licence / readme of
the original and rtts-model.json (written last: the model is complete).
"""

import hashlib
import io
import json
import math
import os
import pickle
import pickletools
import shutil
import time
import zipfile
from collections import OrderedDict
from pathlib import Path

import numpy as np

RECIPE_VERSION = 1                     # = rtts_translate.RECIPE_VERSION
MARKER = "rtts-model.json"

# Everything a plain state dict of tensors needs. Nothing here can run code.
TENSOR_GLOBALS = {
    "collections.OrderedDict", "torch._utils._rebuild_tensor_v2", "torch._utils._rebuild_parameter",
    "torch.HalfStorage", "torch.FloatStorage", "torch.BFloat16Storage", "torch.DoubleStorage", "torch.LongStorage",
    "torch.IntStorage", "torch.ShortStorage", "torch.CharStorage", "torch.ByteStorage", "torch.BoolStorage",
}
STORAGE_DTYPES = {"HalfStorage": "<f2", "FloatStorage": "<f4", "DoubleStorage": "<f8", "BFloat16Storage": "bf16",
                  "LongStorage": "<i8", "IntStorage": "<i4", "ShortStorage": "<i2", "CharStorage": "i1",
                  "ByteStorage": "u1", "BoolStorage": "?"}
MAX_PICKLE_BYTES = 64 << 20            # the pickle itself is small (names + structure); the arrays are separate files


class ConvertError(Exception):
    pass


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def pickle_globals(data):
    """module.name of every global the pickle refers to (parsed by pickletools, never executed)."""
    names, recent = set(), []
    pushes = ("SHORT_BINUNICODE", "BINUNICODE", "UNICODE", "BINUNICODE8")
    for op, arg, _pos in pickletools.genops(data):
        if op.name == "GLOBAL":
            names.add(arg.replace(" ", "."))
        elif op.name == "STACK_GLOBAL":
            if len(recent) == 2 and all(r[0] in pushes for r in recent):
                names.add("%s.%s" % (recent[0][1], recent[1][1]))
            else:
                names.add("<unknown>")         # a memo lookup can't be followed here: refused
        elif op.name in ("INST", "OBJ", "REDUCE_EX"):
            names.add("<%s>" % op.name)
        if op.name not in ("MEMOIZE", "BINPUT", "LONG_BINPUT", "PUT"):
            recent.append((op.name, arg))
            del recent[:-2]
    return names


class _StorageType:
    def __init__(self, dtype):
        self.dtype = dtype


def _rebuild_parameter(data, *_args):
    return data


def _strided(store, offset, size, stride):
    """A tensor's own, contiguous copy out of its storage (bounds checked)."""
    size, stride, offset = tuple(int(s) for s in size), tuple(int(s) for s in stride), int(offset)
    if len(size) != len(stride) or any(s < 0 for s in size) or any(s < 0 for s in stride):
        raise ConvertError("a tensor has an invalid shape")
    if 0 in size:
        return np.zeros(size, dtype=store.dtype)
    last = offset + sum((n - 1) * s for n, s in zip(size, stride))
    if offset < 0 or last >= store.size:
        raise ConvertError("a tensor points outside its data")
    view = np.lib.stride_tricks.as_strided(store[offset:], shape=size, strides=tuple(s * store.itemsize for s in stride))
    return np.array(view)


def _from_raw(raw, dtype):
    if dtype == "bf16":
        return (np.frombuffer(raw, dtype="<u2").astype(np.uint32) << 16).view(np.float32)
    return np.frombuffer(raw, dtype=np.dtype(dtype))


def _check_globals(data):
    unknown = pickle_globals(data) - TENSOR_GLOBALS
    if unknown:
        raise ConvertError("the weights file refers to code / objects that aren't tensors (%s): refused"
                           % ", ".join(sorted(unknown)[:5]))


def _plain_state_dict(obj):
    if not isinstance(obj, dict) or not all(isinstance(k, str) and isinstance(v, np.ndarray) for k, v in obj.items()):
        raise ConvertError("the weights file isn't a plain state dict of tensors")
    return obj


def read_torch_file(path):
    """{name: numpy array} of a PyTorch state dict in either of its formats (zip since PyTorch 1.6, else legacy)."""
    return read_torch_zip(path) if zipfile.is_zipfile(path) else read_torch_legacy(path)


LEGACY_MAGIC = 0x1950a86a20f9469cfc6c          # torch.serialization's MAGIC_NUMBER
LEGACY_PROTOCOL = 1001


def read_torch_legacy(path):
    """RPTTS session 36 (Helsinki-NLP/opus-mt-en-es, saved in 2020): PyTorch's legacy format, without PyTorch and
    without running code. The file is five pickles in a row (magic number, protocol, system info, the state dict whose
    storages are persistent ids, the list of storage keys), then each storage's bytes in that order, each after its
    element count (int64). Every pickle's globals are listed first (pickletools only parses) and must be tensor ones,
    as for the zip format; tensors are built after the storages are read, bounds checked."""
    data = Path(path).read_bytes()
    f = io.BytesIO(data)
    pickles = []
    for _n in range(5):
        start = f.tell()
        for _op in pickletools.genops(f):         # parses up to this pickle's STOP, runs nothing
            pass
        chunk = data[start:f.tell()]
        if len(chunk) > MAX_PICKLE_BYTES:
            raise ConvertError("the pickle is unexpectedly large")
        _check_globals(chunk)
        pickles.append(chunk)
    end_of_pickles = f.tell()

    def plain(chunk):                             # header pickles: plain values, no globals at all
        class NoGlobals(pickle.Unpickler):
            def find_class(self, module, name):
                raise pickle.UnpicklingError("refused: %s.%s" % (module, name))
        return NoGlobals(io.BytesIO(chunk)).load()

    if plain(pickles[0]) != LEGACY_MAGIC or plain(pickles[1]) != LEGACY_PROTOCOL:
        raise ConvertError("not a PyTorch weights file")
    info = plain(pickles[2])
    if not isinstance(info, dict) or info.get("little_endian") is not True:
        raise ConvertError("unsupported PyTorch file (not little-endian)")

    stores = {}                                   # key -> (dtype, element count); arrays filled in later
    pending = []

    class Lazy:
        def __init__(self, key, offset, size, stride):
            self.key, self.offset, self.size, self.stride = key, offset, size, stride

    def rebuild_tensor(store_key, offset, size, stride, *_args):
        t = Lazy(store_key, offset, size, stride)
        pending.append(t)
        return t

    class Restricted(pickle.Unpickler):
        def find_class(self, module, name):
            full = "%s.%s" % (module, name)
            if full == "collections.OrderedDict":
                return OrderedDict
            if full == "torch._utils._rebuild_tensor_v2":
                return rebuild_tensor
            if full == "torch._utils._rebuild_parameter":
                return _rebuild_parameter
            if module == "torch" and name in STORAGE_DTYPES:
                return _StorageType(STORAGE_DTYPES[name])
            raise pickle.UnpicklingError("refused: %s" % full)

        def persistent_load(self, pid):
            if not (isinstance(pid, tuple) and len(pid) == 6 and pid[0] == "storage"
                    and isinstance(pid[1], _StorageType) and pid[5] is None and int(pid[4]) >= 0):
                raise pickle.UnpicklingError("unexpected persistent id")
            key = str(pid[2])
            stores.setdefault(key, (pid[1].dtype, int(pid[4])))
            return key

    obj = Restricted(io.BytesIO(pickles[3])).load()
    keys = plain(pickles[4])
    if not isinstance(keys, list) or sorted(map(str, keys)) != sorted(stores):
        raise ConvertError("the storage list doesn't match the state dict")
    pos, arrays = end_of_pickles, {}
    for key in map(str, keys):
        dtype, count = stores[key]
        if pos + 8 > len(data) or int.from_bytes(data[pos:pos + 8], "little") != count:
            raise ConvertError("a storage's size doesn't match")
        width = 2 if dtype == "bf16" else np.dtype(dtype).itemsize
        pos += 8
        if pos + count * width > len(data):
            raise ConvertError("the file ends inside a storage")
        arrays[key] = _from_raw(data[pos:pos + count * width], dtype)
        pos += count * width
    if pos != len(data):
        raise ConvertError("unexpected bytes after the last storage")
    if not isinstance(obj, dict):
        raise ConvertError("the weights file isn't a plain state dict of tensors")
    out = OrderedDict()
    for k, v in obj.items():
        if not isinstance(v, Lazy):
            raise ConvertError("the weights file isn't a plain state dict of tensors")
        out[k] = _strided(arrays[v.key], v.offset, v.size, v.stride)
    return _plain_state_dict(out)


def read_torch_zip(path):
    """{name: numpy array} of a zip-format PyTorch state dict, without PyTorch and without running code."""
    with zipfile.ZipFile(path) as z:
        pkls = [n for n in z.namelist() if n.endswith("/data.pkl") or n == "data.pkl"]
        if len(pkls) != 1:
            raise ConvertError("not a zip-format PyTorch file (no single data.pkl)")
        info = z.getinfo(pkls[0])
        if info.file_size > MAX_PICKLE_BYTES:
            raise ConvertError("the pickle is unexpectedly large")
        prefix = pkls[0][:-len("data.pkl")]
        data = z.read(pkls[0])
        unknown = pickle_globals(data) - TENSOR_GLOBALS
        if unknown:
            raise ConvertError("the weights file refers to code / objects that aren't tensors (%s): refused"
                               % ", ".join(sorted(unknown)[:5]))
        storages = {}

        def storage(key, dtype):
            if key not in storages:
                raw = z.read(prefix + "data/" + key)
                if dtype == "bf16":
                    storages[key] = (np.frombuffer(raw, dtype="<u2").astype(np.uint32) << 16).view(np.float32)
                else:
                    storages[key] = np.frombuffer(raw, dtype=np.dtype(dtype))
            return storages[key]

        def rebuild_tensor(store, offset, size, stride, *_args):
            size, stride, offset = tuple(int(s) for s in size), tuple(int(s) for s in stride), int(offset)
            if len(size) != len(stride) or any(s < 0 for s in size) or any(s < 0 for s in stride):
                raise ConvertError("a tensor has an invalid shape")
            if 0 in size:
                return np.zeros(size, dtype=store.dtype)
            last = offset + sum((n - 1) * s for n, s in zip(size, stride))
            if offset < 0 or last >= store.size:
                raise ConvertError("a tensor points outside its data")
            view = np.lib.stride_tricks.as_strided(store[offset:], shape=size,
                                                   strides=tuple(s * store.itemsize for s in stride))
            return np.array(view)                    # own, contiguous copy

        class Restricted(pickle.Unpickler):
            def find_class(self, module, name):
                full = "%s.%s" % (module, name)
                if full == "collections.OrderedDict":
                    return OrderedDict
                if full == "torch._utils._rebuild_tensor_v2":
                    return rebuild_tensor
                if full == "torch._utils._rebuild_parameter":
                    return _rebuild_parameter
                if module == "torch" and name in STORAGE_DTYPES:
                    return _StorageType(STORAGE_DTYPES[name])
                raise pickle.UnpicklingError("refused: %s" % full)

            def persistent_load(self, pid):
                if not (isinstance(pid, tuple) and len(pid) == 5 and pid[0] == "storage"
                        and isinstance(pid[1], _StorageType)):
                    raise pickle.UnpicklingError("unexpected persistent id")
                return storage(str(pid[2]), pid[1].dtype)

        obj = Restricted(io.BytesIO(data)).load()
    if not isinstance(obj, dict) or not all(isinstance(k, str) and isinstance(v, np.ndarray) for k, v in obj.items()):
        raise ConvertError("the weights file isn't a plain state dict of tensors")
    return obj


def sinusoidal(num_positions, dim):
    """Marian's (and Hugging Face Marian's) position table: sines in the first half, cosines in the second."""
    positions = np.arange(num_positions)
    timescales = np.power(10000, 2 * (np.arange(dim) // 2) / dim)
    enc = np.expand_dims(positions, 1) / np.expand_dims(timescales, 0)
    table = np.zeros_like(enc)
    table[:, : dim // 2] = np.sin(enc[:, 0::2])
    table[:, dim // 2:] = np.cos(enc[:, 1::2])
    return table.astype(np.float32)


def hf_marian_spec(src_dir):
    """A CTranslate2 TransformerSpec from a Hugging Face Marian folder (config.json, vocab.json, pytorch_model.bin),
    mapped like CTranslate2's MarianMTLoader (post-norm, start from a zero embedding, <pad> removed)."""
    from ctranslate2.converters import utils
    from ctranslate2.specs import common_spec, transformer_spec
    src = Path(src_dir)
    cfg = json.loads((src / "config.json").read_text("utf-8"))
    if cfg.get("model_type") != "marian" or not cfg.get("is_encoder_decoder", True):
        raise ConvertError("not a Marian translation model")
    if cfg.get("normalize_before") or cfg.get("normalize_embedding"):
        raise ConvertError("unexpected Marian variant (pre-norm / embedding norm)")
    acts = {"swish": common_spec.Activation.SWISH, "silu": common_spec.Activation.SWISH,
            "relu": common_spec.Activation.RELU, "gelu": common_spec.Activation.GELU}
    if cfg.get("activation_function") not in acts:
        raise ConvertError("unsupported activation %r" % cfg.get("activation_function"))
    vocab = json.loads((src / "vocab.json").read_text("utf-8"))
    tokens = [t for t, _i in sorted(vocab.items(), key=lambda kv: kv[1])]
    if [vocab[t] for t in tokens] != list(range(len(tokens))):
        raise ConvertError("the vocabulary has gaps")
    sd = {k: v.astype(np.float32) if v.dtype.kind == "f" else v
          for k, v in read_torch_file(src / "pytorch_model.bin").items()}
    d, heads = int(cfg["d_model"]), int(cfg["encoder_attention_heads"])
    nenc, ndec = int(cfg["encoder_layers"]), int(cfg["decoder_layers"])
    used = set()

    def get(name, default=None):
        if name in sd:
            used.add(name)
            return sd[name]
        if default is not None:
            return default
        raise ConvertError("missing weight %s" % name)

    def lin(spec, name):
        spec.weight = get(name + ".weight")
        if name + ".bias" in sd:
            spec.bias = get(name + ".bias")

    def ln(spec, name):
        spec.gamma = get(name + ".weight")
        spec.beta = get(name + ".bias")

    def attention(spec, name, self_attention):
        parts = [common_spec.LinearSpec() for _ in range(3)]
        for part, proj in zip(parts, ("q_proj", "k_proj", "v_proj")):
            lin(part, name + proj)
        if self_attention:
            utils.fuse_linear(spec.linear[0], parts)
        else:
            utils.fuse_linear(spec.linear[0], parts[:1])
            utils.fuse_linear(spec.linear[1], parts[1:])
        lin(spec.linear[-1], name + "out_proj")

    shared = get("model.shared.weight", sd.get("model.encoder.embed_tokens.weight"))
    if shared.shape != (len(tokens), d):
        raise ConvertError("embedding shape %s doesn't match the vocabulary (%d) / d_model (%d)"
                           % (shared.shape, len(tokens), d))
    spec = transformer_spec.TransformerSpec.from_config(
        (nenc, ndec), heads, pre_norm=False, activation=acts[cfg["activation_function"]], layernorm_embedding=False)
    scale = math.sqrt(d) if cfg.get("scale_embedding") else 1.0
    positions = int(cfg.get("max_position_embeddings") or 512)

    enc = spec.encoder
    enc.scale_embeddings = scale
    enc.position_encodings.encodings = get("model.encoder.embed_positions.weight", sinusoidal(positions, d))
    enc.embeddings[0].weight = get("model.encoder.embed_tokens.weight", shared)
    for i, layer in enumerate(enc.layer):
        p = "model.encoder.layers.%d." % i
        attention(layer.self_attention, p + "self_attn.", True)
        ln(layer.self_attention.layer_norm, p + "self_attn_layer_norm")
        lin(layer.ffn.linear_0, p + "fc1")
        lin(layer.ffn.linear_1, p + "fc2")
        ln(layer.ffn.layer_norm, p + "final_layer_norm")

    dec = spec.decoder
    dec.start_from_zero_embedding = True
    dec.scale_embeddings = scale
    dec.position_encodings.encodings = get("model.decoder.embed_positions.weight", sinusoidal(positions, d))
    dec.embeddings.weight = get("model.decoder.embed_tokens.weight", shared)
    for i, layer in enumerate(dec.layer):
        p = "model.decoder.layers.%d." % i
        attention(layer.self_attention, p + "self_attn.", True)
        ln(layer.self_attention.layer_norm, p + "self_attn_layer_norm")
        attention(layer.attention, p + "encoder_attn.", False)
        ln(layer.attention.layer_norm, p + "encoder_attn_layer_norm")
        lin(layer.ffn.linear_0, p + "fc1")
        lin(layer.ffn.linear_1, p + "fc2")
        ln(layer.ffn.layer_norm, p + "final_layer_norm")
    dec.projection.weight = get("lm_head.weight", shared)
    bias = sd.get("final_logits_bias")
    if bias is not None:
        used.add("final_logits_bias")
        bias = bias.reshape(-1)
        if np.any(bias != 0):
            dec.projection.bias = bias

    # Hugging Face adds <pad> (the last token) only to start the decoder from a zero embedding, which CTranslate2
    # has its own option for: drop it so it can never be generated (as MarianMTLoader does)
    if tokens[-1] == "<pad>":
        tokens = tokens[:-1]
        n = len(tokens)
        for s in (enc.embeddings[0], dec.embeddings, dec.projection):
            if s.weight.shape[0] == n + 1:
                s.weight = s.weight[:-1]
            if isinstance(s, common_spec.LinearSpec) and s.has_bias() and s.bias.shape[0] == n + 1:
                s.bias = s.bias[:-1]
    left = [k for k in sd if k not in used and not k.endswith("embed_positions.weight")]
    if left:
        raise ConvertError("weights the model layout doesn't use: %s" % ", ".join(left[:5]))
    spec.register_source_vocabulary(tokens)
    spec.register_target_vocabulary(tokens)
    spec.config.unk_token = "<unk>"
    spec.config.eos_token = "</s>"
    spec.config.decoder_start_token = "</s>"
    spec.config.add_source_eos = True            # the worker passes plain SentencePiece pieces, as for OPUS-MT
    return spec


def marian_text_vocab(path):
    """Tokens of a Marian vocabulary file: YAML ("token: id", .yml / .yaml / .json) by CTranslate2's own reader, else
    Marian's plain text (one token per line, id = line number; a line may hold any character but a line break)."""
    from ctranslate2.converters import marian
    if Path(path).suffix.lower() in (".yml", ".yaml", ".json"):
        return marian.load_vocab(path)
    data = Path(path).read_bytes().decode("utf-8")
    if "\r" in data:
        raise ConvertError("unexpected carriage return in %s" % Path(path).name)
    tokens = data.split("\n")
    if tokens and tokens[-1] == "":
        tokens.pop()
    if not tokens or "" in tokens or len(set(tokens)) != len(tokens):
        raise ConvertError("%s: empty or repeated tokens" % Path(path).name)
    return tokens


def opus_mt_converter(src):
    """CTranslate2's OpusMTConverter, reading plain-text vocabularies too (marian_text_vocab), and checking each
    vocabulary against its own embedding (a separate-vocabulary model has encoder_Wemb / decoder_Wemb)."""
    from ctranslate2.converters import OpusMTConverter, marian

    class _Converter(OpusMTConverter):
        def _load(self):
            original = marian.load_vocab
            marian.load_vocab = marian_text_vocab        # (module-level reader, used by MarianConverter._load)
            try:
                spec = super()._load()
            finally:
                marian.load_vocab = original
            src_vocab, tgt_vocab = (marian_text_vocab(p) for p in (self._vocab_paths[0], self._vocab_paths[-1]))
            weights = np.load(self._model_path)
            names = set(weights.files)
            if "Wemb" in names:
                rows = {"source": weights["Wemb"].shape[0], "target": weights["Wemb"].shape[0]}
            else:
                rows = {"source": weights["encoder_Wemb"].shape[0], "target": weights["decoder_Wemb"].shape[0]}
            for side, vocab in (("source", src_vocab), ("target", tgt_vocab)):
                if len(vocab) != rows[side]:
                    raise ConvertError("%s vocabulary has %d tokens for %d embedding rows" % (side, len(vocab), rows[side]))
            return spec
    return _Converter(str(src))


CT2_FILES = ("model.bin", "config.json", "shared_vocabulary.json")


def _link_or_copy(a, b):
    """A hard link where the volume allows (the 3 GB model.bin isn't written twice), else a copy."""
    try:
        os.link(a, b)
    except OSError:
        shutil.copyfile(a, b)


def prebuilt(src, tmp):
    """Recipe "ct2" (RPTTS 0.9.3, MADLAD-400): the download already is a CTranslate2 model (checked by size and SHA-256
    before this runs). Its config must be a plain CTranslate2 one (JSON, no code), the files are linked into the new
    folder, and the one SentencePiece model serves as source.spm and target.spm (what the worker and
    rtts_translate.installed() look for)."""
    for name in CT2_FILES + ("spiece.model",):
        if not (src / name).is_file():
            raise FileNotFoundError("missing %s" % name)
    cfg = json.loads((src / "config.json").read_text("utf-8"))
    if not isinstance(cfg, dict) or "eos_token" not in cfg:
        raise ConvertError("config.json is not a CTranslate2 model config")
    tmp.mkdir(parents=True)
    for name in CT2_FILES:
        _link_or_copy(src / name, tmp / name)
    for name in ("source.spm", "target.spm"):
        shutil.copyfile(src / "spiece.model", tmp / name)


def convert(recipe, src_dir, out_dir, model_id, quantization="int8", extra=None, log=print):
    """Convert `src_dir` into `out_dir` (replaced). Returns the marker dict."""
    import ctranslate2
    from ctranslate2.converters import OpusMTConverter
    from ctranslate2.converters.converter import Converter

    src, out = Path(src_dir), Path(out_dir)
    tmp = out.with_name(out.name + ".converting")
    if tmp.exists():
        shutil.rmtree(tmp)
    t = time.perf_counter()
    if recipe == "opus-mt":
        opus_mt_converter(src).convert(str(tmp), quantization=quantization, force=True)
        spm = ("source.spm", "target.spm")
    elif recipe == "hf-marian":
        spec = hf_marian_spec(src)

        class _Spec(Converter):
            def _load(self):
                return spec
        _Spec().convert(str(tmp), quantization=quantization, force=True)
        spm = ("source.spm", "target.spm")
    elif recipe == "ct2":
        prebuilt(src, tmp)
        spm = ()
    else:
        raise ConvertError("unknown recipe %r" % recipe)
    for name in spm:
        shutil.copyfile(src / name, tmp / name)
    for name in ("LICENSE", "README.md"):            # licence / readme of the original (attribution)
        if (src / name).is_file():
            shutil.copyfile(src / name, tmp / ("ORIGINAL-" + name))
    info = extra or {}
    if info.get("licence"):                          # who made it, its licence, and that it was converted here
        (tmp / "NOTICE.txt").write_text(
            "%s\nAuthor: %s\nSource: %s\nLicence: %s\n\n%s See translate_worker/THIRD_PARTY_NOTICES.md.\n" % (
                model_id, info.get("author", "?"), info.get("home", "?"), info["licence"],
                "Downloaded as published (already a CTranslate2 model); the files are unchanged." if recipe == "ct2"
                else "Converted on this PC by RTTS Custom (translate_worker/convert.py) to a CTranslate2 %s model; "
                     "the weights are otherwise unchanged." % quantization), "utf-8")
    meta = {"id": model_id, "recipe": recipe, "recipe_version": RECIPE_VERSION, "quantization": quantization,
            "ctranslate2": ctranslate2.__version__, "converted": time.strftime("%Y-%m-%d %H:%M:%S"),
            "seconds": round(time.perf_counter() - t, 2),
            "size_bytes": sum(f.stat().st_size for f in tmp.iterdir() if f.is_file())}
    meta.update(extra or {})
    (tmp / MARKER).write_text(json.dumps(meta, indent=2), "utf-8")
    if out.exists():
        shutil.rmtree(out)
    # Windows can briefly deny a directory rename while a scanner has its newly written files open.
    for attempt in range(6):
        try:
            os.replace(tmp, out)
            break
        except PermissionError as error:
            if getattr(error, "winerror", None) not in (5, 32, 33) or attempt == 5:
                raise
            time.sleep(0.25 * (attempt + 1))
    log("Converted %s (%s) in %.1f s: %.1f MB" % (model_id, recipe, meta["seconds"], meta["size_bytes"] / 1e6))
    return meta
