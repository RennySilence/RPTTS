"""The two shared RVC base models: HuBERT (speech features) and RMVPE (pitch).

Both come from the RVC project's own Hugging Face repo, pinned to one commit and checked by size and SHA-256, so
the files can't change under RTTS. They are pickle files (.pt): setup_models.py opens them once with torch's
restricted loader and saves the weights as .safetensors, which is what the worker loads from then on. Downloading
uses the shared HTTPS helper and does not need torch.
"""

import hashlib
import json
import os
import sys
import urllib.request
from collections import namedtuple
from pathlib import Path

HF_REPO = "lj1995/VoiceConversionWebUI"
HF_COMMIT = "e6d0c1a17da07c33557852f9dfa2bd44cc75737d"

Base = namedtuple("Base", "name url size sha256 out")


def _hf(name):
    return "https://huggingface.co/%s/resolve/%s/%s" % (HF_REPO, HF_COMMIT, name)


HUBERT = Base("hubert_base.pt", _hf("hubert_base.pt"), 189507909,
              "f54b40fd2802423a5643779c4861af1e9ee9c1564dc9d32f54f20b5ffba7db96", "hubert_base.safetensors")
RMVPE = Base("rmvpe.pt", _hf("rmvpe.pt"), 181184272,
             "6d62215f4306e3ca278246188607209f09af3dc77ed4232efdd069798c4ec193", "rmvpe.safetensors")
BASE_FILES = (HUBERT, RMVPE)
MANIFEST = "manifest.json"
USER_AGENT = "RTTS-Custom (RVC base models)"


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def download(base, dest_dir, progress=None):
    """Download one base model into dest_dir (unless a verified copy is already there). Returns its path."""
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / base.name
    if dest.is_file() and dest.stat().st_size == base.size and sha256_of(dest) == base.sha256:
        return dest
    if __package__:
        from . import rtts_https
    else:
        import rtts_https

    part = dest.with_name(dest.name + ".part")
    req = urllib.request.Request(base.url, headers={"User-Agent": USER_AGENT})
    try:
        with rtts_https.urlopen(req, timeout=60) as resp, open(part, "wb") as out:
            done = 0
            while True:
                chunk = resp.read(1 << 20)
                if not chunk:
                    break
                out.write(chunk)
                done += len(chunk)
                if progress:
                    progress(base.name, done, base.size)
        got = part.stat().st_size
        if got != base.size:
            raise IOError("%s: download was incomplete (%d of %d bytes)" % (base.name, got, base.size))
        phase("verify", "Checking %s" % base.name)
        digest = sha256_of(part)
        if digest != base.sha256:
            raise IOError("%s: checksum mismatch (got %s)" % (base.name, digest))
        os.replace(part, dest)
    except BaseException:
        try:
            part.unlink()
        except OSError:
            pass
        raise
    return dest


def ready(base_dir):
    """True if both converted base models are present and were made from the pinned files."""
    base_dir = Path(base_dir)
    try:
        man = json.loads((base_dir / MANIFEST).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    for b in BASE_FILES:
        entry = man.get(b.out) or {}
        f = base_dir / b.out
        if entry.get("source_sha256") != b.sha256 or not f.is_file() or f.stat().st_size != entry.get("size"):
            return False
    return True


# Session 33: when the RPTTS installer or RPTTS reads the output (setup_common.ps1 sets RPTTS_PROGRESS=1), progress
# goes out as "@@ <phase>|<done>|<total>|<bytes per second>|<what>" lines (-1 = not known), at most twice a second.
PROGRESS_LINES = os.environ.get("RPTTS_PROGRESS") == "1"
_rate = {"name": None, "samples": [], "sent": 0.0}


def phase(kind, what, done=-1, total=-1, speed=-1):
    """One progress line (only when the setup's reader asked for them)."""
    if PROGRESS_LINES:
        print("@@ %s|%d|%d|%d|%s" % (kind, done, total, speed, what.replace("|", "/")), flush=True)


def _progress_line(name, done, total):
    import time

    now = time.monotonic()
    if _rate["name"] != name:
        _rate.update(name=name, samples=[], sent=0.0)
    samples = _rate["samples"]
    samples.append((now, done))
    while len(samples) > 2 and samples[0][0] < now - 5:
        samples.pop(0)
    if done < total and now - _rate["sent"] < 0.5:
        return
    _rate["sent"] = now
    span = now - samples[0][0]
    speed = int((done - samples[0][1]) / span) if span >= 2 else -1
    phase("download", "Downloading %s" % name, done, total, speed)


def _print_progress(name, done, total):
    if PROGRESS_LINES:
        _progress_line(name, done, total)
        return
    pct = done * 100 // total if total else 0
    sys.stderr.write("\r  %s: %3d%% (%d / %d MB)" % (name, pct, done // 1000000, total // 1000000))
    if done >= total:
        sys.stderr.write("\n")
    sys.stderr.flush()


if __name__ == "__main__":       # python -I basemodels.py <download folder>: fetch and verify only
    folder = Path(sys.argv[1])
    for b in BASE_FILES:
        print("Downloading %s" % b.name, file=sys.stderr)
        print(download(b, folder, _print_progress))
