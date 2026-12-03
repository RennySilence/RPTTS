"""Chatterbox Turbo / Nano's T3 (a GPT-2 backbone) decoding one speech token per step, captured as a CUDA graph.

Hugging Face's GPT-2 makes one speech token in about 11 ms on an RTX 4060 Ti (Turbo), almost all of it Python and
kernel-launch overhead (Windows' WDDM makes each launch expensive). Here the whole step runs as one CUDA graph:

    previous token -> speech embedding + position embedding -> 24 GPT-2 blocks over a fixed-size KV cache
    -> speech head -> Resemble's sampling (temperature, top-k, top-p, repetition penalty, in that order) -> token

Same weights, same maths (GPT-2's attention, gelu_new MLP, layer norms), same sampling rules as
ChatterboxTurboTTS / T3.inference_turbo; the random draws differ, as any two runs do. The prompt (the voice's
speech tokens + the text) still goes through Hugging Face's model once, and its keys / values are copied into the
fixed cache. Positions past the cache size end the message (more than 30 s of speech; RTTS messages are far shorter).
"""

import torch
import torch.nn.functional as F


class GPT2StepGraph:
    def __init__(self, t3, max_len=1280, temperature=0.8, top_k=1000, top_p=0.95, repetition_penalty=1.2,
                 graphs=True, log=None):
        tf = t3.tfmr
        cfg = tf.config
        self.t3 = t3
        self.tf = tf
        self.dev = t3.device
        self.dtype = next(tf.parameters()).dtype
        self.L, self.H = cfg.n_layer, cfg.n_head
        self.C = cfg.n_embd
        self.Dh = self.C // self.H
        self.max_len = int(min(max_len, cfg.n_positions))
        self.vocab = t3.speech_head.out_features
        self.temperature, self.top_k, self.top_p, self.penalty = temperature, top_k, top_p, repetition_penalty
        self.log = log or (lambda *a: None)
        d, dt = self.dev, self.dtype
        self.k = torch.zeros(self.L, 1, self.H, self.max_len, self.Dh, device=d, dtype=dt)
        self.v = torch.zeros_like(self.k)
        self.mask = torch.full((1, 1, 1, self.max_len), float("-inf"), device=d, dtype=dt)
        self.tok = torch.zeros(1, 1, dtype=torch.long, device=d)       # the token fed in
        self.pos = torch.zeros(1, dtype=torch.long, device=d)           # its position
        self.seen = torch.zeros(1, self.vocab, dtype=torch.bool, device=d)   # tokens made so far (penalty)
        self.out = torch.zeros(1, 1, dtype=torch.long, device=d)        # the token sampled
        self.logits = torch.zeros(1, self.vocab, device=d)               # its raw logits (for checks)
        self.graph = None
        if graphs and d.type == "cuda":
            self._capture()

    # ---------------------------------------------------------------- the step
    @torch.inference_mode()
    def _step(self):
        tf, t3 = self.tf, self.t3
        self.mask.index_fill_(3, self.pos, 0.0)                         # this position is now visible
        x = t3.speech_emb(self.tok) + tf.wpe(self.pos).view(1, 1, -1)
        for i, blk in enumerate(tf.h):
            h = blk.ln_1(x)
            q, k, v = blk.attn.c_attn(h).split(self.C, dim=2)
            q = q.view(1, 1, self.H, self.Dh).transpose(1, 2)
            k = k.view(1, 1, self.H, self.Dh).transpose(1, 2)
            v = v.view(1, 1, self.H, self.Dh).transpose(1, 2)
            self.k[i].index_copy_(2, self.pos, k)
            self.v[i].index_copy_(2, self.pos, v)
            a = F.scaled_dot_product_attention(q, self.k[i], self.v[i], attn_mask=self.mask)
            x = x + blk.attn.c_proj(a.transpose(1, 2).reshape(1, 1, self.C))
            x = x + blk.mlp(blk.ln_2(x))
        logits = t3.speech_head(tf.ln_f(x))[:, -1, :].float()
        self.logits.copy_(logits)
        nxt = self._sample(logits)
        self.out.copy_(nxt)
        self.seen.scatter_(1, nxt, True)
        self.tok.copy_(nxt)
        self.pos.add_(1)

    def _sample(self, scores):
        """transformers' TemperatureLogitsWarper, TopKLogitsWarper, TopPLogitsWarper and
        RepetitionPenaltyLogitsProcessor, in the order inference_turbo builds them, then a draw."""
        if self.temperature > 0 and self.temperature != 1.0:
            scores = scores / self.temperature
        if self.top_k > 0:
            kth = torch.topk(scores, min(self.top_k, scores.size(-1)))[0][..., -1, None]
            scores = scores.masked_fill(scores < kth, float("-inf"))
        if self.top_p < 1.0:
            sorted_logits, sorted_idx = torch.sort(scores, descending=False)
            cum = sorted_logits.softmax(dim=-1).cumsum(dim=-1)
            remove = cum <= (1 - self.top_p)
            remove[..., -1:] = False
            scores = scores.masked_fill(remove.scatter(1, sorted_idx, remove), float("-inf"))
        if self.penalty != 1.0:
            pen = torch.where(scores < 0, scores * self.penalty, scores / self.penalty)
            scores = torch.where(self.seen, pen, scores)
        return torch.multinomial(F.softmax(scores, dim=-1), num_samples=1)

    def _capture(self):
        try:
            self.pos.fill_(self.max_len - 2)          # warm-up steps at the far end, cleared below
            s = torch.cuda.Stream()
            s.wait_stream(torch.cuda.current_stream())
            with torch.cuda.stream(s):
                for _ in range(3):
                    self.pos.fill_(self.max_len - 2)
                    self._step()
            torch.cuda.current_stream().wait_stream(s)
            g = torch.cuda.CUDAGraph()
            self.pos.fill_(self.max_len - 2)
            with torch.cuda.graph(g):
                self._step()
            self.graph = g
        except Exception as e:
            self.log("T3 CUDA graph not used (%s); running it step by step" % e)
            self.graph = None
        self.reset()

    def reset(self):
        self.k.zero_()
        self.v.zero_()
        self.mask.fill_(float("-inf"))
        self.seen.zero_()
        self.pos.zero_()
        self.used = 0

    def wake(self):
        """One step at position 0 with whatever is in the cache (start() clears it): wakes the graphics card."""
        self.pos.zero_()
        self.used = 0
        self.step()

    # ---------------------------------------------------------------- use
    @torch.inference_mode()
    def start(self, past, first_token):
        """After Hugging Face's prompt pass: copy its keys / values in, and feed the first sampled token."""
        self.reset()
        n = None
        for i in range(self.L):
            layer = past.layers[i] if hasattr(past, "layers") else None
            k, v = (layer.keys, layer.values) if layer is not None else past[i][:2]
            n = k.shape[2]
            if n >= self.max_len - 1:
                raise ValueError("the prompt is too long for the T3 cache")
            self.k[i, :, :, :n].copy_(k.to(self.dtype))
            self.v[i, :, :, :n].copy_(v.to(self.dtype))
        self.mask[..., :n] = 0.0
        self.pos.fill_(n)
        self.tok.copy_(first_token.view(1, 1))
        self.seen.scatter_(1, first_token.view(1, 1), True)
        self.used = n

    def room(self):
        return self.max_len - 1 - self.used

    @torch.inference_mode()
    def step(self):
        """One token (a 1x1 tensor on the graphics card; reading it waits for the step)."""
        if self.graph is not None:
            self.graph.replay()
        else:
            self._step()
        self.used += 1
        return self.out


class LlamaCFGStepGraph:
    """The standard Chatterbox's T3 (a 520M Llama) with classifier-free guidance, one speech token per step as a CUDA
    graph: both rows (with and without the text) go through the 30 layers together over a fixed-size KV cache, then
    Resemble's T3.inference rules: guidance mix, repetition penalty, temperature, min-p, top-p (in that order)."""

    def __init__(self, t3, max_len=1536, cfg_weight=0.5, temperature=0.8, min_p=0.05, top_p=1.0,
                 repetition_penalty=1.2, graphs=True, log=None):
        tf = t3.tfmr
        cfg = tf.config
        self.t3, self.tf = t3, tf
        self.dev = t3.device
        self.dtype = next(tf.parameters()).dtype
        self.L, self.H, self.KV = cfg.num_hidden_layers, cfg.num_attention_heads, cfg.num_key_value_heads
        self.Dh = getattr(cfg, "head_dim", None) or cfg.hidden_size // self.H
        self.max_len = int(max_len)
        self.vocab = t3.speech_head.out_features
        self.cfg_weight, self.temperature, self.min_p, self.top_p, self.penalty = \
            cfg_weight, temperature, min_p, top_p, repetition_penalty
        self.log = log or (lambda *a: None)
        d, dt = self.dev, self.dtype
        self.k = torch.zeros(self.L, 2, self.KV, self.max_len, self.Dh, device=d, dtype=dt)
        self.v = torch.zeros_like(self.k)
        self.mask = torch.full((1, 1, 1, self.max_len), float("-inf"), device=d, dtype=dt)
        self.tok = torch.zeros(1, 1, dtype=torch.long, device=d)
        self.pos = torch.zeros(1, dtype=torch.long, device=d)       # position in the transformer's sequence
        self.spos = torch.zeros(1, 1, dtype=torch.long, device=d)   # index of the speech token (its learned embedding)
        self.seen = torch.zeros(1, self.vocab, dtype=torch.bool, device=d)
        self.out = torch.zeros(1, 1, dtype=torch.long, device=d)
        self.logits = torch.zeros(2, self.vocab, device=d)
        self.cfg_t = torch.full((1, 1), float(cfg_weight), device=d)   # guidance weight: an input, so it can change
        self.graph = None
        if graphs and d.type == "cuda":
            self._capture()

    @torch.inference_mode()
    def _step(self):
        from transformers.models.llama.modeling_llama import apply_rotary_pos_emb
        tf, t3 = self.tf, self.t3
        self.mask.index_fill_(3, self.pos, 0.0)
        e = t3.speech_emb(self.tok) + t3.speech_pos_emb.emb(self.spos)
        x = torch.cat([e, e]).to(self.dtype)                         # (2, 1, C): with / without the text
        cos, sin = tf.rotary_emb(x, self.pos.view(1, 1).expand(2, 1))
        for i, layer in enumerate(tf.layers):
            at = layer.self_attn
            h = layer.input_layernorm(x)
            q = at.q_proj(h).view(2, 1, self.H, self.Dh).transpose(1, 2)
            k = at.k_proj(h).view(2, 1, self.KV, self.Dh).transpose(1, 2)
            v = at.v_proj(h).view(2, 1, self.KV, self.Dh).transpose(1, 2)
            q, k = apply_rotary_pos_emb(q, k, cos, sin)
            self.k[i].index_copy_(2, self.pos, k)
            self.v[i].index_copy_(2, self.pos, v)
            a = F.scaled_dot_product_attention(q, self.k[i], self.v[i], attn_mask=self.mask,
                                               enable_gqa=self.KV != self.H)
            x = x + at.o_proj(a.transpose(1, 2).reshape(2, 1, self.H * self.Dh))
            x = x + layer.mlp(layer.post_attention_layernorm(x))
        logits = t3.speech_head(tf.norm(x))[:, -1, :].float()
        self.logits.copy_(logits)
        nxt = self._sample(logits)
        self.out.copy_(nxt)
        self.seen.scatter_(1, nxt, True)
        self.tok.copy_(nxt)
        self.pos.add_(1)
        self.spos.add_(1)

    def _sample(self, logits):
        cond, uncond = logits[0:1], logits[1:2]
        scores = cond + self.cfg_t * (cond - uncond)
        if self.penalty != 1.0:                                       # RepetitionPenaltyLogitsProcessor
            pen = torch.where(scores < 0, scores * self.penalty, scores / self.penalty)
            scores = torch.where(self.seen, pen, scores)
        if self.temperature != 1.0:
            scores = scores / self.temperature
        if self.min_p > 0:                                            # MinPLogitsWarper
            probs = torch.softmax(scores, dim=-1)
            remove = probs < self.min_p * probs.max(dim=-1, keepdim=True)[0]
            order = torch.argsort(scores, descending=True, dim=-1)
            sorted_remove = torch.gather(remove, -1, order)
            sorted_remove[..., :1] = False
            scores = scores.masked_fill(sorted_remove.scatter(1, order, sorted_remove), float("-inf"))
        if self.top_p < 1.0:                                          # TopPLogitsWarper
            sorted_logits, sorted_idx = torch.sort(scores, descending=False)
            cum = sorted_logits.softmax(dim=-1).cumsum(dim=-1)
            remove = cum <= (1 - self.top_p)
            remove[..., -1:] = False
            scores = scores.masked_fill(remove.scatter(1, sorted_idx, remove), float("-inf"))
        return torch.multinomial(torch.softmax(scores, dim=-1), num_samples=1)

    def _capture(self):
        try:
            s = torch.cuda.Stream()
            s.wait_stream(torch.cuda.current_stream())
            with torch.cuda.stream(s):
                for _ in range(3):
                    self.pos.fill_(self.max_len - 2)
                    self.spos.fill_(1)
                    self._step()
            torch.cuda.current_stream().wait_stream(s)
            g = torch.cuda.CUDAGraph()
            self.pos.fill_(self.max_len - 2)
            with torch.cuda.graph(g):
                self._step()
            self.graph = g
        except Exception as e:
            self.log("T3 CUDA graph not used (%s); running it step by step" % e)
            self.graph = None
        self.reset()

    def reset(self):
        self.k.zero_()
        self.v.zero_()
        self.mask.fill_(float("-inf"))
        self.seen.zero_()
        self.pos.zero_()
        self.spos.zero_()
        self.used = 0

    def wake(self):
        self.pos.zero_()
        self.spos.fill_(1)
        self.used = 0
        self.step()

    def set_cfg(self, weight):
        self.cfg_weight = float(weight)
        self.cfg_t.fill_(self.cfg_weight)

    @torch.inference_mode()
    def start(self, past, first_token, bos):
        """After the prompt pass: copy its keys / values in; `first_token` is the token sampled from it (index 1),
        `bos` the start-of-speech token (also counted by the repetition penalty, as in T3.inference)."""
        self.reset()
        n = None
        for i in range(self.L):
            layer = past.layers[i] if hasattr(past, "layers") else None
            k, v = (layer.keys, layer.values) if layer is not None else past[i][:2]
            n = k.shape[2]
            if n >= self.max_len - 1:
                raise ValueError("the prompt is too long for the T3 cache")
            self.k[i, :, :, :n].copy_(k.to(self.dtype))
            self.v[i, :, :, :n].copy_(v.to(self.dtype))
        self.mask[..., :n] = 0.0
        self.pos.fill_(n)
        self.spos.fill_(1)
        self.tok.copy_(first_token.view(1, 1))
        self.seen.scatter_(1, bos.view(1, 1), True)
        self.seen.scatter_(1, first_token.view(1, 1), True)
        self.used = n

    def room(self):
        return self.max_len - 1 - self.used

    @torch.inference_mode()
    def step(self):
        if self.graph is not None:
            self.graph.replay()
        else:
            self._step()
        self.used += 1
        return self.out
