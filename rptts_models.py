"""Models and Languages (session 32): what RPTTS can download, what is on this PC, and taking it off again.

No heavy imports (RTTS imports it at start). RTTS.py builds the packs from its catalog (`App.model_packs`); this
module only knows files and folders, so the checks can run it on a scratch folder (benchmarks/checks/models_check.py).

A pack is one thing a user installs or uninstalls: a voice model ("Chatterbox Turbo"), one language's model of a model
that has one per language ("Pocket TTS - Italiano"), one Piper voice, or a translation model. Packs may share files
(Chatterbox's common files, Kokoro's voice pack, Qwen3-TTS's speech tokenizer): uninstalling a pack deletes only the
files no other INSTALLED pack lists, so a model that still works never loses a file. Packed files (models\\chatterbox-
voices, pocket-voices, vocal-fx, rvc_base, imported voices) are never in a pack, so they are never deleted.

Deleting is limited to paths inside the models folder (a pack naming anything outside it is refused), and `.part`
leftovers of an interrupted download are removed with their file.
"""

import os
import shutil
from pathlib import Path

PROMPT_CHOICES = ("ask", "always", "never")   # setting "model_downloads": before a language / voice download
PROMPT_ENV = "RPTTS_DOWNLOAD_PROMPT"          # tests: overrides the setting (ui_check etc. use "always", the old way)


def prompt_policy(setting):
    """The download prompt's policy: the test override, else the setting, else "ask"."""
    over = (os.environ.get(PROMPT_ENV) or "").strip().lower()
    if over in PROMPT_CHOICES:
        return over
    return setting if setting in PROMPT_CHOICES else "ask"


class Pack:
    """files: remote() entries (name under models\\, size or approx, unpack folder); dirs: extra folders under models\\
    that only this pack writes (caches made on first use, hard-linked copies) and that go with it; langs: language
    codes it speaks (one = a language's own download); entries: catalog ids that use it; group: the model it belongs
    to in the "by model" view."""

    kind = "files"

    def __init__(self, pid, name, group, langs, files=(), dirs=(), entries=(), voice=None, note=""):
        self.id, self.name, self.group, self.langs = pid, name, group, tuple(langs)
        self.files, self.dirs, self.entries = list(files), list(dirs), tuple(entries)
        self.voice, self.note = voice, note

    def total_bytes(self):
        """Everything it downloads (shared files included)."""
        return sum(r.size or r.approx for r in self.files)


class TranslationPack(Pack):
    """A translation model: downloaded, then converted into models\\translate\\<id> (the download is deleted after the
    conversion). `installed_fn(models_root, mid)`, `folders`: the converted model's folder and its download folder."""

    kind = "translation"

    def __init__(self, pid, name, lang, mid, download_bytes, disk_bytes, installed_fn, folders, note=""):
        Pack.__init__(self, pid, name, "Translation", (lang,), note=note)
        self.mid, self.download, self.disk = mid, download_bytes, disk_bytes
        self.installed_fn, self.folders = installed_fn, list(folders)

    def total_bytes(self):
        return self.download


def walk_files(path):
    """(file identity, size, link count) of a file, or of every file under a folder. Qwen3-TTS's speech_tokenizer
    folders are hard links to models\\qwen3-tts-tokenizer: the identity (device, inode) counts such a file once."""
    path = str(path)
    if os.path.isfile(path):
        items = [path]
    else:
        items = []
        try:
            for root, _dirs, names in os.walk(path):
                items += [os.path.join(root, n) for n in names]
        except OSError:
            pass
    for f in items:
        try:
            st = os.stat(f)
        except OSError:
            continue
        yield (st.st_dev, st.st_ino) if st.st_ino else f, st.st_size, max(1, st.st_nlink)


def unique_bytes(paths):
    """Bytes of the files under `paths`, each file (hard links included) counted once."""
    seen, total = set(), 0
    for p in paths:
        for key, size, _links in walk_files(p):
            if key not in seen:
                seen.add(key)
                total += size
    return total


def folder_bytes(path):
    return unique_bytes([path])


def _inside(root, path):
    try:
        root, path = Path(root).resolve(), Path(path).resolve()
    except OSError:
        return False
    return path != root and root in path.parents


class Inventory:
    """The packs over one models folder. `ready(r)` says whether a remote() file is complete on disk (RTTS's
    remote_ready, which reads unpack markers); `unpack_marker(r)` its marker path (zip downloads)."""

    def __init__(self, model_dir, packs, ready):
        self.model_dir = Path(model_dir)
        self.packs = list(packs)
        self.by_id = {p.id: p for p in self.packs}
        self.ready = ready

    # ---------------------------------------------------------------- state and sizes
    def state(self, p):
        """"installed", "partial" (some of its own files there) or "missing"."""
        if p.kind == "translation":
            if p.installed_fn(self.model_dir, p.mid):
                return "installed"
            return "partial" if any(self._exists(f) for f in p.folders) else "missing"
        if not p.files:
            return "installed"
        done = [self.ready(r) for r in p.files]
        if all(done):
            return "installed"
        own = [r for r, d in zip(p.files, done) if d and not self.shared_with(p, r)]
        return "partial" if own or any(self._part(r) for r in p.files) else "missing"

    def installed(self, p):
        return self.state(p) == "installed"

    def _exists(self, rel):
        return (self.model_dir / rel).exists()

    def _part(self, r):
        return (self.model_dir / (r.name + ".part")).exists()

    def disk_bytes(self, p):
        """What it takes on this drive now (shared files counted in full, caches included, hard links once)."""
        return unique_bytes(self._paths(p))

    def _paths(self, p):
        if p.kind == "translation":
            paths = [self.model_dir / f for f in p.folders]
        else:
            paths = ([self.model_dir / (r.unpack if r.unpack and self.ready(r) else r.name) for r in p.files]
                     + [self.model_dir / d for d in p.dirs])
        return [x for x in paths if _inside(self.model_dir, x)]

    def missing_bytes(self, p):
        """What installing it would still download."""
        if p.kind == "translation":
            return 0 if self.installed(p) else p.download
        return sum(r.size or r.approx for r in p.files if not self.ready(r))

    def shared_with(self, p, r):
        """The other packs that list file r."""
        return [q for q in self.packs if q is not p and q.kind == "files" and any(x.name == r.name for x in q.files)]

    def shares(self, p):
        """{other pack name: bytes they share}, for the details line."""
        out = {}
        for r in p.files:
            for q in self.shared_with(p, r):
                out[q.name] = out.get(q.name, 0) + (r.size or r.approx)
        return out

    # ---------------------------------------------------------------- uninstall
    def removal(self, p, keep=()):
        """(paths to delete, bytes freed): its files no other installed pack needs and that aren't in `keep` (file
        names RPTTS needs now: the loaded / loading / picked voice's, a running download's), its .part leftovers, its
        own folders; every path inside the models folder."""
        paths = []
        if p.kind == "translation":
            paths = [self.model_dir / f for f in p.folders]
        else:
            keep = set(keep)
            for q in self.packs:
                if q is not p and q.kind == "files" and self.installed(q):
                    keep.update(r.name for r in q.files)
            for r in p.files:
                if r.name in keep:
                    continue
                paths.append(self.model_dir / r.name)
                paths.append(self.model_dir / (r.name + ".part"))
                if r.unpack:
                    paths.append(self.model_dir / r.unpack)
            paths += [self.model_dir / d for d in p.dirs]
        paths = [x for x in paths if _inside(self.model_dir, x) and x.exists()]
        return paths, freed_bytes(paths)

    def uninstall(self, p, keep=()):
        """Delete what removal() lists, then empty folders it leaves (never the models folder itself). Returns
        (bytes freed, [errors]). A file the voice engine still has open can't be deleted on Windows: reported."""
        paths, _freed = self.removal(p, keep)
        errors, gone = [], []
        parents = set()
        for x in paths:
            n = freed_bytes([x])     # (a link whose twin was deleted just before now counts: its link count fell)
            try:
                if x.is_dir():
                    shutil.rmtree(str(x))
                else:
                    x.unlink()
                gone.append((x, n))
                parents.add(x.parent)
            except OSError as e:
                errors.append("%s: %s" % (x.name, e.strerror or e))
        freed = sum(n for _x, n in gone)
        for d in sorted(parents, key=lambda q: len(q.parts), reverse=True):
            self._prune(d)
        return freed, errors

    def _prune(self, d):
        """Remove d and its parents while they are empty, stopping at the models folder."""
        while _inside(self.model_dir, d):
            try:
                d.rmdir()
            except OSError:
                return
            d = d.parent

    def total_disk(self):
        """Bytes of every pack on this drive, shared files counted once."""
        paths = []
        for p in self.packs:
            paths += self._paths(p)
        return unique_bytes(dict.fromkeys(paths))


def freed_bytes(paths):
    """What deleting `paths` frees: a hard-linked file only when all its links are among them."""
    links, sizes = {}, {}
    for p in paths:
        for key, size, n in walk_files(p):
            links[key] = links.get(key, 0) + 1
            sizes[key] = (size, n)
    return sum(size for key, (size, n) in sizes.items() if links[key] >= n)


def size_text(n):
    """Bytes as "812 MB" / "3.8 GB" (decimal, like the model list)."""
    mb = n / 1e6
    if mb >= 1000:
        return "%.1f GB" % (mb / 1000.0)
    if mb >= 1 or n == 0:
        return "%d MB" % round(mb)
    return "%d KB" % max(1, round(n / 1e3))


# ---------------------------------------------------------------------------------------------------------------------
# Voice engines (session 34): the optional parts the installer sets up, each its own Python environment beside
# RPTTS.exe. They are programs, not voice models: a voice model downloads into models\ and needs its engine to run.
# Sizes are the installer's estimates (RPTTS.iss [Components]): `download` during setup, `disk` once set up. The
# shared parts (the installer's Python in python\, uv in tools\) are never removed with an engine, and neither is
# anything under models\ (voice models, rvc_base, imported character voices) or %APPDATA%\RTTS-Custom (profiles).

class Engine:
    def __init__(self, key, name, venv, what, hardware, download, disk, gpu, models=""):
        self.key, self.name, self.venv, self.what, self.hardware = key, name, venv, what, hardware
        self.download, self.disk = int(download), int(disk)
        # "" (processor), "recommended" or "required" (NVIDIA); session 39: "amd" (a Radeon card AMD's Windows
        # PyTorch supports, ROCm) or "directx" (any DirectX 12 card, DirectML)
        self.gpu = gpu
        self.models = models        # the Voice models group(s) that need it
        self.amd = gpu in ("amd", "directx")      # the experimental AMD build of an engine (setup_amd.ps1)


ENGINES = (
    Engine("chatterbox", "Chatterbox", ".venv-chatterbox",
           "Expressive voices with sound tags such as [laugh] (Turbo, Standard and Nano).",
           "An NVIDIA graphics card is recommended; on the processor it is slow.", 3.0e9, 4.6e9, "recommended",
           "Chatterbox"),
    Engine("qwen3", "Qwen3-TTS", ".venv-qwen3tts",
           "The most natural voices, with speaking tones.",
           "Needs an NVIDIA graphics card (RTX 20 series or newer).", 3.0e9, 4.6e9, "required", "Qwen3-TTS"),
    Engine("pocket", "Pocket TTS", ".venv-pocket",
           "Lightweight voices in several languages.",
           "Runs on the processor: any PC.", 0.3e9, 0.7e9, "", "Pocket TTS"),
    Engine("rvc", "Character voices (RVC)", ".venv-rvc",
           "Turns any voice into a character's voice.",
           "An NVIDIA graphics card is recommended; on the processor it is slow.", 3.0e9, 4.9e9, "recommended"),
    Engine("translate", "Translation", ".venv-translate",
           "Translates what you type before it is spoken (English to eleven languages).",
           "Runs on the processor: any PC.", 0.04e9, 0.15e9, ""),
    Engine("languages", "Japanese and Mandarin for Kokoro", ".venv-languages",
           "Kokoro's reader for Japanese and Mandarin text.",
           "Runs on the processor: any PC.", 0.3e9, 0.45e9, ""),
    # RPTTS session 39: the experimental AMD builds (setup_amd.ps1). Measured in session 40 (a real setup_amd.ps1
    # -Installed run for gfx1200 in a scratch folder, 2026-12-10): each ROCm part on its own downloads AMD's PyTorch +
    # ROCm runtime (1.69 GB) + its own packages (RVC 56 MB, Chatterbox 130 MB, Qwen3-TTS 135 MB) + Python (22 MB);
    # disk = the environment (RVC 4.86, Chatterbox 5.23, Qwen3-TTS 5.12 GB) + Python, RVC + its base models (0.38 GB).
    Engine("kokoro-amd", "Kokoro on the graphics card (DirectML)", ".venv-directml",
           "Runs Kokoro Faster and Best on the graphics card instead of the processor (experimental).",
           "Any DirectX 12 graphics card; made for AMD Radeon cards.", 0.06e9, 0.18e9, "directx", "Kokoro"),
    Engine("rvc-amd", "Character voices for AMD (ROCm)", ".venv-rvc-rocm",
           "Character voices (RVC) on an AMD graphics card (experimental).",
           "AMD Radeon RX 9000 or RX 7000 series with a recent Adrenalin driver.", 1.8e9, 5.4e9, "amd"),
    Engine("chatterbox-amd", "Chatterbox for AMD (ROCm)", ".venv-chatterbox-rocm",
           "Chatterbox Turbo, Standard and Nano on an AMD graphics card (experimental).",
           "AMD Radeon RX 9000 or RX 7000 series with a recent Adrenalin driver.", 1.85e9, 5.4e9, "amd",
           "Chatterbox"),
    Engine("qwen3-amd", "Qwen3-TTS for AMD (ROCm)", ".venv-qwen3tts-rocm",
           "Qwen3-TTS on an AMD graphics card (experimental; its int8 model is slower there for now).",
           "AMD Radeon RX 9000 or RX 7000 series with a recent Adrenalin driver.", 1.9e9, 5.3e9, "amd",
           "Qwen3-TTS"),
)
AMD_FOR = {"kokoro": "kokoro-amd", "rvc": "rvc-amd", "chatterbox": "chatterbox-amd", "qwen3": "qwen3-amd"}
ENGINES_BY_KEY = {e.key: e for e in ENGINES}
BUILT_IN_ENGINES = "Kokoro, Piper, eSpeak, Orpheus"
REMOVING = ".removing"          # <venv>.removing: an engine being deleted (renamed first, so a running one fails fast)


def engine_state(app_dir, e):
    """"installed" (its Python is there and no setup is unfinished), "partial" (a folder from an unfinished setup)
    or "missing"."""
    venv = Path(app_dir) / e.venv
    if (venv / "Scripts" / "python.exe").is_file() and not venv.with_name(venv.name + ".rptts-setup.pending").exists():
        return "installed"
    return "partial" if venv.exists() else "missing"


def engine_disk(app_dir, e):
    """Bytes its environment takes now (a walk over thousands of files: call it off the Tk thread)."""
    return folder_bytes(Path(app_dir) / e.venv)


def remove_engine(app_dir, e):
    """Delete an engine's environment: (bytes freed, error or ""). It is renamed to <venv>.removing first, which
    Windows refuses while any of its programs runs (error, nothing deleted). Only that folder, its setup marker and
    stamp go; Python, uv, models and settings stay."""
    root = Path(app_dir)
    venv = root / e.venv
    if venv.name != e.venv or not venv.name.startswith(".venv-"):
        return 0, "not an engine folder"
    gone = venv.with_name(venv.name + REMOVING)
    freed = 0
    if venv.exists():
        if gone.exists():
            clear_removed(root)
        try:
            venv.rename(gone)
        except OSError as err:
            return 0, "in use: %s" % (err.strerror or err)
    try:
        venv.with_name(venv.name + ".rptts-setup.pending").unlink()
    except OSError:
        pass
    if gone.exists():
        freed = folder_bytes(gone)
        shutil.rmtree(str(gone), ignore_errors=True)
        if gone.exists():
            left = folder_bytes(gone)
            return freed - left, "some files couldn't be deleted yet (they go when RPTTS next removes an engine)"
    return freed, ""


def clear_removed(app_dir):
    """Delete what an earlier removal left behind (<venv>.removing folders)."""
    for d in Path(app_dir).glob(".venv-*" + REMOVING):
        if d.is_dir():
            shutil.rmtree(str(d), ignore_errors=True)
