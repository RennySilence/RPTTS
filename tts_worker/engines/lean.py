"""Keeping on the graphics card only what making speech needs ("lean" loading, on by default; the engines' "lean"
option = false loads everything as before).

Why it can't change the sound: a table lookup is a plain copy of the same rows wherever the table is, and the parts
taken off the card are never used for the built-in voices. Measured with benchmarks/checks/lean_parity.py (fixed
seeds, lean off vs on, 8 clips per model, 2026-11-30), card memory once loaded:

  Qwen3-TTS 1.7B  5482 -> 4770 MB (-712)   audio bit-identical (8/8)
  Qwen3-TTS 0.6B  3540 -> 2848 MB (-692)   audio bit-identical (8/8)
  Chatterbox Turbo 3892 -> 3010 MB (-882)  same lengths; 7/8 bit-identical, 1 within 7.7e-6
  Chatterbox Nano 3270 -> 2484 MB (-786)   same lengths; 6/8 bit-identical, 2 within 6.2e-5
  Chatterbox      4106 -> 3602 MB (-504)   same lengths; 5/8 bit-identical, 3 within 1.1e-4

Chatterbox's own runs already differ this much without the change (two processes with lean off: Standard 4 clips
within 1.1e-4; the same clip twice in one process: Turbo, Nano and Standard each had some), so those differences
are its existing float-level non-determinism (about -80 dBFS at most), not lean loading. First piece unchanged.
"""

import torch
import torch.nn.functional as F


class RamEmbedding(torch.nn.Module):
    """An embedding table kept in RAM instead of video memory.

    Text-token tables are big (Qwen3-TTS: 151,936 x 2,048 = 594 MB; Chatterbox Turbo's T3: 196 MB) but only looked
    up when a message starts, a few dozen rows at a time, so the rows are copied to the card on the spot (well under
    a millisecond). The table is a plain attribute, not a parameter or buffer, so a later model.to(device) or
    .half() leaves it where and as it is."""

    def __init__(self, emb, device):
        super().__init__()
        self.table = emb.weight.detach().to("cpu", copy=True)
        self.out_device = torch.device(device)
        self.num_embeddings, self.embedding_dim = self.table.shape

    def forward(self, ids):
        return F.embedding(ids.to("cpu"), self.table).to(self.out_device)

    def extra_repr(self):
        return "%d, %d, in RAM (%s)" % (self.num_embeddings, self.embedding_dim, self.table.dtype)


class Removed(torch.nn.Module):
    """Stands in for a part of a model that making speech never uses (a training-only head, the encoders that turn a
    reference recording into a voice). Calling it says so instead of failing somewhere obscure. `device` keeps an
    empty parameter there, for code that reads a model's device from that part's parameters (S3Gen.device reads
    its speech tokenizer's)."""

    def __init__(self, what, device=None):
        super().__init__()
        self.what = what
        if device is not None:
            self.anchor = torch.nn.Parameter(torch.zeros(0, device=device), requires_grad=False)

    def forward(self, *args, **kwargs):
        raise RuntimeError("%s isn't loaded (the worker's lean mode: it isn't needed for the built-in voices). "
                           "Load the engine with the option lean=false to use it." % self.what)

    def extra_repr(self):
        return "removed: %s" % self.what


def module_mb(module):
    """Megabytes of parameters and buffers a module holds on the graphics card."""
    n = 0
    for t in list(module.parameters()) + list(module.buffers()):
        if t.is_cuda:
            n += t.numel() * t.element_size()
    return n / 2 ** 20


def free_cached():
    if torch.cuda.is_available():
        torch.cuda.synchronize()
        torch.cuda.empty_cache()
