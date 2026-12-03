"""HuBERT / ContentVec base (the speech-feature model every RVC voice is trained on), without fairseq.

RVC loads hubert_base.pt with fairseq, which needs Python 3.10 or older, a C++ build, and a full (unsafe) pickle
load. This is the same network written in plain PyTorch: the conv feature extractor, the positional conv, and
the post-LayerNorm transformer layers of fairseq's HubertModel, with the same layer names. convert() reads the
fairseq checkpoint once through safeload (tensors only) and writes .safetensors; load() reads that.

RVC v1 voices use layer 9 + final_proj (256-dim features), v2 voices layer 12 (768-dim).
"""

import math

import torch
from torch import nn
from torch.nn import functional as F

STRIDES = (5, 2, 2, 2, 2, 2, 2)          # fairseq's default conv_feature_layers: [(512,10,5)] + [(512,3,2)]*4 + [(512,2,2)]*2
KERNELS = (10, 3, 3, 3, 3, 2, 2)


class FeatureExtractor(nn.Module):
    """ConvFeatureExtractionModel, mode "default": GroupNorm after the first conv only."""

    def __init__(self, dim=512):
        super().__init__()
        self.conv_layers = nn.ModuleList()
        in_d = 1
        for i, (k, s) in enumerate(zip(KERNELS, STRIDES)):
            mods = [nn.Conv1d(in_d, dim, k, stride=s, bias=False), nn.Identity()]   # [1] was dropout
            if i == 0:
                mods.append(nn.GroupNorm(dim, dim, affine=True))
            self.conv_layers.append(nn.Sequential(*mods))
            in_d = dim

    def forward(self, x):
        x = x.unsqueeze(1)
        for i, block in enumerate(self.conv_layers):
            x = block[0](x)
            if i == 0:                        # Fp32GroupNorm
                gn = block[2]
                x = F.group_norm(x.float(), gn.num_groups, gn.weight.float(), gn.bias.float(), gn.eps).type_as(x)
            x = F.gelu(x)
        return x


class SelfAttention(nn.Module):
    def __init__(self, dim, heads):
        super().__init__()
        self.heads = heads
        self.k_proj = nn.Linear(dim, dim)
        self.v_proj = nn.Linear(dim, dim)
        self.q_proj = nn.Linear(dim, dim)
        self.out_proj = nn.Linear(dim, dim)

    def forward(self, x):
        b, t, c = x.shape
        h = self.heads

        def split(y):
            return y.view(b, t, h, c // h).transpose(1, 2)

        y = F.scaled_dot_product_attention(split(self.q_proj(x)), split(self.k_proj(x)), split(self.v_proj(x)))
        return self.out_proj(y.transpose(1, 2).reshape(b, t, c))


class EncoderLayer(nn.Module):
    """TransformerSentenceEncoderLayer with layer_norm_first=False (post-LN), GELU feed-forward."""

    def __init__(self, dim, heads, ffn):
        super().__init__()
        self.self_attn = SelfAttention(dim, heads)
        self.self_attn_layer_norm = nn.LayerNorm(dim)
        self.fc1 = nn.Linear(dim, ffn)
        self.fc2 = nn.Linear(ffn, dim)
        self.final_layer_norm = nn.LayerNorm(dim)

    def forward(self, x):
        x = self.self_attn_layer_norm(x + self.self_attn(x))
        h = F.gelu(self.fc1(x).float()).type_as(x)
        return self.final_layer_norm(x + self.fc2(h))


class Encoder(nn.Module):
    def __init__(self, dim, layers, heads, ffn, conv_pos, conv_pos_groups):
        super().__init__()
        self.conv_pos = conv_pos
        self.pos_conv = nn.Sequential(nn.Conv1d(dim, dim, conv_pos, padding=conv_pos // 2, groups=conv_pos_groups))
        self.layers = nn.ModuleList([EncoderLayer(dim, heads, ffn) for _ in range(layers)])
        self.layer_norm = nn.LayerNorm(dim)

    def forward(self, x, output_layer):
        x_conv = self.pos_conv(x.transpose(1, 2))
        if self.conv_pos % 2 == 0:            # SamePad: drop the extra frame an even kernel adds
            x_conv = x_conv[:, :, :-1]
        x = x + F.gelu(x_conv).transpose(1, 2)
        x = self.layer_norm(x)                # layer_norm_first=False: the norm comes before the layers
        for layer in self.layers[:output_layer]:
            x = layer(x)
        return x


class Hubert(nn.Module):
    def __init__(self, dim=768, layers=12, heads=12, ffn=3072, conv_pos=128, conv_pos_groups=16, final_dim=256,
                 extractor_dim=512):
        super().__init__()
        self.feature_extractor = FeatureExtractor(extractor_dim)
        self.layer_norm = nn.LayerNorm(extractor_dim)
        self.post_extract_proj = nn.Linear(extractor_dim, dim)
        self.encoder = Encoder(dim, layers, heads, ffn, conv_pos, conv_pos_groups)
        self.final_proj = nn.Linear(dim, final_dim)

    @torch.no_grad()
    def features(self, wav, version="v2"):
        """wav: (batch, samples) at 16 kHz -> (batch, frames, 768 for v2 / 256 for v1), 50 frames per second."""
        x = self.feature_extractor(wav).transpose(1, 2)
        x = self.post_extract_proj(self.layer_norm(x))
        if version == "v1":
            return self.final_proj(self.encoder(x, 9))
        return self.encoder(x, 12)


def _shape_config(sd):
    """Network sizes read from the weights themselves."""
    layers = 1 + max(int(k.split(".")[2]) for k in sd if k.startswith("encoder.layers."))
    dim = int(sd["post_extract_proj.weight"].shape[0])
    return dict(dim=dim, layers=layers, heads=dim // 64, ffn=int(sd["encoder.layers.0.fc1.weight"].shape[0]),
                conv_pos=int(sd["encoder.pos_conv.0.weight"].shape[2]),
                conv_pos_groups=dim // int(sd["encoder.pos_conv.0.weight"].shape[1]),
                final_dim=int(sd["final_proj.weight"].shape[0]),
                extractor_dim=int(sd["post_extract_proj.weight"].shape[1]))


def convert(pt_path):
    """fairseq hubert_base.pt -> (state dict for Hubert, config). Opened with safeload (tensors only)."""
    from safeload import ModelError, safe_torch_load
    ckpt = safe_torch_load(pt_path, inert=("fairseq.data.dictionary.Dictionary",))
    model_cfg = ((ckpt.get("cfg") or {}).get("model") or {}) if isinstance(ckpt.get("cfg"), dict) else {}
    for key, want in (("extractor_mode", "default"), ("layer_norm_first", False), ("conv_bias", False)):
        if key in model_cfg and model_cfg[key] != want:
            raise ModelError("Unsupported HuBERT checkpoint: %s=%r" % (key, model_cfg[key]))
    src = ckpt["model"]
    sd = {}
    for k, v in src.items():
        if k in ("mask_emb", "label_embs_concat") or not torch.is_tensor(v):
            continue
        if k == "encoder.pos_conv.0.weight_g" or k == "encoder.pos_conv.0.weight_v":
            continue
        sd[k] = v
    # the positional conv uses weight norm over dim 2 (one norm per kernel tap): fold it into a plain weight
    g = src["encoder.pos_conv.0.weight_g"].float()
    v = src["encoder.pos_conv.0.weight_v"].float()
    sd["encoder.pos_conv.0.weight"] = v * (g / v.pow(2).sum(dim=(0, 1), keepdim=True).sqrt())
    cfg = _shape_config(sd)
    net = Hubert(**cfg)
    expected = net.state_dict()
    missing = [k for k in expected if k not in sd]
    extra = [k for k in sd if k not in expected]
    if missing or extra:
        raise ModelError("HuBERT layers don't match (missing %s, unexpected %s)" % (missing[:3], extra[:3]))
    for k, t in expected.items():
        if tuple(sd[k].shape) != tuple(t.shape):
            raise ModelError("HuBERT layer %s has shape %s, expected %s" % (k, tuple(sd[k].shape), tuple(t.shape)))
    kernels = tuple(int(sd["feature_extractor.conv_layers.%d.0.weight" % i].shape[2]) for i in range(len(KERNELS)))
    if kernels != KERNELS:
        raise ModelError("Unsupported HuBERT feature extractor (kernels %s)" % (kernels,))
    return {k: t.contiguous() for k, t in sd.items()}, cfg


def load(path, device, half):
    """Load the converted .safetensors HuBERT onto device (fp16 if half)."""
    from safetensors.torch import load_file
    sd = load_file(str(path))
    net = Hubert(**_shape_config(sd))
    net.load_state_dict(sd, strict=True)
    net = net.half() if half else net.float()
    return net.to(device).eval()


def frames_for(samples):
    """How many feature frames the conv stack makes from `samples` audio samples."""
    n = samples
    for k, s in zip(KERNELS, STRIDES):
        n = math.floor((n - k) / s) + 1
    return n
