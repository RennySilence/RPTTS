"""SNAC 24 kHz decoder (Orpheus sound codes -> audio) in PyTorch, so it can run on the graphics card next to RVC.

The network is the one in models\\snac_24khz_decoder.onnx (onnx-community/snac_24khz-ONNX, from hubertsiuzdak/snac,
MIT), and its weights are read straight from that file: a small protobuf reader that only extracts tensors (nothing
in the file is executed) and maps them to layers in graph order. With the noise switched off, the output matches
ONNX Runtime's.

SNAC's three code layers per frame: 1 coarse, 2 middle and 4 fine codes; each frame becomes 2048 samples.
"""

import struct

import numpy as np
import torch
from torch import nn
from torch.nn import functional as F

FRAME = 2048                      # samples per frame of 7 codes
STRIDES = (4, 2, 1)               # repeats of each code layer's embeddings to line them up
BLOCKS = ((8, 16), (8, 16), (4, 8), (2, 4))       # (stride, kernel) of the four upsampling blocks
DILATIONS = (1, 3, 9)


# ------------------------------------------------------------------ reading the ONNX file
def _varint(b, i):
    r = s = 0
    while True:
        c = b[i]
        i += 1
        r |= (c & 0x7F) << s
        if c < 0x80:
            return r, i
        s += 7


def _fields(b):
    i = 0
    while i < len(b):
        key, i = _varint(b, i)
        field, wire = key >> 3, key & 7
        if wire == 0:
            v, i = _varint(b, i)
        elif wire == 1:
            v, i = b[i:i + 8], i + 8
        elif wire == 2:
            n, i = _varint(b, i)
            v, i = b[i:i + n], i + n
        elif wire == 5:
            v, i = b[i:i + 4], i + 4
        else:
            raise ValueError("unsupported protobuf wire type %d" % wire)
        yield field, wire, v


def _tensor(b):
    dims, dtype, name, raw = [], None, "", None
    for f, w, v in _fields(b):
        if f == 1:
            if w == 0:
                dims.append(v)
            else:
                j = 0
                while j < len(v):
                    x, j = _varint(v, j)
                    dims.append(x)
        elif f == 2:
            dtype = v
        elif f == 8:
            name = bytes(v).decode()
        elif f == 9:
            raw = v
    return name, dims, dtype, raw


def _node(b):
    inputs, outputs, op = [], [], ""
    for f, _w, v in _fields(b):
        if f == 1:
            inputs.append(bytes(v).decode())
        elif f == 2:
            outputs.append(bytes(v).decode())
        elif f == 4:
            op = bytes(v).decode()
    return op, inputs, outputs


def read_weights(path):
    """[(op, [float32 weight arrays])] for the layers that have weights, in graph order."""
    data = memoryview(open(path, "rb").read())
    graph = next(v for f, _w, v in _fields(data) if f == 7)
    nodes, inits = [], {}
    for f, _w, v in _fields(graph):
        if f == 1:
            nodes.append(_node(v))
        elif f == 5:
            name, dims, dtype, raw = _tensor(v)
            if dtype == 1 and raw is not None:             # float32
                inits[name] = np.frombuffer(raw, dtype=np.float32).reshape(dims).copy()
    out = []
    for op, inputs, _outputs in nodes:
        weights = [inits[x] for x in inputs if x in inits]
        if weights:
            out.append((op, weights))
    return out


# ------------------------------------------------------------------ the network
class Snake(nn.Module):
    """x + r * sin(a * x)^2 (r = 1 / a, stored in the file)."""

    def __init__(self, channels):
        super().__init__()
        self.alpha = nn.Parameter(torch.zeros(1, channels, 1))
        self.recip = nn.Parameter(torch.zeros(1, channels, 1))

    def forward(self, x):
        s = torch.sin(self.alpha * x)
        return x + self.recip * s * s


class ResidualUnit(nn.Module):
    def __init__(self, channels, dilation):
        super().__init__()
        self.snake1 = Snake(channels)
        self.dconv = nn.Conv1d(channels, channels, 7, dilation=dilation, padding=3 * dilation, groups=channels)
        self.snake2 = Snake(channels)
        self.conv = nn.Conv1d(channels, channels, 1)

    def forward(self, x):
        return x + self.conv(self.snake2(self.dconv(self.snake1(x))))


class Block(nn.Module):
    def __init__(self, in_channels, out_channels, stride, kernel):
        super().__init__()
        self.snake = Snake(in_channels)
        self.up = nn.ConvTranspose1d(in_channels, out_channels, kernel, stride, padding=(kernel - stride) // 2)
        self.noise = nn.Conv1d(out_channels, out_channels, 1, bias=False)
        self.units = nn.ModuleList([ResidualUnit(out_channels, d) for d in DILATIONS])
        self.stride = stride

    def forward(self, x, noise):
        x = self.up(self.snake(x))
        x = x + noise * self.noise(x)
        for unit in self.units:
            x = unit(x)
        return x


class SnacDecoder(nn.Module):
    def __init__(self, codebook=4096, codebook_dim=8, latent=768, channels=1024):
        super().__init__()
        self.codebooks = nn.ParameterList([nn.Parameter(torch.zeros(codebook, codebook_dim)) for _ in STRIDES])
        self.out_proj = nn.ModuleList([nn.Conv1d(codebook_dim, latent, 1) for _ in STRIDES])
        self.conv_in = nn.Conv1d(latent, latent, 7, padding=3, groups=latent)
        self.conv_up = nn.Conv1d(latent, channels, 1)
        blocks, c = [], channels
        for stride, kernel in BLOCKS:
            blocks.append(Block(c, c // 2, stride, kernel))
            c //= 2
        self.blocks = nn.ModuleList(blocks)
        self.snake_out = Snake(c)
        self.conv_out = nn.Conv1d(c, 1, 7, padding=3)
        # noise samples needed per input frame, one tensor per block (used by forward)
        self.noise_scales = tuple(int(np.prod([s for s, _k in BLOCKS[:i + 1]])) for i in range(len(BLOCKS)))

    def noise_lengths(self, frames):
        """How many noise samples each block takes for `frames` frames (4 latent steps per frame)."""
        return [frames * 4 * s for s in self.noise_scales]

    def forward(self, c0, c1, c2, noise):
        """codes (1, F), (1, 2F), (1, 4F) int64 and noise: a list of (1, 1, n) per block -> (F * 2048,) audio."""
        z = 0
        for codes, book, proj, stride in zip((c0, c1, c2), self.codebooks, self.out_proj, STRIDES):
            e = proj(book[codes].transpose(1, 2))
            if stride > 1:
                b, ch, n = e.shape
                e = e.unsqueeze(-1).expand(b, ch, n, stride).reshape(b, ch, n * stride)
            z = z + e
        x = self.conv_up(self.conv_in(z))
        for block, eps in zip(self.blocks, noise):
            x = block(x, eps)
        return torch.tanh(self.conv_out(self.snake_out(x))).reshape(-1)


def load(path, device, half=False):
    """Build the decoder and fill it from the ONNX file, layer by layer in graph order."""
    net = SnacDecoder()
    weights = read_weights(path)
    params = {}
    snake_alpha, snake_recip, convs = [], [], []
    for op, w in weights:
        if op == "Gather" and w[0].ndim == 2 and w[0].shape == (4096, 8):
            params.setdefault("codebooks", []).append(w[0])
        elif op in ("Conv", "ConvTranspose"):
            convs.append(w)
        elif op == "Mul" and len(w) == 1 and w[0].ndim == 3 and w[0].shape[0] == 1 and w[0].shape[2] == 1:
            (snake_alpha if len(snake_alpha) == len(snake_recip) else snake_recip).append(w[0])
    snakes, layers = [], []
    layers += [net.out_proj[0], net.out_proj[1], net.out_proj[2], net.conv_in, net.conv_up]
    for block in net.blocks:
        snakes.append(block.snake)
        layers += [block.up, block.noise]
        for unit in block.units:
            snakes += [unit.snake1, unit.snake2]
            layers += [unit.dconv, unit.conv]
    snakes.append(net.snake_out)
    layers.append(net.conv_out)
    if len(params.get("codebooks", ())) != 3 or len(convs) != len(layers) or len(snake_alpha) != len(snakes) \
            or len(snake_recip) != len(snakes):
        raise ValueError("This SNAC file doesn't have the expected layers (%d convolutions, %d activations)"
                         % (len(convs), len(snake_alpha)))
    with torch.no_grad():
        for book, w in zip(net.codebooks, params["codebooks"]):
            book.copy_(torch.from_numpy(w))
        for layer, w in zip(layers, convs):
            if tuple(layer.weight.shape) != w[0].shape or (layer.bias is not None) != (len(w) == 2):
                raise ValueError("SNAC layer shape mismatch: %s vs %s" % (tuple(layer.weight.shape), w[0].shape))
            layer.weight.copy_(torch.from_numpy(w[0]))
            if layer.bias is not None:
                layer.bias.copy_(torch.from_numpy(w[1]))
        for snake, a, r in zip(snakes, snake_alpha, snake_recip):
            snake.alpha.copy_(torch.from_numpy(a))
            snake.recip.copy_(torch.from_numpy(r))
    net = net.half() if half else net.float()
    return net.to(device).eval()


def split_codes(frames):
    """frames (F, 7) -> the three code layers: 1 coarse, 2 middle, 4 fine codes per frame."""
    f = np.asarray(frames, dtype=np.int64).reshape(-1, 7)
    return (f[:, 0].reshape(1, -1), f[:, [1, 4]].reshape(1, -1), f[:, [2, 3, 5, 6]].reshape(1, -1))
