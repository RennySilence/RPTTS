"""A report from RTTS's diagnostics file (Settings > General > Diagnostics, or RTTS.py --diagnostics), optionally with
an nvidia-smi log and RTTS's worker logs: where each message's time went, whether anything got slower over the
session, and what the graphics card and memory were doing.

    .venv\\Scripts\\python.exe -I benchmarks\\session_report.py --latest [--open]
    .venv\\Scripts\\python.exe -I benchmarks\\session_report.py <session-....jsonl> [--gpu-csv GPU.csv] [--logs DIR]
    .venv\\Scripts\\python.exe -I benchmarks\\session_report.py --gpu-csv <folder>\\GPU-....csv --logs %APPDATA%\\RTTS-Custom

Writes <file>.report.md and <file>.report.html next to the diagnostics file (or next to the CSV without one). The
files hold no chat text (the diagnostics file never has any), so they can be shared. nvidia-smi log format: the
one from `nvidia-smi --query-gpu=timestamp,memory.used,memory.free,memory.total,utilization.gpu,utilization.memory,
temperature.gpu,power.draw,clocks.gr,clocks.mem,pstate --format=csv -l 5`.
"""
import argparse
import csv
import datetime as dt
import html
import json
import statistics
import os
import re
import sys
import webbrowser
from pathlib import Path

import numpy as np

APPDATA_DIR = Path(os.environ.get("APPDATA") or Path.home()) / "RTTS-Custom"


# ------------------------------------------------------------------------------------------------ reading
def parse_t(s):
    return dt.datetime.strptime(s[:23], "%Y-%m-%dT%H:%M:%S.%f")


def load_diag(path):
    session, msgs, gpu, events = {}, [], [], []
    with open(path, encoding="utf-8") as f:
        for line in f:
            try:
                r = json.loads(line)
            except ValueError:
                continue
            k = r.get("k")
            if k == "session":
                session = r
            elif k == "msg":
                msgs.append(derive(r))
            elif k == "gpu":
                r["_t"] = parse_t(r["t"])
                gpu.append(r)
            elif k == "event":
                r["_t"] = parse_t(r["t"])
                events.append(r)
    return session, msgs, gpu, events


def _get(d, *path, default=None):
    for p in path:
        if not isinstance(d, dict) or p not in d:
            return default
        d = d[p]
    return d


def derive(r):
    """The numbers a report needs from one msg record (None where a step didn't happen)."""
    m = r.get("marks") or {}
    w = r.get("worker") or {}
    st = w.get("stats") or {}
    parts = st.get("part_stats") or []
    first_stats = parts[0] if parts else st
    ft = first_stats.get("first_timing") or {}
    steps = sum(p.get("steps") or 0 for p in parts) if parts else (st.get("steps") or 0)
    steps_ms = sum(p.get("steps_ms") or 0 for p in parts) if parts else (st.get("steps_ms") or 0)

    def span(a, b):
        return round(m[b] - m[a], 4) if a in m and b in m else None

    rv = r.get("rvc") or {}
    chunks = rv.get("chunks") or 0
    d = {
        "id": r.get("id"), "_t": parse_t(r["sent"]), "src": r.get("src"), "outcome": r.get("outcome"),
        "path": r.get("path"), "engine": r.get("engine"), "weights": r.get("weights"), "voice": r.get("voice"),
        "character": r.get("character"), "chars": r.get("chars"), "words": r.get("words"), "tags": r.get("tags") or [],
        "hash": r.get("hash"), "queued": r.get("queued") or 0, "playing": bool(r.get("playing")),
        "audible": r.get("audible_s"), "wait": m.get("lock", m.get("engine_ready")),
        "queue_wait": m.get("dequeued"), "engine_wait": span("dequeued", "engine_ready"),
        "tts_first": span("req_sent", "tts_first"), "rvc_first": span("tts_first", "rvc_first"),
        "buffer": span("rvc_first", "play_start") if "rvc_first" in m else span("tts_first", "play_start"),
        "play_start": m.get("play_start"), "tts_done": m.get("tts_done"), "end": m.get("end"),
        "w_first": w.get("first_s"), "w_total": w.get("total_s"), "audio_s": w.get("audio_s"),
        "limited": bool(w.get("limited")), "w_queue_ms": _get(w, "diag", "queue_ms"),
        "prep_ms": ft.get("prep_ms"), "prefill_ms": ft.get("prefill_ms"), "first_steps_ms": ft.get("decode_ms"),
        "speech_first_ms": ft.get("speech_ms"), "steps": steps,
        "ms_step": round(steps_ms / steps, 2) if steps else None,
        "rtf": round(w["audio_s"] / w["total_s"], 3) if w.get("audio_s") and w.get("total_s") else None,
        "parts": st.get("parts"),
        "reserved": _get(w, "diag", "after", "reserved_mb"), "alloc": _get(w, "diag", "after", "alloc_mb"),
        "peak": _get(w, "diag", "after", "peak_mb"), "dev_allocs": _get(w, "diag", "after", "device_allocs"),
        "retries": _get(w, "diag", "after", "alloc_retries"), "released": _get(w, "diag", "released"),
        "since_release": _get(w, "diag", "since_release_s"), "idle_s": _get(w, "diag", "idle_s"),
        "since_wake": _get(w, "diag", "since_wake_s"), "gc_ms": _get(w, "diag", "gc_ms"),
        "rvc_chunk_ms": round((rv.get("analysis_ms", 0) + rv.get("index_ms", 0) + rv.get("synth_ms", 0)) / chunks, 2)
        if chunks else None,
        "rvc_push_max": r.get("rvc_push_max_ms"), "rvc_reserved": _get(r, "rvc_mem", "reserved_mb"),
        "refills": r.get("refills") or 0, "dry_ms": r.get("dry_ms") or 0, "underflows": r.get("dev_underflows") or 0,
        "start_need": r.get("start_need_s"), "ratio": r.get("ratio"), "ratio_src": r.get("ratio_src"),
        "char_ratio": r.get("char_ratio"), "ps0": _get(r, "gpu0", "ps"), "gr0": _get(r, "gpu0", "gr"),
        "mem0": _get(r, "gpu0", "mem"), "used0": _get(r, "gpu0", "used"), "gr1": _get(r, "gpu1", "gr"),
        "sim_first": r.get("sim_first_audio_s"), "sim_underruns": r.get("sim_underruns"),
        "probe": r.get("probe"), "error": r.get("error"),
    }
    # "Translate my speech" (session 6): only numbers (rtts_translate / RTTS.finish_translation), never text
    for k, v in r.items():
        if k.startswith("tr_"):
            d[k] = v
    return d


def load_nvsmi(path):
    rows = []
    with open(path, newline="", encoding="utf-8", errors="replace") as f:
        rd = csv.reader(f)
        head = [h.strip() for h in next(rd)]
        idx = {h.split(" [")[0]: i for i, h in enumerate(head)}

        def num(row, key):
            i = idx.get(key)
            if i is None or i >= len(row):
                return None
            try:
                return float(row[i].strip().split()[0])
            except (ValueError, IndexError):
                return None

        for row in rd:
            if not row or len(row) < 3:
                continue
            try:
                t = dt.datetime.strptime(row[idx["timestamp"]].strip(), "%Y/%m/%d %H:%M:%S.%f")
            except (ValueError, KeyError):
                continue
            rows.append({"_t": t, "used": num(row, "memory.used"), "free": num(row, "memory.free"),
                         "total": num(row, "memory.total"), "util": num(row, "utilization.gpu"),
                         "mutil": num(row, "utilization.memory"), "temp": num(row, "temperature.gpu"),
                         "power": num(row, "power.draw"),
                         "gr": num(row, "clocks.current.graphics") or num(row, "clocks.gr"),
                         "mem": num(row, "clocks.current.memory") or num(row, "clocks.mem"),
                         "ps": row[idx["pstate"]].strip() if "pstate" in idx and idx["pstate"] < len(row) else None})
    return rows


LOG_HEAD = re.compile(r"^==== (\d{4}-\d{2}-\d{2}) (\d{2}:\d{2}:\d{2}) RTTS started the (\w+) worker")
LOG_LINE = re.compile(r"^\[(\d{2}:\d{2}:\d{2})\] (.*)")


def load_worker_log(path, kind):
    """Events from tts-worker.log / rvc-worker.log with dates (lines only carry the time; the date comes from the
    last "==== date time RTTS started ..." header)."""
    out = []
    if not path.is_file():
        return out
    day = None
    last = None
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            h = LOG_HEAD.match(line)
            if h:
                day = h.group(1)
                last = dt.datetime.strptime(h.group(1) + " " + h.group(2), "%Y-%m-%d %H:%M:%S")
                out.append({"_t": last, "log": kind, "what": "start %s worker" % h.group(3)})
                continue
            m = LOG_LINE.match(line)
            if not m or day is None:
                continue
            t = dt.datetime.strptime(day + " " + m.group(1), "%Y-%m-%d %H:%M:%S")
            if last is not None and t < last - dt.timedelta(hours=1):      # past midnight
                t += dt.timedelta(days=1)
                day = t.strftime("%Y-%m-%d")
            last = t
            text = m.group(2)
            if text.startswith("Stopped a"):
                # the quoted message text is dropped: only the numbers stay
                n = re.search(r"\(([\d.]+) s(?: for (\d+) characters)?\)", text)
                out.append({"_t": t, "log": kind, "what": "length limit", "limit_s": float(n.group(1)) if n else None,
                            "chars": int(n.group(2)) if n and n.group(2) else None})
            elif text.startswith(("Loaded ", "int8 weights", "Imported voices", "RTTS is ending", "Voice ",
                                  "Base models", "Streaming ready", "Error", "keep-alive step failed",
                                  "Lean loading", "RVC worker started", "TTS worker started")):
                text = re.sub(r"\s*\{.*\}\s*$", "", text)          # (the streaming settings' JSON)
                out.append({"_t": t, "log": kind, "what": re.sub(r"C:\\\S+\\", "", text)[:110]})
    return out


# ------------------------------------------------------------------------------------------------ statistics
def pct(values, q):
    v = [x for x in values if x is not None]
    return float(np.percentile(v, q)) if v else None


def summary(values):
    """n, median, p90 / p95 / p99 (only where the count supports them), max."""
    v = sorted(x for x in values if x is not None)
    if not v:
        return {"n": 0}
    out = {"n": len(v), "median": float(np.median(v)), "max": v[-1], "min": v[0]}
    for q, need in ((90, 10), (95, 20), (99, 100)):
        if len(v) >= need:
            out["p%d" % q] = float(np.percentile(v, q))
    return out


def trend(xs, ys):
    """(slope per unit x, Spearman rho, n) of the pairs that have both values."""
    pairs = [(x, y) for x, y in zip(xs, ys) if x is not None and y is not None]
    if len(pairs) < 8:
        return None, None, len(pairs)
    x = np.array([p[0] for p in pairs], float)
    y = np.array([p[1] for p in pairs], float)
    if np.ptp(x) == 0:
        return None, None, len(pairs)
    slope = float(np.polyfit(x, y, 1)[0])
    rx, ry = np.argsort(np.argsort(x)), np.argsort(np.argsort(y))
    rho = float(np.corrcoef(rx, ry)[0, 1]) if np.ptp(ry) else 0.0
    return slope, rho, len(pairs)


def f(v, unit="", nd=2):
    if v is None:
        return "-"
    if isinstance(v, float):
        return ("%." + str(nd) + "f%s") % (v, unit)
    return "%s%s" % (v, unit)


def stat_row(name, s, unit="s", nd=2):
    return "| %s | %s | %s | %s | %s | %s | %s |" % (
        name, s.get("n", 0), f(s.get("median"), unit, nd), f(s.get("p90"), unit, nd), f(s.get("p95"), unit, nd),
        f(s.get("p99"), unit, nd), f(s.get("max"), unit, nd))


STAT_HEAD = "| | n | median | p90 | p95 | p99 | max |\n| --- | --- | --- | --- | --- | --- | --- |"


def nearest(samples, t, within=10):
    """The sample nearest to t (within `within` seconds), from a list sorted by time."""
    if not samples:
        return None
    ts = [s["_t"] for s in samples]
    import bisect
    i = bisect.bisect_left(ts, t)
    best = None
    for j in (i - 1, i):
        if 0 <= j < len(samples):
            d = abs((samples[j]["_t"] - t).total_seconds())
            if d <= within and (best is None or d < best[0]):
                best = (d, samples[j])
    return best[1] if best else None


# ------------------------------------------------------------------------------------------------ charts
COLORS = ["#2a6fdb", "#e0663e", "#2e9e5b", "#9b59b6", "#c49a00", "#d6336c", "#555555", "#17a2b8"]


def svg_chart(title, series, t0, t1, y_label, height=220, width=900, y_max=None, y_min=0.0, events=()):
    """series: [(label, [(datetime, value)], color, "line" | "dots")]. Times on the x axis (HH:MM)."""
    pad_l, pad_r, pad_t, pad_b = 56, 12, 24, 30
    w, h = width - pad_l - pad_r, height - pad_t - pad_b
    vals = [v for _l, pts, _c, _k in series for _t, v in pts if v is not None]
    if not vals or t1 <= t0:
        return "<p><i>%s: no data</i></p>" % html.escape(title)
    top = y_max if y_max is not None else max(vals) * 1.08 or 1.0
    span = (t1 - t0).total_seconds()

    def X(t):
        return pad_l + w * (t - t0).total_seconds() / span

    def Y(v):
        return pad_t + h * (1 - (min(v, top) - y_min) / ((top - y_min) or 1))

    out = ['<svg viewBox="0 0 %d %d" width="100%%" style="max-width:%dpx" xmlns="http://www.w3.org/2000/svg" '
           'font-family="Segoe UI, sans-serif" font-size="11">' % (width, height, width),
           '<text x="%d" y="15" font-weight="600" font-size="12">%s</text>' % (pad_l, html.escape(title))]
    for i in range(5):                                     # y grid
        v = y_min + (top - y_min) * i / 4
        y = Y(v)
        out.append('<line x1="%d" x2="%d" y1="%.1f" y2="%.1f" stroke="#ddd"/>' % (pad_l, pad_l + w, y, y))
        out.append('<text x="%d" y="%.1f" text-anchor="end" fill="#666">%s</text>' % (pad_l - 4, y + 4,
                                                                                       ("%.2f" % v).rstrip("0").rstrip(".")))
    n_ticks = 8
    for i in range(n_ticks + 1):                           # x ticks
        t = t0 + dt.timedelta(seconds=span * i / n_ticks)
        x = X(t)
        out.append('<line x1="%.1f" x2="%.1f" y1="%d" y2="%d" stroke="#eee"/>' % (x, x, pad_t, pad_t + h))
        out.append('<text x="%.1f" y="%d" text-anchor="middle" fill="#666">%s</text>' % (x, height - 10,
                                                                                         t.strftime("%H:%M")))
    for t, label in events:                                # event markers
        if t0 <= t <= t1:
            x = X(t)
            out.append('<line x1="%.1f" x2="%.1f" y1="%d" y2="%d" stroke="#bbb" stroke-dasharray="3,3"><title>%s'
                       '</title></line>' % (x, x, pad_t, pad_t + h, html.escape(label)))
    out.append('<text x="12" y="%d" transform="rotate(-90 12 %d)" text-anchor="middle" fill="#444">%s</text>' % (
        pad_t + h // 2, pad_t + h // 2, html.escape(y_label)))
    lx = pad_l + 8
    for label, pts, color, kind in series:
        pts = [(t, v) for t, v in pts if v is not None]
        if kind == "line" and len(pts) > 1:
            d = " ".join("%s%.1f,%.1f" % ("M" if i == 0 else "L", X(t), Y(v)) for i, (t, v) in enumerate(pts))
            out.append('<path d="%s" fill="none" stroke="%s" stroke-width="1.3"/>' % (d, color))
        else:
            for t, v in pts:
                out.append('<circle cx="%.1f" cy="%.1f" r="2.4" fill="%s" fill-opacity="0.75"/>' % (X(t), Y(v), color))
        out.append('<rect x="%d" y="%d" width="10" height="10" fill="%s"/><text x="%d" y="%d">%s</text>' % (
            lx, pad_t + 2, color, lx + 14, pad_t + 11, html.escape(label)))
        lx += 22 + 7 * len(label)
    out.append("</svg>")
    return "\n".join(out)


# ------------------------------------------------------------------------------------------------ the report
def time_bins(t0, t1, n_target=8):
    span = (t1 - t0).total_seconds()
    for step in (300, 600, 900, 1800, 3600, 7200):
        if span / step <= n_target:
            return step
    return 7200


def report_messages(lines, msgs, gpu, t0):
    ok = [m for m in msgs if m["outcome"] in ("ok", None) and m["audible"] is not None]
    clean = [m for m in ok if not m["queued"] and not m["playing"]]
    lines.append("## Messages\n")
    by_out = {}
    for m in msgs:
        by_out[m["outcome"]] = by_out.get(m["outcome"], 0) + 1
    engines = sorted({"%s (%s)" % (m["engine"], m["weights"] or "-") for m in msgs if m["engine"]})
    lines.append("%d messages: %s. Engines: %s. Length-limit stops: %d. Paths: %s.\n" % (
        len(msgs), ", ".join("%s %d" % kv for kv in sorted(by_out.items(), key=lambda kv: -kv[1])),
        ", ".join(engines) or "-", sum(m["limited"] for m in msgs),
        ", ".join(sorted({m["path"] or "-" for m in msgs}))))
    if not ok:
        return
    lines.append("**First audio** (Enter to the voice reaching the output device, estimated from RTTS's own timeline; "
                 "the first loud sound is ~0.05 s later). *Unqueued* = nothing was speaking or waiting when it was "
                 "sent, so it shows the engine's own start, not the queue.\n")
    lines.append(STAT_HEAD)
    lines.append(stat_row("all messages", summary([m["audible"] for m in ok])))
    lines.append(stat_row("unqueued", summary([m["audible"] for m in clean])))
    lines.append(stat_row("queued (sent while one spoke)", summary([m["audible"] for m in ok if m not in clean])))
    lines.append("")
    lines.append("**Where the start time went** (unqueued messages, medians):\n")
    lines.append("| step | median | p90 | max |\n| --- | --- | --- | --- |")
    for name, key in (("waiting for the engine / lock", "wait"), ("TTS first piece (request -> first audio piece)",
                                                                  "tts_first"),
                      ("character voice first chunk", "rvc_first"), ("start buffer (held before playback)", "buffer"),
                      ("worker: prompt prep (tokenize, embed)", "prep_ms"), ("worker: prefill", "prefill_ms"),
                      ("worker: first chunk's steps", "first_steps_ms"), ("worker: first speech decode", "speech_first_ms")):
        s = summary([m[key] for m in clean])
        unit = " ms" if key.endswith("_ms") else " s"
        nd = 1 if unit == " ms" else 3
        lines.append("| %s | %s | %s | %s |" % (name, f(s.get("median"), unit, nd), f(s.get("p90"), unit, nd),
                                                f(s.get("max"), unit, nd)))
    lines.append("")
    # over time
    t1 = max(m["_t"] for m in msgs)
    step = time_bins(t0, t1)
    lines.append("### Over the session (bins of %d min; unqueued messages unless noted)\n" % (step // 60))
    lines.append("| from | msgs | first audio median / p90 / max | all msgs median | TTS first | RVC first | buffer | "
                 "ms per step | speed (x real time) | RVC ms per chunk | worker reserved MB | length stops | "
                 "underruns | card P-state at start |")
    lines.append("|" + " --- |" * 14)
    k_of = lambda m: int((m["_t"] - t0).total_seconds() // step)
    for k in sorted({k_of(m) for m in msgs}):
        b = [m for m in msgs if k_of(m) == k]
        bc = [m for m in b if m in clean]
        bo = [m for m in b if m in ok]
        s = summary([m["audible"] for m in bc])
        ps = {}
        for m in b:
            if m["ps0"]:
                ps[m["ps0"]] = ps.get(m["ps0"], 0) + 1
        lines.append("| %s | %d | %s / %s / %s | %s | %s | %s | %s | %s | %s | %s | %s | %d | %d | %s |" % (
            (t0 + dt.timedelta(seconds=k * step)).strftime("%H:%M"), len(b), f(s.get("median")), f(s.get("p90")),
            f(s.get("max")), f(pct([m["audible"] for m in bo], 50)), f(pct([m["tts_first"] for m in bc], 50), "", 3),
            f(pct([m["rvc_first"] for m in bc], 50), "", 3), f(pct([m["buffer"] for m in bc], 50), "", 3),
            f(pct([m["ms_step"] for m in b], 50), "", 1), f(pct([m["rtf"] for m in b], 50)),
            f(pct([m["rvc_chunk_ms"] for m in b], 50), "", 1), f(pct([m["reserved"] for m in b], 50), "", 0),
            sum(m["limited"] for m in b), sum(m["refills"] + m["underflows"] for m in b),
            " ".join("%s:%d" % kv for kv in sorted(ps.items())) or "-"))
    lines.append("")
    # drift
    lines.append("### Did anything get slower? (trend per hour of session, Spearman rho: -1..1, |rho| < 0.2 = none)\n")
    lines.append("| measure | n | change per hour | rho |\n| --- | --- | --- | --- |")
    hours = lambda ms: [(m["_t"] - t0).total_seconds() / 3600 for m in ms]
    for name, key, ms, unit in (("first audio (unqueued)", "audible", clean, " s"),
                                ("TTS first piece (unqueued)", "tts_first", clean, " s"),
                                ("ms per decoding step", "ms_step", msgs, " ms"),
                                ("generation speed (x real time)", "rtf", msgs, ""),
                                ("RVC ms per chunk", "rvc_chunk_ms", msgs, " ms"),
                                ("prefill ms", "prefill_ms", msgs, " ms"),
                                ("worker reserved MB", "reserved", msgs, " MB"),
                                ("RVC reserved MB", "rvc_reserved", msgs, " MB")):
        slope, rho, n = trend(hours(ms), [m[key] for m in ms])
        lines.append("| %s | %d | %s | %s |" % (name, n, f(slope, unit, 3), f(rho, "", 2)))
    lines.append("")
    # probes / repeats
    groups = {}
    for m in ok:
        key = m["probe"] or m["hash"]
        groups.setdefault(key, []).append(m)
    rep = {k: v for k, v in groups.items() if len(v) >= 3}
    if rep:
        lines.append("### Same message repeated (benchmark probes, or exact repeats): early vs late\n")
        lines.append("| message | chars | times | first third: first audio median | last third | change | "
                     "ms per step early / late |\n| --- | --- | --- | --- | --- | --- | --- |")
        for key, v in sorted(rep.items(), key=lambda kv: -len(kv[1]))[:16]:
            n3 = max(1, len(v) // 3)
            a, z = v[:n3], v[-n3:]
            ma, mz = pct([m["audible"] for m in a], 50), pct([m["audible"] for m in z], 50)
            lines.append("| %s | %s | %d | %s | %s | %s | %s / %s |" % (
                key if v[0]["probe"] else "#" + str(key)[:6], v[0]["chars"], len(v), f(ma), f(mz),
                f(mz - ma if ma is not None and mz is not None else None, " s"),
                f(pct([m["ms_step"] for m in a], 50), "", 1), f(pct([m["ms_step"] for m in z], 50), "", 1)))
        lines.append("")
    # state at the start vs latency
    lines.append("### First audio vs the card's state when the message started (unqueued)\n")
    lines.append("| card state | n | median | p90 |\n| --- | --- | --- | --- |")
    for name, pred in (("P0 / P2 (full memory clock)", lambda m: m["ps0"] in ("P0", "P2")),
                       ("P3 (memory clock 5 GHz)", lambda m: m["ps0"] == "P3"),
                       ("P5 / P8 (idle)", lambda m: m["ps0"] in ("P5", "P8")),
                       ("worker cache released before it", lambda m: m["released"]),
                       ("worker cache kept", lambda m: m["released"] is False)):
        v = [m["audible"] for m in clean if pred(m)]
        s = summary(v)
        lines.append("| %s | %d | %s | %s |" % (name, s["n"], f(s.get("median")), f(s.get("p90"))))
    if gpu:
        lines.append("| free card memory < 512 MB (nearest sample) | %s |" % " | ".join(
            _state_cells(clean, gpu, lambda g: g.get("free") is not None and g["free"] < 512)))
        lines.append("| free card memory >= 512 MB | %s |" % " | ".join(
            _state_cells(clean, gpu, lambda g: g.get("free") is not None and g["free"] >= 512)))
        lines.append("| RTTS memory spilled to RAM (shared > 100 MB) | %s |" % " | ".join(
            _state_cells(clean, gpu, lambda g: sum(_get(g, "proc", p, "shr", default=0) or 0
                                                  for p in ("tts", "rvc")) > 100 + 136)))
    lines.append("")


def _state_cells(msgs, gpu, pred):
    v = [m["audible"] for m in msgs if (lambda g: g is not None and pred(g))(nearest(gpu, m["_t"]))]
    s = summary(v)
    return [str(s["n"]), f(s.get("median")), f(s.get("p90"))]


def report_gpu(lines, gpu, label="RTTS's 5 s samples"):
    if not gpu:
        return
    lines.append("## Graphics card and memory (%s)\n" % label)
    t0, t1 = gpu[0]["_t"], gpu[-1]["_t"]
    used = [g.get("used") for g in gpu]
    free = [g.get("free") for g in gpu]
    s_used, s_free = summary(used), summary(free)
    hours = [(g["_t"] - t0).total_seconds() / 3600 for g in gpu]
    slope, rho, _n = trend(hours, used)
    low = [x for x in free if x is not None]
    lines.append("%d samples over %.2f h (%s - %s). Card used: mean %s, median %s, max %s MB; free: min %s MB, "
                 "%.1f %% of samples under 512 MB, %.1f %% under 1 GB. Trend of used memory: %s MB per hour "
                 "(rho %s).\n" % (
                     len(gpu), (t1 - t0).total_seconds() / 3600, t0.strftime("%H:%M"), t1.strftime("%H:%M"),
                     f(float(np.mean([x for x in used if x is not None])), "", 0), f(s_used.get("median"), "", 0),
                     f(s_used.get("max"), "", 0), f(s_free.get("min"), "", 0),
                     100.0 * sum(1 for x in low if x < 512) / max(1, len(low)),
                     100.0 * sum(1 for x in low if x < 1024) / max(1, len(low)), f(slope, "", 1), f(rho, "", 2)))
    for key, name, unit in (("util", "load", " %"), ("temp", "temperature", " C"), ("power", "power", " W"),
                            ("gr", "graphics clock", " MHz"), ("mem", "memory clock", " MHz")):
        v = [g.get(key) for g in gpu if g.get(key) is not None]
        if v:
            lines.append("- %s: mean %s, max %s" % (name, f(float(np.mean(v)), unit, 1), f(float(max(v)), unit, 1)))
    ps = {}
    for g in gpu:
        if g.get("ps"):
            ps[g["ps"]] = ps.get(g["ps"], 0) + 1
    if ps:
        lines.append("- power states: %s" % ", ".join("%s %.0f %%" % (k, 100.0 * v / len(gpu))
                                                     for k, v in sorted(ps.items())))
    if any("proc" in g for g in gpu):
        lines.append("\nPer process (Windows counters; *shared* = put in system RAM because the card was full, which "
                     "slows everything that uses it):\n")
        lines.append("| process | card MB start -> max -> end | shared MB max | RAM MB start -> end | handles start "
                     "-> end | threads start -> end |\n| --- | --- | --- | --- | --- | --- |")
        for p in ("app", "tts", "rvc", "llama", "game"):
            series = [g["proc"][p] for g in gpu if p in (g.get("proc") or {})]
            if not series:
                continue
            ded = [s.get("ded") for s in series if s.get("ded") is not None]
            shr = [s.get("shr") for s in series if s.get("shr") is not None]
            rss = [s.get("rss") for s in series if s.get("rss") is not None]
            hnd = [s.get("handles") for s in series if s.get("handles") is not None]
            thr = [s.get("threads") for s in series if s.get("threads") is not None]
            lines.append("| %s | %s | %s | %s | %s | %s |" % (
                {"app": "RTTS", "tts": "TTS worker", "rvc": "RVC worker", "llama": "llama-server",
                 "game": "Roblox"}[p],
                "%s -> %s -> %s" % (ded[0], max(ded), ded[-1]) if ded else "-", max(shr) if shr else "-",
                "%s -> %s" % (rss[0], rss[-1]) if rss else "-", "%s -> %s" % (hnd[0], hnd[-1]) if hnd else "-",
                "%s -> %s" % (thr[0], thr[-1]) if thr else "-"))
    lines.append("")


def report_translation(lines, msgs, gpu):
    """Translated messages: outcomes, how long they waited for the translation at the start of speaking (normally 0:
    it was made while the message before played), the worker's own time, retries / fallbacks, the worker's memory."""
    tm = [m for m in msgs if m.get("tr_outcome")]
    if not tm:
        return
    lines.append("## Translation\n")
    outcomes = {}
    for m in tm:
        outcomes[m["tr_outcome"]] = outcomes.get(m["tr_outcome"], 0) + 1
    langs = sorted({str(m.get("tr_lang")) for m in tm})
    lines.append("%d translated messages (%s); outcomes: %s. A failed one was spoken in English (status bar note)."
                 % (len(tm), ", ".join(langs), ", ".join("%s %d" % kv for kv in sorted(outcomes.items()))))
    lines.append("")
    lines.append(STAT_HEAD)
    for name, key, unit in (("waited at the start of speaking", "tr_wait_s", "s"),
                            ("Enter to translation ready", "tr_total_s", "s"),
                            ("in the translator's queue", "tr_queue_s", "s"),
                            ("worker time (ms)", "tr_worker_ms", "ms"), ("worker processor time (ms)", "tr_cpu_ms", "ms"),
                            ("first audio, translated messages", "audible", "s")):
        s_ = summary([m.get(key) for m in tm])
        if s_.get("n"):
            lines.append(stat_row(name, s_, unit="" if unit == "ms" else "s", nd=1 if unit == "ms" else 3))
    plain = [m.get("audible") for m in msgs if not m.get("tr_outcome") and m.get("audible") is not None]
    if plain:
        lines.append(stat_row("first audio, other messages", summary(plain), nd=3))
    lines.append("")
    tot = {k: sum(int(m.get(k) or 0) for m in tm) for k in ("tr_protected", "tr_replaced", "tr_fallback_style",
                                                             "tr_fallback_split", "tr_suspect_retry",
                                                             "tr_suspect_left", "tr_inner_tags", "tr_tags")}
    lines.append("Dictionary words: %d protected, %d replaced; placeholder fallbacks: %d other style, %d in pieces "
                 "(every word kept: the pipeline checks it). Broken-looking sentences retried: %d, still broken "
                 "(spoken in English): %d. Tags: %d, of them %d inside a sentence (put back at a break)." % (
                     tot["tr_protected"], tot["tr_replaced"], tot["tr_fallback_style"], tot["tr_fallback_split"],
                     tot["tr_suspect_retry"], tot["tr_suspect_left"], tot["tr_tags"], tot["tr_inner_tags"]))
    mem = [((g.get("proc") or {}).get("translate") or {}) for g in gpu]
    priv = [x.get("priv") for x in mem if x.get("priv") is not None]
    if priv:
        lines.append("")
        lines.append("Translation worker memory (private, MB): first %.0f, median %.0f, max %.0f, last %.0f; processor "
                     "cores (5 s samples): median %.2f, max %.2f." % (
                         priv[0], statistics.median(priv), max(priv), priv[-1],
                         statistics.median([x.get("cores") or 0 for x in mem if x]),
                         max([x.get("cores") or 0 for x in mem if x] or [0])))
    lines.append("")


def report_events(lines, events, logs, t0, t1):
    rows = []
    for e in events:
        if e.get("e") in ("diagnostics_off",):
            continue
        rows.append((e["_t"], "RTTS", e["e"] + " " + ", ".join("%s=%s" % (k, v) for k, v in e.items()
                                                              if k not in ("k", "e", "t", "up", "_t"))))
    for e in logs:
        if t0 - dt.timedelta(minutes=5) <= e["_t"] <= t1 + dt.timedelta(minutes=5):
            what = e["what"]
            if what == "length limit":
                what = "length limit hit (%s s%s)" % (e.get("limit_s"), ", %s characters" % e["chars"]
                                                      if e.get("chars") else "")
            rows.append((e["_t"], e["log"], what))
    if not rows:
        return
    rows.sort(key=lambda r: r[0])
    lines.append("## Events\n")
    limits = [r for r in rows if "length limit" in r[2]]
    if limits:
        per_h = {}
        for r in limits:
            k = r[0].strftime("%H:00")
            per_h[k] = per_h.get(k, 0) + 1
        lines.append("Length-limit stops (a message that ran on past what its text needs): %d; per hour: %s.\n" % (
            len(limits), ", ".join("%s %d" % kv for kv in sorted(per_h.items()))))
    lines.append("| time | from | what |\n| --- | --- | --- |")
    shown = [r for r in rows if "length limit" not in r[2]]
    for t, src, what in shown[:300]:
        lines.append("| %s | %s | %s |" % (t.strftime("%H:%M:%S"), src, what.replace("|", "/")))
    lines.append("")


def md_to_html(md, charts, title):
    """Just enough Markdown (headings, tables, lists, paragraphs, bold/italics) for these reports."""
    out, table = [], []

    def inline(s):
        s = html.escape(s)
        s = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s)
        return re.sub(r"\*(.+?)\*", r"<i>\1</i>", s)

    def flush():
        if table:
            rows = [r for r in table if not re.match(r"^\|\s*-", r)]
            out.append("<table>")
            for i, r in enumerate(rows):
                cells = [c.strip() for c in r.strip().strip("|").split("|")]
                tag = "th" if i == 0 else "td"
                out.append("<tr>" + "".join("<%s>%s</%s>" % (tag, inline(c), tag) for c in cells) + "</tr>")
            out.append("</table>")
            table.clear()

    for line in md.splitlines():
        if line.startswith("|"):
            table.append(line)
            continue
        flush()
        if line.startswith("#"):
            n = len(line) - len(line.lstrip("#"))
            out.append("<h%d>%s</h%d>" % (n, inline(line[n:].strip()), n))
            if line.startswith("## ") and line[3:].strip() in charts:
                out.append(charts[line[3:].strip()])
        elif line.startswith("- "):
            out.append("<li>%s</li>" % inline(line[2:]))
        elif line.strip():
            out.append("<p>%s</p>" % inline(line))
    flush()
    return ("<!doctype html><html><head><meta charset='utf-8'><title>%s</title><style>"
            "body{font-family:Segoe UI,sans-serif;max-width:1100px;margin:24px auto;padding:0 16px;color:#222}"
            "table{border-collapse:collapse;margin:8px 0 16px;font-size:13px}td,th{border:1px solid #ccc;"
            "padding:3px 7px;text-align:left}th{background:#f2f2f2}h2{margin-top:28px;border-bottom:1px solid #ddd}"
            "li{margin:2px 0}</style></head><body>%s</body></html>") % (html.escape(title), "\n".join(out))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("files", nargs="*", help="diagnostics files (session-*.jsonl)")
    ap.add_argument("--latest", action="store_true", help="the newest file in %%APPDATA%%\\RTTS-Custom\\diagnostics")
    ap.add_argument("--gpu-csv", help="an nvidia-smi log (CSV) to add")
    ap.add_argument("--logs", help="folder with tts-worker.log / rvc-worker.log (default: RTTS-Custom's own)")
    ap.add_argument("--out", help="output file name without extension")
    ap.add_argument("--open", action="store_true", help="open the HTML report")
    a = ap.parse_args()
    files = [Path(p) for p in a.files]
    if a.latest:
        found = sorted((APPDATA_DIR / "diagnostics").glob("session-*.jsonl"), key=lambda p: p.stat().st_mtime)
        if not found:
            sys.exit("No diagnostics files in %s (turn them on in Settings > General > Diagnostics)" %
                     (APPDATA_DIR / "diagnostics"))
        files.append(found[-1])
    if not files and not a.gpu_csv:
        sys.exit("Give a diagnostics file, --latest, or --gpu-csv")
    session, msgs, gpu, events = {}, [], [], []
    for p in files:
        s, m, g, e = load_diag(p)
        session = session or s
        msgs += m
        gpu += g
        events += e
    msgs.sort(key=lambda m: m["_t"])
    gpu.sort(key=lambda g: g["_t"])
    nv = load_nvsmi(a.gpu_csv) if a.gpu_csv else []
    stamps = [m["_t"] for m in msgs] + [g["_t"] for g in gpu] + [r["_t"] for r in nv]
    if not stamps:
        sys.exit("Nothing to report: the files have no messages or samples.")
    t0, t1 = min(stamps), max(stamps)
    log_dir = Path(a.logs) if a.logs else (APPDATA_DIR if not files or not session.get("bench") else None)
    logs = []
    if log_dir is not None:
        logs = load_worker_log(log_dir / "tts-worker.log", "tts") + load_worker_log(log_dir / "rvc-worker.log", "rvc")
        logs = [e for e in logs if t0 - dt.timedelta(minutes=10) <= e["_t"] <= t1 + dt.timedelta(minutes=10)]

    title = "RTTS session report %s" % t0.strftime("%Y-%m-%d %H:%M")
    lines = ["# " + title, ""]
    if session:
        lines.append("Recorded by RTTS %s %s, %s (driver %s). Model at start: %s, voice %s, character %s, preset %s." % (
            session.get("app", ""), session.get("commit", ""), _get(session, "gpu", "name", default="?"),
            _get(session, "gpu", "driver", default="?"), session.get("model"), session.get("voice"),
            session.get("character") or "off", session.get("preset")))
        lines.append("")
    lines.append("Covers %s to %s (%.2f h)." % (t0.strftime("%H:%M:%S"), t1.strftime("%H:%M:%S"),
                                               (t1 - t0).total_seconds() / 3600))
    lines.append("")
    charts = {}
    ev_marks = [(e["_t"], e["e"]) for e in events if e.get("e", "").startswith(("load", "worker_restart", "char"))]
    ev_marks += [(e["_t"], e["what"]) for e in logs if e["what"].startswith(("start", "Loaded"))]
    if msgs:
        report_messages(lines, msgs, gpu, t0)
        ok = [m for m in msgs if m["audible"] is not None]
        series = [("first audio (unqueued)", [(m["_t"], m["audible"]) for m in ok
                                              if not m["queued"] and not m["playing"]], COLORS[0], "dots"),
                  ("queued", [(m["_t"], m["audible"]) for m in ok if m["queued"] or m["playing"]], COLORS[1], "dots"),
                  ("TTS first piece", [(m["_t"], m["tts_first"]) for m in ok], COLORS[2], "dots")]
        charts["Messages"] = svg_chart("Seconds from Enter to first audio, per message", series, t0, t1, "seconds",
                                       y_max=min(6.0, max([m["audible"] for m in ok] + [1.0]) * 1.1), events=ev_marks)
        sp = [("ms per decoding step", [(m["_t"], m["ms_step"]) for m in msgs], COLORS[3], "dots"),
              ("RVC ms per chunk", [(m["_t"], m["rvc_chunk_ms"]) for m in msgs], COLORS[4], "dots")]
        charts["Messages"] += svg_chart("Engine speed per message (lower is faster)", sp, t0, t1, "ms",
                                        events=ev_marks)
    if gpu:
        report_gpu(lines, gpu)
        report_translation(lines, msgs, gpu)
        mem_series = [("card used", [(g["_t"], g.get("used")) for g in gpu], COLORS[6], "line")]
        for i, (p, name) in enumerate((("tts", "TTS worker"), ("rvc", "RVC worker"), ("game", "Roblox"))):
            pts = [(g["_t"], _get(g, "proc", p, "ded")) for g in gpu]
            if any(v for _t, v in pts):
                mem_series.append((name + " (card)", pts, COLORS[i], "line"))
            shr = [(g["_t"], (_get(g, "proc", p, "shr") or 0)) for g in gpu]
            if any(v and v > 200 for _t, v in shr):
                mem_series.append((name + " (spilled to RAM)", shr, COLORS[i + 3], "line"))
        charts["Graphics card and memory (RTTS's 5 s samples)"] = svg_chart(
            "Graphics card memory (MB)", mem_series, t0, t1, "MB", y_max=8192, events=ev_marks) + svg_chart(
            "Clocks (MHz)", [("graphics", [(g["_t"], g.get("gr")) for g in gpu], COLORS[0], "line"),
                             ("memory / 4", [(g["_t"], (g.get("mem") or 0) / 4) for g in gpu], COLORS[1], "line")],
            t0, t1, "MHz", events=ev_marks)
    if nv:
        report_gpu(lines, nv, "nvidia-smi log %s" % Path(a.gpu_csv).name)
        key = "Graphics card and memory (nvidia-smi log %s)" % Path(a.gpu_csv).name
        charts[key] = svg_chart("Card memory used / free (MB)",
                                [("used", [(r["_t"], r["used"]) for r in nv], COLORS[0], "line"),
                                 ("free", [(r["_t"], r["free"]) for r in nv], COLORS[2], "line")],
                                t0, t1, "MB", y_max=8192, events=ev_marks) + svg_chart(
            "Load (%) and graphics clock / 30", [("load %", [(r["_t"], r["util"]) for r in nv], COLORS[3], "line"),
                                                 ("graphics MHz / 30", [(r["_t"], (r["gr"] or 0) / 30) for r in nv],
                                                  COLORS[1], "line")], t0, t1, "", y_max=100, events=ev_marks)
        if msgs:
            lines.append("First audio (unqueued) vs the nvidia-smi sample nearest each message:\n")
            clean = [m for m in msgs if m["audible"] is not None and not m["queued"] and not m["playing"]]
            lines.append("| card state | n | median | p90 |\n| --- | --- | --- | --- |")
            for name, pred in (("free < 512 MB", lambda r: r["free"] is not None and r["free"] < 512),
                               ("free >= 512 MB", lambda r: r["free"] is not None and r["free"] >= 512),
                               ("P3 (memory clock 5 GHz)", lambda r: r["ps"] == "P3"),
                               ("P2 / P0", lambda r: r["ps"] in ("P2", "P0"))):
                lines.append("| %s | %s |" % (name, " | ".join(_state_cells(clean, nv, pred))))
            lines.append("")
    report_events(lines, events, logs, t0, t1)
    md = "\n".join(lines) + "\n"
    base = Path(a.out) if a.out else (files[0].with_suffix("") if files else Path(a.gpu_csv).with_suffix(""))
    md_path, html_path = Path(str(base) + ".report.md"), Path(str(base) + ".report.html")
    md_path.write_text(md, encoding="utf-8")
    html_path.write_text(md_to_html(md, charts, title), encoding="utf-8")
    print("wrote %s\n      %s" % (md_path, html_path))
    if a.open:
        webbrowser.open(html_path.resolve().as_uri())


if __name__ == "__main__":
    main()
