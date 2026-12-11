"""int8 weights (W8A16) for Qwen3-TTS's talker and code predictor: an experimental option ("weights": "int8"),
made at load time from the model's own bf16 weights (nothing is written to disk; the model files are untouched).

Each linear layer's weight becomes int8 with one fp32 scale per group of `group` weights (symmetric, round to
nearest: the per-layer error is about 0.5-0.9 % of the output, against ~10 % for 4-bit). Decoding (1-4 rows per
step, inside the CUDA graphs) uses the fused kernel in tts_worker/kernels/w8a16.cu, which reads half the bytes of
bf16; longer inputs (the prompt) are multiplied with the weight dequantized to bf16 on the spot.

RPTTS session 39 (experimental AMD): a ROCm build of PyTorch loads the same kernel built for HIP (rtts_w8a16_hip, see
build_kernels.py; it is checked against PyTorch's own arithmetic before it is used). Without it the int8 weights stay
(the ~1 GB saving) and every product uses the dequantize-on-the-spot path ("torch"): the same arithmetic as the prompt
path, so the same voice, only slower than the fused kernel. The option int8_kernel = "torch" forces that path on an
NVIDIA card too (how it was measured on the development PC); on NVIDIA, a missing kernel still means bf16 as before.
"""
import os
import sys

import torch
import torch.nn.functional as F

KERNELS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "kernels")
_ext = None


def hip_build():
    return bool(getattr(torch.version, "hip", None))


def kernel():
    """The compiled w8a16 kernel (tts_worker/kernels/build_kernels.py builds it); ImportError if it isn't built.
    RPTTS session 39: a ROCm build of PyTorch loads the HIP build (rtts_w8a16_hip), never the CUDA one."""
    global _ext
    if _ext is None:
        if KERNELS not in sys.path:
            sys.path.insert(0, KERNELS)
        if hip_build():
            import rtts_w8a16_hip as mod        # needs torch imported first (its DLLs)
        else:
            import rtts_w8a16 as mod
        _ext = mod
    return _ext


def reference_mm(x, q, s, group):
    """PyTorch's own arithmetic for w8a16_mm: x @ (q * s).T with the weight rounded to x's dtype once."""
    n, k = q.shape
    w = (q.float().reshape(n, k // group, group) * s.unsqueeze(2)).reshape(n, k).to(x.dtype)
    return F.linear(x, w)


def self_test(ext, device="cuda"):
    """Checks a kernel build against reference_mm on random data of the shapes it serves (1-4 rows, group 128):
    (ok, worst relative error). A kernel built for another card, or wrongly, fails here and is never used."""
    g = torch.Generator(device="cpu").manual_seed(1234)
    worst = 0.0
    for m, n, k in ((1, 256, 512), (2, 384, 1024), (4, 128, 2048)):
        x = torch.randn(m, k, generator=g).to(device, torch.bfloat16)
        q = torch.randint(-127, 128, (n, k), generator=g, dtype=torch.int8).to(device)
        sc = (torch.rand(n, k // 128, generator=g) * 0.02 + 1e-4).to(device)
        want = reference_mm(x, q, sc, 128).float()
        got = ext.w8a16_mm(x.contiguous(), q.contiguous(), sc.contiguous(), 128).float()
        err = float((got - want).abs().max() / want.abs().max().clamp(min=1e-6))
        worst = max(worst, err)
        if hasattr(ext, "w8_dequant"):
            ref = (q.float().reshape(n, k // 128, 128) * sc.unsqueeze(2)).reshape(n, k).to(torch.bfloat16)
            if not torch.equal(ext.w8_dequant(q, sc, 128), ref):
                return False, 1.0
    return worst < 2e-2, worst


def choose(mode, log):
    """Which int8 path to use: (extension module or None for the PyTorch path, label). mode = the int8_kernel
    option: "auto" (the kernel; on a ROCm build the PyTorch path when the HIP kernel is missing or fails its check),
    "torch" (the PyTorch path anywhere). On a CUDA build "auto" raises ImportError without the kernel (bf16)."""
    mode = (mode or "auto").lower()
    if mode == "torch":
        return None, "torch"
    try:
        ext = kernel()
    except Exception as err:
        if not hip_build():
            raise
        log("int8: no HIP kernel (%r): the int8 weights use PyTorch's dequantize + matmul" % err)
        return None, "torch"
    if hip_build():
        try:
            ok, err = self_test(ext)
        except Exception as e:
            ok, err = False, repr(e)
        if not ok:
            log("int8: the HIP kernel failed its check (%s): using PyTorch's dequantize + matmul" % err)
            return None, "torch"
        log("int8: HIP kernel checked (worst relative error %.2e)" % err)
        return ext, "hip"
    return ext, "kernel"


class Int8Linear(torch.nn.Module):
    def __init__(self, lin, group=128, ext="auto"):
        super().__init__()
        w = lin.weight.detach()
        n, k = w.shape
        g = group if group and k % group == 0 and group % 16 == 0 else k
        wf = w.float().reshape(n, k // g, g)
        s = wf.abs().amax(dim=2).clamp(min=1e-12) / 127.0
        q = torch.round(wf / s.unsqueeze(2)).clamp(-127, 127).to(torch.int8).reshape(n, k)
        self.register_buffer("q", q.contiguous())
        self.register_buffer("s", s.float().contiguous())
        self.bias = None if lin.bias is None else torch.nn.Parameter(lin.bias.detach().clone(), requires_grad=False)
        self.in_features, self.out_features, self.group, self.wdtype = k, n, g, w.dtype
        self.ext = kernel() if ext == "auto" else ext       # None: the PyTorch path (session 39)

    def dequantized(self):
        if self.ext is not None and self.wdtype == torch.bfloat16 and hasattr(self.ext, "w8_dequant"):  # fused
            return self.ext.w8_dequant(self.q, self.s, self.group)
        w = self.q.float().reshape(self.out_features, -1, self.group) * self.s.unsqueeze(2)
        return w.reshape(self.out_features, self.in_features).to(self.wdtype)

    def forward(self, x):
        shape = x.shape
        x2 = x.reshape(-1, self.in_features)
        if self.ext is not None and x2.shape[0] <= 4 and x2.dtype == torch.bfloat16:
            x2 = x2.contiguous()
            if x2.data_ptr() % 16:
                x2 = x2.clone()
            y = self.ext.w8a16_mm(x2, self.q, self.s, self.group)
        else:
            y = F.linear(x2, self.dequantized())
        if self.bias is not None:
            y = y + self.bias
        return y.reshape(*shape[:-1], self.out_features)

    def extra_repr(self):
        return "%d -> %d, int8, group %d%s" % (self.in_features, self.out_features, self.group,
                                               "" if self.ext is not None else ", PyTorch path")


LINEARS = (("self_attn", ("q_proj", "k_proj", "v_proj", "o_proj")), ("mlp", ("gate_proj", "up_proj", "down_proj")))


def quantize_layers(layers, group=128, ext="auto"):
    """Replace the attention and MLP linears of every decoder layer in `layers` with Int8Linear; returns the
    number of weights converted. ext: the kernel module, None (PyTorch path) or "auto" (kernel())."""
    count = 0
    for layer in layers:
        for part_name, names in LINEARS:
            part = getattr(layer, part_name)
            for name in names:
                lin = getattr(part, name)
                if isinstance(lin, torch.nn.Linear):
                    count += lin.weight.numel()
                    setattr(part, name, Int8Linear(lin, group, ext))
                    del lin
    return count
