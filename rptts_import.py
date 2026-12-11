"""RPTTS session 41: a side-by-side test build's first start (the AMD Experimental edition installs beside the public
RPTTS, with its own folder and its own data folder). Offered once, before the main window: copy the public RPTTS's
settings, character profiles and dictionaries, and share its imported character voices and downloaded voice models.

No heavy imports (RTTS.py imports this only for a side-by-side edition). Nothing of the public RPTTS is ever changed:
its data folder and its install folder are only read.

Sharing models = NTFS hard links (two names for one file, no extra space; nothing like a folder link, which
RedirectionGuard would refuse). It is safe because RPTTS never writes into an existing model file: downloads, unzips,
translation conversions, Pocket TTS voice caches and character voice imports all write a new file (.part / a temporary
folder) and then swap it in, which leaves the other edition's name on the old file; deleting a model (Models and
Languages, an uninstaller) removes only that edition's name. Not linked:
- models\\rvc_base: rvc_worker\\setup_models.py writes those files in place (each edition's setup makes its own);
- the folders the installer packs (sound-tag recordings, Chatterbox / Qwen3-TTS / Pocket TTS voices): the edition
  has its own copies, and an installer update rewrites them;
- program files (.exe / .dll, Orpheus's llama.cpp): a running program locks its file under every name, which would
  stop the other edition from updating or uninstalling it; they are copied;
- small files (< 1 MiB: model.json, configs, markers, vocabularies): copied, so a file that is ever rewritten in place
  (open(..., "w") keeps the inode) can never change in both editions at once; only the large weights are shared;
- unfinished downloads (.part, .unpacking, translate\\downloads), and anything already present.
On another drive no link is possible: imported character voices are copied (user data), voice models are left to
download again when picked (a model's small files alone would look installed).
A model file that is open in one RPTTS can't be deleted under its other name either (Windows' sharing rules): close the
other RPTTS before uninstalling a model or an edition.
"""

import json
import os
import shutil
from pathlib import Path

MARKER = "public_import.txt"          # in the edition's data folder: the offer was made (never asked again)
# the public RPTTS's installer AppId (RPTTS.iss AppGuid): its uninstall key names its folder (read only)
PUBLIC_UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\{0CC414E4-72BC-4C66-AC51-ED5AF8433D29}_is1"
DATA_FILES = ("settings.json", "character_profiles.json", "translation_dictionary.json", "dictionary_library.json",
              "speech_muting.json")
DATA_DIRS = ("dictionaries",)
NOT_SHARED = ("rvc_base", "vocal-fx", "chatterbox-voices", "qwen3-voices", "pocket-voices")
COPIED_EXT = (".exe", ".dll")
LINK_MIN = 1 << 20                    # smaller files are copied
VOICES = "rvc_voices"
# settings that belong to the public RPTTS's update channel (the edition never updates itself)
NOT_COPIED_SETTINGS = ("auto_update", "update_check")


def public_install_dir(own_dir=None):
    """The public RPTTS's install folder (from its uninstall key, read only), or None: not installed, its folder
    gone, or the same folder as this copy's."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, PUBLIC_UNINSTALL_KEY) as k:
            path = winreg.QueryValueEx(k, "Inno Setup: App Path")[0]
    except (OSError, ImportError):
        return None
    d = Path(path)
    if not (d / "RPTTS.exe").is_file():
        return None
    if own_dir is not None:
        try:
            if d.resolve() == Path(own_dir).resolve():
                return None
        except OSError:
            return None
    return d


def data_present(src):
    """The public RPTTS's data worth copying: names of the files / folders there."""
    src = Path(src)
    found = [n for n in DATA_FILES if (src / n).is_file()]
    found += [n for n in DATA_DIRS if (src / n).is_dir() and any((src / n).iterdir())]
    return found


def _walk(root):
    """(relative path, absolute path) of every file under root."""
    for d, dirs, files in os.walk(root):
        rel_dir = Path(d).relative_to(root)
        dirs[:] = [x for x in dirs if not x.endswith(".unpacking") and not (rel_dir == Path("translate") and
                                                                              x == "downloads")]
        if rel_dir == Path("."):
            dirs[:] = [x for x in dirs if x not in NOT_SHARED]
        for f in files:
            if f.endswith(".part"):
                continue
            yield rel_dir / f, Path(d) / f


def same_volume(a, b):
    """True when a hard link from a to b is possible (both on one drive; b may not exist yet)."""
    try:
        b = Path(b)
        while not b.exists():
            b = b.parent
        return Path(a).stat().st_dev == b.stat().st_dev
    except OSError:
        return False


def models_present(src_models):
    """(files, bytes) the public RPTTS has that sharing would consider (hard-linked files counted once)."""
    n = size = 0
    seen = set()
    if not Path(src_models).is_dir():
        return 0, 0
    for _rel, p in _walk(src_models):
        try:
            st = p.stat()
        except OSError:
            continue
        n += 1
        key = (st.st_dev, st.st_ino)
        if key not in seen:
            seen.add(key)
            size += st.st_size
    return n, size


def copy_data(src, dst):
    """Copy the public RPTTS's settings, character profiles, dictionaries and muting rules into this edition's data
    folder (nothing already there is replaced). Returns the names copied."""
    src, dst = Path(src), Path(dst)
    dst.mkdir(parents=True, exist_ok=True)
    done = []
    for name in DATA_FILES:
        s, d = src / name, dst / name
        if not s.is_file() or d.exists():
            continue
        if name == "settings.json":
            try:
                data = json.loads(s.read_text(encoding="utf-8"))
            except (OSError, ValueError, UnicodeError):
                continue
            if not isinstance(data, dict):
                continue
            for k in NOT_COPIED_SETTINGS:
                data.pop(k, None)
            tmp = d.with_name(d.name + ".tmp")
            tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
            os.replace(tmp, d)
        else:
            tmp = d.with_name(d.name + ".tmp")
            shutil.copyfile(s, tmp)
            os.replace(tmp, d)
        done.append(name)
    for name in DATA_DIRS:
        s = src / name
        if not s.is_dir():
            continue
        for f in s.iterdir():
            d = dst / name / f.name
            if f.is_file() and not d.exists():
                d.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(f, d)
                if name not in done:
                    done.append(name)
    return done


def share_models(src_models, dst_models, progress=None):
    """Hard-link the public RPTTS's imported character voices and downloaded models into this edition's models
    folder (see the module docstring for what is skipped). Returns {"linked", "linked_bytes", "copied",
    "copied_bytes", "skipped" (other drive: models left to download), "present", "failed"}."""
    src_models, dst_models = Path(src_models), Path(dst_models)
    out = {"linked": 0, "linked_bytes": 0, "copied": 0, "copied_bytes": 0, "skipped": 0, "present": 0, "failed": 0}
    if not src_models.is_dir():
        return out
    dst_models.mkdir(parents=True, exist_ok=True)
    linkable = same_volume(src_models, dst_models)
    for i, (rel, s) in enumerate(_walk(src_models)):
        if progress is not None and i % 200 == 0:
            progress(i)
        d = dst_models / rel
        if d.exists():
            out["present"] += 1
            continue
        voice = bool(rel.parts) and rel.parts[0] == VOICES
        if not linkable and not voice:
            out["skipped"] += 1                                # another drive: it downloads again when picked
            continue
        try:
            size = s.stat().st_size
            d.parent.mkdir(parents=True, exist_ok=True)
            if linkable and size >= LINK_MIN and s.suffix.lower() not in COPIED_EXT:
                os.link(s, d)
                out["linked"] += 1
                out["linked_bytes"] += size
            else:
                _copy(s, d)
                out["copied"] += 1
                out["copied_bytes"] += size
        except OSError:
            out["failed"] += 1
    _drop_empty(dst_models)
    return out


def _copy(s, d):
    tmp = d.with_name(d.name + ".part")
    shutil.copyfile(s, tmp)
    os.replace(tmp, d)


def _drop_empty(root):
    for d, _dirs, _files in sorted(os.walk(root), key=lambda t: -len(t[0])):
        if d != str(root):
            try:
                os.rmdir(d)                                     # only empty folders go
            except OSError:
                pass


def offered(data_dir):
    return (Path(data_dir) / MARKER).is_file()


def mark_offered(data_dir, text):
    try:
        Path(data_dir).mkdir(parents=True, exist_ok=True)
        (Path(data_dir) / MARKER).write_text(text, encoding="utf-8")
    except OSError:
        pass


def gb(n):
    return "%.1f GB" % (n / 1e9) if n >= 1e8 else "%d MB" % max(1, round(n / 1e6))


def ask(root, title, edition_name, data_names, models, same_drive, tr=lambda s: s):
    """The one-time question (modal, before the main window). Returns (copy_data, share_models) or None (Start
    fresh). models = (files, bytes) or None."""
    import tkinter as tk
    from tkinter import ttk
    win = tk.Toplevel(root)
    win.title(title)
    win.resizable(False, False)
    f = ttk.Frame(win, padding=(16, 14))
    f.grid(row=0, column=0)
    ttk.Label(f, wraplength=460, justify="left", text=tr(
        "RPTTS %s is installed beside your RPTTS, with its own folder and settings. Do you want to start from what "
        "you have in RPTTS? Nothing in your RPTTS is changed.") % edition_name).grid(row=0, column=0, sticky="w")
    v_data = tk.BooleanVar(value=bool(data_names))
    v_models = tk.BooleanVar(value=bool(models and models[0]))
    c1 = ttk.Checkbutton(f, variable=v_data, text=tr("Copy my settings, character profiles and dictionaries"))
    c1.grid(row=1, column=0, sticky="w", pady=(12, 0))
    if not data_names:
        c1.state(["disabled"])
    if models and models[0]:
        hint = (tr("Use my imported character voices and downloaded voice models (%s): shared on disk with RPTTS, "
                   "no extra space") % gb(models[1]) if same_drive else
                tr("Copy my imported character voices (the voice models are on another drive: they download again "
                   "when you pick them)"))
    else:
        hint = tr("Use my imported character voices and downloaded voice models (none found)")
    c2 = ttk.Checkbutton(f, variable=v_models, text=hint)
    c2.grid(row=2, column=0, sticky="w", pady=(6, 0))
    if not (models and models[0]):
        c2.state(["disabled"])
    ttk.Label(f, wraplength=460, justify="left", foreground="#666666", text=tr(
        "This is asked once. Changes you make later in either RPTTS stay in that one.")).grid(
        row=3, column=0, sticky="w", pady=(10, 0))
    result = [None]

    def go(choice):
        result[0] = choice
        win.destroy()

    bf = ttk.Frame(f)
    bf.grid(row=4, column=0, sticky="e", pady=(14, 0))
    ok = ttk.Button(bf, text=tr("Continue"), command=lambda: go((v_data.get(), v_models.get())))
    ok.pack(side="left")
    ttk.Button(bf, text=tr("Start fresh"), command=lambda: go(None)).pack(side="left", padx=(6, 0))
    win.protocol("WM_DELETE_WINDOW", lambda: go(None))
    win.update_idletasks()
    sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
    win.geometry("+%d+%d" % ((sw - win.winfo_width()) // 2, (sh - win.winfo_height()) // 3))
    ok.focus_set()
    win.grab_set()
    root.wait_window(win)
    return result[0]
