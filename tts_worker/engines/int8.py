"""int8 weights (W8A16) for Qwen3-TTS's talker and code predictor: an experimental option ("weights": "int8"),
made at load time from the model's own bf16 weights (nothing is written to disk; the model files are untouched).

Each linear layer's weight becomes int8 with one fp32 scale per group of `group` weights (symmetric, round to
nearest: the per-layer error is about 0.5-0.9 % of the output, against ~10 % for 4-bit). Decoding (1-4 rows per
step, inside the CUDA graphs) uses the fused kernel in tts_worker/kernels/w8a16.cu, which reads half the bytes of
bf16; longer inputs (the prompt) are multiplied with the weight dequantized to bf16 on the spot.
"""
import os
import sys

import torch
import torch.nn.functional as F

KERNELS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "kernels")
_ext = None


def kernel():
    """The compiled w8a16 kernel (tts_worker/kernels/build_kernels.py builds it); ImportError if it isn't built."""
    global _ext
    if _ext is None:
        if KERNELS not in sys.path:
            sys.path.insert(0, KERNELS)
        import rtts_w8a16                       # needs torch imported first (its DLLs)
        _ext = rtts_w8a16
    return _ext


class Int8Linear(torch.nn.Module):
    def __init__(self, lin, group=128):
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
        self.ext = kernel()

    def dequantized(self):
        if self.wdtype == torch.bfloat16 and hasattr(self.ext, "w8_dequant"):       # fused, same values
            return self.ext.w8_dequant(self.q, self.s, self.group)
        w = self.q.float().reshape(self.out_features, -1, self.group) * self.s.unsqueeze(2)
        return w.reshape(self.out_features, self.in_features).to(self.wdtype)

    def forward(self, x):
        shape = x.shape
        x2 = x.reshape(-1, self.in_features)
        if x2.shape[0] <= 4 and x2.dtype == torch.bfloat16:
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
        return "%d -> %d, int8, group %d" % (self.in_features, self.out_features, self.group)


LINEARS = (("self_attn", ("q_proj", "k_proj", "v_proj", "o_proj")), ("mlp", ("gate_proj", "up_proj", "down_proj")))


def quantize_layers(layers, group=128):
    """Replace the attention and MLP linears of every decoder layer in `layers` with Int8Linear; returns the
    number of weights converted."""
    count = 0
    for layer in layers:
        for part_name, names in LINEARS:
            part = getattr(layer, part_name)
            for name in names:
                lin = getattr(part, name)
                if isinstance(lin, torch.nn.Linear):
                    count += lin.weight.numel()
                    setattr(part, name, Int8Linear(lin, group))
                    del lin
    return count
