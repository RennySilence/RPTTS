"""RPTTS session 39: an ONNX model rewritten so DirectML runs it right (Kokoro v1.0).

Two things in Kokoro's model go wrong on DirectML (measured 2026-12-10 with onnxruntime-directml 1.24.4 on an RTX 4060
Ti, layer by layer against the processor: benchmarks/checks/amd_sim_check.py keeps the comparison):

1. DirectML refuses the depthwise transposed convolutions (ConvTranspose with group = channels, kernel 3, stride 2,
   pads 1, output_padding 1: "The parameter is incorrect", with and without metacommands or graph optimizations:
   DirectML's own validation, so not one vendor's). Each becomes the same arithmetic in operators DirectML runs:
       z = the input with a zero after every sample      (Unsqueeze, Pad, Reshape: length 2L)
       y = Conv(z, the kernel reversed, bias, group = channels, pads [k-1-p, k-1-p+output_padding-1])
   which for stride 2 is exactly ConvTranspose's definition (y[o] = sum of x[i] * w[j] over o = 2i - p + j).
2. The harmonic source's sine (SineGen: sin of a running phase, a CumSum upsampled 300 times) gets arguments of
   tens of thousands of radians (56,777 for a 3.6 s line). A graphics card's sine is only accurate near zero: the
   source came out wrong by up to 0.4 and the speech ~15 % quieter. The phase is first brought into one turn,
       r = (x - k * C1) - k * C2,   k = floor(x / 2 pi),   C1 + C2 = 2 pi,   C1 = 6.28125 (8 bits: k * C1 exact)
   (Cody-Waite reduction: r is x's own value to within its float spacing, so sin(r) is the sine the processor
   computes). Only Sin / Cos nodes fed by a CumSum through a few elementwise / shape steps are changed. (On the
   NVIDIA card the sine itself held up; AMD's hardware sine takes a limited range, so this stays as a safeguard.)
3. The source's STFT phase: at the DC and Nyquist bins the imaginary part is zero in theory, but the STFT op leaves
   ~1e-7 of either sign (the processor +, DirectML - at DC: 91 % / 8 % of frames), and the exported atan2
   (Atan(y / x) + Where(y > 0, +pi, -pi) for x < 0) turns that sign into +pi or -pi: DirectML fed the generator -pi
   where PyTorch's torch.angle, which the model was trained with, gives +pi. The two bins' imaginary parts are set
   to exactly zero after the STFT and the test becomes y >= 0, so x < 0 gives +pi as in PyTorch (the processor's
   own Nyquist bin still says -pi: its float artifact, kept on the processor path).
4. Speed (split(), used by ort_worker/worker.py): DirectML compiles each operator for the shapes of the first
   message only, and Kokoro's six LSTMs cost 0.72 s of a 1.0 s run to recompile for every other length (measured).
   The recurrent layers and everything they depend on (text encoder, durations) run in a processor session of
   their own (0.06-0.1 s), the rest (the generator) on the card: Kokoro Best 0.45-0.6 s instead of ~1.0 s per new
   line, and the durations, so the line lengths, come out exactly as on RPTTS's processor path. (Making the LSTMs
   float64 so DirectML leaves them alone doesn't work: ONNX Runtime's processor LSTM refuses float64.)
Also (ort_worker/worker.py): ONNX Runtime's extended fusions are off for DirectML (they lost precision).

Nothing else changes; a model without these patterns is returned as it was.
"""

C1 = 6.28125                       # 201 / 32: few enough bits that k * C1 is exact for k < 2 ** 16
C2 = 0.0019353071795864769         # 2 pi - C1
INV_2PI = 0.15915494309189535
# operators a running phase passes through on its way from the CumSum to the sine (SineGen: Mul, Transpose, Resize)
PHASE_OPS = {"Mul", "Add", "Sub", "Div", "Transpose", "Resize", "Unsqueeze", "Squeeze", "Reshape", "Slice", "Concat",
             "Cast", "Gather", "Expand", "Identity", "Upsample"}
PHASE_DEPTH = 8


def fixable(node, helper):
    if node.op_type != "ConvTranspose" or len(node.input) < 2:
        return None
    a = {x.name: helper.get_attribute_value(x) for x in node.attribute}
    k = list(a.get("kernel_shape") or [])
    s = list(a.get("strides") or [1])
    p = list(a.get("pads") or [0, 0])
    op = list(a.get("output_padding") or [0])
    d = list(a.get("dilations") or [1])
    g = int(a.get("group", 1))
    if len(k) != 1 or s != [2] or d != [1] or g <= 1 or len(p) != 2 or p[0] != p[1] or len(op) != 1:
        return None
    if a.get("output_shape") or a.get("auto_pad", b"NOTSET") not in (b"NOTSET", "NOTSET"):
        return None
    k, p, op = k[0], p[0], op[0]
    left = k - 1 - p
    right = k - 1 - p + op - 1            # (the stuffed input already ends with one zero)
    if left < 0 or right < 0 or op >= 2:
        return None
    return {"group": g, "k": k, "left": left, "right": right}


def phase_sines(nodes):
    """Indexes of the Sin / Cos nodes fed by a running phase: a CumSum at most PHASE_DEPTH elementwise / shape
    steps up."""
    consumers = {}
    for i, n in enumerate(nodes):
        for t in n.input:
            if t:
                consumers.setdefault(t, []).append(i)
    found = set()
    for n in nodes:
        if n.op_type != "CumSum":
            continue
        frontier, seen = [(t, 0) for t in n.output], set()
        while frontier:
            t, depth = frontier.pop()
            for i in consumers.get(t, []):
                if i in seen:
                    continue
                seen.add(i)
                c = nodes[i]
                if c.op_type in ("Sin", "Cos"):
                    found.add(i)
                elif c.op_type in PHASE_OPS and depth < PHASE_DEPTH:
                    frontier += [(o, depth + 1) for o in c.output]
    return found


def const_value(name, nodes, inits):
    """A constant tensor's value (an initializer or a Constant node's), else None."""
    from onnx import numpy_helper
    if name in inits:
        return numpy_helper.to_array(inits[name])
    for n in nodes:
        if n.op_type == "Constant" and n.output and n.output[0] == name:
            for a in n.attribute:
                if a.name == "value":
                    return numpy_helper.to_array(a.t)
    return None


def atan2_tests(nodes, inits):
    """Indexes of the Greater(y, 0) nodes of exported atan2s: Where(Greater(y, 0), Atan(..) + c, Atan(..) - c)."""
    made = {}
    for i, n in enumerate(nodes):
        for o in n.output:
            made[o] = i
    found = set()
    for w in nodes:
        if w.op_type != "Where" or len(w.input) != 3 or not all(t in made for t in w.input):
            continue
        g, a, b = (nodes[made[t]] for t in w.input)
        if g.op_type != "Greater" or a.op_type != "Add" or b.op_type != "Sub":
            continue
        atans = lambda n: [t for t in n.input if t in made and nodes[made[t]].op_type == "Atan"]
        zero = const_value(g.input[1], nodes, inits)
        if atans(a) and atans(b) and zero is not None and zero.size == 1 and float(zero.reshape(-1)[0]) == 0.0:
            found.add(made[w.input[0]])
    return found


def rewrite(model, fixes=("convtranspose", "phase", "stft")):
    """Returns (model, number of nodes changed). Changes the model in place."""
    import numpy as np
    import onnx
    from onnx import helper, numpy_helper
    opset = max([o.version for o in model.opset_import if o.domain in ("", "ai.onnx")] or [13])
    if opset < 13:                        # (Unsqueeze / Pad take their axes / pads as inputs from opset 13 / 11)
        return model, 0
    graph = model.graph
    nodes = []
    for n in graph.node:                  # (copies: the graph's own list is replaced below)
        c = onnx.NodeProto()
        c.CopyFrom(n)
        nodes.append(c)
    inits = {t.name: t for t in graph.initializer}
    sines = phase_sines(nodes) if "phase" in fixes else set()
    tests = atan2_tests(nodes, inits) if "stft" in fixes else set()
    out_nodes, done = [], 0
    consts, renamed = {}, {}

    def const(name, value):
        if name not in consts:
            consts[name] = "rptts_dml_" + name
            graph.initializer.append(numpy_helper.from_array(np.array(value, np.float32), consts[name]))
        return consts[name]

    for i, node in enumerate(nodes):
        for j, t in enumerate(node.input):
            if t in renamed:
                node.input[j] = renamed[t]
        if i in tests:
            done += 1
            node.op_type = "GreaterOrEqual"
        if node.op_type == "STFT" and "stft" in fixes and len(node.input) >= 4:
            onesided = next((a.i for a in node.attribute if a.name == "onesided"), 1)
            n_fft = const_value(node.input[3], nodes, inits)
            if onesided and n_fft is not None and n_fft.size == 1:
                n_fft = int(n_fft.reshape(-1)[0])
                bins = n_fft // 2 + 1
                mask = np.ones((1, 1, bins, 2), np.float32)
                mask[0, 0, 0, 1] = 0.0                       # DC
                if n_fft % 2 == 0:
                    mask[0, 0, bins - 1, 1] = 0.0            # Nyquist
                done += 1
                base = (node.name or "stft%d" % i).strip("/").replace("/", "_") + "_real_bins"
                out = node.output[0]
                masked = base + "_out"
                graph.initializer.append(numpy_helper.from_array(mask, base + "_mask"))
                out_nodes += [node, helper.make_node("Mul", [out, base + "_mask"], [masked], name=base)]
                renamed[out] = masked
                continue
        if i in sines:
            done += 1
            x = node.input[0]
            base = (node.name or "sin%d" % i).strip("/").replace("/", "_") + "_wrap"
            t = {n: "%s_%s" % (base, n) for n in ("q", "k", "a", "d", "b", "r")}
            out_nodes += [
                helper.make_node("Mul", [x, const("inv_2pi", INV_2PI)], [t["q"]], name=base + "_q"),
                helper.make_node("Floor", [t["q"]], [t["k"]], name=base + "_k"),
                helper.make_node("Mul", [t["k"], const("c1", C1)], [t["a"]], name=base + "_a"),
                helper.make_node("Sub", [x, t["a"]], [t["d"]], name=base + "_d"),
                helper.make_node("Mul", [t["k"], const("c2", C2)], [t["b"]], name=base + "_b"),
                helper.make_node("Sub", [t["d"], t["b"]], [t["r"]], name=base + "_r"),
            ]
            node.input[0] = t["r"]
            out_nodes.append(node)
            continue
        f = fixable(node, helper) if "convtranspose" in fixes else None
        if f is None:
            out_nodes.append(node)
            continue
        done += 1
        base = (node.name or "convtranspose%d" % i).strip("/").replace("/", "_") + "_dml"
        x, w = node.input[0], node.input[1]
        names = {n: "%s_%s" % (base, n) for n in ("axes", "pads", "shape", "rev", "u", "p", "z", "wr")}
        graph.initializer.extend([
            numpy_helper.from_array(np.array([3], np.int64), names["axes"]),
            numpy_helper.from_array(np.array([0, 0, 0, 0, 0, 0, 0, 1], np.int64), names["pads"]),
            numpy_helper.from_array(np.array([0, 0, -1], np.int64), names["shape"]),
            numpy_helper.from_array(np.arange(f["k"] - 1, -1, -1, dtype=np.int64), names["rev"]),
        ])
        out_nodes += [
            helper.make_node("Unsqueeze", [x, names["axes"]], [names["u"]], name=base + "_unsqueeze"),
            helper.make_node("Pad", [names["u"], names["pads"]], [names["p"]], name=base + "_pad", mode="constant"),
            helper.make_node("Reshape", [names["p"], names["shape"]], [names["z"]], name=base + "_reshape"),
            helper.make_node("Gather", [w, names["rev"]], [names["wr"]], name=base + "_reverse", axis=2),
            helper.make_node("Conv", [names["z"], names["wr"]] + list(node.input[2:3]), list(node.output),
                             name=base + "_conv", group=f["group"], kernel_shape=[f["k"]], strides=[1],
                             dilations=[1], pads=[f["left"], f["right"]]),
        ]
    if done:
        del graph.node[:]
        graph.node.extend(out_nodes)
        for o in graph.output:
            if o.name in renamed:                            # (not in Kokoro: its STFT output isn't a model output)
                raise ValueError("an STFT output is also a model output: %s" % o.name)
    return model, done


def load_fixed(path):
    """The model at `path` as bytes for InferenceSession, rewritten if it has what DirectML gets wrong; (bytes or None
    when nothing needed changing, number of nodes changed)."""
    import onnx
    model = onnx.load(path)
    model, done = rewrite(model)
    if not done:
        return None, 0
    return model.SerializeToString(), done


# the recurrent layers that go to the processor (com.microsoft DynamicQuantizeLSTM: Kokoro Faster's int8 model)
RECURRENT = {"LSTM", "GRU", "RNN", "DynamicQuantizeLSTM"}


def split(model):
    """The model in two: (the processor's part, the graphics card's part, the tensors handed between), or None when
    it has no recurrent layer. The processor's part is every recurrent layer and every node it depends on; the
    card's part is the rest, fed by those tensors and the model's own inputs (onnx.utils.Extractor makes both)."""
    from onnx import utils
    g = model.graph
    made = {}
    for i, n in enumerate(g.node):
        for o in n.output:
            if o:
                made[o] = i
    cpu, stack = set(), [i for i, n in enumerate(g.node) if n.op_type in RECURRENT]
    if not stack:
        return None
    while stack:
        i = stack.pop()
        if i in cpu:
            continue
        cpu.add(i)
        stack += [made[t] for t in g.node[i].input if t in made]
    inits = {t.name for t in g.initializer}
    inputs = [x.name for x in g.input if x.name not in inits]
    outputs = [o.name for o in g.output]
    boundary = []
    for i, n in enumerate(g.node):
        if i not in cpu:
            boundary += [t for t in n.input if t in made and made[t] in cpu and t not in boundary]
    first_out = boundary + [o for o in outputs if o in made and made[o] in cpu and o not in boundary]
    second_out = [o for o in outputs if o not in first_out]
    if not boundary or not second_out:
        return None
    ex = utils.Extractor(model)
    return ex.extract_model(inputs, first_out), ex.extract_model(boundary + inputs, second_out), boundary
