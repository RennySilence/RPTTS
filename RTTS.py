"""
RTTS (Roblox Text-to-Speech) - local AI voice edition.

Type in Roblox chat as normal. When you press Enter, the message is also spoken
by an offline voice into a virtual audio cable (VB-Cable), which Roblox voice
chat uses as your microphone.

Pick a language and a voice model from the lists: eSpeak, Piper, Kokoro or Orpheus,
in English, Spanish, French, Portuguese (Brazil), German, Hindi, Russian, Arabic or
Chinese. Every model runs on your own PC (no account, no API key, no internet after
the one-time download). RTTS's own text is translated in rtts_i18n.py.

RPTTS (this build, Roleplay Text-to-speech, formerly "RTTS Custom"): an optional character voice stage (RVC voice
conversion, see rtts_rvc.py and rvc_worker/) turns the spoken message into an imported character's voice before it
plays. It keeps its settings in %APPDATA%\\RTTS-Custom, apart from the regular RTTS, and only updates itself from its
own GitHub releases (RPTTS_REPO), never from the original RTTS's.


Made using AI (RTTS: mostly Claude; RPTTS: Claude Code and Codex)
"""

import atexit
import contextlib
import ctypes
import errno
import hashlib
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import unicodedata
import urllib.error
import urllib.request
import uuid
import webbrowser
from collections import deque, namedtuple
from pathlib import Path

# pythonw.exe (no console) has no stdout/stderr; make sure printing never crashes.
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w")

import tkinter as tk
from tkinter import messagebox, ttk
from tkinter import font as tkfont

# This custom build (RPTTS) adds character voices (RVC), PyTorch voices and translation. It keeps its own settings
# folder and updates only from its own GitHub releases, so an official RTTS update can't replace it and it never
# touches the regular RTTS's settings.
CUSTOM_BUILD = True
APP_TITLE = "RPTTS" if CUSTOM_BUILD else "RTTS"
APP_DESCRIPTION = "Roleplay Text-to-speech"
APP_VERSION = "1.1.1"      # the original RTTS release this build is based on
# RPTTS's own version, bump all three for every release. RPTTS_VERSION is the one people see (header, About, What's
# New, the setup filename with hyphens for spaces, the release title). RPTTS_FILE_VERSION = numbers only (the exe's Properties, the
# installer's AppVersion, which Setup compares with the installed one). RPTTS_RELEASE = the GitHub tag without "v",
# what the updater compares (version_key). 0.9.1B: v0.9.1's updater reads only the tag's first three numbers, so
# 0.9.1B used v0.9.2-b. Its updater ranks all suffixes equally, so 0.9.1C uses the newer plain v0.9.2 tag.
# 0.9.2 uses a fourth tag component so the installed 0.9.1C updater sees a newer release.
# A test build's edition (build_exe.ps1 -Edition, see read_edition below) adds its name to RPTTS_VERSION at start-up.
RPTTS_VERSION = "0.9.3"
RPTTS_FILE_VERSION = "0.9.3"
RPTTS_RELEASE = "0.9.3"
CURRENT_VERSION = RPTTS_VERSION if CUSTOM_BUILD else APP_VERSION
USER_AGENT = ("RPTTS/" + RPTTS_VERSION) if CUSTOM_BUILD else ("RTTS/" + APP_VERSION)
ORIGINAL_REPO_URL = "https://github.com/RobloxTTS/RTTS"     # the original project RPTTS is built on
RPTTS_REPO = "RennySilence/RPTTS"
GITHUB_REPO = RPTTS_REPO if CUSTOM_BUILD else "RobloxTTS/RTTS"
REPO_URL = "https://github.com/" + GITHUB_REPO
RELEASES_URL = REPO_URL + "/releases/latest"
README_URL = REPO_URL + "#readme"
RPTTS_DISCORD_URL = "https://discord.gg/Sxyc5N5qRG"
RPTTS_KOFI_URL = "https://ko-fi.com/rennysilence"
# RPTTS_UPDATE_API (tests only) points the update check at another URL, e.g. a local server with a fake release
LATEST_RELEASE_API = (os.environ.get("RPTTS_UPDATE_API")
                      or "https://api.github.com/repos/%s/releases/latest" % GITHUB_REPO)
SETUP_ASSET = re.compile(r"RPTTS-Setup-[\w.\-]+\.exe" if CUSTOM_BUILD else r"RTTS-Setup-[\w.\-]+\.exe")
# test builds' installers (RPTTS-Setup-0.9.3-AMD-Experimental.exe, RPTTS-Setup-session35-test.exe): never updates
TEST_ASSET = re.compile(r"experimental|-test\b|session\d", re.I)
IS_WIN = sys.platform == "win32"
FROZEN = bool(getattr(sys, "frozen", False))
APP_DIR = Path(sys.executable).resolve().parent if FROZEN else Path(__file__).resolve().parent


def read_edition():
    """A test build's edition, e.g. {"id": "amd-experimental", "name": "AMD Experimental", "updates": False} for the
    AMD volunteers' installer; None = the public build (every build from source, and every release). build_exe.ps1
    -Edition bakes it into the exe as _internal\\rptts-edition.json: only the exe's own bundle is read, never a file
    beside RPTTS.exe, so a public update (which replaces _internal) always ends the edition. Tests from source set
    RPTTS_TEST_EDITION to the same JSON.
    Session 41: "data" = the edition's own data folder in %APPDATA% (the AMD Experimental edition installs beside the
    public RPTTS, with its own AppId, folder and data), or None = the public RPTTS's folder (RTTS-Custom)."""
    raw = None
    try:
        if FROZEN:
            meipass = getattr(sys, "_MEIPASS", None)
            f = Path(meipass) / "rptts-edition.json" if meipass else None
            if f is not None and f.is_file():
                raw = f.read_text(encoding="utf-8")
        elif CUSTOM_BUILD:
            raw = os.environ.get("RPTTS_TEST_EDITION") or None
        if not raw:
            return None
        d = json.loads(raw)
        eid, name = str(d.get("id", "")), str(d.get("name", ""))
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,39}", eid) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 ]{0,29}", name):
            return None
        data = d.get("data")
        if data is not None:
            data = str(data)
            if (not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]{0,39}", data)
                    or data.lower() in ("rtts", "rtts-custom", "rptts")):
                return None
        return {"id": eid, "name": name, "updates": bool(d.get("updates", True)), "data": data}
    except (OSError, ValueError, UnicodeError, AttributeError):
        return None


RPTTS_BASE_VERSION = RPTTS_VERSION      # the release a test build is made from (What's New)
EDITION = read_edition()
if EDITION:
    # shown everywhere the version is (header, About, What's New, diagnostics, the AMD check, error.log), so a
    # tester's report always says which build it came from
    RPTTS_VERSION = "%s %s" % (RPTTS_VERSION, EDITION["name"])
    CURRENT_VERSION = RPTTS_VERSION
    USER_AGENT = "RPTTS/%s (%s)" % (RPTTS_RELEASE, EDITION["id"])
# A test build that is kept off the public update channel: no update check at start, Check for updates explains
# instead of asking GitHub, and it never downloads or runs an installer (install_update).
UPDATES_ENABLED = not (EDITION and not EDITION["updates"])
MODEL_DIR = APP_DIR / "models"
ORIGINAL_DATA_DIR = Path(os.environ.get("APPDATA") or Path.home()) / "RTTS"     # the regular RTTS's settings
DATA_DIR = ORIGINAL_DATA_DIR.with_name("RTTS-Custom") if CUSTOM_BUILD else ORIGINAL_DATA_DIR
PUBLIC_DATA_DIR = DATA_DIR             # the public RPTTS's data folder (a side-by-side edition only reads it)
# session 41: a side-by-side edition (AMD Experimental) keeps its own data folder; its first start offers to copy the
# public RPTTS's settings and share its models (rptts_import.py, main()).
SIDE_BY_SIDE = bool(CUSTOM_BUILD and EDITION and EDITION.get("data"))
if SIDE_BY_SIDE:
    DATA_DIR = ORIGINAL_DATA_DIR.with_name(EDITION["data"])
SETTINGS_FILE = DATA_DIR / "settings.json"
PROFILES_FILE = DATA_DIR / "character_profiles.json"   # saved character voice profiles (custom build)
ERROR_LOG = DATA_DIR / "error.log"
UPDATE_DIR = DATA_DIR / "updates"     # downloaded installers; cleared on the next start
STATS_CHOICE_FILE = DATA_DIR / "voice_stats_choice.txt"   # written by the installer's "voice stats" tick
# RPTTS: the installer's "Check GitHub for new versions" tick, left next to RPTTS.exe (RPTTS.iss). Read once on the
# next start into the update_check setting, then deleted. Updates never write it, so they never change the choice.
UPDATE_CHOICE_FILE = APP_DIR / "update_check_choice.txt"
WHATS_NEW_FILE = APP_DIR / "whats_new_version.txt"   # written by Setup when an older version is upgraded
# Anonymous voice stats (opt-in, see README > Privacy), sent to PostHog. The project API key starts with "phc_"
# (PostHog > Project settings); the host is https://us.i.posthog.com or https://eu.i.posthog.com, whichever the
# project is in. While the key is empty, RTTS sends nothing even with the setting on.
# RPTTS collects no data at all: the original RTTS's key is left out of this build, so nothing can be sent.
STATS_API_KEY = "" if CUSTOM_BUILD else "phc_n5WxUgpG4SXEELokVELgR2TY4rLeVya9TuyAUePURW4z"
STATS_HOST = "https://us.i.posthog.com"

# RTTS's own text in other languages lives in rtts_i18n.py, next to this file (PyInstaller bundles it).
if not FROZEN and str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))
import rptts_ui  # noqa: E402
from rtts_i18n import UI_FONTS, UI_LANGUAGES, set_ui_language, tr, windows_ui_language  # noqa: E402
from rtts_rvc import (CharacterVoice, Profiles, RVCError, detect_index, guess_name, index_problem, popen_outside_bundle,  # noqa: E402
                      set_priority)
import rtts_stream  # noqa: E402
import rtts_tts  # noqa: E402  (the PyTorch voice engines' worker processes)
import rtts_tags  # noqa: E402  (what each engine does with chat tags: the Tags window)
import rtts_diag  # noqa: E402  (optional session diagnostics: per-message timings, card / memory samples)
import rtts_install  # noqa: E402
import rtts_translate  # noqa: E402  ("Translate my speech": the translation worker's app side, the dictionary)
import rtts_mute  # noqa: E402  (session 28: speech muting rules + roleplay actions, applied in say())
import rtts_guard  # noqa: E402  (Resource Protection: warns when the graphics card stays overloaded)
import rtts_pitch  # noqa: E402  (RPTTS 0.9.2: Output pitch, applied after the voice and the character voice)
import rtts_filters  # noqa: E402  (RPTTS 0.9.2 phase 2: audio filters, after Output pitch)
import rptts_tutorial  # noqa: E402  (session 31: the interactive tutorial, Info & guides > Interactive tutorial)
import rptts_models  # noqa: E402  (session 32: Settings > Models and Languages, the download prompt)
import rptts_gpu  # noqa: E402  (session 39: graphics cards from DXGI, Windows' memory counters, the Radeon table)
import rptts_dml  # noqa: E402  (session 39: Kokoro on the graphics card through DirectML, the app side)
from rvc_worker import rtts_https  # noqa: E402

# Before the rename to RTTS this app kept its settings in a folder named after the old name.
OLD_DATA_DIR = DATA_DIR.parent / "RobloxChatVoice"


def migrate_old_data():
    """One time: copy the settings from the old folder so the rename loses nothing."""
    if CUSTOM_BUILD:
        return
    try:
        if OLD_DATA_DIR.is_dir() and not DATA_DIR.exists():
            shutil.copytree(OLD_DATA_DIR, DATA_DIR)
    except Exception:
        pass


# Choices the original RTTS's settings must not carry into RPTTS: they were made for RTTS, so RPTTS asks again
# (auto_update would install RPTTS updates without asking; voice_stats is never used here).
NOT_IMPORTED = ("auto_update", "voice_stats", "update_check")


def import_original_settings():
    """Custom build, first start: start from a copy of the regular RTTS's settings.json (that file is only read),
    without its update and statistics choices. A side-by-side edition first offers the public RPTTS's own
    (main(): offer_public_import), then comes here."""
    if not CUSTOM_BUILD or SETTINGS_FILE.exists():
        return
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        src = ORIGINAL_DATA_DIR / "settings.json"
        if src.is_file():
            with open(src, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                for key in NOT_IMPORTED:
                    data.pop(key, None)
                with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
                    json.dump(data, f, indent=2)
    except Exception:
        pass


migrate_old_data()
if not SIDE_BY_SIDE:
    import_original_settings()


def forget_openai_key():
    """One time: the cloud (OpenAI) voices were removed, so delete a saved API key instead of keeping it on disk."""
    try:
        with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict) and "openai_key" in data:
            del data["openai_key"]
            with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
    except Exception:
        pass


forget_openai_key()


def apply_installer_choice(path, key):
    """An installer tick leaves a 1 / 0 file. Save it as the setting `key`, then delete the file."""
    try:
        choice = path.read_text(encoding="utf-8").strip() == "1"
    except Exception:
        return
    data = {}
    try:
        with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
            loaded = json.load(f)
        if isinstance(loaded, dict):
            data = loaded
    except Exception:
        pass
    data[key] = choice
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        path.unlink()
    except Exception:
        pass


def apply_installer_stats_choice():
    """The installer's "voice stats" tick (the original RTTS only: RPTTS sends no statistics)."""
    if not CUSTOM_BUILD:
        apply_installer_choice(STATS_CHOICE_FILE, "voice_stats")


apply_installer_stats_choice()
if CUSTOM_BUILD:
    apply_installer_choice(UPDATE_CHOICE_FILE, "update_check")     # RPTTS.iss: "Check GitHub for new versions"

BASE_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
PIPER_URL = "https://huggingface.co/rhasspy/piper-voices/resolve/main/"

# One downloadable file. size / sha are checked when they are known; approx (bytes) only feeds the
# progress bar for files whose exact size isn't known in advance. unpack names a folder in models\ that a
# .zip is extracted into (the .zip itself is deleted afterwards).
Remote = namedtuple("Remote", "name url size sha approx unpack")


def remote(name, url, size=0, sha=None, approx=0, unpack=None):
    return Remote(name, url, size, sha, approx, unpack)


KOKORO_VOICES = remote("voices-v1.0.bin", BASE_URL + "voices-v1.0.bin", 28214398,
                       "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d")
KOKORO_BEST = remote("kokoro-v1.0.onnx", BASE_URL + "kokoro-v1.0.onnx", 325532387,
                     "7d5df8ecf7d4b1878015a32686053fd0eebe2bc377234608764cc0ef3636a6c5")
KOKORO_FAST = remote("kokoro-v1.0.int8.onnx", BASE_URL + "kokoro-v1.0.int8.onnx", 92361271,
                     "6e742170d309016e5891a994e1ce1559c702a2ccd0075e67ef7157974f6406cb")


# Orpheus 3B runs in llama.cpp's llama-server, and SNAC turns its sound codes into audio. Both download the first
# time Orpheus is picked. The Vulkan build of llama.cpp is one small download that uses NVIDIA, AMD and Intel
# graphics cards (on an RTX 4060 Ti it is as fast as the 650 MB CUDA build), and falls back to the processor.
# Every URL is pinned to one release / commit, so the files can't change under RTTS.
LLAMA_BUILD = "b11228"
LLAMA_DIR = "llama.cpp-%s-vulkan" % LLAMA_BUILD
LLAMA_RUNTIME = remote(
    "llama-%s-bin-win-vulkan-x64.zip" % LLAMA_BUILD,
    "https://github.com/ggml-org/llama.cpp/releases/download/%s/llama-%s-bin-win-vulkan-x64.zip"
    % (LLAMA_BUILD, LLAMA_BUILD), 33065094,
    "3b80cbb95b79b40967a4ec24592e32e966f50742d58042e777dc48862f0802d5", unpack=LLAMA_DIR)
ORPHEUS_MODEL = remote(
    "orpheus-3b-0.1-ft-Q4_K_M.gguf",
    "https://huggingface.co/unsloth/orpheus-3b-0.1-ft-GGUF/resolve/e2b00302c46af8205f521f60016600aa25a068e6/"
    "orpheus-3b-0.1-ft-Q4_K_M.gguf", 2092569120,
    "4e94a925593c8fc1c20ee50e5b0e4bf915ea106a0bda3b917ff69b02559f7ab9")
SNAC_DECODER = remote(
    "snac_24khz_decoder.onnx",
    "https://huggingface.co/onnx-community/snac_24khz-ONNX/resolve/f317cdff7efb7b2a63148c9e68bbb0320fe629a1/"
    "onnx/decoder_model.onnx", 52600822,
    "9e2991fce96c3b49c508304e656052f4f6b860fe8432164fcd976eee195fd4f0")
ORPHEUS_FILES = [ORPHEUS_MODEL, SNAC_DECODER, LLAMA_RUNTIME]
ORPHEUS_VOICES = [
    ("tara", "Tara (female)"), ("leah", "Leah (female)"), ("jess", "Jess (female)"), ("mia", "Mia (female)"),
    ("zoe", "Zoe (female)"), ("leo", "Leo (male)"), ("dan", "Dan (male)"), ("zac", "Zac (male)"),
]

# RTTS Custom: voice engines that need PyTorch (Chatterbox, Pocket TTS, Qwen3-TTS). Each runs in a worker process
# with its own Python environment (rtts_tts.py, tts_worker\, setup_engines.ps1), and only the one that is picked is
# loaded. Their files come from Hugging Face, every URL pinned to one commit and checked by size and SHA-256.
HF_URL = "https://huggingface.co/%s/resolve/%s/%s"


def hf_files(repo, rev, items):
    """remote() entries for files of one Hugging Face repo at one commit. items: (name under models\\, path in the
    repo, size, sha256)."""
    return [remote(name, HF_URL % (repo, rev, path), size, sha) for name, path, size, sha in items]


_CBT = ("ResembleAI/chatterbox-turbo", "749d1c1a46eb10492095d68fbcf55691ccf137cd")
CHATTERBOX_COMMON = hf_files(*_CBT, [      # shared by Turbo and Nano (the voice encoder also by the standard model)
    ("chatterbox-common/ve.safetensors", "ve.safetensors", 5695784,
     "f0921cab452fa278bc25cd23ffd59d36f816d7dc5181dd1bef9751a7fb61f63c"),
    ("chatterbox-common/s3gen_meanflow.safetensors", "s3gen_meanflow.safetensors", 1064875036,
     "d65cb687a2ed581ee6cc297e919ffefa63386944f42364ae13b78a594945514f"),
    ("chatterbox-common/conds.pt", "conds.pt", 169454,
     "b1852099306fd6a7814eb9d0bd10186caba7249596cc23868f78a0eefbfa5033"),
    ("chatterbox-common/added_tokens.json", "added_tokens.json", 418,
     "72e4ab6acb0d9309ac3df4b526ae5fd80a2da5bc5ab7bb02d85096a374f69193"),
    ("chatterbox-common/merges.txt", "merges.txt", 456318,
     "1ce1664773c50f3e0cc8842619a93edc4624525b728b188a9e0be33b7726adc5"),
    ("chatterbox-common/special_tokens_map.json", "special_tokens_map.json", 470,
     "92ba8063bf40aa163eadebbfe0de07c2aebe44cf0d4a9e8726580b0781fd2640"),
    ("chatterbox-common/tokenizer_config.json", "tokenizer_config.json", 3878,
     "bca16a2ac1ddbd78b8d6228f0031884cc74b6ea54b967d6f6d2ebae9ccde23e6"),
    ("chatterbox-common/vocab.json", "vocab.json", 999186,
     "f6bd25a65e4e63ca31360e9fb11c7e4f9a391a78385d640acd814092dd6eee4f")])
CHATTERBOX_TURBO = hf_files(*_CBT, [("chatterbox-turbo/t3_turbo_v1.safetensors", "t3_turbo_v1.safetensors",
                                     1915480052, "fcf1f8c1d651bb7e3acd69ee5be269b4ac10c02980b7708213d598bc9f7cdf87")])
CHATTERBOX_NANO = hf_files("ResembleAI/chatterbox-nano", "71ccd1d0081b430592cea481f4307e764e07bc64", [
    ("chatterbox-nano/t3_nano_v1.safetensors", "t3_nano_v1.safetensors", 869899204,
     "72b110185087d945dbdf54dee4e333848e1811bdd5fd6cb16ceb8da50006f0c9")])
CHATTERBOX_STANDARD = hf_files("ResembleAI/chatterbox", "5bb1f6ee58e50c3b8d408bc82a6d3740c2db6e18", [
    ("chatterbox/t3_cfg.safetensors", "t3_cfg.safetensors", 2129653744,
     "914cb1696f47527fe8852ca8f1fe1fa63cb34f76f9c715e84e067b744dd0da81"),
    ("chatterbox/s3gen.safetensors", "s3gen.safetensors", 1056484620,
     "2b78103c654207393955e4900aac14a12de8ef25f4b09424f1ef91941f161d4e"),
    ("chatterbox/tokenizer.json", "tokenizer.json", 25470,
     "d71e3a44eabb1784df9a68e9f95b251ecbf1a7af6a9f50835856b2ca9d8c14a5"),
    ("chatterbox/conds.pt", "conds.pt", 107374,
     "6552d70568833628ba019c6b03459e77fe71ca197d5c560cef9411bee9d87f4e")])
CHATTERBOX_VOICES = [("default", "Default (female)", "en")]

_PK = ("kyutai/pocket-tts-without-voice-cloning", "a7056f505a4a8ca72d8b5fb1440071d6f1a35739")
# Pocket TTS's built-in voices: Kyutai's precomputed voice states (CC BY 4.0 / CC0 sources, see
# tts_worker\THIRD_PARTY_NOTICES.md). (id, label, file size, sha256)
POCKET_VOICE_FILES = [
    ("alba", "Alba (female)", 6244152, "5850f417028fb2bf6de31e5e395e56ee7a21ac0e52ef31aebd4a6a2847d72e9c"),
    ("anna", "Anna (female)", 7620408, "626a19a37e3cbf5cac1e6893748c3f0dd2081b26b1ce787ae0deb42cb1ddb7f6"),
    ("azelma", "Azelma (female)", 7178040, "3073cbb90cd659fbfe15aa38449ddd4588c6d6c1a1de64fa36422bbb95f96b4e"),
    ("eponine", "Eponine (female)", 6932280, "ea923ff050147966af1c7ebd0978fd16f099ead813dfcd1fd2f927d709307f50"),
    ("eve", "Eve (female)", 6145848, "4444e6c2671a068ce385bba95fa6dd079e6432e51979ad1bfccd48d618363412"),
    ("fantine", "Fantine (female)", 6440760, "2c3cde0d2324a9bf4d77dc28f9bfb9fe78e8e1f8c29a412f035fb4855b09fda3"),
    ("jane", "Jane (female)", 7325496, "f802b7b0ce91578dc5448e1cdf4827695e64a34cc6b2f95989dc335082522887"),
    ("mary", "Mary (female)", 5949240, "fc75f7c7cefa8c0b1957ac564037dfaac053dd067ceeffff27982f87314b5a35"),
    ("vera", "Vera (female)", 6686520, "fe136ebb9c88b65803e73ab8fc04fcc7faaa5aa790559bdab3d2382826eea44a"),
    ("caro_davy", "Caro (female)", 5064504, "90309a130521328aa79f33b5ccc6008ba26163f621967455c0ed5c7b9e2854fd"),
    ("cosette", "Cosette (female)", 6244152, "5f0a7ce2562a9320f026bd0694c8cc18f14e8140795f46e08eddb4f1fd410aed"),
    ("charles", "Charles (male)", 6195000, "007c66f069aa3a564139974e5d4e1e1902ae95d91e76963bee64f4309a75cf8f"),
    ("george", "George (male)", 5900088, "566330f66e20f95efd4fbea1e399e26dd84cf8e3ab1606e0114604e473dbc9fd"),
    ("michael", "Michael (male)", 7128888, "9f6538650ed3b664ab847d05244f51f04db22ce7ea00e2b285f51d91d6308ce0"),
    ("paul", "Paul (male)", 6833976, "940ebd4c051aec0a9f7802f5ba36f3265be68029f5ae01c4b1322d50cfb4e03d"),
    ("javert", "Javert (male)", 6145848, "2bfe465c053195e9650cbdee889de3c941971ced3f2c69f71ad3e91cde202948"),
    ("marius", "Marius (male)", 6244152, "05621a1fa88bfe110063dd6fd206d0262891e374a36a04edc309317e961f14c9"),
    ("jean", "Jean (male)", 6096696, "61a8e5b72bdffc69d58b6dc070e0b2e46ad9fc70c420916ab19f40fe111287ec"),
    ("bill_boerst", "Bill (male)", 6539064, "a4510681c5ca6ac978b9fee83fc8a0d6569f7627b380caab0c5d23c53e4c0607"),
    ("peter_yearsley", "Peter (male)", 3639088, "f0eb3f23bb8e2ce5203a27ee4369ebeba07eda564cecebd84ccbdb4d9507cbca"),
    ("stuart_bell", "Stuart (male)", 5064504, "5f1131db588c711127179a65f9eaaeb23b1ff0f5d460352e066c447858abdeb8"),
]
POCKET_FILES = hf_files(*_PK, [
    ("pocket-tts/english/model.safetensors", "languages/english/model.safetensors", 219029196,
     "4c56cbd171c63e8a26ea61f5d48b8a0cd8f3c51f4652c0ab9a19bfcced8c931d")]) + hf_files(
    "kyutai/pocket-tts-without-voice-cloning", "00eac05ed3d16bdc3f6b5d598874019c34a89214", [
        ("pocket-tts/english/tokenizer.json", "languages/english/tokenizer.json", 245020,
         "f498428e1eafee50492f7be13dc9bfafcfc12e508cd0eb1b01c92ecd5d8c6687")]) + hf_files(*_PK, [
    ("pocket-tts/english/embeddings/%s.safetensors" % v, "languages/english/embeddings/%s.safetensors" % v, size, sha)
    for v, _label, size, sha in POCKET_VOICE_FILES])
POCKET_VOICES = [(v, label, "en") for v, label, _size, _sha in POCKET_VOICE_FILES]
# RPTTS 0.9.1: Pocket TTS in Italian and Japanese, a model of its own each, downloaded only when one of that language's
# voices is picked (entry_files); English keeps its files and its plain voice ids, other languages' ids are
# "<language>/<voice>". Italian is Kyutai's (same repository and licence, CC BY 4.0): Giovanni speaks Italian natively
# (Common Voice, CC0), the others are the English voices' speakers computed by Kyutai for the Italian model (its
# Spanish, German, Portuguese, French and Dutch speakers are left out). Japanese is takuma104/pocket-tts-ja-cc (CC BY 4.0,
# Pocket TTS fine-tuned on CC BY speech; credit it and Kyutai's original): its ten voices are recordings made with
# Irodori-TTS (MIT) from text descriptions, nobody's voice; the worker turns each into a voice state once (cached).
POCKET_IT_VOICE_FILES = [
    ("giovanni", "Giovanni (male)", 4130608, "5cede7852c7076f611750e4a8d3c95d19c6386852abc55940b3279f775fc5f9b"),
    ("alba", "Alba (female)", 6244152, "259cc88884106f291c7bbff3139da1cc55bd1cdf57e7c988dcbd35818b35e105"),
    ("anna", "Anna (female)", 7620408, "d980145802244a61136c4221b3b9a97935ce914e23c18c866df9446b77b8dbde"),
    ("azelma", "Azelma (female)", 7178040, "8a1e0b615b9761f2665d4af6f9f8c5677d8527b15d7dc20829fa50157dac5fbe"),
    ("eponine", "Eponine (female)", 6932280, "c199f2a04f4c101ebe573b7c978c47cdf2c8c626a5539cb73fda6c5a8b385a8f"),
    ("eve", "Eve (female)", 6145848, "19bf7611b446437d8b134060f2f8256739f4c14b07dd289c531edc6811a4d330"),
    ("fantine", "Fantine (female)", 6440760, "f7d900d34f3d4709ea3138d74a5d31956a0d78f7395b9fe1e758d754402622ed"),
    ("jane", "Jane (female)", 7325496, "b9787a3a8e3d3e608c493bd24ec2880fe65717807f938a8c1565c126590acdc4"),
    ("mary", "Mary (female)", 5949240, "1204c4898ccc02a91f9d1d560d99ff12617be985313583202c4e49c4cf0386be"),
    ("vera", "Vera (female)", 6686520, "54f01613af6cf8ae4e9896f3a31207ccd3535b0e2f12db94591ed1423bac855a"),
    ("caro_davy", "Caro (female)", 5064504, "58817a09c7caf0febddef1780111326f3d80fbc26e0ad585f7a033b09f208acf"),
    ("cosette", "Cosette (female)", 6244152, "5e5000174fd46e5c84fbe9b72cd26313642519c29d46ff5e7b6f3ff3afd30942"),
    ("charles", "Charles (male)", 6195000, "44d15fcbd75a80db6b73da991f57f5b0e581fabaa24d5d09b552866dacb2204a"),
    ("george", "George (male)", 5900088, "14bfdfb5dbdc9ffab3eb457489aa60d586aaaa87fb381db10c598ca4b60b3a98"),
    ("michael", "Michael (male)", 7128888, "fcb8bcbfe18f9875f2aa6c5d404972f7e46f9a9e155ecf88967d82cbc53dd143"),
    ("paul", "Paul (male)", 6833976, "a98133aa0a75c221026e97cf7f6368f248301905f75fdcf6e4ccd79f6ae57139"),
    ("javert", "Javert (male)", 6145848, "9e2bfcc88a8c7b3b364b955376cecf1ddffdfd3c9974aa318bcd817343c9b521"),
    ("marius", "Marius (male)", 6244152, "f0ff88d23b2afb0f6ecb8f028b1c616a71295531a867746eb5a39561520b1cd9"),
    ("jean", "Jean (male)", 6096696, "ffd5f2ea6323967270be8ab625b719bac3244f954e75e45d7f3dde49703bc7b6"),
    ("bill_boerst", "Bill (male)", 6539064, "5aa040787c4d22ca349dbf4b6ccf1f664a9bf5ee12cf51b436ec73721d715ed9"),
    ("peter_yearsley", "Peter (male)", 3639088, "1dce605726cfe85afa3ff0123011644e8ffcc8f02a58199c8606642a2c4698a0"),
    ("stuart_bell", "Stuart (male)", 5064504, "ec0b8709bde934e65be2b2ebb791170ec2e5914012a1bf478e802d873ec41495"),
]
POCKET_IT_FILES = hf_files(*_PK, [
    ("pocket-tts/italian/model.safetensors", "languages/italian/model.safetensors", 219029196,
     "16365c43eaabee9b222cd414d6a48f0976b4800a21fe5d55253f645eff7eeb1f"),
    ("pocket-tts/italian/tokenizer.json", "languages/italian/tokenizer.json", 246586,
     "4bc1c0d4d54f9480183e94c94cfabf74fd89b0912537d4ef607d1982c4a381ec")] + [
    ("pocket-tts/italian/embeddings/%s.safetensors" % v, "languages/italian/embeddings/%s.safetensors" % v, size, sha)
    for v, _label, size, sha in POCKET_IT_VOICE_FILES])
POCKET_JA_VOICE_FILES = [
    ("female_01", "Calm announcer (female)", 660524, "8705798fd21b7366ed2d34f5283c6485786a16452d67deec87ffe2a56a1b957c"),
    ("female_02", "Bright, cheerful (female)", 580466,
     "fd1cc48a9cb629a207a2822acd3c352fe1d9384a5c7f8b97a782f71bd138aec6"),
    ("female_03", "Gentle (female)", 666496, "5111236ec3d84e8917a4d890f049003725fb731b59225db6b5bd18d5d68f018f"),
    ("female_04", "Low, cool (female)", 681930, "e94655416a5af4bcbcc58525477536c9efecb7e2bc325bfccf72da5d1980a619"),
    ("female_05", "High, cute (female)", 711390, "b88f9e41463d33580f347e3468cd7be869b0acd82a7cd0e3545b921a91d89683"),
    ("male_01", "Calm narrator (male)", 712364, "ffd3cbcfd1df333b36f0da01380c9e089cc7ba231eb07ba5e08c31741bcce116"),
    ("male_02", "Bright, fresh (male)", 620204, "6950eca54884c6407b84194db6e591ffad2b9046e153c91afdd51ac60d193f42"),
    ("male_03", "Gentle (male)", 658604, "06991df751082dea3ac9952167b1568fa1bb43572ea2c878b1251fc859de8237"),
    ("male_04", "Deep, older (male)", 733484, "117426c2bb9766ac391c0c0bfc828fccda521a885fc72ab723d827d549fb8d63"),
    ("male_05", "Light (male)", 627884, "bae9b4aba363a4d5fe99de402fa3c301f76109f62db6fe6e8f14ae3f5459005c"),
]
_PK_JA = ("takuma104/pocket-tts-ja-cc", "be230e44b52819d541c023b2bce01ae866ce162c")
POCKET_JA_FILES = hf_files("takuma104/pocket-tts-ja-cc", "6bfc869a67f0a58fef45349d7f24c741c7ebb58c", [
    ("pocket-tts/japanese/japanese.yaml", "japanese.yaml", 2795,          # (its config; it names the files below)
     "0451a9c363e8d1139b378fb0a8b8fe2230bddfd8c216bfb1903ec305885e20bc")]) + hf_files(*_PK_JA, [
    ("pocket-tts/japanese/model.safetensors", "japanese/model.safetensors", 219029196,
     "308ed24b21023046d89529e9e6148cae7d1532ba66fc426134c02c9d664d96af"),
    ("pocket-tts/japanese/tokenizer.model", "tokenizer.model", 60459,
     "c30e3bc60da1f8bd0a320e518b945fe0e6195b7052dae09fcacb9b48c8c14841")] + [
    ("pocket-tts/japanese/voices/%s.wav" % v, "voices/%s.wav" % v, size, sha)
    for v, _label, size, sha in POCKET_JA_VOICE_FILES])
# RPTTS 0.9.2: German and Brazilian Portuguese are Kyutai's own models (same repository and licence, CC BY 4.0, like
# Italian): Juergen speaks German natively and Rafael Portuguese (Kyutai doesn't document these two recordings'
# sources); the others are the English voices' speakers computed by Kyutai for each model. Russian is
# ArtShtorm/Shtorm-PocketTTS-RU v2 "fast" (CC BY 4.0, Pocket TTS fine-tuned for Russian, with voice cloning and no
# voices of its own): its voices are short Russian recordings made for RPTTS with Qwen3-TTS 1.7B's speakers
# (models\pocket-voices\ru, packed with RPTTS like models\chatterbox-voices; made by benchmarks\checks\voice_refs.py),
# turned into voice states on first use like the Japanese ones. No Pocket TTS model for Arabic exists (searched
# 2026-12-05).
_PK_LANG = ("kyutai/pocket-tts-without-voice-cloning", "0fc18535ef60b43603130f82832a2b6dbbe6b04b")
POCKET_DE_VOICE_FILES = [
    ("juergen", "Jürgen (male)", 6096696, "65104a25b2aa797c50b2cee555cb75deb6abba10169168b95857227a054126d1"),
    ("alba", "Alba (female)", 6244152, "e34da39d613abe74a8a255426c816738372f085a83604c0c441845d7ae6c8192"),
    ("anna", "Anna (female)", 7620408, "54e036b70a09478ed11a5108c1e651c6d59ddd63db8191ad9b8264c0cc0d677e"),
    ("azelma", "Azelma (female)", 7178040, "0df5e6ab44f1adccd6717ddac4444a8a82e25bb9b2ef98c73aa20fd033cf87cb"),
    ("eponine", "Eponine (female)", 6932280, "73cddc2c86df453d4a0d8be05814a9e9d8c050be03cf2ce8bd9df0624c4c8a57"),
    ("eve", "Eve (female)", 6145848, "de30237de9ab96251ca7d73746f1ecc8184b91b8f025f8c06096f7a33afe7bbf"),
    ("fantine", "Fantine (female)", 6440760, "b77367001a30d0862e83741f19ba9263870d882310e19a0cac3ba8befe406b04"),
    ("jane", "Jane (female)", 7325496, "bd1bc91fd38a724b14f5c9cb4d67327f968568beb28d72fe7bb81f0fba75b685"),
    ("mary", "Mary (female)", 5949240, "aa2f706eeed7ff410778b3e23070b8f6dd27c27460b76cdd1baef4f7d7d61da5"),
    ("vera", "Vera (female)", 6686520, "b3e44170a5a4fa97ecdabaac23706cc06e03bd3e9c0492b2aa43582c6cdc18cc"),
    ("caro_davy", "Caro (female)", 5064504, "1f19753a2d06366db2dc261bf9026f582836cde579fea9857a21e9f28c474362"),
    ("cosette", "Cosette (female)", 6244152, "193030388c5b3046f711926ab42181a414b775e99477119e9503d0e59ad4b334"),
    ("charles", "Charles (male)", 6195000, "81199ad1a12f63dc2d47df1da3c55ca010cfe9e222ddffbeea056c372450af0b"),
    ("george", "George (male)", 5900088, "a6c1a5b927b8481dbac08beada45f00b478716aeaf81f080f98c6ba04e65c12b"),
    ("michael", "Michael (male)", 7128888, "cf14510456e4a0047160f052ccaa35a24b012eddf260b593b64dfa9fa1fe6d73"),
    ("paul", "Paul (male)", 6833976, "3b4afcddd3c88a4daa3a19a8e3d84a1c08cb06483442d3623d10bd00bdbe9bf5"),
    ("javert", "Javert (male)", 6145848, "c6ed2465f41a015d78c4dee4be1d4a517e25db3cb43e944e27f984e70006822f"),
    ("marius", "Marius (male)", 6244152, "1919d2fed89aa8f894753569fe15079f20abc4c9859ed9da889c8b282b244449"),
    ("jean", "Jean (male)", 6096696, "edc98158f39c0dfb73d5e461289dcb163b47f2350dbaead5032263d73cd28c2b"),
    ("bill_boerst", "Bill (male)", 6539064, "15c4f662fdd05a1d379a589466ce31a4fa34ebdec9a3e9d94ec6ef5d8a1efbd1"),
    ("peter_yearsley", "Peter (male)", 3639088, "50360c335454f22bb80353e83070f33ccb08d7223449855f4078a3ebce6ca70d"),
    ("stuart_bell", "Stuart (male)", 5064504, "60062fc7b9f52bcdf7cfdfc574abb84e476595979283bdadfcd53cf6b5b3e384"),
]
POCKET_DE_MODEL = (219029196, "9fe42605604832349e3f495177bde56b77ae8fee73b2ed4b63236092ccde7621")
POCKET_PT_VOICE_FILES = [
    ("rafael", "Rafael (male)", 6244152, "5aadaa0adf8d4c095f8c90cd2ece0006bbd5c66325ed01af9f955ddc8a2b5236"),
    ("alba", "Alba (female)", 6244152, "494d52b7f3b91ed4ff3dec90b44a7f985194485cf5c46cf903867ae8fdc6d2aa"),
    ("anna", "Anna (female)", 7620408, "6933387edee7aee630834fe2e8bd40a4bf73b5e364da997388fd5de1cb8f5b5d"),
    ("azelma", "Azelma (female)", 7178040, "8b26e719afe49fda3c6b1a23aa1e11e1c842c466ec83f83df016df2f12155270"),
    ("eponine", "Eponine (female)", 6932280, "bf074c83a0741555e28abd3a6ad7fb195a90bdeae1d18b4f414ac43077cf46bc"),
    ("eve", "Eve (female)", 6145848, "86840ca3163b6050212ff37e9048575581aff75b74fb40d74ae2f52e6366fc7a"),
    ("fantine", "Fantine (female)", 6440760, "0934eabaa5fa5fe12535614c136bf4d073d4fe1085124495b4866011a02b4a11"),
    ("jane", "Jane (female)", 7325496, "161d4cc6b023d20207220d3687e42d41847c1f823956062646b0c9e22705805e"),
    ("mary", "Mary (female)", 5949240, "148e07e6297293af34ea09bcbe2039eb703060c6650122f7de1dd116d4a94226"),
    ("vera", "Vera (female)", 6686520, "8f802122e2970eb3ae7f193ba3b6604f8da3cc4d59f932e5b30a6fae995dfdeb"),
    ("caro_davy", "Caro (female)", 5064504, "1c6ad7eb3746121912edda71d26e411f4a3150c0080c07147bccf07e84765df2"),
    ("cosette", "Cosette (female)", 6244152, "16e51cd604da0e426ac417efe38e853f0d10caa31f6c1f0e94e1c58f302be98d"),
    ("charles", "Charles (male)", 6195000, "26654297467c0a3541a37c8e64be9cbad7a78d86bc8f8b51e58874e7eecfd800"),
    ("george", "George (male)", 5900088, "8e37c8fd8839aab501bdc0c30c8e4d37996e62fb66c063d3e54c80c98b4b6ea5"),
    ("michael", "Michael (male)", 7128888, "07b19d1897d626a8456a9c58e76461bb8d21289f42b594b9c05ec7b4091cb8b2"),
    ("paul", "Paul (male)", 6833976, "08c2e7e31b232866c124c312af8e34daf35e867782b2cd5271fde4b4b3c79002"),
    ("javert", "Javert (male)", 6145848, "1c8cb25be8928811ab7632a0a915f88ef52d05447352ac5d9fee679b62715224"),
    ("marius", "Marius (male)", 6244152, "9f6cc305d08f6652aa15ff0ac17c216bcd17a3fe50432afc0bcab6cd4573cbdd"),
    ("jean", "Jean (male)", 6096696, "9ee74e7ec6b7b41c4d4b143817c8270aeccfd959187045456eea677aced507d7"),
    ("bill_boerst", "Bill (male)", 6539064, "955d3ddd5455ecde43fbf92bbb48d90a6c50ddce4cacd369cb20dab002abaa0c"),
    ("peter_yearsley", "Peter (male)", 3639088, "dbbaf9f0f8f352ca95d7817d49343c5af7d1fc76855e9be8ab7bda398d78fcaf"),
    ("stuart_bell", "Stuart (male)", 5064504, "5a6ce1b11af8d644e81f0daae1a77b463316abd565468cb7424bd28172cd77e7"),
]
POCKET_PT_MODEL = (219029196, "28e20f32515ba8bd0eaec69671f11f8921414fcdc375aa072fa09f46cc1057c5")


def _pocket_kyutai_files(folder, model, tokenizer, voices):
    """The files of one of Kyutai's other-language Pocket TTS models: model, tokenizer, the voices' states."""
    return hf_files(*_PK_LANG, [
        ("pocket-tts/%s/model.safetensors" % folder, "languages/%s/model.safetensors" % folder) + model,
        ("pocket-tts/%s/tokenizer.json" % folder, "languages/%s/tokenizer.json" % folder) + tokenizer] + [
        ("pocket-tts/%s/embeddings/%s.safetensors" % (folder, v), "languages/%s/embeddings/%s.safetensors" % (folder, v),
         size, sha) for v, _label, size, sha in voices])


POCKET_DE_FILES = _pocket_kyutai_files("german", POCKET_DE_MODEL, (
    245966, "2d77849811e3d1b6ae80e5b11b203f57e1847901104d8a0573b34f46f8dddb53"), POCKET_DE_VOICE_FILES)
POCKET_PT_FILES = _pocket_kyutai_files("portuguese", POCKET_PT_MODEL, (
    247014, "b33e269f7f042a763080d71ba087d74d2f6759674b238a723c028e436b1a25ab"), POCKET_PT_VOICE_FILES)
# (id, label): the Qwen3-TTS speaker each was recorded with speaking Russian (models\pocket-voices\ru\<id>.wav)
POCKET_RU_VOICES = [("vivian", "Vivian (female)"), ("serena", "Serena (female)"), ("sohee", "Sohee (female)"),
                    ("ryan", "Ryan (male)"), ("aiden", "Aiden (male)"), ("uncle_fu", "Uncle Fu (male)")]
_PK_RU = ("ArtShtorm/Shtorm-PocketTTS-RU", "33f6c328d62c4da5c1227bbe081e89b574a6183a")
POCKET_RU_FILES = hf_files(*_PK_RU, [
    ("pocket-tts/russian/config.yaml", "config.yaml", 1219,           # (its config; it names the files below)
     "846a765376d4482997950a8493b30dfd6a54ccfd1ac8831ae23e674469781ff2"),
    ("pocket-tts/russian/model_fast.safetensors", "model_fast.safetensors", 438033312,
     "de8ad576d3d549372a34b40df03d6e6b8f668e857dac32f61934e9c5c1da8d52"),
    ("pocket-tts/russian/tokenizer.model", "tokenizer.model", 316834,
     "95d0b8e61951408c7744e09fb5b87ff8e318612b0c8168cc593ea0a812f34f81")])
# RPTTS session 37: Korean is seastar105/pocket-tts-korean-100m (CC BY 4.0, a community model, not Kyutai's: a
# 6-layer student distilled from the author's 24-layer Korean teacher, trained from Kyutai's English model on Emilia /
# YODAS Korean speech; float32, voice cloning, no voices of its own). Its korean.yaml pins the weights to commit
# 487e8440 and the tokenizer to caf65e27: the same files (SHA-256) as fed23331, pinned here. Its voices are short Korean
# recordings made for RPTTS with Qwen3-TTS 1.7B's speakers (models\pocket-voices\ko, like the Russian ones): Sohee is
# Qwen's native Korean speaker; the others speak Korean with Qwen's Korean conditioning. Its card: English reading is
# very poor, numbers untested, so digits are written out in Korean first (pocket_engine.ko_text).
POCKET_KO_VOICES = [("sohee", "Sohee (female)"), ("vivian", "Vivian (female)"), ("serena", "Serena (female)"),
                    ("ryan", "Ryan (male)"), ("aiden", "Aiden (male)"), ("uncle_fu", "Uncle Fu (male)")]
_PK_KO = ("seastar105/pocket-tts-korean-100m", "fed23331d461a7a0bfc6bfa30ca6b0099f4e9ad3")
POCKET_KO_FILES = hf_files(*_PK_KO, [
    ("pocket-tts/korean/korean.yaml", "korean.yaml", 1452,             # (its config; it names the files below)
     "111e303977ac7911fefc80e0af475075c65e85eb8c20713b6459153005a2100e"),
    ("pocket-tts/korean/model.safetensors", "model.safetensors", 438033312,
     "46050dec1f12cec70fc41dbf7c45a49edea06cdd842b49a39a34140ba52abcf9"),
    ("pocket-tts/korean/tokenizer.model", "tokenizer.model", 63083,
     "930a09912fc1ef73f2cec8ab16ae3411cf4308b7e7ac7b477eb9a52d13034982")])
# RPTTS session 38: Indonesian is anak10thn/pocket-tts-indonesian (CC BY 4.0, a community model: the 6-layer student
# its card recommends, distilled from the author's 24-layer Indonesian teacher, trained from Kyutai's English model on
# 502 h of LEMAS Indonesian speech; float32, voice cloning). Pinned at 17257664, the revision its card's usage names
# (its indonesian_6l.yaml pins the weights to a0cd8c1f and the tokenizer to 6a373f5f: the same files, SHA-256).
# Its card: EOS threshold -6.0 (pocket_engine.EOS), digits out of vocabulary (pocket_engine.id_text), "!" out of
# vocabulary, now and then a silent generation (retried). Its voices are the four Common Voice 22.0 Indonesian prompts
# its author picked (CC0, 48 kHz, four speakers who clone distinctly; voices/README.md), packed as
# models\pocket-voices\id\<id>.wav (24 kHz).
POCKET_ID_VOICES = [("cv_female_a", "Speaker A (female)"), ("cv_female_b", "Speaker B (female)"),
                    ("cv_male_a", "Speaker C (male)"), ("cv_male_b", "Speaker D (male)")]
_PK_ID = ("anak10thn/pocket-tts-indonesian", "17257664e384561c957b02ac92edd1a24807f0e5")
POCKET_ID_FILES = hf_files(*_PK_ID, [
    ("pocket-tts/indonesian/indonesian_6l.yaml", "indonesian_6l.yaml", 1316,   # (its config; it names the files below)
     "edcd74066eca08247bc4d250f3481c79a50cab3dab966e5d8dee8f69642eede7"),
    ("pocket-tts/indonesian/6l/model.safetensors", "6l/model.safetensors", 438033312,
     "3b9e74387594d12737fce7e2b34eea249ebc57ae6cb3d157c7ec3a21fb475bf2"),
    ("pocket-tts/indonesian/tokenizer.model", "tokenizer.model", 311347,
     "3ae0af2658bf8f54c6720603b4d965cad97d67cb0f245636d0eb23ff4f865fd8")])
POCKET_LANG_FILES = {"it": POCKET_IT_FILES, "ja": POCKET_JA_FILES, "de": POCKET_DE_FILES, "pt": POCKET_PT_FILES,
                     "ru": POCKET_RU_FILES, "ko": POCKET_KO_FILES, "id": POCKET_ID_FILES}
POCKET_ALL_VOICES = (POCKET_VOICES + [("it/" + v, label, "it") for v, label, _size, _sha in POCKET_IT_VOICE_FILES]
                     + [("ja/" + v, label, "ja") for v, label, _size, _sha in POCKET_JA_VOICE_FILES]
                     + [("de/" + v, label, "de") for v, label, _size, _sha in POCKET_DE_VOICE_FILES]
                     + [("pt/" + v, label, "pt") for v, label, _size, _sha in POCKET_PT_VOICE_FILES]
                     + [("ru/" + v, label, "ru") for v, label in POCKET_RU_VOICES]
                     + [("ko/" + v, label, "ko") for v, label in POCKET_KO_VOICES]
                     + [("id/" + v, label, "id") for v, label in POCKET_ID_VOICES])

_Q06 = ("Qwen/Qwen3-TTS-12Hz-0.6B-CustomVoice", "85e237c12c027371202489a0ec509ded67b5e4b5")
_Q17 = ("Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice", "0c0e3051f131929182e2c023b9537f8b1c68adfe")
QWEN_TOKENIZER = hf_files(*_Q06, [         # the speech tokenizer both sizes use (hard-linked into each model folder)
    ("qwen3-tts-tokenizer/config.json", "speech_tokenizer/config.json", 2336,
     "ee65bb901c876664ab8707c487157aa1a6ee57c65969b28fb5ec9dc211e68167"),
    ("qwen3-tts-tokenizer/configuration.json", "speech_tokenizer/configuration.json", 76,
     "6bc26d64eb5024b4d1dab5a52371958b429256d6c9d59787f1f5294a54e0cebd"),
    ("qwen3-tts-tokenizer/model.safetensors", "speech_tokenizer/model.safetensors", 682293092,
     "836b7b357f5ea43e889936a3709af68dfe3751881acefe4ecf0dbd30ba571258"),
    ("qwen3-tts-tokenizer/preprocessor_config.json", "speech_tokenizer/preprocessor_config.json", 234,
     "fcb3805e597e786d4067706e602f6688524640f8d3396790e2e09b5942fcbdfb")])
_QWEN_TEXT = [("generation_config.json", 245, "f1b90b4513f3b34c62851049e2492d7b4c5940daf1276f89c82b8ef04127f3aa"),
              ("merges.txt", 1671839, "599bab54075088774b1733fde865d5bd747cbcc7a547c5bc12610e874e26f5e3"),
              ("preprocessor_config.json", 127, "efdde1022ea9d76928bf7a9cd53139138f5ba2e466e837f08f6105ab1af1c119"),
              ("tokenizer_config.json", 7344, "dc3c31c3bdaedd5016382bb3cbe07323026775ad51f5a4fb564505992ae4a670"),
              ("vocab.json", 2776833, "ca10d7e9fb3ed18575dd1e277a2579c16d108e32f27439684afa0e10b1440910")]
QWEN_06B = hf_files(*_Q06, [
    ("qwen3-tts-0.6b/config.json", "config.json", 4908,
     "81aca2b6fac304944d8acf345272d8a9a727d5fc2e2e66b222ab4729340c7455"),
    ("qwen3-tts-0.6b/model.safetensors", "model.safetensors", 1811626576,
     "bc3c7e785eb961179c25450d1acff03f839e0002f2f3a5aeb67b5735c0fa2adb")] + [
    ("qwen3-tts-0.6b/" + n, n, size, sha) for n, size, sha in _QWEN_TEXT]) + QWEN_TOKENIZER
QWEN_17B = hf_files(*_Q17, [
    ("qwen3-tts-1.7b/config.json", "config.json", 4908,
     "17a07f527a1c25ea30b4e023a184482a23d3e279d697b1dc81b1bde498d29cf9"),
    ("qwen3-tts-1.7b/model.safetensors", "model.safetensors", 3833402552,
     "38b1d5971bdbd982b561cccec982669a53b0537c3cf5e9bd4778ed07bb2f5137")] + [
    ("qwen3-tts-1.7b/" + n, n, size, sha) for n, size, sha in _QWEN_TEXT]) + QWEN_TOKENIZER
# Qwen3-TTS's nine speakers each speak every language it knows; a voice id is "<language>/<speaker>". Native
# English speakers first. (Japanese is listed since session 6, for "Translate my speech", Italian since 0.9.1, Korean
# since session 37: Sohee is its native Korean speaker.)
QWEN_SPEAKERS = [("ryan", "Ryan (male)"), ("aiden", "Aiden (male)"), ("vivian", "Vivian (female)"),
                 ("serena", "Serena (female)"), ("ono_anna", "Ono Anna (female)"), ("sohee", "Sohee (female)"),
                 ("uncle_fu", "Uncle Fu (male)"), ("dylan", "Dylan (male)"), ("eric", "Eric (male)")]
QWEN_VOICES = [("%s/%s" % (lang, s), label, lang) for lang in ("en", "es", "fr", "pt", "de", "ru", "zh", "ja", "it", "ko")
               for s, label in QWEN_SPEAKERS]

LARGE_MARK = "⚡"          # shown next to models with 1B+ parameters


def piper_files(path, mb, sha=None):
    """The two files of one Piper voice (model + settings). `path` is its folder/name in the voice repo."""
    name = path.rsplit("/", 1)[-1]
    return [remote(name + ".onnx", PIPER_URL + path + ".onnx", 0, sha, int(mb * 1000000)),
            remote(name + ".onnx.json", PIPER_URL + path + ".onnx.json", 0, None, 6000)]


# The languages RTTS can speak: (code, name in that language). Picked under Voice > Language; each model
# lists only its voices for that language, and models with none are hidden (see models_for()).
LANGUAGES = [
    ("en", "English"), ("es", "Español"), ("fr", "Français"), ("pt", "Português (Brasil)"), ("de", "Deutsch"),
    ("it", "Italiano"),       # RPTTS 0.9.1: eSpeak, Kokoro (2 voices) and Qwen3-TTS speak it
    ("hi", "हिन्दी"), ("ru", "Русский"), ("ar", "العربية"), ("zh", "中文 (普通话)"),
    ("ja", "日本語"),          # RTTS Custom (session 6): Qwen3-TTS's Japanese, for "Translate my speech"
    ("ko", "한국어"),          # RPTTS session 37: Qwen3-TTS (Sohee), Pocket TTS's Korean model, eSpeak
    ("id", "Bahasa Indonesia"),   # RPTTS session 38: Pocket TTS's Indonesian model, eSpeak
]
LANGUAGE_NAMES = dict(LANGUAGES)
DEFAULT_LANGUAGE = "en"
# Shown under the voice when its language is picked: how to type messages RTTS can read in that language.
# (RTTS reads the keys you press. A plain keyboard layout gives it the letters; an input method that turns
# Latin letters into characters, like Pinyin, doesn't.)
LANGUAGE_TIPS = {
    "zh": "Chinese typed with an input method (like Pinyin) can't be read: RTTS only sees the Latin letters you "
          "press. Paste your message into the chat with Ctrl+V instead.",
    "ja": "Japanese typed with an input method can't be read: RTTS only sees the Latin letters you press. Type in "
          "English with \"Translate my speech\" on, or paste your message into the chat with Ctrl+V.",
    "ko": "Korean typed with the Korean keyboard (IME) can't be read: RTTS only sees the Latin keys you press. Type "
          "in English with \"Translate my speech\" on, or paste your message into the chat with Ctrl+V.",
}

# espeak-ng voices: (voice name, label, language). "+m3" / "+f3" are its built-in male / female variants.
# Its British English voice is called plain "en" ("en-gb" is not a voice name it knows). No Arabic: written
# Arabic leaves out most vowels, and eSpeak can't add them back, so its Arabic is very hard to understand.
ESPEAK_VOICES = [
    ("en-us", "Classic (US)", "en"),
    ("en-us+m3", "Male (US)", "en"),
    ("en-us+f3", "Female (US)", "en"),
    ("en+m3", "Male (UK)", "en"),
    ("en+f3", "Female (UK)", "en"),
    ("en-us+whisper", "Whisper (US)", "en"),
    ("es", "Classic (Spain)", "es"),
    ("es-419", "Classic (Latin America)", "es"),
    ("es+m3", "Male (Spain)", "es"),
    ("es+f3", "Female (Spain)", "es"),
]
for _code, _voice in (("fr", "fr"), ("pt", "pt-br"), ("de", "de"), ("it", "it"), ("hi", "hi"), ("ru", "ru"),
                      ("zh", "cmn"), ("pl", "pl"), ("ko", "ko"), ("id", "id")):
    ESPEAK_VOICES += [(_voice, "Classic", _code), (_voice + "+m3", "Male", _code), (_voice + "+f3", "Female", _code)]
# (RTTS Custom, session 8: Polish isn't a Voice > Language, so its eSpeak voices are never listed; they speak messages
# translated into Polish when eSpeak is the voice, see translated_voice)

# The model list, from the lightest / most robotic to the heaviest / most natural.
#   kind  : which engine runs it        where : "local" (every model runs on this PC)
# Piper voices are (id, label, files, language); each is its own download.
CATALOG = [
    dict(id="espeak", name="eSpeak", kind="espeak", where="local", params="no neural net",
         note="Robotic. Instant, tiny, almost no CPU."),
    dict(id="piper-low", name="Piper Low", kind="piper", where="local", params="~16M params",
         note="Light neural voice. Fast, a bit rough.",
         voices=[("lessac-low", "Lessac (US female)",
                  piper_files("en/en_US/lessac/low/en_US-lessac-low", 63.2,
                              "f7d01dde371555732c4c314111ac79672b1a5ce2fc19266ab42178fd8df7f375"), "en"),
                 ("kerstin-low", "Kerstin (female)",
                  piper_files("de/de_DE/kerstin/low/de_DE-kerstin-low", 63.1,
                              "d352a7641892cebf2903859af94e9ba81a141110215fe3943bcda7f7da401b7a"), "de")]),
    dict(id="piper-medium", name="Piper Medium", kind="piper", where="local", params="~16M params",
         note="Natural neural voice. Good all-rounder.",
         voices=[("lessac-medium", "Lessac (US female)",
                  piper_files("en/en_US/lessac/medium/en_US-lessac-medium", 63.2), "en"),
                 ("alba-medium", "Alba (UK female)",
                  piper_files("en/en_GB/alba/medium/en_GB-alba-medium", 63.2,
                              "401369c4a81d09fdd86c32c5c864440811dbdcc66466cde2d64f7133a66ad03b"), "en"),
                 ("alan-medium", "Alan (UK male)",
                  piper_files("en/en_GB/alan/medium/en_GB-alan-medium", 63.2), "en"),
                 ("davefx-medium", "Davefx (Spain, male)",
                  piper_files("es/es_ES/davefx/medium/es_ES-davefx-medium", 63.2,
                              "6658b03b1a6c316ee4c265a9896abc1393353c2d9e1bca7d66c2c442e222a917"), "es"),
                 ("ald-medium", "Ald (Mexico, male)",
                  piper_files("es/es_MX/ald/medium/es_MX-ald-medium", 63.2,
                              "019b3803293c93e34a206dd2e53a3889209a514e786fd7144f7b70196c579b63"), "es"),
                 ("siwis-medium", "Siwis (female)",
                  piper_files("fr/fr_FR/siwis/medium/fr_FR-siwis-medium", 63.2,
                              "641d1ab097da2b81128c076810edb052b385decc8be3381814802a64a73baf99"), "fr"),
                 ("tom-medium", "Tom (male)",
                  piper_files("fr/fr_FR/tom/medium/fr_FR-tom-medium", 63.5,
                              "bf65074ccdeeeeaa832e75edb1c0a513c01c9a972bdf085ff8a6e71ea234fd41"), "fr"),
                 ("faber-medium", "Faber (male)",
                  piper_files("pt/pt_BR/faber/medium/pt_BR-faber-medium", 63.2,
                              "858555e3a064209c57088fe6bd70c4c3dc54d03eaa00c45d5ecaf43a33f95aa7"), "pt"),
                 ("thorsten-medium", "Thorsten (male)",
                  piper_files("de/de_DE/thorsten/medium/de_DE-thorsten-medium", 63.2,
                              "7e64762d8e5118bb578f2eea6207e1a35a8e0c30595010b666f983fc87bb7819"), "de"),
                 ("priyamvada-medium", "Priyamvada (female)",
                  piper_files("hi/hi_IN/priyamvada/medium/hi_IN-priyamvada-medium", 63.5,
                              "aa63bcf2cd493b55a450f280e23cf77f03afc9af7015e6e5acd43b652f166c88"), "hi"),
                 ("pratham-medium", "Pratham (male)",
                  piper_files("hi/hi_IN/pratham/medium/hi_IN-pratham-medium", 63.5,
                              "169964b0871667f6793416d4b35e97357a68ba1ad01df8580c28048989ee7693"), "hi"),
                 # RPTTS 0.9.1: Italian (CC BY 4.0 data, synthetic: made with Qwen3-TTS; Piper 1.5 config)
                 ("serena-medium", "Serena (female)",
                  piper_files("it/it_IT/serena/medium/it_IT-serena-medium", 63.5,
                              "fe4e26b2c1236e2a44d2e295cad564d94a0d8b0a9fca1ccdfd70dd4af3116eb5"), "it"),
                 ("irina-medium", "Irina (female)",
                  piper_files("ru/ru_RU/irina/medium/ru_RU-irina-medium", 63.2,
                              "8ff38212d23da300bbe3705c645e6e5b9475f0bfde01558eb17813e22acaaaaa"), "ru"),
                 ("ruslan-medium", "Ruslan (male)",
                  piper_files("ru/ru_RU/ruslan/medium/ru_RU-ruslan-medium", 63.2,
                              "72a5f88e0b20928064eb45d88e1daa21f8af62d18613580d32cbb4aed48dcf7f"), "ru"),
                 ("kareem-medium", "Kareem (male)",
                  piper_files("ar/ar_JO/kareem/medium/ar_JO-kareem-medium", 63.2,
                              "9e95cab07b679da603bba17c4dec7ab3111320571964ee95c0379603c086491e"), "ar"),
                 ("huayan-medium", "Huayan (female)",
                  piper_files("zh/zh_CN/huayan/medium/zh_CN-huayan-medium", 63.2,
                              "9929917bf8cabb26fd528ea44d3a6699c11e87317a14765312420be230be0f3d"), "zh")]),
    dict(id="piper-high", name="Piper High", kind="piper", where="local", params="~30M params",
         note="Clearer neural voice. Bigger and slower.",
         voices=[("ryan-high", "Ryan (US male)",
                  piper_files("en/en_US/ryan/high/en_US-ryan-high", 121,
                              "b3990d7606e183ec8dbfba70a4607074f162de1a0c412e0180d1ff60bb154eca"), "en"),
                 ("daniela-high", "Daniela (Argentina, female)",
                  piper_files("es/es_AR/daniela/high/es_AR-daniela-high", 114.2,
                              "7ceb1fc0dab349418c5b54a639ae9ee595212d7c9ea422220d8419163d5cc985"), "es"),
                 ("thorsten-high", "Thorsten (male)",
                  piper_files("de/de_DE/thorsten/high/de_DE-thorsten-high", 113.9,
                              "9df1c43c61149ef9b39e618e2b861fbe41e1fcea9390b2dac62e8761573ea4f1"), "de"),
                 ("serena-high", "Serena (female)",
                  piper_files("it/it_IT/serena/high/it_IT-serena-high", 114.2,
                              "7462fbdf03727fb4c0c161286ad538fe6436b7e4b1c3059ef52930032475955f"), "it")]),
    dict(id="kokoro-fast", name="Kokoro Faster", kind="kokoro", where="local", params="82M params",
         note="Very natural, compressed for speed. Incl. 28 MB voice pack.",
         files=[KOKORO_VOICES, KOKORO_FAST]),
    dict(id="kokoro-best", name="Kokoro Best", kind="kokoro", where="local", params="82M params",
         note="Very natural, best local quality. Incl. 28 MB voice pack.",
         files=[KOKORO_VOICES, KOKORO_BEST]),
    # RTTS Custom: PyTorch voice engines, each in its own worker process and environment (rtts_tts.py). "folder" is
    # the model's folder in models\, "dirs" more folders it reads (options for the worker), "device" where it runs.
    dict(id="pocket-tts", name="Pocket TTS", kind="worker", engine="pocket", folder="pocket-tts", device="cpu",
         where="local", params="100M params", files=POCKET_FILES, voices=POCKET_ALL_VOICES,
         lang_files=POCKET_LANG_FILES,
         note="Kyutai's quick voice, made for the processor. Speaks while it is made. Speed has no effect."),
    dict(id="chatterbox-nano", name="Chatterbox Nano", kind="worker", engine="chatterbox", variant="nano",
         folder="chatterbox-nano", dirs={"common_dir": "chatterbox-common"}, device="auto", where="local",
         params="110M params", files=CHATTERBOX_COMMON + CHATTERBOX_NANO, voices=CHATTERBOX_VOICES,
         note="Expressive. Knows [laugh] [sigh] [whispering] [angry] ... Graphics card recommended."),
    dict(id="chatterbox-turbo", name="Chatterbox Turbo", kind="worker", engine="chatterbox", variant="turbo",
         folder="chatterbox-turbo", dirs={"common_dir": "chatterbox-common"}, device="auto", where="local",
         params="350M params", files=CHATTERBOX_COMMON + CHATTERBOX_TURBO, voices=CHATTERBOX_VOICES,
         note="Very expressive. Knows [laugh] [sigh] [whispering] [angry] ... Graphics card recommended."),
    dict(id="chatterbox", name="Chatterbox", kind="worker", engine="chatterbox", variant="standard",
         folder="chatterbox", dirs={"common_dir": "chatterbox-common"}, device="auto", where="local",
         params="500M params", files=CHATTERBOX_COMMON[:1] + CHATTERBOX_STANDARD, voices=CHATTERBOX_VOICES,
         note="Resemble AI's original Chatterbox. Natural, slower. Needs an NVIDIA graphics card."),
    dict(id="qwen3-0.6b", name="Qwen3-TTS 0.6B", kind="worker", engine="qwen3", variant="0.6b",
         folder="qwen3-tts-0.6b", dirs={"tokenizer_dir": "qwen3-tts-tokenizer"}, device="cuda", where="local",
         params="0.6B params", files=QWEN_06B, voices=QWEN_VOICES,
         note="Natural, 7 languages, speaks while it is made. Needs an NVIDIA graphics card."),
    dict(id="qwen3-1.7b", name="Qwen3-TTS 1.7B", kind="worker", engine="qwen3", variant="1.7b",
         folder="qwen3-tts-1.7b", dirs={"tokenizer_dir": "qwen3-tts-tokenizer"}, device="cuda", where="local",
         params="1.7B params", params_b=1.7, files=QWEN_17B, voices=QWEN_VOICES,
         note="%s Large model. Most natural Qwen voice; tags like <laugh> set its mood. NVIDIA card needed."
              % LARGE_MARK),
    # RTTS Custom (experimental): the same 1.7B model with 8-bit weights made at load time (tts_worker/engines/
    # int8.py; the model files are unchanged). Needs the kernel built by tts_worker/kernels/build_kernels.py;
    # without it the worker loads the normal weights and logs why.
    dict(id="qwen3-1.7b-int8", name="Qwen3-TTS 1.7B int8", kind="worker", engine="qwen3", variant="1.7b",
         folder="qwen3-tts-1.7b", dirs={"tokenizer_dir": "qwen3-tts-tokenizer"}, device="cuda", where="local",
         params="1.7B params", params_b=1.7, files=QWEN_17B, voices=QWEN_VOICES, options={"weights": "int8"},
         note="%s Experimental: Qwen3-TTS 1.7B with 8-bit weights, about 1 GB less video memory and faster. "
              "NVIDIA card needed." % LARGE_MARK),
    dict(id="orpheus", name="Orpheus", kind="orpheus", where="local", params="3B params", params_b=3.0,
         voices=ORPHEUS_VOICES,
         note="%s Large model. Most realistic local voice. Speed slider has no effect." % LARGE_MARK),
]
CATALOG_BY_ID = {e["id"]: e for e in CATALOG}
DEFAULT_MODEL = "kokoro-best"
LEGACY_MODELS = {"Best quality (326 MB)": "kokoro-best", "Faster (92 MB)": "kokoro-fast"}


def entry_mb(e):
    """Download size in MB shown in the list (0 = nothing to download)."""
    if e["kind"] == "kokoro":
        return int(round(sum(r.size for r in e["files"]) / 1e6))
    if e["kind"] == "piper":
        return int(round(max(v[2][0].approx for v in e["voices"]) / 1e6))
    if e["kind"] == "orpheus":
        return int(round(sum(r.size for r in ORPHEUS_FILES) / 1e6))
    if e["kind"] == "worker":
        return int(round(sum(r.size for r in e["files"]) / 1e6))
    return 0


def size_text(mb):
    return ("%.1f GB" % (mb / 1000.0)) if mb >= 1000 else ("%d MB" % mb)


def is_large(e):
    """Models with 1B+ parameters: marked in the list, and they ask before their first download."""
    return e.get("params_b", 0) >= 1


def model_label(e):
    """Text shown in the model drop-down: name, size (and the large-model mark)."""
    tail = size_text(entry_mb(e)) if entry_mb(e) else tr("built in")
    return "%s%s \u00b7 %s" % (LARGE_MARK + " " if is_large(e) else "", e["name"], tail)


def voice_language(e, voice_id):
    """The language code a voice of catalog entry e speaks."""
    if e["kind"] == "kokoro":
        return KOKORO_LANGUAGES.get(voice_id[:1], "en")
    if e["kind"] == "piper":
        return next((v[3] for v in e["voices"] if v[0] == voice_id), "en")
    if e["kind"] == "espeak":
        return next((v[2] for v in ESPEAK_VOICES if v[0] == voice_id), "en")
    if e["kind"] == "worker":
        # a voice the catalog doesn't list (made locally): Qwen3-TTS ids say their language ("es/turbo")
        return next((v[2] for v in e["voices"] if v[0] == voice_id),
                    voice_id.split("/", 1)[0] if "/" in voice_id else "en")
    return "en"                              # Orpheus speaks English only


def catalog_voices(e, lang=None):
    """[(voice_id, label)] for a catalog entry, known before anything is downloaded; only `lang` if given."""
    if e["kind"] == "kokoro":
        pairs = [(v, voice_label(v)) for v in VOICE_ORDER]
    elif e["kind"] == "piper":
        pairs = [(v[0], v[1]) for v in e["voices"]]
    elif e["kind"] == "espeak":
        pairs = [(v[0], v[1]) for v in ESPEAK_VOICES]
    elif e["kind"] == "orpheus":
        pairs = list(ORPHEUS_VOICES)
    elif e["kind"] == "worker":
        pairs = [(v[0], v[1]) for v in e["voices"]]
    else:
        pairs = [(v, v.capitalize()) for v in e["voices"]]
    if lang is not None:
        pairs = [p for p in pairs if voice_language(e, p[0]) == lang]
    return pairs


def models_for(lang):
    """The catalog entries that have at least one voice in `lang`, in catalog order."""
    return [e for e in CATALOG if catalog_voices(e, lang)]


def translated_voice(engine, voice, lang):
    """RTTS Custom (session 8): how the picked voice speaks a message translated into `lang` (Voice > Into, which
    doesn't have to be the voice's own language). Returns (voice id, the TTS worker's "language" option or None).

    A model that speaks `lang` keeps the picked speaker and gets that language's own conditioning: Qwen3-TTS
    "en/vivian" -> "ja/vivian" (what translating into the voice's own language always did), eSpeak "en-us+f3" ->
    "pl+f3". A model that doesn't is given the text to try (experimental pronunciation) with the voice as it is,
    except Qwen3-TTS (engine info "auto_language"), which reads it with the same speaker's English setting: measured
    on Polish (benchmarks/checks/polish_probe.py), English conditioning came out nearer Polish pronunciation and
    steadier than Qwen's automatic language mode or a Japanese voice's own setting (that one run-on, slower speech).
    RTTS_UNSUPPORTED_LANGUAGE=auto (or =voice) tries the others. The model, the voice picked in the menu and the
    character voice never change. (A module function, not an App method: benchmarks/e2e.py's stand-in app copies
    the methods that call it.)"""
    ids = getattr(engine, "voice_ids", ()) or ()
    info = getattr(engine, "info", None) or {}
    if "/" in voice:                                  # Qwen3-TTS: "<language>/<speaker>"
        own, speaker = voice.split("/", 1)
        if own == lang:
            return voice, None
        if lang + "/" + speaker in ids:
            return lang + "/" + speaker, None
    elif isinstance(engine, KokoroEngine):            # RPTTS 0.9.1: the voice as it is, that language's phonemes
        own = KOKORO_LANGUAGES.get(voice[:1], "en")
        return voice, (lang if lang != own and lang in KOKORO_SPEECH else None)
    elif isinstance(engine, ESpeakEngine):
        own = next((v[2] for v in ESPEAK_VOICES if v[0] == voice), None)
        base = next((v[0] for v in ESPEAK_VOICES if v[2] == lang and "+" not in v[0]), None)
        if own == lang or base is None:
            return voice, None
        variant = voice.partition("+")[2]
        cand = base + "+" + variant if variant else base
        return (cand if cand in ids else base), None
    if not info.get("auto_language"):
        return voice, None
    if lang in (info.get("languages") or ()):         # (a voice without that language's id: by the option)
        return voice, lang
    how = (os.environ.get("RTTS_UNSUPPORTED_LANGUAGE") or "en").strip().lower()
    if how == "voice":
        return voice, None
    if how == "auto":
        return voice, "auto"
    if "/" in voice:                                  # the same speaker's English setting, as an English voice
        if voice.split("/", 1)[0] == "en":
            return voice, None
        if "en/" + voice.split("/", 1)[1] in ids:
            return "en/" + voice.split("/", 1)[1], None
    return voice, "en"


def speaks_language(entry, lang, voice=None):
    """The catalog entry has a voice of its own in `lang` (else a message translated into it is experimental).
    RPTTS 0.9.1: for a model with a model per language (Pocket TTS), what counts is the picked voice's model (`voice`):
    an English voice's model reads Italian or Japanese text as English (a message never switches the model)."""
    if voice is not None and entry.get("lang_files"):
        return voice_language(entry, voice) == lang
    return bool(catalog_voices(entry, lang))


def entry_files(e, voice):
    """The files that must be on disk to use this model (and voice). Empty for built-in (eSpeak)."""
    if e["kind"] == "kokoro":
        return list(e["files"])
    if e["kind"] == "piper":
        for v in e["voices"]:
            if v[0] == voice:
                return list(v[2])
        return list(e["voices"][0][2])
    if e["kind"] == "orpheus":
        return list(ORPHEUS_FILES)
    if e["kind"] == "worker":
        # RPTTS 0.9.1: a model with a model per language (Pocket TTS) needs that language's files ("" = English)
        return list((e.get("lang_files") or {}).get(voice_language(e, voice) if voice else "", e["files"]))
    return []


def model_language(e, voice):
    """RPTTS 0.9.1: the language whose own model `voice` needs (Pocket TTS: "it", "ja"), or "" (the entry's main
    model, also for every model that speaks all its languages with one model)."""
    lang = voice_language(e, voice) if voice and e.get("lang_files") else ""
    return lang if lang in (e.get("lang_files") or {}) else ""


def engine_key(e, voice):
    """What identifies a loaded engine: Piper needs a new load when the voice changes, Pocket TTS (RPTTS 0.9.1)
    when the voice is in another language (another model)."""
    if e["kind"] == "piper":
        return (e["id"], voice)
    return (e["id"], model_language(e, voice))


# Session 32: Settings > Models and Languages. What can be installed / uninstalled, one pack each (rptts_models.py):
# a model, a Pocket TTS language model, a Piper voice, a translation model. Entries with the same files are one pack
# (Qwen3-TTS 1.7B and 1.7B int8). `keys` = the engine_key()s that load from it (in use = one of them is loaded,
# loading or picked). Translation packs are added by App.model_packs (their names come from the App's tables).
QWEN_LANGS = ("en", "es", "fr", "pt", "de", "ru", "zh", "ja", "it", "ko")
POCKET_LANG_DIR = {"it": "italian", "ja": "japanese", "de": "german", "pt": "portuguese", "ru": "russian",
                   "ko": "korean", "id": "indonesian"}
POCKET_CACHE_DIRS = {"ja": "pocket-tts/japanese/embeddings", "ru": "pocket-tts/russian/embeddings",
                     "ko": "pocket-tts/korean/embeddings", "id": "pocket-tts/indonesian/embeddings"}   # made on first use


def voice_model_packs():
    packs, by_files = [], {}
    for e in CATALOG:
        kind = e["kind"]
        if kind == "espeak":
            continue
        if kind == "piper":
            for vid, label, files, lang in e["voices"]:
                p = rptts_models.Pack("%s/%s" % (e["id"], vid), "%s · %s" % (label, LANGUAGE_NAMES.get(lang, lang)),
                                      e["name"], (lang,), files, entries=(e["id"],), voice=vid)
                p.keys = {(e["id"], vid)}
                packs.append(p)
            continue
        if kind == "kokoro":
            langs = tuple(dict.fromkeys(KOKORO_LANGUAGES.values()))
            p = rptts_models.Pack(e["id"], e["name"], e["name"], langs, e["files"], entries=(e["id"],))
        elif kind == "orpheus":
            p = rptts_models.Pack(e["id"], e["name"], e["name"], ("en",), ORPHEUS_FILES, entries=(e["id"],))
        elif kind == "worker":
            names = tuple(r.name for r in e["files"])
            if names in by_files:                     # (the same files under another name: int8)
                p = by_files[names]
                p.entries += (e["id"],)
                p.keys.add((e["id"], ""))
                p.name = "%s (+ %s)" % (p.name, e["name"].replace(p.group, "").strip() or e["name"])
                continue
            if e["engine"] == "pocket":
                p = rptts_models.Pack(e["id"], "%s · %s" % (e["name"], LANGUAGE_NAMES["en"]), e["name"], ("en",),
                                      e["files"], entries=(e["id"],))
                p.keys = {(e["id"], "")}
                packs.append(p)
                for lang, files in e.get("lang_files", {}).items():
                    q = rptts_models.Pack("%s/%s" % (e["id"], lang), "%s · %s" % (
                        e["name"], LANGUAGE_NAMES.get(lang, lang)), e["name"], (lang,), files,
                        dirs=[POCKET_CACHE_DIRS[lang]] if lang in POCKET_CACHE_DIRS else [], entries=(e["id"],))
                    q.keys = {(e["id"], lang)}
                    packs.append(q)
                continue
            langs = QWEN_LANGS if e["engine"] == "qwen3" else ("en",)
            dirs = ["%s/speech_tokenizer" % e["folder"]] if e["engine"] == "qwen3" else []   # (hard links, re-made)
            p = rptts_models.Pack(e["id"], e["name"], e["name"], langs, e["files"], dirs=dirs, entries=(e["id"],))
            by_files[names] = p
        else:
            continue
        p.keys = {(eid, "") for eid in p.entries}
        packs.append(p)
    return packs

# Kokoro voices, best sounding first within each language. The first letter of a voice id is its language
# (a / b = US / UK English, e = Spanish, f = French, h = Hindi, i = Italian, p = Brazilian Portuguese, j = Japanese,
# z = Mandarin). RPTTS 0.9.1: the Japanese and Mandarin voices were made with misaki's readings, not eSpeak's (with
# eSpeak's phonemes its Chinese came out garbled in testing): KokoroReaders reads those two languages (an optional
# setup, setup_languages.ps1). Hexgrad grades them C to C- (Japanese) and D (Mandarin, little training data).
VOICE_ORDER = [
    "af_heart", "af_bella", "af_nicole", "af_sarah", "af_sky", "af_aoede",
    "af_kore", "af_nova", "af_river", "af_alloy", "af_jessica",
    "am_michael", "am_fenrir", "am_puck", "am_adam", "am_echo", "am_eric",
    "am_liam", "am_onyx", "am_santa",
    "bf_emma", "bf_isabella", "bf_alice", "bf_lily",
    "bm_george", "bm_fable", "bm_lewis", "bm_daniel",
    "ef_dora", "em_alex", "em_santa",
    "ff_siwis",
    "if_sara", "im_nicola",
    "hf_alpha", "hf_beta", "hm_omega", "hm_psi",
    "pf_dora", "pm_alex", "pm_santa",
    "jf_alpha", "jf_gongitsune", "jf_tebukuro", "jf_nezumi", "jm_kumo",
    "zf_xiaoxiao", "zf_xiaoyi", "zf_xiaobei", "zf_xiaoni", "zm_yunxi", "zm_yunjian", "zm_yunyang", "zm_yunxia",
]
VOICE_KIND = {"af": "US female", "am": "US male", "bf": "UK female", "bm": "UK male",
              "ef": "female", "em": "male", "ff": "female", "hf": "female", "hm": "male", "pf": "female", "pm": "male",
              "if": "female", "im": "male", "jf": "female", "jm": "male", "zf": "female", "zm": "male"}
KOKORO_LANGUAGES = {"a": "en", "b": "en", "e": "es", "f": "fr", "h": "hi", "i": "it", "p": "pt", "j": "ja", "z": "zh"}
KOKORO_ESPEAK = {"a": "en-us", "b": "en-gb", "e": "es", "f": "fr-fr", "h": "hi", "i": "it",
                 "p": "pt-br"}                                                    # its phonemizer's names
# RPTTS 0.9.1: the phonemizer for a message translated into one of Kokoro's languages (Voice > Into), whatever the
# voice: the picked voice keeps its sound and reads the words with that language's pronunciation rules. Japanese and
# Mandarin (KOKORO_READERS) are read by KokoroReaders instead of eSpeak. RPTTS 0.9.2: Russian too, which Kokoro has no
# voices for (experimental): eSpeak's Russian phonemes are all in Kokoro's vocabulary, while a voice's own English
# reader spelled out every Cyrillic letter by name (measured).
KOKORO_SPEECH = {"en": "en-us", "es": "es", "fr": "fr-fr", "hi": "hi", "it": "it", "pt": "pt-br", "ja": "ja", "zh": "zh",
                 "ru": "ru", "id": "id"}     # (session 38: eSpeak's Indonesian phonemes are all in Kokoro's vocabulary)
KOKORO_READERS = ("ja", "zh")
# RPTTS 0.9.1: voices much louder than the rest (measured: if_sara's level is 2-3x the others' and its peaks went past
# full scale, so it clipped); their audio is scaled by this
KOKORO_GAIN = {"if_sara": 0.5}
DEFAULT_VOICE = "af_heart"

MAX_CHAT_CHARS = 200          # Roblox's own chat limit
CAPTURE_TIMEOUT = 90          # seconds, same as the original app (RPTTS 0.9.2 phase 3: since the last key, not
#                               since "/": a long roleplay message is no longer dropped while it is being typed)
DRAFT_KEEP_S = 600            # RPTTS 0.9.2 phase 3: how long a draft on hold (the chat box lost the keyboard) is kept
LEAD_SILENCE = 0.15           # seconds of silence before the voice
TAIL_SILENCE = 0.35           # seconds of silence after the voice
MAX_LOAD_WAIT_S = 120        # RPTTS 0.9.1: a message waits this long for a model to load, then it is skipped
ENGINE_RELEASE_WAIT = 15      # RTTS Custom: a model switch lets the message being made finish for this long
UI_STALL_DUMP_S = 15          # RTTS Custom: the window not answering this long writes every thread's stack to a log
CANCEL_FADE_S = 0.03          # RTTS Custom: a stopped message fades out over this long instead of cutting off
CHUNK_FRAMES = 1024

DEFAULTS = {
    "voice": DEFAULT_VOICE,
    "model": DEFAULT_MODEL,
    "language": DEFAULT_LANGUAGE,  # the language the voice speaks (Voice > Language)
    "ui_language": "",         # the language of RTTS's own text; "" = match Windows (English if not supported)
    "output": "",
    "speed": 100,
    "volume": 100,
    "output_pitch": 0,         # RPTTS 0.9.2: Voice Options > Output pitch, semitones -12..12 (0 = off: not processed)
    "audio_filters": rtts_filters.defaults(),   # RPTTS 0.9.2 phase 2: the Filters tab ({key: {on, amount 1-100}})
    "key": "/",
    "only_roblox": True,
    "speakers": True,
    "interrupt": False,        # a new chat message stops the one that is playing
    "slash_typed": False,
    "skip_emojis": False,
    "skip_actions": False,     # RPTTS 0.9.2 phase 3: don't speak roleplay actions (*like this*)
    "auto_update": False,      # install new versions without asking (Settings > About and updates)
    "update_check": True,      # RPTTS: ask GitHub for a newer release when the installed app starts (installer tick
                               # or Settings > About and updates; never from source)
    "voice_stats": False,      # send which voice is used, nothing else (opt-in; installer tick or Settings)
    "theme": "midnight",        # a THEMES key, "system" (Classic or Midnight to match Windows) or "custom"
    "custom_accent": "#61E4C4",   # the Custom theme: its colour, on a light or dark base
    "custom_base": "dark",
    "topmost": False,
    "start_key": "f6",         # Start / Stop hotkeys (pynput key names), set in Settings > Keybinds
    "stop_key": "f7",
    "translate_key": "",       # RPTTS 0.9.2 phase 3: ticks / unticks Translate my speech ("" = no key)
    # Character voice (RVC, custom build): the imported voice ("" = off) and how it is applied
    "rvc_voice": "",
    "rvc_pitch": 0,            # semitones, -24..24
    "rvc_index": 75,           # index strength, 0..100 %
    "rvc_protect": 33,         # consonant / breath protection, 0..50 (RVC's 0.00..0.50)
    "rvc_profile": "",         # the character profile picked last
    "rvc_device": "auto",      # auto (graphics card if it works, else processor), cuda or cpu
    "rvc_streaming": True,     # Orpheus + a character voice: speak while it is being made (False = the whole message first)
    "perf_preset": "auto",     # speed preset: auto, performance, balanced or gaming (see rtts_stream)
    "diagnostics": False,      # RTTS Custom: record per-message timings and card / memory samples (rtts_diag;
                               # never the chat text). Also on for one run with --diagnostics or RTTS_DIAGNOSTICS=1
    "translate": False,        # RTTS Custom (session 6): "Translate my speech" (English -> the voice's language)
    "translate_to": "voice",   # ... (session 8) Into: "voice" (the voice's language, as before) or a language code
    "tone": "off",             # RTTS Custom (session 7): Voice Options > Tone, a TONE_CHOICES key (Qwen3-TTS 1.7B)
    "guard": True,             # RTTS Custom (session 7): Resource Protection (Settings > General): warn when the
                               # graphics card is overloaded (rtts_guard)
    "model_downloads": "ask",  # session 32: a language / voice / model picked in the main window needs a download:
                               # "ask" (the prompt), "always" (download, as before) or "never" (don't; Settings >
                               # Models and Languages installs it)
    "amd_gpu": True,           # session 39 (experimental): run engines on the AMD graphics card through their AMD
                               # builds, where installed (Settings > General > Experimental; apply_amd_choice)
}
# RTTS Custom (session 7): the speaking tone. Sent with every message as the request's "tone" option to the models that
# take a style instruction (tts_worker/engines/qwen3_engine.py TONES has the instructions); never part of the text, so
# never typed into chat, translated or read out. A style tag in the message keeps its own instruction for its words.
TONE_CHOICES = [("off", "Off"), ("plain", "Plain"), ("soft", "Soft-spoken"), ("serious", "Serious"),
                ("nonchalant", "Nonchalant"), ("flat", "Flat"), ("playful", "Playful"),
                ("authoritative", "Authoritative")]
TONE_MODELS = {"qwen3-1.7b", "qwen3-1.7b-int8"}    # (the 0.6B model takes no instructions)
# RTTS Custom: diagnostics for this run only (not saved), from the command line or the environment
DIAG_FORCED = "--diagnostics" in sys.argv or os.environ.get("RTTS_DIAGNOSTICS") == "1"
DIAG_DIR = DATA_DIR / "diagnostics"


def git_commit():
    """The source build's commit (short hash, branch), read from .git without running git: for diagnostics."""
    try:
        git = APP_DIR / ".git"
        head = (git / "HEAD").read_text("utf-8").strip()
        if not head.startswith("ref:"):
            return head[:9]
        ref = head[4:].strip()
        f = git / ref
        if f.is_file():
            return "%s (%s)" % (f.read_text("utf-8").strip()[:9], ref.rsplit("/", 1)[-1])
        for line in (git / "packed-refs").read_text("utf-8").splitlines():
            if line.endswith(" " + ref):
                return "%s (%s)" % (line[:9], ref.rsplit("/", 1)[-1])
    except Exception:
        pass
    return ""


def error_text(e):
    """An exception for the diagnostics file without anything quoted from a message (quoted parts become '...')."""
    if isinstance(e, EngineProblem) and e.__cause__ is not None:   # RPTTS 0.9.1: the error under the message
        e = e.__cause__
    text = re.sub(r"(['\"]).*?\1", "'...'", str(e))
    home = os.path.expanduser("~")
    if len(home) > 3:          # (a folder named in the error, such as a log's, keeps no Windows user name)
        text = re.sub(re.escape(home), "~", text, flags=re.IGNORECASE)
    return ("%s: %s" % (e.__class__.__name__, text))[:160]
RVC_DEVICES = [("auto", "Automatic (GPU when possible)"), ("cuda", "Graphics card (NVIDIA CUDA)"),
               ("cpu", "Processor (slower)")]
RVC_AMD_LABEL = "Graphics card (AMD ROCm, experimental)"    # session 39: "cuda" while the AMD build runs them

# Use Windows UI typography. The original bundled fonts remain available to older views.
FONT_FILES = ("SpaceMono-Regular.ttf", "SpaceMono-Bold.ttf")
UI_FAMILY = "Segoe UI"
FONT_SIZE = 9


def ui_font(size=None, bold=False):
    """(family, size[, "bold"]) in RTTS's font; size None = the normal text size (set in main())."""
    size = FONT_SIZE if size is None else size + (FONT_SIZE - 9)   # other sizes scale with a bigger base size
    return (UI_FAMILY, size, "bold") if bold else (UI_FAMILY, size)


# Colour schemes (Settings > Appearance). Every theme has the same keys:
#   face = window and button grey, hot = button under the mouse, text / hint / heading = text colours,
#   field = inside text boxes, light / light2 / shadow / darkest = the 3D bevel edges (outer light, inner
#   light, inner shadow, outer shadow), accent / accent_dark = the highlight colour (Start, the
#   sliders, progress, selections), good / warn / bad = status colours, dark = dark Windows title bar.
def _theme(name, dark, face, hot, text, hint, heading, field, light, light2, shadow, darkest,
           accent, accent_dark, good, warn, bad):
    return dict(name=name, dark=dark, face=face, hot=hot, text=text, hint=hint, heading=heading, field=field,
                light=light, light2=light2, shadow=shadow, darkest=darkest, accent=accent,
                accent_dark=accent_dark, good=good, warn=warn, bad=bad)


THEMES = {
    "classic": _theme("Classic", False, "#F4F7FB", "#DDE7F1", "#172538", "#526479", "#006854", "#FFFFFF",
                      "#FFFFFF", "#E4EAF1", "#B6C4D2", "#96A9BC", "#007D69", "#006854",
                      "#116637", "#834600", "#AD233A"),
    "midnight": _theme("Midnight", True, "#151C29", "#334355", "#F2F6FC", "#AABBD0", "#61E4C4", "#202C3D",
                       "#405064", "#293649", "#415168", "#35455B", "#61E4C4", "#157963",
                       "#7DE5AD", "#FFCA80", "#FF979F"),
    "ocean": _theme("Ocean", False, "#C0C0C0", "#CCCCCC", "#000000", "#333333", "#00006E", "#FFFFFF",
                    "#FFFFFF", "#DFDFDF", "#808080", "#000000", "#1084D0", "#000080",
                    "#0F5A1E", "#6B3A00", "#8E0E16"),
    "grape": _theme("Grape", False, "#CBC5DB", "#D6D1E3", "#000000", "#35304A", "#43207F", "#FFFFFF",
                    "#FFFFFF", "#E4E0EE", "#837C99", "#000000", "#8A5CE6", "#3B1E7A",
                    "#0F5A1E", "#6B3A00", "#8E0E16"),
    "bubblegum": _theme("Bubblegum", False, "#F0D3E1", "#F6E0EA", "#000000", "#4A2A3A", "#7A1442", "#FFFFFF",
                        "#FFFFFF", "#F9E9F1", "#B07F97", "#3A0A20", "#E0408A", "#7A1442",
                        "#0F5A1E", "#6B3A00", "#8E0E16"),
    "terminal": _theme("Terminal", True, "#0F1A12", "#16261A", "#7CFF8A", "#4FC25E", "#B6FFBE", "#000000",
                       "#2E4A33", "#22382A", "#060C07", "#000000", "#1FA83A", "#0B4D19",
                       "#7CFF8A", "#F0D050", "#FF7B72"),
    "amber": _theme("Amber", True, "#1E1810", "#2A2216", "#FFC861", "#D9A548", "#FFE0A0", "#0C0904",
                    "#4A3D24", "#372D1A", "#0A0805", "#000000", "#E89B12", "#7A4A00",
                    "#9BE07A", "#FFC861", "#FF8A6E"),
}
DEFAULT_THEME = "midnight"
LEGACY_THEMES = {"light": "classic", "dark": "midnight"}     # the 1.0 Light / Dark choices
THEME_TILES = list(THEMES) + ["system", "custom"]            # the order of the tiles in Settings > Appearance
HEX_COLOR = re.compile(r"^#[0-9A-Fa-f]{6}$")


def _rgb(c):
    return int(c[1:3], 16), int(c[3:5], 16), int(c[5:7], 16)


def _hex(r, g, b):
    return "#%02X%02X%02X" % tuple(max(0, min(255, int(round(v)))) for v in (r, g, b))


def mix(a, b, t):
    """The colour t of the way from a to b (0 = a, 1 = b)."""
    (r1, g1, b1), (r2, g2, b2) = _rgb(a), _rgb(b)
    return _hex(r1 + (r2 - r1) * t, g1 + (g2 - g1) * t, b1 + (b2 - b1) * t)


def luminance(c):
    def lin(v):
        v /= 255.0
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = _rgb(c)
    return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)


def contrast(a, b):
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def readable_on(bg, color, toward):
    """Move `color` toward `toward` (black or white) until it reads well on `bg` (WCAG 4.5:1)."""
    for i in range(11):
        c = mix(color, toward, i / 10.0)
        if contrast(c, bg) >= 4.5:
            return c
    return toward


def stop_fill(t):
    """The muted red that fills Stop while RPTTS is stopped, from the theme's own red: dark themes' reds are light
    (darkened toward black), light themes' are deep (eased toward the window colour). Its text is on_color()."""
    if t["dark"]:
        return mix(t["bad"], "#000000", 0.45)
    return mix(t["bad"], t["face"], 0.15)


def run_styles(running):
    """(Start's style, Stop's style): the one for the current state filled (Start accent / Stop muted red), the
    other an ordinary button. Mutually exclusive by construction."""
    return ("Accent.TButton", "TButton") if running else ("TButton", "Stop.TButton")


def custom_theme(accent, base):
    """The Custom theme: Classic or Midnight with the picked colour as the accent."""
    t = dict(THEMES["midnight" if base == "dark" else "classic"])
    t["name"] = "Custom"
    t["accent"] = accent
    t["accent_dark"] = mix(accent, "#000000", 0.5)
    t["heading"] = readable_on(t["face"], accent, "#FFFFFF" if t["dark"] else "#000000")
    return t


def load_bundled_fonts():
    """Make the fonts in assets/fonts usable by this process only (nothing is installed on the PC)."""
    if not IS_WIN:
        return False
    ok = False
    for name in FONT_FILES:
        f = resource_path("assets/fonts/" + name)
        if f is None:
            continue
        try:
            # FR_PRIVATE (0x10): only RTTS sees the font, and Windows forgets it when RTTS closes
            if ctypes.windll.gdi32.AddFontResourceExW(ctypes.c_wchar_p(str(f)), 0x10, 0) > 0:
                ok = True
        except Exception:
            log_error(traceback.format_exc())
    return ok


def resource_path(name):
    """Find a bundled file: next to the script/exe, or inside a PyInstaller build."""
    bases = [APP_DIR]
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        bases.append(Path(meipass))
    for base in bases:
        f = base / name
        if f.is_file():
            return f
    return None


def voice_label(voice_id):
    return "%s (%s)" % (voice_id[3:].capitalize(), VOICE_KIND.get(voice_id[:2], "?"))


def voice_display(label):
    """A voice label in RTTS's language: "Lessac (US female)" keeps the name and translates the part in brackets."""
    m = re.match(r"^(.*?) \((.*)\)$", label)
    if not m:
        return tr(label)
    return "%s (%s)" % (tr(m.group(1)), tr(m.group(2)))


def voice_lang(voice_id):
    """The phonemizer language Kokoro needs for one of its voices."""
    return KOKORO_ESPEAK.get(voice_id[:1], "en-us")


def log_error(text):
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        with open(ERROR_LOG, "a", encoding="utf-8") as f:
            f.write("[%s] %s %s\n%s\n\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), APP_TITLE, CURRENT_VERSION, text))
    except Exception:
        pass


# --------------------------------------------------------------------------
#  Third-party libraries (from source: setup_rvc.ps1 installs requirements-app.txt into .venv; the exe bundles them)
# --------------------------------------------------------------------------
try:
    import numpy as np
    if FROZEN:      # the installer packs PortAudio without its ASIO build, which this variable would make it look for
        os.environ.pop("SD_ENABLE_ASIO", None)
    import sounddevice as sd
    from pynput import keyboard, mouse
except Exception as _exc:  # pragma: no cover - only hit on a broken install
    _r = tk.Tk()
    _r.withdraw()
    messagebox.showerror(
        APP_TITLE,
        "A required component is missing:\n\n%s\n\n%s" % (_exc, "Run the RPTTS installer again." if FROZEN
                                                             else "Run setup_rvc.ps1 again."),
    )
    raise SystemExit(1)


# --------------------------------------------------------------------------
#  Windows helpers (foreground window, Caps Lock)
# --------------------------------------------------------------------------
if IS_WIN:
    from ctypes import wintypes

    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _user32.GetForegroundWindow.argtypes = ()
    _user32.GetForegroundWindow.restype = wintypes.HWND
    _user32.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
    _user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    _user32.GetWindowTextW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
    _user32.GetWindowTextW.restype = ctypes.c_int
    _user32.GetKeyState.argtypes = (ctypes.c_int,)
    _user32.GetKeyState.restype = ctypes.c_short
    _user32.GetKeyboardLayout.argtypes = (wintypes.DWORD,)
    _user32.GetKeyboardLayout.restype = ctypes.c_void_p
    _kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    _kernel32.OpenProcess.restype = wintypes.HANDLE
    _kernel32.QueryFullProcessImageNameW.argtypes = (
        wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD))
    _kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
    _kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    _kernel32.CloseHandle.restype = wintypes.BOOL
    _user32.GetParent.argtypes = (wintypes.HWND,)
    _user32.GetParent.restype = wintypes.HWND
    _user32.SetWindowPos.argtypes = (wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                                     ctypes.c_int, ctypes.c_int, wintypes.UINT)
    _user32.SetWindowPos.restype = wintypes.BOOL
    _user32.GetAsyncKeyState.argtypes = (ctypes.c_int,)
    _user32.GetAsyncKeyState.restype = ctypes.c_short
    _user32.OpenClipboard.argtypes = (wintypes.HWND,)
    _user32.OpenClipboard.restype = wintypes.BOOL
    _user32.CloseClipboard.argtypes = ()
    _user32.CloseClipboard.restype = wintypes.BOOL
    _user32.GetClipboardData.argtypes = (wintypes.UINT,)
    _user32.GetClipboardData.restype = wintypes.HANDLE
    _kernel32.GlobalLock.argtypes = (wintypes.HANDLE,)
    _kernel32.GlobalLock.restype = ctypes.c_void_p
    _kernel32.GlobalUnlock.argtypes = (wintypes.HANDLE,)
    _kernel32.GlobalUnlock.restype = wintypes.BOOL


def foreground_info():
    """Return (exe_name_lowercase, window_title) of the active window."""
    if not IS_WIN:
        return "", ""
    hwnd = _user32.GetForegroundWindow()
    if not hwnd:
        return "", ""
    tbuf = ctypes.create_unicode_buffer(512)
    _user32.GetWindowTextW(hwnd, tbuf, 512)
    pid = wintypes.DWORD(0)
    _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    exe = ""
    handle = _kernel32.OpenProcess(0x1000, False, pid.value)  # PROCESS_QUERY_LIMITED_INFORMATION
    if handle:
        try:
            size = wintypes.DWORD(1024)
            pbuf = ctypes.create_unicode_buffer(1024)
            if _kernel32.QueryFullProcessImageNameW(handle, 0, pbuf, ctypes.byref(size)):
                exe = os.path.basename(pbuf.value).lower()
        finally:
            _kernel32.CloseHandle(handle)
    return exe, tbuf.value


def roblox_active():
    if not IS_WIN:
        return True  # nothing to check against on other systems
    try:
        exe, title = foreground_info()
    except Exception:
        return False
    low = title.lower()
    if exe == "robloxplayerbeta.exe":
        return True
    if exe in ("windows10universal.exe", "applicationframehost.exe") and "roblox" in low:
        return True
    if exe == "" and title.strip() == "Roblox":   # exe name hidden from us
        return True
    return False


def caps_lock_on():
    if not IS_WIN:
        return False
    try:
        return bool(_user32.GetKeyState(0x14) & 1)
    except Exception:
        return False


def system_uses_dark():
    """True if Windows is set to dark mode for apps."""
    if not IS_WIN:
        return False
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as k:
            return winreg.QueryValueEx(k, "AppsUseLightTheme")[0] == 0
    except Exception:
        return False


def set_titlebar_dark(win, dark):
    """Make the Windows title bar dark/light to match (Windows 10 1809+ / 11). Harmless elsewhere."""
    if not IS_WIN:
        return
    try:
        win.update_idletasks()
        hwnd = _user32.GetParent(win.winfo_id()) or win.winfo_id()
        value = ctypes.c_int(1 if dark else 0)
        dwm = ctypes.WinDLL("dwmapi")
        for attr in (20, 19):  # DWMWA_USE_IMMERSIVE_DARK_MODE (20, older builds used 19)
            if dwm.DwmSetWindowAttribute(wintypes.HWND(hwnd), attr, ctypes.byref(value), 4) == 0:
                break
        # nudge Windows to repaint the frame: NOSIZE|NOMOVE|NOZORDER|NOACTIVATE|FRAMECHANGED
        _user32.SetWindowPos(hwnd, None, 0, 0, 0, 0, 0x0037)
    except Exception:
        pass


def key_down(vk):
    """True while the given virtual key is physically held (Windows only)."""
    if not IS_WIN:
        return False
    try:
        return _user32.GetAsyncKeyState(vk) < 0
    except Exception:
        return False


def ctrl_only_down():
    """Ctrl held without Alt. AltGr shows up as Ctrl+Alt, and must still type characters."""
    return key_down(0x11) and not key_down(0x12)


def shift_down():
    return key_down(0x10)


def clipboard_text():
    """Plain text currently on the clipboard ('' if none)."""
    if not IS_WIN:
        return ""
    try:
        opened = False
        for _ in range(5):
            if _user32.OpenClipboard(None):
                opened = True
                break
            time.sleep(0.01)
        if not opened:
            return ""
        try:
            handle = _user32.GetClipboardData(13)  # CF_UNICODETEXT
            if not handle:
                return ""
            ptr = _kernel32.GlobalLock(handle)
            if not ptr:
                return ""
            try:
                return ctypes.wstring_at(ptr)
            finally:
                _kernel32.GlobalUnlock(handle)
        finally:
            _user32.CloseClipboard()
    except Exception:
        return ""


# --------------------------------------------------------------------------
#  PC check for large models (graphics card, memory, free space)
# --------------------------------------------------------------------------
GIB = 1024 ** 3
VRAM_GOOD_GB = 7.5             # "8 GB" cards report a little under 8 GiB
VRAM_MIN_GB = 3.5              # "4 GB" cards report a little under 4 GiB
RAM_GOOD_GB = 15               # "16 GB" PCs report a little under 16 GiB


def nvidia_gpus():
    """[(name, video_memory_bytes)] from the NVIDIA driver; [] if there is none.

    Windows' own WMI figure stops at 4 GB, so the real amount has to come from the driver (nvml.dll)."""
    if not IS_WIN:
        return []
    nv = None
    for dll in ("nvml.dll", os.path.join(os.environ.get("ProgramW6432") or r"C:\Program Files",
                                         "NVIDIA Corporation", "NVSMI", "nvml.dll")):
        try:
            nv = ctypes.WinDLL(dll)
            break
        except OSError:
            continue
    if nv is None:
        return []
    try:
        if nv.nvmlInit_v2() != 0:
            return []
    except Exception:
        return []
    try:
        dev = ctypes.c_void_p
        mem_t = ctypes.c_ulonglong * 3                 # nvmlMemory_t: total, free, used
        nv.nvmlDeviceGetCount_v2.argtypes = (ctypes.POINTER(ctypes.c_uint),)
        nv.nvmlDeviceGetHandleByIndex_v2.argtypes = (ctypes.c_uint, ctypes.POINTER(dev))
        nv.nvmlDeviceGetName.argtypes = (dev, ctypes.c_char_p, ctypes.c_uint)
        nv.nvmlDeviceGetMemoryInfo.argtypes = (dev, ctypes.POINTER(mem_t))
        count = ctypes.c_uint(0)
        if nv.nvmlDeviceGetCount_v2(ctypes.byref(count)) != 0:
            return []
        found = []
        for i in range(count.value):
            h, name, mem = dev(), ctypes.create_string_buffer(96), mem_t()
            if (nv.nvmlDeviceGetHandleByIndex_v2(i, ctypes.byref(h)) == 0
                    and nv.nvmlDeviceGetName(h, name, 96) == 0
                    and nv.nvmlDeviceGetMemoryInfo(h, ctypes.byref(mem)) == 0):
                found.append((name.value.decode("utf-8", "replace"), int(mem[0])))
        return found
    except Exception:
        log_error(traceback.format_exc())
        return []
    finally:
        try:
            nv.nvmlShutdown()
        except Exception:
            pass


def display_adapters():
    """[(name, video_memory_bytes)] for every graphics card Windows has a driver for (any brand)."""
    if not IS_WIN:
        return []
    import winreg
    found = []
    path = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path) as cls:
            i = 0
            while True:
                try:
                    sub = winreg.EnumKey(cls, i)
                except OSError:
                    break
                i += 1
                if not sub.isdigit():                 # e.g. "Properties", which isn't an adapter
                    continue
                try:
                    with winreg.OpenKey(cls, sub) as k:
                        name = str(winreg.QueryValueEx(k, "DriverDesc")[0])
                        mem = 0
                        for value in ("HardwareInformation.qwMemorySize", "HardwareInformation.MemorySize"):
                            try:
                                v = winreg.QueryValueEx(k, value)[0]
                            except OSError:
                                continue
                            mem = int.from_bytes(v[:8], "little") if isinstance(v, bytes) else int(v)
                            if mem:
                                break
                        found.append((name, mem))
                except OSError:
                    continue
    except OSError:
        pass
    return found


def total_ram():
    """Installed memory (RAM) in bytes, 0 if unknown."""
    if not IS_WIN:
        return 0

    class MEMORYSTATUSEX(ctypes.Structure):
        _fields_ = [("dwLength", wintypes.DWORD), ("dwMemoryLoad", wintypes.DWORD)] + [
            (n, ctypes.c_ulonglong) for n in ("ullTotalPhys", "ullAvailPhys", "ullTotalPageFile", "ullAvailPageFile",
                                              "ullTotalVirtual", "ullAvailVirtual", "ullAvailExtendedVirtual")]
    st = MEMORYSTATUSEX()
    st.dwLength = ctypes.sizeof(st)
    try:
        return int(st.ullTotalPhys) if _kernel32.GlobalMemoryStatusEx(ctypes.byref(st)) else 0
    except Exception:
        return 0


_GPU = []


def best_gpu():
    """The graphics card a large model would run on: dict(name, vram, nvidia). Checked once per run."""
    if not _GPU:
        nv = nvidia_gpus()
        if nv:
            name, vram = max(nv, key=lambda g: g[1])
            _GPU.append(dict(name=name, vram=vram, nvidia=True))
        else:
            cards = [a for a in display_adapters() if not a[0].lower().startswith("microsoft")]   # basic / remote display
            name, vram = max(cards, key=lambda a: a[1]) if cards else ("", 0)
            _GPU.append(dict(name=name, vram=vram, nvidia=False))
    return _GPU[0]


Check = namedtuple("Check", "level text detail")      # level: "ok", "warn" or "bad"


def large_model_check(entry):
    """The PC check shown in the large-model popup: ([Check, ...], bytes still to download, can_download)."""
    todo = [r for r in entry_files(entry, "") if not remote_ready(r)]
    download = sum(r.size for r in todo)
    checks = []

    gpu = best_gpu()
    vram = gpu["vram"] / GIB
    card = gpu["name"] or tr("No graphics card found")
    if gpu["name"] and gpu["vram"]:
        card += " \u00b7 " + tr("%d GB video memory") % max(1, round(vram))
    if gpu["nvidia"] and vram >= VRAM_GOOD_GB:
        checks.append(Check("ok", tr("Your GPU is powerful enough"), card))
    else:
        if gpu["nvidia"] and vram >= VRAM_MIN_GB:
            why = tr("It has less than the 8 GB of video memory this model needs to run smoothly.")
        elif gpu["nvidia"]:
            why = tr("It has less than 4 GB of video memory, so most of the model would run on your processor, "
                     "which is much slower.")
        else:
            why = tr("Large models run best on an NVIDIA graphics card. On other cards they can be much slower.")
        checks.append(Check("warn", tr("Your GPU might not be powerful enough to run this model"), card + "\n" + why))

    ram = total_ram() / GIB
    if ram and ram < RAM_GOOD_GB:
        checks.append(Check("warn", tr("Your PC has less memory (RAM) than recommended"),
                            tr("%d GB RAM \u00b7 16 GB recommended") % max(1, round(ram))))
    elif ram:
        checks.append(Check("ok", tr("Your PC has enough memory (RAM)"), tr("%d GB RAM") % round(ram)))

    # a .zip needs room for itself and for what comes out of it while it is unpacked
    need = sum(r.size * (3 if r.unpack else 1) for r in todo) + 200 * 1000000
    try:
        where = MODEL_DIR if MODEL_DIR.exists() else APP_DIR
        free = shutil.disk_usage(str(where)).free
    except OSError:
        free = None
    drive = os.path.splitdrive(str(APP_DIR))[0] or str(APP_DIR)
    if free is not None and free < need:
        checks.append(Check("bad", tr("Not enough free space"),
                            tr("Needs %s on %s, but only %s is free. Free up some space, then pick this model "
                               "again.") % (size_text(need / 1e6), drive, size_text(free / 1e6))))
    elif free is not None:
        checks.append(Check("ok", tr("Enough free space"), tr("%s free on %s") % (size_text(free / 1e6), drive)))
    return checks, download, not any(c.level == "bad" for c in checks)


# --------------------------------------------------------------------------
#  Voice model files
# --------------------------------------------------------------------------
def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            block = f.read(1 << 20)
            if not block:
                break
            h.update(block)
    return h.hexdigest()


class DownloadCancelled(Exception):
    """Raised inside a download when the user has already picked another model."""


class InstallProgress:
    """An installation and its reopenable Tk progress window. All updates arrive on the Tk thread."""

    def __init__(self, app, name, retry, cancel=None):
        self.app, self.name, self.retry = app, name, retry
        self.cancel = cancel                 # session 32: shown as Cancel while it runs (Settings > Models and Languages)
        self.win = None
        self.running = True
        self.failed = False
        self.details = ""
        self.message = tr("Starting installation ...")
        self.percent = None

    def open(self):
        if self.win is not None and self.win.winfo_exists():
            self.win.lift()
            return
        win = self.win = tk.Toplevel(self.app.root)
        win.title(self.name)
        win.transient(self.app.root)
        win.resizable(False, False)
        self.app.apply_icon(win)
        f = ttk.Frame(win, padding=16)
        f.grid(sticky="nsew")
        ttk.Label(f, text=self.name, style="Bold.TLabel", wraplength=420).grid(sticky="w")
        self.label = ttk.Label(f, wraplength=420, justify="left")
        self.label.grid(sticky="ew", pady=(6, 8))
        self.bar = ttk.Progressbar(f, length=420)
        self.bar.grid(sticky="ew")
        bf = ttk.Frame(f)
        bf.grid(sticky="e", pady=(8, 0))
        self.retry_button = ttk.Button(bf, text=tr("Retry Download"), command=self.retry)
        self.retry_button.grid(row=0, column=0, padx=(0, 6))
        self.details_button = ttk.Button(bf, text=tr("Details"), command=self.show_details)
        self.details_button.grid(row=0, column=1, padx=(0, 6))
        self.cancel_button = None
        if self.cancel is not None:
            self.cancel_button = ttk.Button(bf, text=tr("Cancel download"), command=self.on_cancel)
            self.cancel_button.grid(row=0, column=2, padx=(0, 6))
        ttk.Button(bf, text=tr("Close"), command=win.destroy).grid(row=0, column=3)
        win.bind("<Escape>", lambda _e: win.destroy())
        self.render()

    def on_cancel(self):
        if self.running and self.cancel is not None:
            self.cancel()
            self.update(tr("Stopping after the current file ..."))

    def show_details(self):
        if self.win is None or not self.win.winfo_exists():
            self.open()
        box = getattr(self, "detail_box", None)
        if box is not None and box.winfo_exists():
            box.frame.destroy()
            self.details_button.configure(text=tr("Details"))
            return
        from tkinter.scrolledtext import ScrolledText

        self.detail_box = box = ScrolledText(self.win, width=62, height=10, wrap="word", font=ui_font(),
                                             bg=self.app.theme["field"], fg=self.app.theme["text"])
        box.grid(sticky="ew", padx=16, pady=(0, 16))
        box.insert("1.0", self.details)
        box.configure(state="disabled")
        self.details_button.configure(text=tr("Hide details"))

    def update(self, message=None, percent=None):
        if message is not None:
            self.message = message
        self.percent = percent
        self.render()

    def finish(self, message, details=""):
        self.running = False
        self.failed = bool(details)
        self.details = details
        self.update(message)

    def restart(self):
        self.running = True
        self.failed = False
        self.details = ""
        box = getattr(self, "detail_box", None)
        if box is not None and box.winfo_exists():
            box.frame.destroy()
            self.details_button.configure(text=tr("Details"))
        self.update(tr("Starting installation ..."))
        self.open()

    def render(self):
        if self.win is None or not self.win.winfo_exists():
            return
        self.label.configure(text=self.message, style="Warn.TLabel" if self.failed else "TLabel")
        if not self.running:
            self.bar.stop()
            self.bar.configure(mode="determinate")
            self.bar.grid_remove()
        elif self.percent is not None:
            self.bar.stop()
            self.bar.configure(mode="determinate", value=self.percent)
        elif str(self.bar["mode"]) != "indeterminate":
            self.bar.configure(mode="indeterminate")
            self.bar.start(65)
        if self.running:
            self.bar.grid()
        if self.failed:
            self.retry_button.grid()
            self.details_button.grid()
        else:
            self.retry_button.grid_remove()
            self.details_button.grid_remove()
        if getattr(self, "cancel_button", None) is not None:
            if self.running:
                self.cancel_button.grid()
            else:
                self.cancel_button.grid_remove()


class EngineProblem(Exception):
    """RPTTS 0.9.1: why a voice engine couldn't start, sorted by what helps (beta feedback: a missing engine, a card it
    can't use and a failed download all gave the same message, with a list of download links and an old Start menu
    name). summary: one sentence (the status bar shows it too); action: what to do about it; details: the technical
    part behind the dialog's Details button (it can hold paths, so never the diagnostics file's); setup: the
    setup_engines.ps1 -Engine name when setting that engine up (again) fixes it.

    kind: "setup" (its environment isn't installed, or is broken), "busy" (being set up right now), "hardware" (no
    card it can use), "files" (model files missing or damaged), "download", "disk" (no room), "memory", "install"
    (RPTTS's own files: run the installer again) or "start" (anything else)."""

    def __init__(self, kind, summary, action="", details="", setup=None):
        super().__init__(summary)
        self.kind = kind
        self.summary = summary
        self.action = action
        self.details = details
        self.setup = setup


# RPTTS 0.9.1: the engines setup_engines.ps1 sets up (its -Engine names): the name its Set up button shows, the size
SETUP_ENGINES = {"chatterbox": ("Chatterbox", "about 3 GB"), "pocket": ("Pocket TTS", "about 300 MB"),
                 "qwen3": ("Qwen3-TTS", "about 3 GB"),
                 "languages": ("Japanese and Mandarin for Kokoro", "about 300 MB"),
                 "translate": ("Translation", "about 40 MB"), "rvc": ("Character voices", "about 3 GB")}
SETUP_RUNNING = {}            # engine -> the active setup process
CPU_ENGINES = "Kokoro, Piper, Pocket TTS, eSpeak"
_NVIDIA = []


def nvidia_present():
    """RPTTS 0.9.1: this PC has an NVIDIA graphics card (NVML found one or, its DLL missing, a display adapter is named
    NVIDIA). Checked once per run. RPTTS_TEST_NO_NVIDIA=1 pretends there is none (tests)."""
    if os.environ.get("RPTTS_TEST_NO_NVIDIA"):
        return False
    if not _NVIDIA:
        try:
            found = best_gpu()["nvidia"] or any("nvidia" in a[0].lower() for a in display_adapters())
        except Exception:
            found = True               # can't tell: let the engine try (it says so itself when it can't)
        _NVIDIA.append(found)
    return _NVIDIA[0]


# --------------------------------------------------------------------------
#  RPTTS session 39: experimental AMD graphics card support
# --------------------------------------------------------------------------
# The AMD builds of four engines, each in its own environment (setup_amd.ps1 -Engine <name>, rptts_models.ENGINES):
# PyTorch built for ROCm (AMD's Windows wheels) for the character voices, Chatterbox and Qwen3-TTS, and onnxruntime's
# DirectML build for Kokoro. AMD's Windows PyTorch keeps PyTorch's CUDA interface (device "cuda"), so the workers
# run unchanged; the AMD choice only says which environment starts them (rtts_tts.ENV_CHOICE,
# CharacterVoice.use_environment). Nothing changes on a PC with an NVIDIA card, nor with the setting off.
AMD_SETUP = {"kokoro-amd": "kokoro", "rvc-amd": "rvc", "chatterbox-amd": "chatterbox", "qwen3-amd": "qwen3"}
SETUP_ENGINES.update({"kokoro-amd": ("Kokoro on the graphics card (DirectML)", "about 60 MB"),   # (measured, s40)
                      "rvc-amd": ("Character voices for AMD", "about 1.8 GB"),
                      "chatterbox-amd": ("Chatterbox for AMD", "about 1.9 GB"),
                      "qwen3-amd": ("Qwen3-TTS for AMD", "about 1.9 GB")})
AMD = {"use": False, "card": None, "rocm": False, "envs": {}, "why": "not checked"}     # apply_amd_choice's result
_NOTICE = []                  # the App's status-bar note for an engine that changes course while it speaks


def runtime_notice(text):
    for fn in _NOTICE:
        try:
            fn(text)
        except Exception:
            pass


def gpu_backend_override():
    """RPTTS_GPU_BACKEND: "auto" (default), "amd" (use the AMD builds whatever the card: tests, a volunteer's card
    that isn't on the list) or "off" (never)."""
    v = (os.environ.get("RPTTS_GPU_BACKEND") or "auto").strip().lower()
    return v if v in ("auto", "amd", "off") else "auto"


def amd_hardware():
    """(card, ROCm) whatever the setting: the AMD card (rptts_gpu.best_amd) and whether AMD's Windows PyTorch has its
    architecture. Not on a PC with an NVIDIA card (its CUDA builds win). RPTTS_GPU_BACKEND=amd: the best card, any
    brand, counted as ROCm-capable (a worker that can't use it says so); "off": (None, False)."""
    mode = gpu_backend_override()
    if mode == "off":
        return None, False
    try:
        card = rptts_gpu.best_amd()
        if mode == "amd":
            card = card or rptts_gpu.best()
            return card, card is not None
    except Exception:
        log_error(traceback.format_exc())
        return None, False
    if card is None or nvidia_present():
        return None, False
    return card, bool(card.rocm)


def amd_relevant():
    """Show the AMD setting and engines: a Radeon card worth using (on AMD's list, or with 3 GB of its own memory: not
    a Ryzen's integrated graphics), an AMD environment installed, or RPTTS_GPU_BACKEND=amd."""
    card, rocm = amd_hardware()
    if card is not None and (rocm or card.vram >= 3 * GIB):
        return True
    return any(amd_env_ready(k) for k in AMD_SETUP)


def amd_env_ready(key):
    """An AMD environment is installed: its python.exe is there and no setup is pending."""
    exe = APP_DIR / rptts_models.ENGINES_BY_KEY[key].venv / "Scripts" / "python.exe"
    return exe.is_file() and not rtts_tts.setup_pending(exe)


def regular_env_ready(engine):
    exe = APP_DIR / (".venv-rvc" if engine == "rvc" else rtts_tts.ENVIRONMENTS[engine]) / "Scripts" / "python.exe"
    return exe.is_file() and not rtts_tts.setup_pending(exe)


def amd_choice(setting=True):
    """Which engines run in their AMD environment: dict(use, card, rocm, envs={engine: environment key}, why).
    Kokoro: DirectML when its environment is installed (else the processor, as always). Qwen3-TTS: its AMD build
    whenever the card is ROCm-capable (its CUDA build can't run on an AMD card; not set up = its Set up offers the
    AMD build). Chatterbox and the character voices: the AMD build when it is installed, or when the regular one isn't
    either (the regular one runs on the processor on an AMD PC: kept as it was until the AMD build is installed)."""
    card, rocm = amd_hardware()
    if not setting:
        return dict(use=False, card=card, rocm=False, envs={}, why="setting off")
    if card is None:
        return dict(use=False, card=None, rocm=False, envs={}, why="no AMD card" if not nvidia_present() else
                    "NVIDIA card")
    envs = {}
    if amd_env_ready("kokoro-amd"):
        envs["kokoro"] = "kokoro-amd"
    if rocm:
        envs["qwen3"] = "qwen3-amd"
        for engine in ("chatterbox", "rvc"):
            key = rptts_models.AMD_FOR[engine]
            if amd_env_ready(key) or not regular_env_ready(engine):
                envs[engine] = key
    return dict(use=True, card=card, rocm=rocm, envs=envs, why="" if rocm else "card not on AMD's ROCm list")


def rocm_env():
    """More environment for a ROCm worker: MIOpen (AMD's cuDNN) keeps its tuning database and compiled kernels in
    RPTTS's data folder, so they survive updates and aren't made again on every start."""
    folder = DATA_DIR / "miopen"
    try:
        (folder / "cache").mkdir(parents=True, exist_ok=True)
    except OSError:
        return {}
    return {"MIOPEN_USER_DB_PATH": str(folder), "MIOPEN_CUSTOM_CACHE_DIR": str(folder / "cache")}


def apply_amd_choice(setting=True, character=None):
    """Route the engines as amd_choice says (rtts_tts.ENV_CHOICE, the character voice's environment). Returns whether
    the character voice's environment changed. Workers already running keep theirs until they start again."""
    choice = amd_choice(setting)
    AMD.clear()
    AMD.update(choice)
    rtts_tts.ENV_CHOICE.clear()
    rtts_tts.ENV_CHOICE.update({k: v for k, v in choice["envs"].items() if k in ("chatterbox", "qwen3")})
    rtts_tts.ROCM_ENV.clear()
    if choice["rocm"]:
        rtts_tts.ROCM_ENV.update(rocm_env())
    if character is None:
        return False
    key = choice["envs"].get("rvc", "rvc")
    return character.use_environment(key, rtts_tts.ROCM_ENV if key != "rvc" else None)


def gpu_ready(engine):
    """A model that needs a graphics card (device "cuda") can have one here: an NVIDIA card, or the AMD card through
    the engine's ROCm build."""
    return nvidia_present() or rtts_tts.ENV_CHOICE.get(engine) in rtts_tts.ROCM_ENVIRONMENTS


def setup_key(engine):
    """The setup that installs what runs `engine` here: "chatterbox-amd" for Chatterbox on the AMD card, else
    `engine` itself."""
    if engine == "rvc":
        return AMD.get("envs", {}).get("rvc", "rvc")
    return rtts_tts.ENV_CHOICE.get(engine) or engine


def on_amd(engine):
    """`engine` ("chatterbox", "qwen3", "rvc", "kokoro") runs on the AMD card here."""
    return engine in AMD.get("envs", {})


def engine_backend(entry):
    """Where the AMD choice runs a model now: "directml" / "cpu" for Kokoro, the environment key for a PyTorch voice
    engine, None for the others (App.backend_stale compares it with the loaded engine's `backend`)."""
    if entry.get("kind") == "kokoro":
        return "directml" if on_amd("kokoro") else "cpu"
    if entry.get("kind") == "worker":
        return rtts_tts.ENV_CHOICE.get(entry["engine"]) or entry["engine"]
    return None


def kokoro_gpu():
    """The card Kokoro's DirectML worker should use (rptts_gpu.Adapter: its DXGI index), or None: the processor."""
    return AMD.get("card") if on_amd("kokoro") else None


def amd_model_note(text):
    """A catalog note for a model that runs on the AMD card here: its NVIDIA sentence says so instead (English: the
    AMD support is experimental and its words are new)."""
    return (text.replace("Needs an NVIDIA graphics card.", "Runs on your AMD graphics card (experimental).")
                .replace("Needs an NVIDIA card.", "Runs on your AMD card (experimental).")
                .replace("NVIDIA card needed.", "AMD graphics card: experimental."))


def setup_progress(line):
    """Session 33: a setup script's progress line "@@ <phase>|<done>|<total>|<bytes per second>|<what>" (bytes, -1 = not
    known) -> (message, percent or None) for InstallProgress.update; None if it isn't one."""
    try:
        phase, done, total, speed, what = line[3:].rstrip("\r\n").split("|", 4)
        done, total, speed = int(done), int(total), int(speed)
    except ValueError:
        return None
    size = rptts_models.size_text
    detail, percent = "", None
    if total > 0 and done >= 0:
        done = min(done, total)
        percent = done * 100.0 / total
        detail = tr("%s of %s (%d%%)") % (size(done), size(total), int(percent))
    elif done >= 0:
        detail = tr("%s downloaded so far") % size(done)
    if speed > 0:
        detail += ("  \u00b7  " if detail else "") + "%s/s" % size(speed)
        if total > 0 and 0 <= done < total:
            detail += "  \u00b7  " + tr("about %s left") % duration_text((total - done) / speed)
    return (what + ("\n" + detail if detail else "")), percent


def duration_text(seconds):
    """'12 s' / '4 min' / '1 h 5 min' (rounded up)."""
    s = int(seconds + 0.999)
    if s < 60:
        return "%d s" % max(1, s)
    if s < 3600:
        return "%d min" % ((s + 59) // 60)
    return "%d h %d min" % (s // 3600, (s % 3600 + 59) // 60)


def engine_setup_command(engine):
    """The non-interactive command for one optional component."""
    if engine in AMD_SETUP:            # session 39: the AMD builds (setup_amd.ps1 -Engine <name> -Arch <gfx target>)
        script = APP_DIR / "setup_amd.ps1"
        if not script.is_file():
            return None
        ps = Path(os.environ.get("SystemRoot") or "C:/Windows") / "System32/WindowsPowerShell/v1.0/powershell.exe"
        args = [str(ps) if ps.is_file() else "powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy",
                "Bypass", "-File", str(script), "-Engine", AMD_SETUP[engine]]
        card, _rocm = amd_hardware()
        if card is not None and card.arch:
            args += ["-Arch", card.arch]
        if FROZEN:
            args.append("-Installed")
        return args
    own = "setup_rvc.ps1" if engine == "rvc" else rtts_tts.SETUP_SCRIPTS.get(engine)
    script = APP_DIR / (own or "setup_engines.ps1")
    if engine not in SETUP_ENGINES or not script.is_file():
        return None
    ps = Path(os.environ.get("SystemRoot") or "C:/Windows") / "System32/WindowsPowerShell/v1.0/powershell.exe"
    args = [str(ps) if ps.is_file() else "powershell.exe", "-NoProfile", "-NonInteractive",
            "-ExecutionPolicy", "Bypass", "-File", str(script)] + ([] if own else ["-Engine", engine])
    if FROZEN:
        args.append("-Installed")      # an installed RPTTS: the installer's uv and Python, as the shortcut does
    elif engine == "rvc":
        args.append("-ComponentOnly")
    return args


def setup_worker(engine):
    if engine == "languages":
        return KokoroReaders.make_worker()
    worker = rtts_tts.TTSWorker(APP_DIR, engine, DATA_DIR / "tts-worker.log")
    if engine == "translate":
        worker.script = APP_DIR / "translate_worker" / "worker.py"
    elif engine == "kokoro-amd":
        worker.script = APP_DIR / "ort_worker" / "worker.py"
    return worker


def disk_full(e):
    return isinstance(e, OSError) and (e.errno == errno.ENOSPC or getattr(e, "winerror", None) in (39, 112))


def no_space_problem(label, details):
    return EngineProblem("disk", tr("There isn't enough free disk space for %s.") % label,
                         tr("Free some space on the drive RPTTS is installed on, then pick the model again."), details)


def worker_problem(entry, worker):
    """RPTTS 0.9.1: what stops a PyTorch voice engine before anything is downloaded or started, as an EngineProblem
    (None: nothing known). A model that needs CUDA on a PC without an NVIDIA card is said so first: its setup skips
    it on such a PC, so "isn't set up yet" (beta feedback, Intel Iris Xe) sent people to a setup that can't help."""
    name = entry["name"]
    if entry.get("device") == "cuda" and not gpu_ready(entry["engine"]):
        card, rocm = amd_hardware()
        if card is not None and entry["engine"] in rptts_models.AMD_FOR:      # session 39: an AMD card
            action = ("Turn on Settings > General > Experimental > Use my AMD graphics card to run it on your "
                      "Radeon card." if rocm else
                      "AMD's PyTorch for Windows supports Radeon RX 7000 and RX 9000 cards, and this one isn't on "
                      "its list, so this model can't run here. These voice engines run on the processor: %s."
                      % CPU_ENGINES)
            return EngineProblem("hardware", tr("%s needs a supported graphics card.") % name, action,
                                 tr("Graphics card: %s") % "%s (%s)" % (card.name, card.arch or "?"))
        return EngineProblem(
            "hardware", tr("%s needs an NVIDIA graphics card.") % name,
            tr("This PC doesn't have one, so this model can't run here. These voice engines run on the processor: "
               "%s.") % CPU_ENGINES,
            tr("Graphics card: %s") % (best_gpu()["name"] or tr("No graphics card found")))
    engine = setup_key(entry["engine"])        # session 39: "chatterbox-amd" when the AMD build runs it
    label, size = SETUP_ENGINES.get(engine, (name, ""))
    proc = SETUP_RUNNING.get(engine)
    if proc is not None and proc.poll() is None:
        return EngineProblem("busy", tr("%s is being set up right now.") % label,
                             tr("Wait until installation finishes in RPTTS, then pick the model again."))
    what = worker.missing()
    if what == "environment":
        if engine_setup_command(engine):
            action = tr("Click Set up to install it (%s, a few minutes), or pick a voice engine that is ready, "
                        "like Kokoro.") % size
        else:
            action = tr("Use Start menu > RPTTS > Set up voice engines, or pick a voice engine that is ready, like "
                        "Kokoro.")
        return EngineProblem("setup", tr("%s isn't set up on this PC yet.") % label, action,
                             tr("Its environment isn't there: %s") % worker.python_exe.parent.parent, setup=engine)
    if what == "worker":
        return EngineProblem("install", tr("Some of RPTTS's files are missing."),
                             tr("Run the RPTTS installer again: your settings, voices and models are kept."),
                             tr("Missing: %s") % worker.script)
    return None


def files_problem(entry, details, missing):
    text = tr("Some of %s's model files are missing.") if missing else tr("Some of %s's model files look damaged.")
    return EngineProblem("files", text % entry["name"],
                         tr("Delete the model's folder (see Details), then pick the model again: RPTTS downloads "
                            "it again."),
                         details + "\n\n" + tr("Model folder: %s") % (MODEL_DIR / entry.get("folder", "")))


def worker_error_problem(err, entry):
    """RPTTS 0.9.1: a PyTorch voice engine's load error (rtts_tts.TTSError, with the worker's exception class) as an
    EngineProblem, or None if it is none of the kinds below."""
    name, engine = entry["name"], entry.get("engine", "")
    text = str(err)
    low = text.lower()
    etype = getattr(err, "etype", None) or ""
    details = "%s: %s" % (etype, text) if etype else text
    if etype == "OutOfMemoryError" or "cuda out of memory" in low:
        return EngineProblem(
            "memory", tr("%s ran out of graphics card memory while it was loading.") % name,
            tr("Close programs that use the graphics card, or lower the game's graphics settings, then pick it "
               "again. Smaller models need less; Kokoro, Piper and Pocket TTS need none."), details)
    if etype == "MemoryError" or "defaultcpuallocator" in low or "not enough memory" in low:
        return EngineProblem("memory", tr("%s ran out of memory (RAM) while it was loading.") % name,
                             tr("Close other programs, then pick it again, or pick a smaller model."), details)
    if entry.get("id") == "qwen3-1.7b-int8" and "no kernel image is available" in low:
        return EngineProblem(
            "hardware", tr("This RPTTS build has no INT8 CUDA kernel for this graphics card."),
            tr("Pick Qwen3-TTS 1.7B to keep using your graphics card with standard weights."), details)
    if "pytorch (rocm)" in low:                    # session 39: the AMD build's worker found no card it can use
        return EngineProblem(
            "hardware", tr("%s can't use this PC's AMD graphics card.") % name,
            "Update the AMD Adrenalin driver and restart the PC, then pick it again. If it still fails, turn off "
            "Settings > General > Experimental > Use my AMD graphics card, or pick a voice engine that runs on the "
            "processor: %s." % CPU_ENGINES, details)
    if "nvidia" in low and "cuda" in low:          # tts_worker.worker.pick_device: no card PyTorch can use
        return EngineProblem(
            "hardware", tr("%s can't use this PC's graphics card.") % name,
            tr("It needs an NVIDIA graphics card with a working driver. Update the graphics driver, or pick a voice "
               "engine that runs on the processor: %s.") % CPU_ENGINES, details)
    if etype in ("ModuleNotFoundError", "ImportError") or "dll load failed" in low:
        engine = setup_key(engine) if engine else engine
        label = SETUP_ENGINES.get(engine, (name,))[0]
        return EngineProblem("setup", tr("%s's setup is incomplete or damaged.") % label,
                             tr("Click Set up to repair it (it installs its packages again), then pick the model "
                                "again."), details, setup=engine if engine_setup_command(engine) else None)
    if etype in ("FileNotFoundError", "NotADirectoryError") or "no such file" in low:
        return files_problem(entry, details, missing=True)
    if any(s in low for s in ("safetensor", "headertoolarge", "invalid load key", "unexpected eof", "corrupt",
                              "pytorchstreamreader", "central directory")):
        return files_problem(entry, details, missing=False)
    if "another rptts version" in low or "files are incomplete" in low:
        return EngineProblem("install", tr("RPTTS's files don't match each other."),
                             tr("Run the RPTTS installer again: your settings, voices and models are kept."), details)
    return None


def classify_engine_error(e, entry):
    """RPTTS 0.9.1: any error from loading a voice engine as an EngineProblem (what the failure message says)."""
    if isinstance(e, EngineProblem):
        return e
    name = entry["name"]
    details = "%s: %s" % (e.__class__.__name__, e)
    if disk_full(e):
        return no_space_problem(name, details)
    if isinstance(e, MemoryError):
        return EngineProblem("memory", tr("%s ran out of memory (RAM) while it was loading.") % name,
                             tr("Close other programs, then pick it again, or pick a smaller model."), details)
    if isinstance(e, rtts_tts.TTSError):
        found = worker_error_problem(e, entry)
        if found is not None:
            return found
    low = str(e).lower()
    if "protobuf parsing failed" in low or "invalid_protobuf" in low:      # a damaged ONNX file (Kokoro, Orpheus)
        return files_problem(entry, details, missing=False)
    if "is missing from" in low:                                           # Orpheus: llama-server.exe
        return EngineProblem("install", tr("Some of RPTTS's files are missing."),
                             tr("Run the RPTTS installer again: your settings, voices and models are kept."), details)
    return EngineProblem("start", tr("%s couldn't start.") % name,
                         tr("Pick it again to retry. If it keeps failing, pick another voice engine and report it on "
                            "RPTTS's GitHub page with the error log (see Details)."), details)


def fetch_files(files, label, status, prog, cancelled=None, speed=None, verify_cached=False):
    """RPTTS 0.9.1: ensure_files, with a failed download reported as an EngineProblem: the links only in its details
    (the old message listed every link, also when the download wasn't what failed)."""
    try:
        return ensure_files(files, label, status, prog, cancelled, speed, verify_cached)
    except DownloadCancelled:
        raise
    except Exception as e:
        details = "%s: %s" % (e.__class__.__name__, e)
        if disk_full(e):
            raise no_space_problem(label, details) from e
        todo = [r for r in files if not remote_ready(r, verify_cached)]
        links = "\n".join("%s\n    -> %s" % (r.url, MODEL_DIR / r.name) for r in todo)
        raise EngineProblem(
            "download", tr("Couldn't download %s.") % label,
            tr("Check your connection and click Retry Download. Completed files are kept."),
            details + ("\n\n" + tr("Files still missing (link, then where it goes):") + "\n" + links if links else
                       "")) from e


def pc_status(entry, langs=()):
    """RPTTS 0.9.1: can this model run on this PC? ("ok" | "warn" | "bad", one line). Under the model list only the
    "warn" and "bad" lines show; Info & guides > Voice engines on this PC lists them all. `langs`: the languages it
    will speak (App.kokoro_langs: Kokoro's Japanese and Mandarin need their readers)."""
    kind = entry["kind"]
    if kind == "kokoro" and set(langs) & set(KOKORO_READERS) and KokoroReaders.missing():
        return "warn", tr("Kokoro's Japanese and Mandarin need a one-time setup (%s): Info & guides > Voice engines "
                          "on this PC has its Set up button.") % SETUP_ENGINES["languages"][1]
    if kind == "kokoro" and on_amd("kokoro"):
        return "ok", "Runs on the graphics card through DirectML (experimental); on the processor if that fails."
    if kind in ("espeak", "kokoro", "piper"):
        return "ok", tr("Runs on the processor: works on any PC.")
    if kind == "orpheus":
        if best_gpu()["vram"] >= VRAM_GOOD_GB * GIB:
            return "ok", tr("Runs on the graphics card.")
        return "warn", tr("Large model: it may be slow on this PC's graphics card.")
    if kind != "worker":
        return "ok", ""
    if entry.get("device") == "cuda" and not gpu_ready(entry["engine"]):
        if amd_hardware()[1] and entry["engine"] in rptts_models.AMD_FOR:     # session 39: the setting is off
            return "bad", "Not available with Use my AMD graphics card off (Settings > General > Experimental)."
        return "bad", tr("Not available on this PC: it needs an NVIDIA graphics card.")
    label, size = SETUP_ENGINES.get(setup_key(entry["engine"]), (entry["name"], ""))
    if rtts_tts.TTSWorker(APP_DIR, entry["engine"], DATA_DIR / "tts-worker.log").missing() == "environment":
        return "warn", tr("%s isn't set up on this PC yet (%s): pick it to set it up.") % (label, size)
    if rtts_tts.ENV_CHOICE.get(entry["engine"]) in rtts_tts.ROCM_ENVIRONMENTS:
        return "ok", "Set up. Runs on your AMD graphics card (experimental)."
    if entry.get("device") == "auto" and not nvidia_present():
        return "warn", tr("Without an NVIDIA graphics card it runs on the processor: slow (experimental).")
    if entry.get("device") == "cpu":
        return "ok", tr("Set up. Runs on the processor: works on any PC.")
    return "ok", tr("Set up and ready on this PC.")


def download_file(url, dest, expected_size, expected_sha, progress):
    Path(dest).parent.mkdir(parents=True, exist_ok=True)      # the PyTorch voices keep their files in sub-folders
    part = Path(str(dest) + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with rtts_https.urlopen(req, timeout=30) as resp, open(part, "wb") as out:
            announced = int(resp.headers.get("Content-Length") or 0)
            total = announced or expected_size or 0
            done = 0
            while True:
                chunk = resp.read(1 << 16)
                if not chunk:
                    break
                out.write(chunk)
                done += len(chunk)
                progress(done, total)
        want = expected_size or announced
        if want and part.stat().st_size != want:
            raise IOError(tr("Download was incomplete (%d of %d bytes).") % (part.stat().st_size, want))
        if expected_sha and sha256_of(part) != expected_sha:
            raise IOError(tr("Downloaded file is corrupted (checksum mismatch). Please try again."))
        os.replace(part, dest)
    except BaseException:
        try:
            part.unlink()
        except Exception:
            pass
        raise


def unpack_marker(r):
    """Written into the folder once a .zip download has been fully unpacked there. (The file name only: a .zip
    kept in a sub-folder of models\\, like the translation models', would otherwise point into a folder that
    doesn't exist.)"""
    return MODEL_DIR / r.unpack / (Path(r.name).name + ".ok")


def unpack_zip(r):
    """Extract the downloaded .zip `r` into models\\<r.unpack>, mark it complete, then delete the .zip."""
    import zipfile
    zip_path = MODEL_DIR / r.name
    folder = MODEL_DIR / r.unpack
    folder.parent.mkdir(parents=True, exist_ok=True)
    root = folder.with_name(folder.name + ".unpacking").resolve()
    if root.exists():
        shutil.rmtree(root)
    try:
        with zipfile.ZipFile(zip_path) as z:
            for member in z.infolist():
                target = (root / member.filename).resolve()
                if target != root and root not in target.parents:
                    raise IOError("%s contains an unsafe path: %s" % (r.name, member.filename))
            z.extractall(root)
        (root / unpack_marker(r).name).write_text(r.sha or "", encoding="utf-8")
        if folder.exists():
            shutil.rmtree(folder)
        os.replace(root, folder)
    finally:
        if root.exists():
            shutil.rmtree(root, ignore_errors=True)
    zip_path.unlink()


def remote_ready(r, verify_cached=False):
    """True if this file is already on disk (files only appear under their final name once complete)."""
    if r.unpack:
        try:
            return unpack_marker(r).read_text(encoding="utf-8") == (r.sha or "")
        except (OSError, UnicodeError):
            return False
    path = MODEL_DIR / r.name
    try:
        n = path.stat().st_size
        ready = n == r.size if r.size else n > 0
        return ready and (not verify_cached or not r.sha or sha256_of(path) == r.sha)
    except OSError:
        return False


def files_ready(files):
    return bool(files) and all(remote_ready(r) for r in files)


def ensure_files(files, label, status, prog, cancelled=None, speed=None, verify_cached=False):
    """Download whichever of `files` are missing and report ONE overall percentage for all of them.

    status(text) gets a human message, prog(percent) the 0-100 number, and speed(text) the current
    download speed such as "4.2 MB/s" (and "" when the download is over). Returns the local paths."""
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    paths = [MODEL_DIR / r.name for r in files]
    todo = [r for r in files if not remote_ready(r, verify_cached)]
    if not todo:
        return paths
    grand = max(1, sum(r.size or r.approx for r in todo))
    finished = 0
    last = [0.0]
    samples = []              # (time, bytes received) over the last ~1.5 s, for the MB/s readout
    received = [0]            # bytes actually received for the files that are already finished
    status(tr("Downloading %s ...") % label)
    prog(0)
    for r in todo:
        if cancelled is not None and cancelled():
            raise DownloadCancelled()
        weight = r.size or r.approx
        seen = [0]            # bytes received so far for this file

        def progress(done, total, base=finished, seen=seen):
            if cancelled is not None and cancelled():
                raise DownloadCancelled()
            seen[0] = done
            now = time.time()
            if now - last[0] < 0.2 and not (total and done >= total):
                return
            last[0] = now
            got = min(grand, base + done)
            pct = min(99, int(got * 100 // grand))
            status(tr("Downloading %s: %d%% (%.0f of %.0f MB)") % (label, pct, got / 1e6, grand / 1e6))
            prog(pct)
            if speed is not None:
                have = received[0] + done
                samples.append((now, have))
                while len(samples) > 1 and now - samples[0][0] > 1.5:
                    samples.pop(0)
                t0, b0 = samples[0]
                if len(samples) > 1 and now - t0 >= 0.3:
                    speed("%.1f MB/s" % ((have - b0) / (now - t0) / 1e6))

        # Only serialize writers of the same file. A second app can reuse the completed file.
        key = hashlib.sha256(r.name.encode("utf-8")).hexdigest()
        with rtts_install.model_install_lock(MODEL_DIR / ".download-locks" / key, cancelled or (lambda: False)):
            if cancelled is not None and cancelled():
                raise DownloadCancelled()
            if not remote_ready(r, verify_cached):
                zip_path = MODEL_DIR / r.name
                if not (r.unpack and zip_path.is_file() and zip_path.stat().st_size == r.size
                        and (not r.sha or sha256_of(zip_path) == r.sha)):
                    download_file(r.url, zip_path, r.size, r.sha, progress)
                if r.unpack:
                    status(tr("Unpacking %s ...") % label)
                    unpack_zip(r)
        finished += weight
        received[0] += seen[0]
    prog(100)
    if speed is not None:
        speed("")
    return paths


# --------------------------------------------------------------------------
#  Audio output helpers
# --------------------------------------------------------------------------
def mme_index():
    try:
        for i, api in enumerate(sd.query_hostapis()):
            if "MME" in api["name"]:
                return i
    except Exception:
        pass
    return None


def list_outputs():
    """Return ([(device_index, name), ...], default_device_index_or_None)."""
    mme = mme_index()
    outs = []
    for i, d in enumerate(sd.query_devices()):
        if d["max_output_channels"] > 0 and (mme is None or d["hostapi"] == mme):
            outs.append((i, d["name"]))
    default = None
    try:
        if mme is not None:
            default = sd.query_hostapis(mme)["default_output_device"]
        if default is None or default < 0:
            default = sd.default.device[1]
        if default is None or default < 0:
            default = None
    except Exception:
        default = None
    return outs, default


def find_index(names, needle):
    if not needle:
        return -1
    needle = needle.lower()
    for i, n in enumerate(names):
        if needle in n.lower():
            return i
    return -1


def resample_linear(audio, sr_from, sr_to):
    if sr_from == sr_to:
        return audio
    n_out = int(round(len(audio) * sr_to / sr_from))
    x_old = np.linspace(0.0, 1.0, num=len(audio), endpoint=False)
    x_new = np.linspace(0.0, 1.0, num=n_out, endpoint=False)
    return np.interp(x_new, x_old, audio).astype(np.float32)


# --------------------------------------------------------------------------
#  Updates (checked against this repo's latest GitHub release every time RTTS starts; RPTTS: RPTTS_REPO's releases,
#  only in the installed exe and only while Settings > "Check for updates when RPTTS starts" is on)
# --------------------------------------------------------------------------
def version_key(v):
    """'v1.2.3' / '1.2.3.4' / '1.2.3-b' -> comparable tuple: up to four numbers, then 1 for a plain version or 0 when
    a "-suffix" follows (a pre-release: '0.9.2-b' < '0.9.2'). (v0.9.1's version_tuple read the first three numbers.)"""
    m = re.match(r"\s*[vV]?(\d+(?:\.\d+){0,3})(.*)", v or "")
    if not m:
        return (0, 0, 0, 0, 0)
    nums = [int(n) for n in m.group(1).split(".")] + [0, 0, 0]
    return tuple(nums[:4]) + (0 if m.group(2).startswith("-") else 1,)


def fetch_latest_release():
    """The newest published release: {version, url, asset (name, url, size, sha) or None}. None if there is none."""
    req = urllib.request.Request(LATEST_RELEASE_API, headers={"User-Agent": USER_AGENT,
                                                              "Accept": "application/vnd.github+json"})
    try:
        with rtts_https.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code == 404:                       # no release published yet
            return None
        raise
    if CUSTOM_BUILD and (data.get("prerelease") or data.get("draft")):
        return None       # session 42: never offer a pre-release (the AMD Experimental test build) as an update;
                          # GitHub's /releases/latest already skips them, this only guards against another endpoint
    asset = None
    for a in data.get("assets") or ():
        if CUSTOM_BUILD and TEST_ASSET.search(a.get("name") or ""):
            continue              # a test build's installer (AMD Experimental, session tests) is never an update
        if SETUP_ASSET.fullmatch(a.get("name") or ""):
            digest = a.get("digest") or ""
            sha = digest[7:].lower() if digest.startswith("sha256:") else None
            if CUSTOM_BUILD and not (sha and re.fullmatch(r"[0-9a-f]{64}", sha)):
                break             # RPTTS only runs an installer it can check: without GitHub's SHA-256, show the page
            asset = (a["name"], a["browser_download_url"], int(a.get("size") or 0), sha)
            break
    return {"version": (data.get("tag_name") or "").lstrip("vV"), "url": data.get("html_url") or RELEASES_URL,
            "asset": asset}


# --------------------------------------------------------------------------
#  Anonymous voice stats (only if the user turned them on)
# --------------------------------------------------------------------------
STATS_SESSION = uuid.uuid4().hex      # random per launch, never saved, so launches can't be linked


def send_voice_stat(model_id, voice):
    """Tell PostHog which voice is being used. Only the model and voice are sent; failures are ignored."""
    if CUSTOM_BUILD or not STATS_API_KEY:      # the custom build sends nothing
        return
    body = {
        "api_key": STATS_API_KEY,
        "event": "voice_used",
        "distinct_id": STATS_SESSION,
        "properties": {
            "model": model_id,
            "voice": voice,
            "$process_person_profile": False,   # no person profile: just an anonymous event
            "$geoip_disable": True,             # don't look up a location from the IP address
        },
    }
    req = urllib.request.Request(STATS_HOST + "/i/v0/e/", data=json.dumps(body).encode("utf-8"),
                                 headers={"Content-Type": "application/json", "User-Agent": "RTTS"})
    try:
        urllib.request.urlopen(req, timeout=10).close()
    except Exception:
        pass


# RTTS Custom: sound and emotion tags typed in chat, <laugh> or [laugh]. The PyTorch voices sort them out in their
# worker (tts_worker/engines/base.py: each engine's own tags in its own form, every other tag dropped). Here, for the
# engines RTTS runs itself: Orpheus gets its 8 sound tags as <tag> (either spelling, a few aliases), and every
# engine drops the tag names any engine knows, so none is read out loud. Other bracketed words are left as typed.
# (a length after a colon, [laugh:long], is the PyTorch voices' business: here it is the plain tag)
CHAT_TAG = re.compile(r"<\s*([a-z][a-z _-]{1,20})(?:\s*[:;]\s*[a-z]{1,16})?\s*>"
                      r"|\[\s*([a-z][a-z _-]{1,20})(?:\s*[:;]\s*[a-z]{1,16})?\s*\]", re.I)
ORPHEUS_TAGS = {"laugh", "chuckle", "sigh", "cough", "sniffle", "groan", "yawn", "gasp"}
ORPHEUS_TAG_ALIASES = {"laughing": "laugh", "giggle": "chuckle", "sniff": "sniffle", "sighing": "sigh"}
KNOWN_TAGS = ORPHEUS_TAGS | set(ORPHEUS_TAG_ALIASES) | {
    # Chatterbox Turbo / Nano (its tokenizer's 19 added tokens) and the worker's aliases
    "advertisement", "angry", "chuckle", "clear throat", "cough", "crying", "dramatic", "fear", "gasp", "groan",
    "happy", "laugh", "narration", "sarcastic", "shush", "sigh", "sniff", "surprised", "whispering",
    "whisper", "cry", "clearthroat", "scared", "surprise", "sad",
    # Qwen3-TTS 1.7B's style words (tts_worker/engines/qwen3_engine.py TAG_STYLE)
    "yell", "excited",
    # Qwen3-TTS's experimental improvisation (qwen3_engine.IMPROV): other engines leave them out
    "random", "sing", "jsing", "csing", "jchatter", "cchatter", "hum"}


def chat_tags(text, keep=(), fmt="<%s>", aliases=None):
    """`text` with the tags in `keep` written as fmt % tag and the other known tags removed (unknown bracketed words
    stay as typed). ValueError when nothing speakable is left."""
    aliases = aliases or {}

    def sub(m):
        name = re.sub(r"[_\s-]+", " ", (m.group(1) or m.group(2))).strip().lower()
        name = aliases.get(name, name)
        if name in keep:
            return " %s " % (fmt % name)
        return " " if name in KNOWN_TAGS else m.group(0)
    out = re.sub(r"\s{2,}", " ", CHAT_TAG.sub(sub, text)).strip()
    if not any(c.isalnum() for c in out):
        raise ValueError("nothing speakable")
    return out


def strip_emojis(text):
    """Remove emojis (with their skin tones, joiners and variation selectors), keeping plain symbols like © and °."""
    out = []
    for ch in text:
        cp = ord(ch)
        if (cp >= 0x2000 and unicodedata.category(ch) in ("So", "Sk")) \
                or cp in (0x200D, 0x20E3, 0xFE0E, 0xFE0F) or 0xE0020 <= cp <= 0xE007F:
            continue
        out.append(ch)
    return re.sub(r"\s+", " ", "".join(out)).strip()


# RPTTS 0.9.2 phase 3: roleplay actions ("*adjusts her mask*" left out); session 28: they live in rtts_mute beside the
# user's own speech muting rules
RP_ACTION, strip_actions = rtts_mute.RP_ACTION, rtts_mute.strip_actions


def parse_chat_key(text):
    """Turn what the user typed into ('char', 'x') or ('key', Key.xxx); None if unknown."""
    t = (text or "").strip()
    if not t:
        return None
    if len(t) == 1:
        return ("char", t)
    name = t.lower().replace(" ", "_")
    k = keyboard.Key.__members__.get(name)
    if k is not None and name not in ("shift", "ctrl", "alt", "cmd"):
        return ("key", k)
    return None


# Start / Stop hotkeys work in every program and still reach it, so they can't be keys you type, move or
# edit chat with. Keys Roblox itself uses are allowed, but only after a warning.
HOTKEY_BLOCKED = {
    "shift", "shift_l", "shift_r", "ctrl", "ctrl_l", "ctrl_r", "alt", "alt_l", "alt_r", "alt_gr",
    "cmd", "cmd_l", "cmd_r", "caps_lock",
    "enter", "esc", "space", "backspace", "delete", "left", "right", "up", "down", "home", "end",
}
ROBLOX_KEYS = {
    "tab": "shows the player list",
    "page_up": "moves the camera",
    "page_down": "moves the camera",
    "f9": "opens the Developer Console",
    "f11": "switches full screen on and off",
}
DEFAULT_HOTKEYS = {"start": "f6", "stop": "f7"}

# Where a chat-key character sits on a US keyboard (scan codes), to find that key under a non-Latin layout
US_SCAN_CODES = {"/": 0x35, "\\": 0x2B, ";": 0x27, "'": 0x28, "`": 0x29, "-": 0x0C, "=": 0x0D, "[": 0x1A,
                 "]": 0x1B, ",": 0x33, ".": 0x34}
US_SCAN_CODES.update(zip("qwertyuiop", range(0x10, 0x1A)))
US_SCAN_CODES.update(zip("asdfghjkl", range(0x1E, 0x27)))
US_SCAN_CODES.update(zip("zxcvbnm", range(0x2C, 0x33)))
# Primary language ids of keyboard layouts that don't type Latin letters: Arabic, Bulgarian, Chinese, Greek,
# Hebrew, Japanese, Korean, Russian, Thai, Persian, Ukrainian, Belarusian, Hindi, Bengali, Tamil, Kazakh ...
NON_LATIN_LANGUAGE_IDS = {0x01, 0x02, 0x04, 0x08, 0x0D, 0x11, 0x12, 0x19, 0x1E, 0x29, 0x22, 0x23, 0x39, 0x45,
                          0x46, 0x47, 0x49, 0x4A, 0x4B, 0x4E, 0x3F, 0x28, 0x2F, 0x40, 0x44, 0x50}


def hotkey_name(key):
    """The settings name of a Start / Stop key (e.g. "f6"), or None if the key can't be one."""
    if isinstance(key, keyboard.Key) and key.name not in HOTKEY_BLOCKED:
        return key.name
    return None


def key_display(key):
    """How a key is written in the window: "F6", "Page Up", or the character it types."""
    name = getattr(key, "name", None)
    if not name:
        ch = getattr(key, "char", None)
        return ch.upper() if ch and ch.strip() else tr("That key")
    if re.fullmatch(r"f\d+", name):
        return name.upper()
    return name.replace("_", " ").title()


# --------------------------------------------------------------------------
#  Voice engines (one class per kind of model in the catalog)
# --------------------------------------------------------------------------
SYNTH_LOCK = threading.Lock()   # espeak-ng keeps global state, so only one thing may synthesize at a time


class CorruptModel(Exception):
    """A downloaded model file could not be read (so it should be downloaded again)."""


def setup_espeak():
    """Point phonemizer at the espeak-ng that ships with espeakng_loader (what kokoro-onnx does too)."""
    import espeakng_loader
    from phonemizer.backend.espeak.wrapper import EspeakWrapper
    EspeakWrapper.set_data_path(espeakng_loader.get_data_path())
    EspeakWrapper.set_library(espeakng_loader.get_library_path())


class Engine:
    """A loaded voice engine. synth() returns (mono float32 audio, sample rate)."""

    def voice_list(self):
        return []

    def synth(self, text, voice, speed):
        raise NotImplementedError

    def speak(self, text, voice, speed):
        with SYNTH_LOCK:
            return self.synth(text, voice, speed)

    def close(self):
        """Free what the engine holds once another model replaces it (most engines hold nothing extra)."""

    @property
    def voice_ids(self):
        return [v for v, _label in self.voice_list()]

    @property
    def default_voice(self):
        ids = self.voice_ids
        return ids[0] if ids else ""


# RPTTS 0.9.1: in a Japanese or Mandarin message for Kokoro, runs of Latin letters (with the spaces, punctuation and
# numbers between their words) are read by eSpeak's English, as Kokoro reads English; the rest by KokoroReaders
_LATIN_WORD = r"[A-Za-zÀ-ɏ][A-Za-zÀ-ɏ0-9'’-]*"
_LATIN_GAP = r"[\s,.!?;:\"()-]+"
LATIN_RUN = re.compile(r"%s(?:%s(?:\d[\d.,]*%s)*%s)*[.!?,;:]*" % (_LATIN_WORD, _LATIN_GAP, _LATIN_GAP, _LATIN_WORD))
WIDE_FORMS = re.compile(r"[０-９Ａ-Ｚａ-ｚ･-ﾟ]+")


class KokoroReaders:
    """RPTTS 0.9.1: reads Japanese and Mandarin for Kokoro. Its voices for them were made with misaki's readings (the
    reader of Kokoro's own pipeline), which need Python packages RPTTS doesn't bundle: they run in a worker of their
    own, g2p_worker/worker.py in .venv-languages (an optional setup: setup_languages.ps1). Japanese: misaki's cutlet
    reader (MeCab, UniDic-lite); Mandarin: misaki's ZHG2P without a version (jieba, pypinyin), the modes Kokoro v1.0's
    voices were made with. Started in the background when such a voice (or Voice > Into) is picked, else by the first
    such message; ended with the engine. Measured: starts in 0.15 s, dictionaries 0.1 s (Japanese) and 0.8 s
    (Mandarin), about 140 MB of memory with both, 1-2 ms a message; on the processor at below-normal priority."""
    LOG = "reader-worker.log"

    def __init__(self):
        self.worker = None
        self.lock = threading.Lock()      # starts and requests (never taken on the window thread)
        self.loaded = set()               # languages whose dictionaries the worker has open
        self.closed = False
        self.preparing = False

    @staticmethod
    def make_worker():
        w = rtts_tts.TTSWorker(APP_DIR, "languages", DATA_DIR / KokoroReaders.LOG, job_fn=end_with_rtts)
        w.script = APP_DIR / "g2p_worker" / "worker.py"
        return w

    @classmethod
    def missing(cls):
        """What this PC lacks to read Japanese and Mandarin: "environment" (not set up), "worker" (RPTTS's own files
        are incomplete) or None. Only looks for files: fine on the window thread."""
        return cls.make_worker().missing()

    @classmethod
    def problem(cls):
        """Why Kokoro can't read Japanese or Mandarin here, as an EngineProblem (its Set up button runs
        setup_languages.ps1), or None."""
        proc = SETUP_RUNNING.get("languages")
        if proc is not None and proc.poll() is None:
            return EngineProblem("busy", tr("Kokoro's Japanese and Mandarin are being set up right now."),
                                 tr("Wait until installation finishes in RPTTS, then speak again."))
        w = cls.make_worker()
        what = w.missing()
        if what == "environment":
            if engine_setup_command("languages"):
                action = tr("Click Set up to install their reader (%s, a few minutes). Kokoro's other languages "
                            "work without it.") % SETUP_ENGINES["languages"][1]
            else:
                action = tr("Use Start menu > RPTTS > Set up Japanese and Mandarin for Kokoro. Kokoro's other "
                            "languages work without it.")
            return EngineProblem("setup", tr("Kokoro's Japanese and Mandarin need a one-time setup on this PC."),
                                 action, tr("Its environment isn't there: %s") % w.python_exe.parent.parent,
                                 setup="languages")
        if what == "worker":
            return EngineProblem("install", tr("Some of RPTTS's files are missing."),
                                 tr("Run the RPTTS installer again: your settings, voices and models are kept."),
                                 tr("Missing: %s") % w.script)
        return None

    def _ensure(self, langs):
        """(holding self.lock) The worker, running, with the dictionaries of `langs` open."""
        if self.closed:
            raise RuntimeError("Kokoro was closed")
        w = self.worker
        if w is None or not w.alive():
            problem = self.problem()
            if problem:
                raise problem
            w = self.make_worker()
            t = time.perf_counter()
            w.start()
            w.set_priority("below")
            self.worker, self.loaded = w, set()
            rtts_diag.event("kokoro_readers_start", ms=round((time.perf_counter() - t) * 1000))
            if self.closed:                         # (the engine was closed while it started)
                self.worker = None
                w.stop(why="Kokoro was closed")
                raise RuntimeError("Kokoro was closed")
        todo = sorted(set(langs) - self.loaded)
        if todo:
            reply = w.request({"cmd": "prepare", "langs": todo}, timeout=60)[0]
            self.loaded.update(reply.get("loaded") or todo)
            rtts_diag.event("kokoro_readers_prepare", langs=todo, ms=reply.get("ms"), mb=reply.get("private_mb"))
        return w

    def phonemes(self, lang, texts):
        """misaki's reading of each of `texts` in `lang` ("ja" / "zh"). A worker that ended since the last message
        is started again (once)."""
        with self.lock:
            for attempt in (0, 1):
                w = self._ensure([lang])
                try:
                    reply = w.request({"cmd": "g2p", "lang": lang, "texts": list(texts)}, timeout=20)[0]
                    return [str(p) for p in reply.get("phonemes") or []]
                except rtts_tts.TTSError:
                    if attempt or w.alive():
                        raise
                    log_error("Kokoro's reader worker ended; starting it again")

    def prepare_soon(self, langs):
        """Start the worker and open the dictionaries of `langs` in the background, so the first message doesn't
        wait for them (about 1 s). Never waits (called on the window thread)."""
        langs = set(langs) & set(KOKORO_READERS)
        if not langs or self.closed or self.preparing or self.missing():
            return
        w = self.worker
        if w is not None and w.alive() and langs <= self.loaded:
            return
        self.preparing = True

        def run():
            try:
                with self.lock:
                    self._ensure(langs)
            except Exception:
                log_error(traceback.format_exc())
            finally:
                self.preparing = False

        threading.Thread(target=run, daemon=True, name="kokoro-readers").start()

    def close(self):
        """End the worker (the engine is replaced, or RPTTS closes). Never waits: RPTTS's window thread calls it when
        RPTTS closes (the worker's job object ends it with RPTTS in any case)."""
        self.closed = True
        w, self.worker = self.worker, None
        if w is not None:
            threading.Thread(target=w.stop, kwargs={"why": "Kokoro was closed"}, daemon=True).start()


class KokoroEngine(Engine):
    def __init__(self, model_path, voices_path, gpu=None, status=None):
        from kokoro_onnx import Kokoro
        self.paths = (str(model_path), str(voices_path))
        # session 39: gpu = the card to run the model on through DirectML (kokoro_gpu(); rptts_dml.DmlSession in its
        # own worker). `backend` is what was asked for (App.backend_stale), `dml` the session while it works.
        self.backend = "directml" if gpu is not None else "cpu"
        self.dml = self.worker = None
        self.gpu_note = ""            # why it runs on the processor although the card was asked for (status bar)
        self.k = None
        if gpu is not None:
            if status is not None:
                status("Loading Kokoro on the graphics card (DirectML) ...")
            try:
                sess = rptts_dml.DmlSession(APP_DIR, model_path, DATA_DIR / "tts-worker.log", job_fn=end_with_rtts,
                                            device_id=gpu.index)
                try:
                    self.k = Kokoro.from_session(sess, str(voices_path))
                except BaseException:
                    sess.close()
                    raise
                self.dml, self.worker = sess, sess.worker
            except Exception as e:
                log_error(traceback.format_exc())
                rtts_diag.event("kokoro_gpu_failed", error=error_text(e), at="load")
                self.gpu_note = "Kokoro couldn't use the graphics card, so it runs on the processor (see the error log)."
        if self.k is None:
            self.k = Kokoro(*self.paths)
        self.ids = set(self.k.get_voices())
        self.readers = KokoroReaders()      # RPTTS 0.9.1: Japanese and Mandarin (its worker starts when needed)
        try:  # warm-up so the first real message isn't slow
            self.speak("Ready.", DEFAULT_VOICE if DEFAULT_VOICE in self.ids else sorted(self.ids)[0], 1.0)
        except Exception:
            log_error(traceback.format_exc())

    def voice_list(self):
        got = [(v, voice_label(v)) for v in VOICE_ORDER if v in self.ids]
        return got or [(DEFAULT_VOICE, voice_label(DEFAULT_VOICE))]

    def close(self):
        self.readers.close()
        dml, self.dml, self.worker = self.dml, None, None
        if dml is not None:
            dml.close()

    def set_priority(self, level):
        """The DirectML worker's priority follows the speed preset, like the other helpers' (set by pid, no wait)."""
        dml = self.dml
        if dml is not None and dml.alive():
            dml.worker.set_priority(level)

    def create(self, *args, **kwargs):
        """kokoro-onnx's create(); a failed DirectML run (rptts_dml.DmlFailed: the worker stopped, a driver error)
        sends Kokoro back to the processor for the rest of this load, and the message is made there."""
        try:
            return self.k.create(*args, **kwargs)
        except rptts_dml.DmlFailed as e:
            if self.dml is None:
                raise
            self.to_processor(e)
            return self.k.create(*args, **kwargs)

    def to_processor(self, err):
        from kokoro_onnx import Kokoro
        log_error("Kokoro on the graphics card failed, so it runs on the processor now: %s" % err)
        rtts_diag.event("kokoro_gpu_failed", error=error_text(err), at="speech")
        dml, self.dml, self.worker = self.dml, None, None
        try:
            dml.close()
        except Exception:
            pass
        self.k = Kokoro(*self.paths)
        self.ids = set(self.k.get_voices())
        runtime_notice("Kokoro's graphics card helper stopped, so Kokoro runs on the processor now.")

    def read(self, text, lang):
        """RPTTS 0.9.1: Kokoro's phonemes for a Japanese or Mandarin message: its runs of Latin letters by eSpeak's
        English (LATIN_RUN), the rest by KokoroReaders. A message without Japanese or Chinese text (English typed
        for a Japanese voice) never needs the readers."""
        # full-width letters and digits, half-width kana: one form each (not the punctuation: misaki reads "，" as
        # ", " and a plain "," as "," with no pause after it)
        text = WIDE_FORMS.sub(lambda m: unicodedata.normalize("NFKC", m.group(0)), text)
        parts, pos = [], 0
        for m in LATIN_RUN.finditer(text):
            if m.start() > pos:
                parts.append((False, text[pos:m.start()]))
            parts.append((True, m.group(0)))
            pos = m.end()
        if pos < len(text):
            parts.append((False, text[pos:]))
        other = [t for latin, t in parts if not latin and t.strip()]
        readings = iter(self.readers.phonemes(lang, other) if other else ())
        out = []
        for latin, t in parts:
            if latin:
                out.append(self.k.tokenizer.phonemize(t, "en-us"))
            elif t.strip():
                out.append(next(readings, ""))
        joined = re.sub(r"\s+([,.!?;:”)])", r"\1", " ".join(p.strip() for p in out if p.strip()))
        vocab = self.k.tokenizer.vocab
        return "".join(c for c in joined if c in vocab)

    def synth(self, text, voice, speed):
        text = chat_tags(text)                  # no sound tags in Kokoro: drop them instead of reading them out
        if voice not in self.ids:
            voice = DEFAULT_VOICE
        # RPTTS 0.9.1: a message translated into another of Kokoro's languages (finish_translation sets speech_lang)
        speech = getattr(self, "speech_lang", None)
        if (speech or KOKORO_LANGUAGES.get(voice[:1], "en")) in KOKORO_READERS:      # Japanese, Mandarin
            phonemes = self.read(text, speech or KOKORO_LANGUAGES[voice[:1]])
            audio, rate = self.create(phonemes, voice=voice, speed=speed, is_phonemes=True)
        else:
            lang = KOKORO_SPEECH.get(speech or "") or voice_lang(voice)
            audio, rate = self.create(text, voice=voice, speed=speed, lang=lang)
        if voice in KOKORO_GAIN:
            audio = np.asarray(audio, dtype=np.float32) * KOKORO_GAIN[voice]
        return audio, rate


class EspeakRaw:
    """Tiny ctypes wrapper that turns text into audio with espeak-ng (the DLL bundled for phonemizer)."""
    _CB = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.POINTER(ctypes.c_short), ctypes.c_int, ctypes.c_void_p)

    def __init__(self, lib_path, data_path):
        # Like phonemizer, use a private copy of the library: espeak-ng keeps global state, and a copy
        # can't disturb the instances phonemizer / kokoro / piper are using.
        self.tmp = tempfile.mkdtemp(prefix="rtts-espeak-")
        atexit.register(shutil.rmtree, self.tmp, True)
        copy = os.path.join(self.tmp, os.path.basename(lib_path))
        shutil.copy(lib_path, copy)
        self.lib = lib = ctypes.cdll.LoadLibrary(copy)
        lib.espeak_Initialize.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_char_p, ctypes.c_int]
        lib.espeak_Initialize.restype = ctypes.c_int
        lib.espeak_SetSynthCallback.argtypes = [self._CB]
        lib.espeak_SetSynthCallback.restype = None
        lib.espeak_SetVoiceByName.argtypes = [ctypes.c_char_p]
        lib.espeak_SetVoiceByName.restype = ctypes.c_int
        lib.espeak_SetParameter.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_int]
        lib.espeak_SetParameter.restype = ctypes.c_int
        lib.espeak_Synth.argtypes = [ctypes.c_char_p, ctypes.c_size_t, ctypes.c_uint, ctypes.c_int,
                                     ctypes.c_uint, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p]
        lib.espeak_Synth.restype = ctypes.c_int
        lib.espeak_Synchronize.argtypes = []
        lib.espeak_Synchronize.restype = ctypes.c_int
        rate = lib.espeak_Initialize(0x02, 0, data_path.encode("utf-8"), 0)   # 0x02 = AUDIO_OUTPUT_SYNCHRONOUS
        if rate <= 0:
            raise RuntimeError("espeak-ng could not start (code %d)" % rate)
        self.rate = rate
        self.chunks = []
        self._cb = self._CB(self._on_audio)      # keep a reference so it isn't garbage collected
        lib.espeak_SetSynthCallback(self._cb)

    def _on_audio(self, wav, count, _events):
        if wav and count > 0:
            self.chunks.append(np.frombuffer(ctypes.string_at(wav, count * 2), dtype=np.int16))
        return 0                                  # 0 = keep going

    def synth(self, text, voice, wpm):
        self.chunks = []
        if self.lib.espeak_SetVoiceByName(voice.encode("utf-8")) != 0:
            raise RuntimeError("eSpeak doesn't know the voice %r" % voice)
        self.lib.espeak_SetParameter(1, int(wpm), 0)                    # 1 = espeakRATE (words per minute)
        data = text.encode("utf-8")
        err = self.lib.espeak_Synth(data, len(data) + 1, 0, 1, 0, 1, None, None)  # 1 = character positions / UTF-8
        if err != 0:
            raise RuntimeError("eSpeak couldn't speak that (error %d)" % err)
        self.lib.espeak_Synchronize()
        if not self.chunks:
            raise ValueError("eSpeak produced no audio")
        pcm = np.concatenate(self.chunks).astype(np.float32) / 32768.0
        self.chunks = []
        return pcm, self.rate


_ESPEAK_RAW = []


def espeak_raw():
    if not _ESPEAK_RAW:
        import espeakng_loader
        _ESPEAK_RAW.append(EspeakRaw(espeakng_loader.get_library_path(), espeakng_loader.get_data_path()))
    return _ESPEAK_RAW[0]


class ESpeakEngine(Engine):
    def __init__(self):
        self.raw = espeak_raw()

    def voice_list(self):
        return [(v[0], v[1]) for v in ESPEAK_VOICES]

    def synth(self, text, voice, speed):
        text = chat_tags(text)
        if voice not in {v[0] for v in ESPEAK_VOICES}:
            voice = ESPEAK_VOICES[0][0]
        pcm, rate = self.raw.synth(text, voice, min(450, max(80, int(175 * speed))))
        peak = float(np.max(np.abs(pcm))) if pcm.size else 0.0
        if peak > 0:
            pcm = pcm * (0.8 / peak)              # eSpeak is quiet; bring it level with the neural voices
        return pcm, rate


class PiperEngine(Engine):
    """Runs one Piper voice (.onnx + .onnx.json) with onnxruntime; text -> espeak phonemes -> ids -> audio."""

    def __init__(self, voice_id, label, model_path, config_path):
        import onnxruntime as ort
        self.vid, self.label = voice_id, label
        try:
            with open(config_path, "r", encoding="utf-8") as f:
                cfg = json.load(f)
            self.rate = int(cfg["audio"]["sample_rate"])
            self.id_map = cfg["phoneme_id_map"]
            inf = cfg.get("inference") or {}
            self.noise = float(inf.get("noise_scale", 0.667))
            self.length = float(inf.get("length_scale", 1.0))
            self.noise_w = float(inf.get("noise_w", 0.8))
            self.espeak_voice = (cfg.get("espeak") or {}).get("voice") or "en-us"
            if (cfg.get("phoneme_type") or "espeak") != "espeak":
                raise ValueError("unsupported phoneme type %r" % cfg.get("phoneme_type"))
            opts = ort.SessionOptions()
            opts.log_severity_level = 3
            self.sess = ort.InferenceSession(str(model_path), sess_options=opts,
                                             providers=["CPUExecutionProvider"])
        except Exception as e:
            raise CorruptModel(str(e)) from e
        self.has_sid = "sid" in {i.name for i in self.sess.get_inputs()}
        setup_espeak()
        from phonemizer.backend import EspeakBackend
        self.backend = None
        fallback = "en-gb" if self.espeak_voice.startswith("en-gb") else "en-us"
        for lang in (self.espeak_voice, fallback):
            try:
                self.backend = EspeakBackend(lang, preserve_punctuation=True, with_stress=True,
                                             language_switch="remove-flags")
                break
            except Exception:
                log_error(traceback.format_exc())
        if self.backend is None:
            raise RuntimeError("Piper couldn't start its phonemizer (espeak-ng).")
        try:  # warm-up so the first real message isn't slow
            self.speak("Ready.", voice_id, 1.0)
        except Exception:
            log_error(traceback.format_exc())

    def voice_list(self):
        return [(self.vid, self.label)]

    def _ids(self, sentence):
        """Phoneme ids for one sentence, or None if there is nothing to say."""
        raw = self.backend.phonemize([sentence], strip=False)[0]
        phonemes = unicodedata.normalize("NFD", raw).strip()
        m = self.id_map
        ids = list(m["^"])
        spoken = 0
        for p in phonemes:
            if p in m:
                ids.extend(m[p])
                ids.extend(m["_"])
                if p.isalpha():
                    spoken += 1
        ids.extend(m["$"])
        return ids if spoken else None

    def _run(self, ids, speed):
        x = np.asarray([ids], dtype=np.int64)
        feed = {"input": x,
                "input_lengths": np.asarray([x.shape[1]], dtype=np.int64),
                "scales": np.asarray([self.noise, self.length / max(0.25, speed), self.noise_w],
                                     dtype=np.float32)}
        if self.has_sid:
            feed["sid"] = np.asarray([0], dtype=np.int64)
        a = np.asarray(self.sess.run(None, feed)[0], dtype=np.float32).reshape(-1)
        peak = float(np.max(np.abs(a))) if a.size else 0.0
        return a * (0.95 / max(0.01, peak)) if peak > 0 else a

    def synth(self, text, voice, speed):
        text = chat_tags(text)
        gap = np.zeros(int(self.rate * 0.12), dtype=np.float32)
        parts = []
        for sentence in re.split(r"(?<=[.!?])\s+", text.strip()):
            if not sentence.strip():
                continue
            ids = self._ids(sentence)
            if ids is None:
                continue
            if parts:
                parts.append(gap)
            parts.append(self._run(ids, speed))
        if not parts:
            raise ValueError("nothing speakable")
        return np.concatenate(parts), self.rate


def free_port():
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def end_with_rtts(proc):
    """Put a child process in a Windows job object that ends it when RTTS ends, even if RTTS crashes.

    Returns the job handle (keep it open for as long as the child should live), or None."""
    if not IS_WIN:
        return None
    try:
        k = _kernel32

        class BASIC(ctypes.Structure):
            _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                        ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                        ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                        ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                        ("SchedulingClass", wintypes.DWORD)]

        class EXTENDED(ctypes.Structure):
            _fields_ = [("BasicLimitInformation", BASIC), ("IoInfo", ctypes.c_ulonglong * 6),
                        ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                        ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]

        k.CreateJobObjectW.argtypes = (ctypes.c_void_p, wintypes.LPCWSTR)
        k.CreateJobObjectW.restype = wintypes.HANDLE
        k.SetInformationJobObject.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD)
        k.SetInformationJobObject.restype = wintypes.BOOL
        k.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
        k.AssignProcessToJobObject.restype = wintypes.BOOL
        job = k.CreateJobObjectW(None, None)
        if not job:
            return None
        info = EXTENDED()
        info.BasicLimitInformation.LimitFlags = 0x2000          # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if (k.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info))   # 9 = extended limits
                and k.AssignProcessToJobObject(job, int(proc._handle))):
            return job
        k.CloseHandle(job)
    except Exception:
        log_error(traceback.format_exc())
    return None


class OrpheusEngine(Engine):
    """Orpheus 3B, a Llama-based speech model. llama.cpp's llama-server (a separate program that RTTS starts and
    stops) writes it as sound codes, and the SNAC decoder turns those into 24 kHz audio.

    It streams: stream() hands out the first bit of sound about half a second after it starts, and the rest while
    Orpheus is still writing it, so long messages don't keep everyone waiting."""
    RATE = 24000
    FRAME = 2048                      # samples of audio per frame (7 sound codes)
    START_HUMAN, BOS, EOT, END_HUMAN, START_AI, START_SPEECH = 128259, 128000, 128009, 128260, 128261, 128257
    END_SPEECH_ID = 128258
    END_SPEECH = "<custom_token_2>"   # token 128258, written out like this in the server's text
    AUDIO_BASE = 128266               # <custom_token_10>, the first sound code; 7 codes (one per slot) make a frame
    # Streamed decoding: 4 new frames at a time, with 4 frames before and 2 after as context. Measured: the result
    # differs from decoding the whole message at once no more than two whole decodes differ (SNAC adds a little noise).
    BLOCK, BEFORE, AFTER = 4, 4, 2
    # Sampling as Orpheus was tuned for, with top_k first: picking from 50 instead of all 156,000 tokens is what makes
    # it faster than real time on an RTX 4060 Ti (~100 tokens/s, and it needs ~86).
    SAMPLING = {"temperature": 0.6, "top_p": 0.8, "top_k": 50, "repeat_penalty": 1.1, "repeat_last_n": 64,
                "samplers": ["penalties", "top_k", "top_p", "temperature"]}
    LOG = DATA_DIR / "orpheus-server.log"
    streams = True

    def __init__(self, model_path, decoder_path, server_dir, status, cancelled):
        import onnxruntime as ort
        self.proc = None
        self.job = None
        self.closed = False
        self.ratio = 1.0              # seconds of speech made per second while streaming (updated every message)
        self.live = None              # ... of the message being made now (live_ratio)
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))   # localhost: never via a proxy
        try:
            opts = ort.SessionOptions()
            opts.log_severity_level = 3
            opts.intra_op_num_threads = min(4, os.cpu_count() or 4)   # more threads is slower on P-core/E-core CPUs
            # idle threads sleep between decodes instead of spinning: half the processor time (and 10% faster here),
            # which a game running alongside needs
            opts.add_session_config_entry("session.intra_op.allow_spinning", "0")
            self.decoder = ort.InferenceSession(str(decoder_path), sess_options=opts,
                                                providers=["CPUExecutionProvider"])
        except Exception as e:
            raise CorruptModel(str(e)) from e
        self.exe = next(iter(sorted(Path(server_dir).rglob("llama-server.exe"))), None)
        if self.exe is None:
            raise RuntimeError(tr("llama-server.exe is missing from %s.") % server_dir)
        self.model_path = model_path
        # -bs: sample on the graphics card. Measured: the same tokens as sampling on the processor (same seed),
        # about 8% faster. It is marked experimental in llama.cpp, so without it if the server can't start.
        self.extra = ["-bs"]
        self.priority = "normal"
        self.busy = 0                 # messages being generated right now (prewarm waits)
        self.busy_lock = threading.Lock()
        atexit.register(self.close)
        status(tr("Starting Orpheus on your graphics card ..."))
        try:
            try:
                self._start(cancelled)
            except DownloadCancelled:
                raise
            except Exception:
                log_error(traceback.format_exc())
                try:
                    self.extra = []
                    self._start(cancelled, retry=True)
                except DownloadCancelled:
                    raise
                except Exception:
                    log_error(traceback.format_exc())
                    status(tr("Orpheus couldn't use your graphics card, starting it on your processor (much slower) ..."))
                    self.extra = ["-ngl", "0"]
                    self._start(cancelled, retry=True)
        except BaseException:
            self.close()                  # never leave a half-started llama-server behind
            raise
        status(tr("Warming up Orpheus ..."))
        try:  # warm-up so the first real message isn't slow (and to measure how fast this PC runs it)
            self.speak("Hello there, this is a quick test.", ORPHEUS_VOICES[0][0], 1.0)
        except Exception:
            log_error(traceback.format_exc())

    def _start(self, cancelled, retry=False):
        """Start llama-server and wait until the model is loaded. With no -ngl it fits as much as it can on the GPU."""
        self._stop()
        self.url = "http://127.0.0.1:%d" % free_port()
        args = [str(self.exe), "-m", str(self.model_path), "--host", "127.0.0.1", "--port", self.url.rsplit(":", 1)[1],
                "-c", "4096", "-np", "1", "--no-webui"] + self.extra
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        with open(self.LOG, "a" if retry else "w", encoding="utf-8", errors="replace") as log:   # keep earlier tries
            self.proc = subprocess.Popen(args, cwd=str(self.exe.parent), stdin=subprocess.DEVNULL, stdout=log,
                                         stderr=subprocess.STDOUT, creationflags=0x08000000)   # CREATE_NO_WINDOW
        self.job = end_with_rtts(self.proc)
        set_priority(self.proc, self.priority)
        deadline = time.time() + 300
        while True:
            if cancelled():
                self.close()
                raise DownloadCancelled()
            if self.proc.poll() is not None:
                raise RuntimeError(tr("Orpheus stopped while it was loading (code %s). Details are in %s")
                                   % (self.proc.returncode, self.LOG))
            try:
                # a short timeout: on Windows a connection to a port nobody listens on yet can hang until it runs out
                with self.opener.open(self.url + "/health", timeout=0.5) as r:
                    if r.status == 200:
                        return
            except (urllib.error.URLError, OSError):     # not listening yet, or 503 while the model loads
                pass
            if time.time() > deadline:
                raise RuntimeError(tr("Orpheus took too long to start. Details are in %s") % self.LOG)
            time.sleep(0.1)

    def _ensure_running(self):
        """Start llama-server again if it stopped on its own (it is a separate program, so it can crash)."""
        if self.proc is None or self.proc.poll() is not None:
            log_error("Orpheus's llama-server had stopped (code %s); starting it again."
                      % (self.proc.returncode if self.proc else "-"))
            self._start(lambda: self.closed)

    def _failed(self, e):
        if self.closed:
            return RuntimeError(tr("Orpheus was switched off."))
        if self.proc is None or self.proc.poll() is not None:
            return RuntimeError(tr("Orpheus stopped working. It will start again with the next message."))
        return RuntimeError(tr("Couldn't get speech from Orpheus: %s") % e)

    def _open(self, path, body, timeout):
        req = urllib.request.Request(self.url + path, data=json.dumps(body).encode("utf-8"),
                                     headers={"Content-Type": "application/json"})
        try:
            return self.opener.open(req, timeout=timeout)
        except (urllib.error.URLError, OSError) as e:
            raise self._failed(e)

    def _post(self, path, body, timeout=60):
        with self._open(path, body, timeout) as r:
            try:
                return json.loads(r.read().decode("utf-8"))
            except (OSError, ValueError) as e:
                raise self._failed(e)

    def voice_list(self):
        return list(ORPHEUS_VOICES)

    def synth(self, text, voice, speed):
        return np.concatenate(list(self.stream(text, voice, speed))), self.RATE

    def set_priority(self, level):
        self.priority = level
        set_priority(self.proc, level)

    def live_ratio(self):
        """Seconds of speech per second Orpheus is making the current message at right now (over its last couple of
        seconds), or None until it is measurable."""
        times = list(self.live or ())
        if len(times) < 6 or times[-1] <= times[0]:
            return None
        return (len(times) - 1) * self.FRAME / float(self.RATE) / (times[-1] - times[0])

    def prewarm(self):
        """Wake the graphics card before a message is sent: after a few idle seconds the first sound codes would
        otherwise take about 0.3 s longer. Asks for one token after the start every prompt shares."""
        if self.closed or self.busy or self.proc is None or self.proc.poll() is not None:
            return
        try:
            self._post("/completion", {"prompt": [self.START_HUMAN, self.BOS], "n_predict": 1, "cache_prompt": True,
                                       "samplers": ["temperature"]}, timeout=10)
        except Exception:
            pass                       # only a speed-up: a real message reports problems

    def stream(self, text, voice, speed, cancelled=lambda: False):
        """Yield the speech as pieces of float32 audio (24 kHz) while Orpheus is still writing it."""
        frames, done = [], 0
        for frame in self.stream_frames(text, voice, cancelled):
            frames.append(frame)
            while len(frames) - done >= self.BLOCK + self.AFTER:
                yield self._span(frames, done, done + self.BLOCK)
                done += self.BLOCK
        if cancelled():
            return
        if done < len(frames):
            yield self._span(frames, done, len(frames))

    def stream_frames(self, text, voice, cancelled=lambda: False):
        """Yield Orpheus's sound codes, one frame (7 codes, 2048 samples of audio) at a time, as it writes them."""
        text = chat_tags(text, ORPHEUS_TAGS, "<%s>", ORPHEUS_TAG_ALIASES)   # its own sound tags, as <tag>
        with self.busy_lock:
            self.busy += 1
        try:
            yield from self._stream_frames(text, voice, cancelled)
        finally:
            with self.busy_lock:
                self.busy -= 1

    def _stream_frames(self, text, voice, cancelled):
        if self.closed:
            raise RuntimeError(tr("Orpheus was switched off."))
        self._ensure_running()
        if voice not in dict(ORPHEUS_VOICES):
            voice = ORPHEUS_VOICES[0][0]
        # parse_special=False: typed text that looks like a control token (e.g. "<|eot_id|>") stays plain text
        words = self._post("/tokenize", {"content": "%s: %s" % (voice, text), "add_special": False,
                                         "parse_special": False})["tokens"]
        prompt = [self.START_HUMAN, self.BOS] + words + [self.EOT, self.END_HUMAN, self.START_AI, self.START_SPEECH]
        body = dict(self.SAMPLING, prompt=prompt, n_predict=min(2400, 400 + 10 * len(text)), stop=[self.END_SPEECH],
                    stream=True, return_tokens=True, cache_prompt=True)
        frames, frame, sent = [], [], 0
        first = last = None                       # when the first / latest frame arrived
        first_n = 0
        self.live = deque(maxlen=30)              # when the latest frames arrived (about 2.5 s): see live_ratio
        resp = self._open("/completion", body, timeout=60)
        try:
            ended = False
            while not ended:
                try:
                    line = resp.readline()
                except OSError as e:
                    raise self._failed(e)
                if not line:
                    break
                if cancelled():
                    return
                if not line.startswith(b"data: "):
                    continue
                try:
                    d = json.loads(line[6:])
                except ValueError:
                    continue
                for t in d.get("tokens") or ():
                    if t == self.END_SPEECH_ID:
                        ended = True
                        break
                    if self._take(t, frame, frames):
                        last = time.time()
                        if first is None:
                            first, first_n = last, len(frames)
                        self.live.append(last)
                while sent < len(frames):
                    yield frames[sent]
                    sent += 1
                if d.get("stop"):
                    break
        finally:
            resp.close()                          # also tells the server to stop if we gave up early
        if cancelled():
            return
        if not frames:
            raise ValueError("Orpheus produced no speech")
        while sent < len(frames):
            yield frames[sent]
            sent += 1
        if first is not None and last > first and len(frames) - first_n >= 8:
            measured = (len(frames) - first_n) * self.FRAME / float(self.RATE) / (last - first)
            self.ratio = 0.6 * self.ratio + 0.4 * measured

    def _take(self, t, frame, frames):
        """Add one generated token. Every 7 sound codes make a frame; returns True when a frame is complete.

        Each of the 7 slots has its own range of 4096 token ids. A code that doesn't fit the slot it would go in is
        skipped, so one stray token can't shift every frame after it."""
        if t < self.AUDIO_BASE:
            return False
        code = t - self.AUDIO_BASE - len(frame) * 4096
        if not 0 <= code < 4096:
            return False
        frame.append(code)
        if len(frame) < 7:
            return False
        frames.append(list(frame))
        del frame[:]
        return True

    def _span(self, frames, a, b):
        """Audio for frames a..b, decoded with some frames around them so the joins are seamless."""
        lo, hi = max(0, a - self.BEFORE), min(len(frames), b + self.AFTER)
        audio = self.decode(frames[lo:hi])
        return audio[(a - lo) * self.FRAME:(b - lo) * self.FRAME]

    def decode(self, frames):
        """SNAC's three layers per frame: 1 coarse code, 2 middle codes, 4 fine codes."""
        f = np.asarray(frames, dtype=np.int64)
        feed = {"audio_codes.0": f[:, 0].reshape(1, -1),
                "audio_codes.1": f[:, [1, 4]].reshape(1, -1),
                "audio_codes.2": f[:, [2, 3, 5, 6]].reshape(1, -1)}
        return np.asarray(self.decoder.run(None, feed)[0], dtype=np.float32).reshape(-1)

    def _stop(self):
        p, self.proc = self.proc, None
        if p is not None and p.poll() is None:
            try:
                p.terminate()
                p.wait(5)
            except Exception:
                try:
                    p.kill()
                except Exception:
                    pass
        job, self.job = self.job, None
        if job:
            _kernel32.CloseHandle(job)

    def close(self):
        """Stop llama-server, which frees the graphics card's memory."""
        self.closed = True
        unregister_exit(self.close)
        self._stop()


class WorkerEngine(Engine):
    """RTTS Custom: a voice engine that needs PyTorch (Chatterbox, Pocket TTS, Qwen3-TTS). rtts_tts runs it in a
    worker process with the engine's own Python environment; closing the engine ends the process, which frees all
    its memory, so only the model that is picked is ever loaded.

    It streams like Orpheus: stream() hands out pieces of 24 kHz audio while the engine is still making the message,
    and with a character voice rtts_stream converts the pieces as they arrive (stream_kind "audio")."""
    RATE = 24000
    streams = True
    stream_kind = "audio"

    def __init__(self, entry, status, cancelled, voice=""):
        self.entry = entry
        self.model_lang = model_language(entry, voice)   # RPTTS 0.9.1: Pocket TTS's other-language model ("": main)
        self.model_voice = voice if self.model_lang else ""   # (its warm-up prepares that voice)
        self.closed = False
        self.ratio = 2.0              # seconds of speech made per second (updated every message)
        self.live = None              # (arrival time, samples) of the message being made now: live_ratio
        self.busy = 0
        self.busy_lock = threading.Lock()
        self.priority = "normal"
        self.voices = list(entry.get("voices") or [])
        self.tone = None              # RTTS Custom (session 7): the message's speaking tone (set by _run_job_body)
        self.speech_lang = None       # ... (session 8) the language of a translated message the voice doesn't speak
        self.last_stats = None        # the engine's own stats of the last message (its final reply)
        # audio held before playback starts: without a character voice (speak_streamed), and with one
        # (rtts_stream.speak_character_audio: until the second converted chunk is there, measured gap-free)
        self.start_buffer = float(entry.get("start_buffer", 0.15))
        self.rvc_start_buffer = float(entry.get("rvc_start_buffer", 0.2))
        self.worker = rtts_tts.TTSWorker(APP_DIR, entry["engine"], DATA_DIR / "tts-worker.log", job_fn=end_with_rtts)
        self.backend = self.worker.env_key      # session 39: its environment ("chatterbox-amd" on the AMD card)
        problem = worker_problem(entry, self.worker)
        if problem:
            raise problem
        atexit.register(self.close)
        status(tr("Starting %s ...") % entry["name"])
        try:
            self._load(cancelled, status)
        except BaseException:
            self.close()               # never leave a half-started worker behind
            raise

    LOAD_STEPS = {"code": "Starting %s: loading the engine ...", "model": "Starting %s: loading the model ...",
                  "warmup": "Starting %s: warming up ..."}

    def _load(self, cancelled, status=None):
        e = self.entry
        opts = {k: str(MODEL_DIR / v) for k, v in (e.get("dirs") or {}).items()}
        opts.update(e.get("options") or {})
        if self.model_lang:           # RPTTS 0.9.1 (English sends exactly what it always did)
            opts.update(model_language=self.model_lang, voice=self.model_voice)
        progress = None
        if status is not None:        # RPTTS 0.9.1: the worker reports its load's steps (a long load looked stuck)
            def progress(step):
                if step in self.LOAD_STEPS:
                    status(tr(self.LOAD_STEPS[step]) % e["name"])
        try:
            info = rtts_tts.load_engine(self.worker, e.get("variant", ""), MODEL_DIR / e["folder"],
                                        e.get("device", "auto"), e.get("threads", 0), opts, cancelled=cancelled,
                                        progress=progress)
        except rtts_tts.TTSCancelled:
            raise DownloadCancelled()
        except rtts_tts.TTSError as err:
            raise classify_engine_error(err, e) from err      # (the worker's own error stays in the error log)
        # the catalog's voices that the loaded model really has (Qwen3-TTS also offers languages RTTS doesn't list)
        have = {v[0] for v in info.get("voices") or [] if len(v) >= 3}
        listed = [v for v in e.get("voices") or [] if v[0] in have]
        if listed:
            self.voices = listed
            # voices made locally: tts_worker/make_voice.py (models/chatterbox-voices) for Chatterbox,
            # tts_worker/make_qwen_voice.py (models/qwen3-voices) for Qwen3-TTS
            if e["engine"] in ("chatterbox", "qwen3"):
                known = {v[0] for v in listed}
                self.voices += [tuple(v[:3]) for v in info["voices"] if len(v) >= 3 and v[0] not in known]
        elif have:
            self.voices = [tuple(v[:3]) for v in info["voices"] if len(v) >= 3]
        self.info = info
        self.worker.set_priority(self.priority)

    def _ensure_running(self):
        """Start the worker again if it stopped on its own (it is a separate process, so it can crash)."""
        if self.closed:
            raise RuntimeError(tr("%s was switched off.") % self.entry["name"])
        if not self.worker.alive():
            code = self.worker.proc.poll() if self.worker.proc is not None else "-"
            log_error("The %s worker had stopped (code %s); starting it again." % (self.entry["name"], code))
            rtts_diag.event("worker_restart", model=self.entry["id"], code=str(code))
            t = time.perf_counter()
            self._load(lambda: self.closed)
            rtts_diag.event("worker_restarted", model=self.entry["id"], seconds=round(time.perf_counter() - t, 2))

    def voice_list(self):
        return [(v[0], v[1]) for v in self.voices]

    def _broken(self, err):
        """The worker stopped, or reported a CUDA error after which it ends itself (tts_worker.worker.cuda_broken):
        wait a moment for it to exit. True if a fresh worker is needed."""
        text = str(err)
        if any(s in text for s in ("device-side assert", "illegal memory access", "unspecified launch failure",
                                   "AcceleratorError", "stopped (code")):
            proc = self.worker.proc
            if proc is not None:
                try:
                    proc.wait(5)
                except Exception:
                    pass
            return True
        return False          # (a timeout, a user error ...: no retry, the message would come much too late)

    def synth(self, text, voice, speed):
        pieces = list(self.stream(text, voice, speed))
        if not pieces:
            raise ValueError("%s produced no speech" % self.entry["name"])
        return np.concatenate(pieces), self.RATE

    def set_priority(self, level):
        self.priority = level
        if not self.closed and self.worker.alive():
            self.worker.set_priority(level)        # direct (never waits for a message being made)

    def live_ratio(self):
        """Seconds of speech per second the engine is making the current message at right now, or None until it is
        measurable (a few pieces over at least half a second)."""
        got = list(self.live or ())
        if len(got) < 3 or got[-1][0] - got[0][0] < 0.5:
            return None
        return sum(n for _t, n in got[1:]) / float(self.RATE) / (got[-1][0] - got[0][0])

    def prewarm(self):
        """Wake the graphics card before a message is sent (the first piece is slower after a few idle seconds)."""
        if self.closed or self.busy or not self.worker.alive():
            return
        try:
            self.worker.request({"cmd": "warm"}, timeout=10)
        except Exception:
            pass                       # only a speed-up: a real message reports problems

    def stream(self, text, voice, speed, cancelled=lambda: False):
        """Yield the speech as pieces of float32 audio (24 kHz) while the engine is still making it."""
        trace, self.trace = getattr(self, "trace", None) or rtts_diag.NULL, None    # (set by the caller, diagnostics)
        with self.busy_lock:
            self.busy += 1
        try:
            self._ensure_running()
            if voice not in {v[0] for v in self.voices} and self.voices:
                voice = self.voices[0][0]
            self.live = got = deque(maxlen=40)
            first = None
            made = 0
            # RTTS Custom (session 7): the speaking tone goes with the request as an option (never in the text), only
            # to a model that takes style instructions (Qwen3-TTS 1.7B reports "instruct"); Off sends nothing
            tone = self.tone if self.tone and (getattr(self, "info", None) or {}).get("instruct") else None
            options = {"tone": tone} if tone else {}
            # (session 8) a message translated into a language its voice isn't set to: "auto" or a language code, only
            # to a model that takes it (Qwen3-TTS reports "auto_language"); otherwise nothing is sent, as before
            lang = getattr(self, "speech_lang", None)
            if lang and (getattr(self, "info", None) or {}).get("auto_language"):
                options["language"] = lang
            for attempt in (1, 2):
                try:
                    trace.mark("req_sent")
                    for head, data in self.worker.stream({"text": text, "voice": voice, "options": options},
                                                         cancelled):
                        if not head.get("more"):
                            self.last_stats = head.get("stats")
                            trace.mark("tts_done")      # the final reply (timings): the stream ends by itself
                            if trace:
                                trace.set(worker=worker_summary(head))
                            continue
                        piece = np.frombuffer(data, dtype=np.float32).copy()
                        now = time.time()
                        got.append((now, piece.size))
                        if first is None:
                            first = now
                            trace.mark("tts_first")
                        else:
                            made += piece.size
                        yield piece
                    break
                except rtts_tts.TTSError as e:
                    if self.closed:
                        raise RuntimeError(tr("%s was switched off.") % self.entry["name"])
                    if "nothing speakable" in str(e):
                        raise ValueError(str(e))
                    # RTTS Custom: the worker hit a CUDA error it can't recover from (it ends itself) before any of
                    # this message was heard: start a fresh worker and make the message again, once
                    if attempt == 1 and first is None and not cancelled() and self._broken(e):
                        log_error("The %s worker failed (%s); starting it again and retrying the message."
                                  % (self.entry["name"], e))
                        trace.set(retried=True)
                        rtts_diag.event("worker_retry", model=self.entry["id"], error=error_text(e))
                        self._ensure_running()
                        continue
                    raise RuntimeError(tr("Couldn't get speech from %s: %s") % (self.entry["name"], e))
            if first is not None and len(got) >= 3 and got[-1][0] - first >= 0.5:
                measured = made / float(self.RATE) / (got[-1][0] - first)
                self.ratio = 0.6 * self.ratio + 0.4 * measured
        finally:
            with self.busy_lock:
                self.busy -= 1

    def close(self):
        """End the worker, which frees its memory (RAM and video memory)."""
        self.closed = True
        unregister_exit(self.close)
        try:
            self.worker.stop()
        except Exception:
            pass


def worker_summary(head):
    """RTTS Custom: a TTS worker's final reply for the diagnostics file: its timings, the engine's own stats (Qwen:
    prompt / prefill / steps / speech decoder, int8 or bf16) and the process's memory, minus the style instruction."""
    out = {k: (round(v, 4) if isinstance(v, float) else v) for k, v in head.items()
           if k in ("first_s", "total_s", "audio_s", "pieces", "limited", "cancelled", "diag")}
    stats = dict(head.get("stats") or {})
    stats.pop("instruct", None)
    if isinstance(stats.get("part_stats"), list):
        stats["part_stats"] = [{k: v for k, v in (p or {}).items() if k != "instruct"} for p in stats["part_stats"]]
    out["stats"] = stats
    return out


def finish_trace(trace, job, outcome):
    """RTTS Custom: write a message's diagnostics record (with its estimated audible start) once."""
    if trace:
        trace.set(audible_s=rtts_diag_audible(trace, job))
    trace.finish(outcome)


def rtts_diag_audible(trace, job):
    """RTTS Custom: when the first speech reached the output (estimate, seconds since the message was sent): the
    device plays the lead silence first, so the voice starts after both playback started and the lead silence ended,
    plus the device's own buffer. None if nothing played."""
    start, ready = trace.at("play_start"), trace.at("dev_ready")
    if start is None or ready is None:
        return None
    lead = float(job.get("lead_s", LEAD_SILENCE))
    lat = float(trace.f.get("dev_latency_s") or 0.0) if hasattr(trace, "f") else 0.0
    return round(max(start, ready + lead) + lat, 4)


def unregister_exit(fn):
    """RTTS Custom: take back an atexit registration once it is done. atexit holds the engine object (its bound
    close), so every engine closed by a model switch stayed in memory until RTTS exited: measured, each visit to
    Orpheus left about 100 MB in RTTS (its sound decoder's ONNX session)."""
    try:
        atexit.unregister(fn)
    except Exception:
        pass


def build_engine(entry, voice, status, prog, cancelled, speed=None, before_load=None):
    """Download whatever is missing, then load the engine. Runs on a background thread. before_load() is called
    once the files are on disk, right before the engine itself loads (RTTS Custom: the old engine leaves then)."""
    kind = entry["kind"]
    ready = before_load or (lambda: None)
    if kind == "espeak":
        ready()
        status(tr("Loading eSpeak ..."))
        return ESpeakEngine()
    if kind == "kokoro":
        paths = fetch_files(entry["files"], entry["name"], status, prog, cancelled, speed)
        ready()
        status(tr("Loading voice engine (first start can take a few seconds)..."))
        return KokoroEngine(paths[1], paths[0], gpu=kokoro_gpu(), status=status)
    if kind == "piper":
        vid, label, files = next((v for v in entry["voices"] if v[0] == voice), entry["voices"][0])[:3]
        paths = fetch_files(files, "%s (%s)" % (entry["name"], label.split(" (")[0]), status, prog, cancelled,
                            speed)
        ready()
        status(tr("Loading %s ...") % entry["name"])
        try:
            return PiperEngine(vid, label, paths[0], paths[1])
        except CorruptModel as e:
            for p in paths:
                try:
                    p.unlink()
                except Exception:
                    pass
            raise RuntimeError(tr("The voice file looked damaged, so it was deleted. "
                                  "Pick the voice again to re-download it. (%s)") % e)
    if kind == "orpheus":
        fetch_files(ORPHEUS_FILES, entry["name"], status, prog, cancelled, speed)
        ready()
        return OrpheusEngine(MODEL_DIR / ORPHEUS_MODEL.name, MODEL_DIR / SNAC_DECODER.name, MODEL_DIR / LLAMA_DIR,
                             status, cancelled)
    if kind == "worker":
        # what stops it (no NVIDIA card for a CUDA model, environment not set up ...) is said before any download
        problem = worker_problem(entry, rtts_tts.TTSWorker(APP_DIR, entry["engine"], DATA_DIR / "tts-worker.log"))
        if problem:
            raise problem
        fetch_files(entry_files(entry, voice), entry["name"], status, prog, cancelled, speed)
        ready()
        return WorkerEngine(entry, status, cancelled, voice)
    raise RuntimeError("Unknown model type: %s" % kind)


# --------------------------------------------------------------------------
#  Sliders, palette previews and widget styles
# --------------------------------------------------------------------------
def pixel_scale(widget):
    """Whole-pixel size of one "retro pixel": 1 at 100-125% Windows scaling, 2 at 150-200%, and so on."""
    return max(1, int(round(widget.winfo_fpixels("1i") / 96.0)))


def on_color(bg):
    """Black or white, whichever reads better on bg."""
    return "#FFFFFF" if contrast("#FFFFFF", bg) >= contrast("#000000", bg) else "#000000"


class FlatSlider(tk.Canvas):
    """Horizontal slider with a filled track and a keyboard focus ring.

    Works like ttk.Scale for what RTTS needs: `variable` (a DoubleVar) holds the value, `command`
    is called after the user moves it. Values are whole numbers from `from_` to `to`."""

    def __init__(self, master, from_, to, variable, command=None, width=100):
        k = max(1.0, master.winfo_fpixels("1i") / 96.0)      # follow Windows display scaling
        self.k = k
        self.p = pixel_scale(master)
        self.thumb_w = int(round(13 * k))
        super().__init__(master, width=width, height=int(round(22 * k)), highlightthickness=0, bd=0,
                         takefocus=True)
        self.lo, self.hi = float(from_), float(to)
        self.t = THEMES[DEFAULT_THEME]
        self.var = variable
        self.command = command
        self.hot = False                  # mouse is over the handle (or dragging it)
        self.focused = False
        self.drag_dx = None               # where inside the handle the mouse grabbed it; None = not dragging
        self.var.trace_add("write", lambda *_: self.redraw())
        self.bind("<Configure>", lambda e: self.redraw())
        self.bind("<ButtonPress-1>", self._press)
        self.bind("<B1-Motion>", self._drag)
        self.bind("<ButtonRelease-1>", self._release)
        self.bind("<Motion>", self._hover)
        self.bind("<Leave>", self._leave)
        self.bind("<FocusIn>", lambda e: self._focus(True))
        self.bind("<FocusOut>", lambda e: self._focus(False))
        for seq, step in (("<Left>", -1), ("<Down>", -1), ("<Right>", 1), ("<Up>", 1),
                          ("<Prior>", 10), ("<Next>", -10)):
            self.bind(seq, lambda e, s=step: self._key(s))
        self.bind("<Home>", lambda e: self._key_to(self.lo))
        self.bind("<End>", lambda e: self._key_to(self.hi))

    # ---- value <-> pixels ----
    def _value(self):
        try:
            v = float(self.var.get())
        except Exception:
            v = self.lo
        return min(self.hi, max(self.lo, v))

    def _width(self):
        w = self.winfo_width()
        return w if w > 1 else int(float(self.cget("width")))

    def _travel(self):
        """How far (in pixels) the left edge of the handle can move."""
        return max(1, self._width() - 1 - self.thumb_w)

    def _thumb_x(self):
        span = self.hi - self.lo
        frac = (self._value() - self.lo) / span if span else 0.0
        return int(round(frac * self._travel()))

    def _set(self, value):
        value = float(int(round(min(self.hi, max(self.lo, value)))))
        if value != self._value():
            self.var.set(value)
            if self.command is not None:
                self.command(value)

    def _set_from_x(self, x0):
        frac = min(1.0, max(0.0, x0 / float(self._travel())))
        self._set(self.lo + frac * (self.hi - self.lo))

    # ---- mouse and keyboard ----
    def _over_thumb(self, x):
        x0 = self._thumb_x()
        return x0 <= x <= x0 + self.thumb_w

    def _press(self, e):
        self.focus_set()
        if self._over_thumb(e.x):
            self.drag_dx = e.x - self._thumb_x()
        else:                                          # click on the track: jump there and keep dragging
            self.drag_dx = self.thumb_w // 2
            self._set_from_x(e.x - self.drag_dx)
        self.hot = True
        self.redraw()

    def _drag(self, e):
        if self.drag_dx is not None:
            self._set_from_x(e.x - self.drag_dx)

    def _release(self, e):
        self.drag_dx = None
        self.hot = self._over_thumb(e.x) and 0 <= e.y < self.winfo_height()
        self.redraw()

    def _hover(self, e):
        hot = self.drag_dx is not None or self._over_thumb(e.x)
        if hot != self.hot:
            self.hot = hot
            self.redraw()

    def _leave(self, _e):
        if self.drag_dx is None and self.hot:
            self.hot = False
            self.redraw()

    def _focus(self, on):
        self.focused = on
        self.redraw()

    def _key(self, step):
        self._set(self._value() + step)
        return "break"

    def _key_to(self, value):
        self._set(value)
        return "break"

    def set_theme(self, t):
        """Recolour for the theme `t` (a THEMES-style dict)."""
        self.t = t
        self.configure(bg=t["face"])
        self.redraw()

    # ---- drawing ----
    def redraw(self):
        self.delete("all")
        w = self._width()
        h = self.winfo_height()
        if h <= 1:
            h = int(float(self.cget("height")))
        t, p = self.t, self.p
        x0 = self._thumb_x()
        cx, cy = x0 + self.thumb_w // 2, h // 2
        radius = self.thumb_w // 2
        ink = t["accent"] if contrast(t["accent"], t["face"]) >= 3 else t["heading"]
        self.create_line(radius, cy, w-radius, cy, width=3*p, fill=t["shadow"], capstyle="round")
        self.create_line(radius, cy, cx, cy, width=3*p, fill=ink, capstyle="round")
        self.create_oval(cx-radius, cy-radius, cx+radius, cy+radius, fill=ink,
                         outline=t["text"] if self.hot else ink)
        if self.focused:
            self.create_rectangle(0, 0, w - 1, h - 1, outline=t["text"], dash=(1, 1))


class ThemeTile(tk.Canvas):
    """A clickable preview of one colour scheme for Settings > Appearance: a tiny window in its colours."""

    def __init__(self, master, key, command):
        k = max(1.0, master.winfo_fpixels("1i") / 96.0)
        self.p = pixel_scale(master)
        super().__init__(master, width=int(round(112 * k)), height=int(round(64 * k)), highlightthickness=0,
                         bd=0, takefocus=True, cursor="hand2")
        self.key = key
        self.command = command
        self.selected = False
        self.preview = THEMES.get(key, THEMES[DEFAULT_THEME])
        self.window_t = THEMES[DEFAULT_THEME]           # the theme in use, for the area around the preview
        self.focused = False
        self.bind("<Button-1>", lambda e: self.command(self.key))
        self.bind("<space>", lambda e: self.command(self.key))
        self.bind("<Return>", lambda e: self.command(self.key))
        self.bind("<FocusIn>", lambda e: self._focus(True))
        self.bind("<FocusOut>", lambda e: self._focus(False))
        self.bind("<Configure>", lambda e: self.redraw())

    def _focus(self, on):
        self.focused = on
        self.redraw()

    def update_look(self, window_t, preview_t, selected):
        self.window_t, self.preview, self.selected = window_t, preview_t, selected
        self.redraw()

    def _mini(self, x0, y0, x1, y1, t):
        self.create_rectangle(x0, y0, x1, y1, fill=t["face"], outline=t["shadow"])
        dx, dy = (x1-x0)/8, (y1-y0)/8
        for a, b, width, height, colour in ((1, 1, 3, .6, "text"), (1, 3, 6, 1.5, "field"),
                                             (1, 5.5, 3, 1.3, "accent"), (5, 5.5, 2, 1.3, "shadow")):
            self.create_rectangle(x0+a*dx, y0+b*dy, x0+(a+width)*dx, y0+(b+height)*dy,
                                  fill=t[colour], outline="")

    def redraw(self):
        self.delete("all")
        wt, p = self.window_t, self.p
        self.configure(bg=wt["face"])
        w = self.winfo_width()
        if w <= 1:
            w = int(float(self.cget("width")))
        h = self.winfo_height()
        if h <= 1:
            h = int(float(self.cget("height")))
        m = 4 * p
        if self.key == "system":          # Match Windows: Classic and Midnight side by side
            mid = w // 2
            self._mini(m, m, w - m - (w // 3), h - m - 3 * p, THEMES["classic"])
            self._mini(mid - 6 * p, m + 3 * p, w - m, h - m, THEMES["midnight"])
        else:
            self._mini(m, m, w - m, h - m, self.preview)
        if self.selected:
            for i in range(2 * p):
                self.create_rectangle(i, i, w - 1 - i, h - 1 - i, outline=wt["heading"])
        elif self.focused:
            self.create_rectangle(1, 1, w - 2, h - 2, outline=wt["text"], dash=(1, 1))


def style_theme(st, t):
    # Reuse one native Tk theme, including during colour edits.
    if st.theme_use() != "clam":
        st.theme_use("clam")
    sel_bg = t["accent_dark"]
    sel_fg = on_color(sel_bg)
    disabled = mix(t["face"], t["text"], 0.45)
    trough = mix(t["face"], t["field"], 0.5)
    st.configure(".", background=t["face"], foreground=t["text"], fieldbackground=t["field"],
                 bordercolor=t["darkest"], lightcolor=t["light"], darkcolor=t["shadow"], troughcolor=trough,
                 focuscolor=t["text"], insertcolor=t["text"], selectbackground=sel_bg,
                 selectforeground=sel_fg, font=ui_font())
    st.map(".", foreground=[("disabled", disabled)])
    st.configure("TFrame", background=t["face"])
    st.configure("TLabel", background=t["face"], foreground=t["text"])
    edge = mix(t["face"], t["text"], .24)
    for name, bg, fg in (("TButton", t["light2"], t["text"]),
                         ("TMenubutton", t["light2"], t["text"]),
                         ("Accent.TButton", t["accent"], on_color(t["accent"])),
                         ("Stop.TButton", stop_fill(t), on_color(stop_fill(t)))):
        st.configure(name, foreground=fg, background=bg, padding=(12, 6), font=ui_font(bold=True),
                     relief="flat", borderwidth=0, anchor="center", focuscolor=fg, arrowcolor=fg)
        st.map(name, foreground=[("disabled", disabled), ("active", fg)],
               background=[("pressed", mix(bg, fg, .16)), ("active", mix(bg, fg, .08))])
    for name in ("TEntry", "TCombobox"):
        st.configure(name, foreground=t["text"], fieldbackground=t["field"], background=t["field"],
                     arrowcolor=t["text"], bordercolor=edge, lightcolor=t["field"], darkcolor=t["field"],
                     padding=(8, 5), arrowsize=15)
        st.map(name, bordercolor=[("focus", t["heading"]), ("active", t["heading"])],
               fieldbackground=[("disabled", t["face"]), ("readonly", t["field"])],
               foreground=[("disabled", disabled), ("readonly", t["text"])],
               background=[("active", t["hot"])], arrowcolor=[("disabled", disabled)])
    st.configure("Brand.TLabel", font=ui_font(21, True))
    st.configure("Badge.TLabel", foreground=t["heading"], font=ui_font(8, True))
    st.configure("Credit.TLabel", foreground=t["hint"], font=ui_font(8))
    st.configure("Field.TFrame", background=t["field"])
    st.configure("Horizontal.TProgressbar", background=t["accent"])
    st.configure("Horizontal.TScale", background=t["heading"], troughcolor=edge)
    st.configure("TCheckbutton", background=t["face"], foreground=t["text"], focuscolor=t["text"], padding=(0, 1))
    st.configure("TCheckbutton", indicatorbackground=t["field"], indicatorforeground=t["heading"],
                 upperbordercolor=edge, lowerbordercolor=edge)
    st.map("TCheckbutton", background=[("active", t["face"])],
           indicatorbackground=[("selected", t["field"]), ("active", t["hot"])])
    st.configure("TRadiobutton", background=t["face"], foreground=t["text"], indicatorbackground=t["field"],
                 indicatorforeground=t["text"], upperbordercolor=t["shadow"], lowerbordercolor=t["light"])
    st.map("TRadiobutton", background=[("active", t["face"])],
           indicatorbackground=[("pressed", t["face"]), ("selected", t["field"])])
    st.configure("TLabelframe", relief="flat", borderwidth=0, background=t["face"], padding=(10, 6), labelmargins=(8, 0, 8, 0))
    st.configure("TLabelframe.Label", background=t["face"], foreground=t["heading"], font=ui_font(bold=True),
                 padding=(3, 0))
    st.configure("Status.TLabel", background=t["face"], foreground=t["text"], padding=(6, 2))
    st.configure("Vertical.TScrollbar", background=t["face"], troughcolor=trough, bordercolor=t["darkest"],
                 lightcolor=t["light"], darkcolor=t["shadow"], arrowcolor=t["text"], gripcount=0, arrowsize=15)
    st.map("Vertical.TScrollbar", background=[("pressed", t["face"]), ("active", t["hot"])])
    st.configure("TSeparator", background=t["shadow"])
    flat = dict(bordercolor=t["face"], lightcolor=t["face"], darkcolor=t["face"])
    st.layout("TNotebook.Tab", [("RPTTS.tab", {"sticky": "nsew", "children": [
        ("Notebook.padding", {"sticky": "nsew", "children": [
            ("Notebook.focus", {"sticky": "nsew", "children": [("Notebook.label", {"sticky": ""})]})
        ]})
    ]})])
    st.configure("TNotebook", background=t["face"], borderwidth=0, tabmargins=0, **flat)
    st.configure("TNotebook.Tab", background=t["face"], foreground=t["hint"], borderwidth=0,
                 relief="flat", padding=(15, 7), font=ui_font(10, True), focuscolor=t["heading"], **flat)
    st.map("TNotebook.Tab", background=[("selected", t["light2"]), ("active", t["hot"])],
           padding=[("selected", (15, 7))],
           foreground=[("selected", t["heading"]), ("active", t["text"])], expand=[("selected", (0, 0, 0, 0))])
    # RTTS Custom: the translation dictionary's list
    try:
        rowheight = int(tkfont.Font(font=ui_font()).metrics("linespace") * 1.35)
    except Exception:
        rowheight = 22
    st.configure("Treeview", background=t["field"], fieldbackground=t["field"], foreground=t["text"],
                 font=ui_font(), rowheight=rowheight)
    st.map("Treeview", background=[("selected", t["accent_dark"])],
           foreground=[("selected", on_color(t["accent_dark"]))])
    st.configure("Treeview.Heading", background=t["face"], foreground=t["text"], font=ui_font(bold=True))
    st.configure("Hint.TLabel", foreground=t["hint"])
    st.configure("Warn.TLabel", foreground=t["warn"])
    st.configure("Good.TLabel", foreground=t["good"])
    st.configure("Bad.TLabel", foreground=t["bad"])
    st.configure("Title.TLabel", font=ui_font(11, True))
    st.configure("Bold.TLabel", font=ui_font(bold=True))
    for name in ("Good", "Warn", "Bad"):
        st.configure("%sBold.TLabel" % name, font=ui_font(bold=True), foreground=t[name.lower()])


# --------------------------------------------------------------------------
#  The app
# --------------------------------------------------------------------------
def branded(text):
    """Keep existing translated copy while adapting references to the app in UI prose."""
    return re.sub(r"\bRTTS\b", APP_TITLE, tr(text))


INFO_TABS = {"translation": 1, "setup": 2, "about": 3, "whats-new": 4, "help-support": 5}
MONITOR_CHECKBOX_LABEL = "Also play the voice on my speakers"


class App:
    def __init__(self, root):
        self.root = root
        root.title(f"{APP_TITLE}  ·  {APP_DESCRIPTION}  ·  Beta")
        root.resizable(False, False)

        self.ui_q = queue.Queue()          # callables to run on the Tk thread
        self.jobs = queue.Queue()          # speech jobs for the worker thread
        self.gen = 0                       # bumped to cancel everything queued/playing
        self.closing = False
        self.running = False

        self.engine = None
        self.model_downloads = "ask"        # session 32: the download prompt's policy (set_download_policy)
        self.loading_sel = None            # (entry, voice) being loaded: the prompt's fallback while it loads
        self.download_win = None
        self.engine_ready = threading.Event()   # set while an engine is loaded and no model switch is running
        self.load_lock = threading.Lock()
        self.loaded_key = None             # engine_key() of the engine in self.engine
        self.loaded_entry = None
        self.loaded_voice = ""
        self.loading = False               # a model is being downloaded / loaded right now
        self.loading_key = None
        self.load_gen = 0                  # bumped on every model switch; older loads give up
        self.voice_map = {}                # voice label -> voice id
        self.chosen_entry = CATALOG_BY_ID[DEFAULT_MODEL]   # the model picked last (the menu goes back to it on Cancel)
        self._pct = 0                      # download progress and speed shown left of the progress bar
        self._speed = ""

        self.out_devices = []              # [(index, name)]
        self.default_out = None

        # Character voice (RVC): a worker process holding the imported voice, between the TTS engine and playback
        self.character = CharacterVoice(APP_DIR, MODEL_DIR, DATA_DIR, job_fn=end_with_rtts)
        self.character.snac_path = MODEL_DIR / SNAC_DECODER.name      # streaming decodes Orpheus in the worker
        self.rvc_streaming = True          # Settings > Character voices: speak while converting (Orpheus)
        self.perf_preset = "auto"          # ... and the speed preset (rtts_stream.PRESETS, or "auto")
        self.char_ratio = None             # seconds of character speech made per second (sizes the start buffer)
        self.warm_at = 0.0                 # when the graphics card was last pinged
        try:
            self.rvc_problem = self.character.setup_problem()      # None = ready to use
        except Exception as e:
            log_error(traceback.format_exc())
            self.rvc_problem = str(e)
        self.profiles = Profiles(PROFILES_FILE)
        self.char_map = {}                 # Character menu label -> voice id ("" = off)
        self.rvc_device = "auto"
        self.rvc_protect = 0.33
        self.char_gen = 0                  # bumped on every character pick: an older load doesn't update the window
        self.char_restarts = []            # when the worker was restarted after failing (stops a crash loop)
        self.char_busy = False             # an import is running

        # RTTS Custom (session 7): Resource Protection (rtts_guard): a once-a-second watch on the graphics card while
        # RTTS is in use, and the notice it shows (never takes the keyboard). Started by apply_settings.
        self.guard = None                  # rtts_guard.Guard while the setting is on
        self.guard_on = True               # the setting (Settings > General)
        self.amd_on = True                 # session 39: Settings > General > Experimental > Use my AMD graphics card
        _NOTICE[:] = [lambda text: self.post(self.set_status, tr(text))]
        self.guard_notice = None           # the notice on screen (rtts_guard.Notice)
        self.guard_last = {}               # the last notice: its numbers, suggestion and lines (tests read it)
        self.last_job_t = 0.0              # when a message was last being made (RTTS counts as in use for a while)

        # RTTS Custom (session 6): "Translate my speech". The translator's worker process only runs while the box is
        # ticked (rtts_translate.Translator); the dictionary is the player's protected words / replacements.
        # Session 29: a library of named dictionaries (rtts_translate.DictionaryLibrary); self.dictionary is the
        # active one (the old translation_dictionary.json is the "Default" dictionary).
        self.mute_rules = rtts_mute.MuteRules(DATA_DIR / "speech_muting.json")     # session 28 (global, like actions)
        self.dict_lib = rtts_translate.DictionaryLibrary(DATA_DIR)
        try:
            self.dict_lib.load()
            self.dictionary = self.dict_lib.current
        except (OSError, rtts_translate.DictionaryError) as e:
            log_error("dictionary library: %s" % error_text(e))
            self.dict_lib = None
            self.dictionary = rtts_translate.Dictionary(DATA_DIR / rtts_translate.DEFAULT_FILE)
            try:
                self.dictionary.load()
            except rtts_translate.DictionaryError as e2:
                log_error("translation dictionary: %s" % e2)
        for note in (self.dict_lib.notes if self.dict_lib else []):
            log_error(note)
        self.translator = rtts_translate.Translator(
            APP_DIR, MODEL_DIR, DATA_DIR / "translate-worker.log", job_fn=end_with_rtts,
            current_gen=lambda: self.gen, on_state=lambda s, d: self.post(self.on_translate_state, s, d),
            on_event=rtts_diag.event, log=log_error)
        self.tr_state = ("off", "")         # the translator's last state (for the line under the language)
        self.tr_asked = set()               # models whose download was already offered this run
        self.tr_installs = {}
        self.component_installs = {}

        # Chat capture state (touched by the key-listener thread and Tk tick)
        self.cap_lock = threading.Lock()
        self.cap_active = False
        self.cap_buf = []
        self.cap_started = 0.0
        self.cap_pos = 0                   # cursor position inside cap_buf
        self.cap_sel = False               # True after Ctrl+A (everything selected)
        # RPTTS 0.9.2 phase 3: a draft on hold (the chat box lost the keyboard: a click, another window) until the chat
        # key carries on with it; cap_last = the last key typed into it (the timeouts count from there)
        self.cap_held = False
        self.cap_last = 0.0

        self.audio_lock = threading.Lock()
        self._streams = 0                  # number of open output streams

        # Start / Stop hotkeys, and which one is waiting for a new key in Settings > Keybinds (None = neither)
        self.hotkeys = {w: keyboard.Key[n] for w, n in DEFAULT_HOTKEYS.items()}
        self.hotkeys["translate"] = None   # RPTTS 0.9.2 phase 3: Translate my speech on / off (None = no key)
        self.binding = None
        self.bind_btns = {}
        self.v_bind = {}
        self.last_layout = None            # keyboard layout of the window in front (see follow_keyboard_layout)
        self.non_latin_layout = False      # ... and whether it types a non-Latin script (see _is_chat_key)

        # Settings mirrored for the listener thread (plain values, replaced atomically)
        self.snap = {"keyspec": ("char", "/"), "only": True, "slash": False,
                     "start": self.hotkeys["start"], "stop": self.hotkeys["stop"], "translate": None}
        self.recent = []

        self.settings_win = None
        self.tutorial = None               # session 31: the running rptts_tutorial.Tutorial, if any
        self.tutorial_on = False           # ... read by the key listener (attribute only)
        self.tutorial_offer = None         # ... the offer window while it shows
        self.ui_language_setting = ""      # Settings > General > Language: a UI_LANGUAGES code, "" = match Windows
        self.theme = THEMES[DEFAULT_THEME]   # the colours in use (see apply_theme)
        self.tab_fills = [tk.PhotoImage(master=root, width=8, height=8) for _ in range(3)]
        style = ttk.Style(root)
        style.theme_use("clam")
        normal, selected, hover = self.tab_fills
        style.element_create("RPTTS.tab", "image", normal, ("selected", selected), ("active", hover), border=2)
        self.tiles = {}                    # Settings > Appearance: theme key -> ThemeTile
        # text boxes and drop-down menus take Tk's default fonts, so those become the RTTS font too
        for name in ("TkDefaultFont", "TkTextFont", "TkMenuFont", "TkHeadingFont", "TkTooltipFont",
                     "TkCaptionFont", "TkSmallCaptionFont", "TkIconFont"):
            try:
                tkfont.nametofont(name, root=root).configure(family=UI_FAMILY, size=FONT_SIZE)
            except Exception:
                pass
        self.apply_icon(root)
        self.build_ui()
        self.load_settings()
        self.sync_snap()
        self.refresh_ready_status()

        self.worker = threading.Thread(target=self.worker_loop, daemon=True)
        self.worker.start()

        self.kb_listener = keyboard.Listener(on_press=self.on_key_press)
        self.ms_listener = mouse.Listener(on_click=self.on_mouse_click)
        self.kb_listener.daemon = True
        self.ms_listener.daemon = True
        self.kb_listener.start()
        self.ms_listener.start()

        root.protocol("WM_DELETE_WINDOW", self.on_close)
        root.bind("<FocusIn>", self.show_pending_problem, add="+")      # RPTTS 0.9.1 (on_engine_failed)
        root.after(40, self.pump)
        root.after(250, self.tick)
        if self.needs_large_confirm(self.current_entry()):
            # a large model is saved as the choice but its files aren't here: ask first, once the window is up
            self.set_status(tr("Waiting for you to confirm the %s download ...") % self.current_entry()["name"])
            root.after(300, self.confirm_startup_model)
        else:
            self.start_engine_load(self.current_entry(), self.voice_id())
        self.update_busy = False          # an update is downloading / starting
        self.update_checking = False      # a check is in progress
        # RPTTS checks its own releases, only as the installed exe (never from source: tests and development) and
        # only while the setting is on. The original RTTS checks every time.
        # A test build kept off the public channel (UPDATES_ENABLED False) never checks.
        if not CUSTOM_BUILD or (FROZEN and UPDATES_ENABLED and self.v_check.get()):
            root.after(1500, self.start_update_check)
        root.after(400, lambda: self.on_char_change(startup=True))   # load the saved character voice, if any
        if CUSTOM_BUILD:
            threading.Thread(target=self.warn_if_original_running, daemon=True).start()
            try:
                self.whats_new_pending = WHATS_NEW_FILE.read_text(encoding="ascii").strip() in (
                    RPTTS_VERSION, RPTTS_BASE_VERSION)
            except (OSError, UnicodeError):
                self.whats_new_pending = False
            if self.whats_new_pending:
                root.bind("<FocusIn>", self.show_updated_release, add="+")
                root.after_idle(self.show_updated_release)
            # session 31: offer the tutorial on first launch / after an update with new or revised tutorials
            self.tutorial_due, self.tutorial_revised = rptts_tutorial.offer_due(DATA_DIR)
            # session 41: a test build's own tour (its introduction first), offered on its own marker
            self.edition_tour_due = bool(EDITION) and rptts_tutorial.edition_offer_due(DATA_DIR, EDITION["id"])
            if self.tutorial_due or self.edition_tour_due:
                root.bind("<FocusIn>", self.maybe_offer_tutorial, add="+")
                root.after(1500, self.maybe_offer_tutorial)

    # ---------------- UI ----------------
    def build_ui(self):
        r = self.root
        r.option_add("*TCombobox*Listbox.font", ui_font())
        r.columnconfigure(0, weight=1)

        self.v_voice = tk.StringVar()
        self.v_lang = tk.StringVar(value=LANGUAGE_NAMES[DEFAULT_LANGUAGE])   # shows the language's own name
        self.v_lang_note = tk.StringVar()
        self.v_model = tk.StringVar()
        self.v_output = tk.StringVar()
        self.v_speed = tk.DoubleVar(value=100)
        self.v_volume = tk.DoubleVar(value=100)
        self.v_key = tk.StringVar(value="/")
        self.v_only = tk.BooleanVar(value=True)
        self.v_mon = tk.BooleanVar(value=True)
        self.v_interrupt = tk.BooleanVar(value=False)
        self.v_slash = tk.BooleanVar(value=False)
        self.v_emoji = tk.BooleanVar(value=False)
        self.v_actions = tk.BooleanVar(value=False)   # RPTTS 0.9.2 phase 3: don't speak *roleplay actions*
        self.v_auto = tk.BooleanVar(value=False)
        self.v_check = tk.BooleanVar(value=True)     # RPTTS: check GitHub for a new release when it starts
        self.v_stats = tk.BooleanVar(value=False)
        self.v_diag = tk.BooleanVar(value=False)     # Settings > General > Diagnostics (shows what is running)
        self.diag_saved = False                      # ... what is saved (--diagnostics turns it on without saving)
        self.stats_sent = set()          # (model, voice) already reported this launch
        self.v_theme = tk.StringVar(value=DEFAULT_THEME)
        self.v_custom_accent = tk.StringVar(value=DEFAULTS["custom_accent"])
        self.v_custom_base = tk.StringVar(value=DEFAULTS["custom_base"])
        self.v_top = tk.BooleanVar(value=False)
        self.v_test = tk.StringVar(value=tr("Hello, this is a test."))
        self.v_status = tk.StringVar(value=tr("Starting..."))
        self.v_info = tk.StringVar()
        self.v_engine_hint = tk.StringVar()
        self.v_pct = tk.StringVar()
        self.v_speed_txt = tk.StringVar(value="100%")
        self.v_vol_txt = tk.StringVar(value="100")
        self.v_out_pitch = tk.DoubleVar(value=rtts_pitch.SLIDER_NEUTRAL)
        self.v_out_pitch_txt = tk.StringVar(value=str(rtts_pitch.SLIDER_NEUTRAL))
        self.v_stream = tk.BooleanVar(value=True)    # Settings > Character voices: speak while converting
        self.v_char = tk.StringVar()                 # Character menu (RVC voice, or Off)
        self.v_pitch = tk.DoubleVar(value=0)
        self.v_index = tk.DoubleVar(value=75)
        self.v_pitch_txt = tk.StringVar(value="0")
        self.v_index_txt = tk.StringVar(value="75%")
        self.v_profile = tk.StringVar()
        self.v_char_info = tk.StringVar()
        self.v_tone = tk.StringVar(value=tr("Off"))   # RTTS Custom (session 7): Voice Options > Tone
        self.v_tone_note = tk.StringVar()             # ... why it is greyed out
        self.v_guard = tk.BooleanVar(value=True)      # Settings > General > Resource Protection
        self.v_amd = tk.BooleanVar(value=True)        # session 39: Settings > General > Experimental (AMD card)

        r.rowconfigure(0, weight=1)
        outer = ttk.Frame(r, padding=(22, 12, 22, 0))
        outer.grid(row=0, column=0, sticky="nsew")
        outer.columnconfigure(0, weight=1, minsize=self.wrap_px(680))
        outer.rowconfigure(1, weight=1)
        header = ttk.Frame(outer)
        header.grid(row=0, column=0, sticky="ew", pady=(0, 14))
        self.logo = tk.Canvas(header, width=self.wrap_px(33), height=self.wrap_px(33), highlightthickness=0)
        self.logo.pack(side="left")
        identity = ttk.Frame(header)
        identity.pack(side="left", padx=12)
        ttk.Label(identity, text=APP_TITLE, style="Brand.TLabel").grid(row=0, column=0, sticky="w")
        badge = ttk.Frame(identity)
        badge.grid(row=0, column=1, padx=8)
        ttk.Label(badge, text="B E T A", style="Badge.TLabel").pack()
        if CUSTOM_BUILD:
            ttk.Label(badge, text=RPTTS_VERSION, style="Credit.TLabel").pack()
        ttk.Label(identity, text=APP_DESCRIPTION, style="Hint.TLabel").grid(row=1, column=0, columnspan=2, sticky="w")
        ttk.Button(header, text=tr("Settings..."), command=self.open_settings).pack(side="right")
        ttk.Button(header, text=tr("Appearance"), command=self.open_appearance).pack(side="right", padx=8)
        guide = ttk.Menubutton(header, text=tr("Info & guides"))
        self.guide_menu = tk.Menu(guide, tearoff=False, font=ui_font())
        guide.configure(menu=self.guide_menu)
        guide.pack(side="right")
        for label, action in (("Set up Roblox and VB-Cable", lambda: self.open_info("setup")),
                              ("Current voice engine", self.show_engine_details),
                              ("Voice engines on this PC", self.open_engine_overview),
                              ("Tags and expressions", self.open_tags),
                              ("Translation", lambda: self.open_info("translation")),
                              ("Dictionary...", self.open_dictionary),
                              ("Speech muting...", self.open_mute_rules),
                              ("About RPTTS and privacy", lambda: self.open_info("about"))):
            self.guide_menu.add_command(label=tr(label), command=action)
        if CUSTOM_BUILD:
            self.guide_menu.insert_command(0, label=tr("What's New"), command=lambda: self.open_info("whats-new"))
            # session 31 (after Set up Roblox and VB-Cable: ui_check invokes items 0 / 1)
            self.guide_menu.insert_command(2, label=tr("Interactive tutorial"), command=self.start_tutorial)
            self.guide_menu.add_command(label=tr("Help & Support"), command=lambda: self.open_info("help-support"))

        self.pages = nb = ttk.Notebook(outer)
        nb.grid(row=1, column=0, sticky="nsew")
        voice, character, filters, audio, recent = [ttk.Frame(nb, padding=(0, 14, 0, 6)) for _ in range(5)]
        for page, title in ((voice, "Voice"), (character, "Character voices"), (filters, "Filters"),
                            (audio, "Audio & chat"), (recent, "Recent Messages")):
            nb.add(page, text=tr(title))
            page.columnconfigure(0, weight=1)
        nb.enable_traversal()
        voice.columnconfigure(0, weight=1, uniform="half")
        voice.columnconfigure(1, weight=1, uniform="half")
        g1 = ttk.Frame(voice, padding=(0, 0, 16, 0))
        g1.grid(row=0, column=0, rowspan=2, sticky="new")
        g1.columnconfigure(0, weight=1)
        ttk.Label(g1, text=tr("Speaking language"), style="Bold.TLabel").grid(row=0, column=0, sticky="w")
        self.cb_lang = ttk.Combobox(g1, textvariable=self.v_lang, state="readonly",
                                    values=[name for _code, name in LANGUAGES], width=20)
        self.cb_lang.grid(row=1, column=0, sticky="ew", pady=(4, 10))
        translate = ttk.Frame(voice, padding=(16, 0, 0, 0))
        translate.grid(row=1, column=1, sticky="new")
        translate.columnconfigure(0, weight=1)
        # RTTS Custom (session 6): translate what you type (English) into the language picked here
        self.v_translate = tk.BooleanVar(value=False)
        self.v_tr_note = tk.StringVar()
        ttk.Checkbutton(translate, text=tr("Translate my speech"), variable=self.v_translate,
                        command=self.on_translate_toggle).grid(row=0, column=0, sticky="w")
        ttk.Label(translate, text=tr("Type in English. Choose what your listeners hear."),
                  style="Hint.TLabel", wraplength=self.wrap_px(300)).grid(row=1, column=0, sticky="w", pady=(2, 6))
        self.tr_row = ttk.Frame(translate)
        self.tr_row.grid(row=2, column=0, sticky="ew")
        self.tr_row.columnconfigure(2, weight=1)
        # RTTS Custom (session 8): Into: the voice's own language (as before) or another one, which the voice then
        # tries to speak; it never changes the model, the voice or the character voice
        self.v_tr_target = tk.StringVar(value=tr("Same as the voice"))
        ttk.Label(self.tr_row, text=tr("Into:")).grid(row=0, column=0, sticky="w")
        tr_labels = [label for _key, label in self.tr_target_choices()]
        self.cb_tr_target = ttk.Combobox(self.tr_row, textvariable=self.v_tr_target, state="readonly",
                                         values=tr_labels, width=max(len(t) for t in tr_labels) + 1)
        self.cb_tr_target.grid(row=0, column=1, sticky="w", padx=(6, 0))
        self.cb_tr_target.bind("<<ComboboxSelected>>", self.on_tr_target_change)
        ttk.Button(self.tr_row, text=tr("Dictionary..."), command=self.open_dictionary).grid(
            row=0, column=3, sticky="e", padx=(6, 0))
        self.lbl_tr = ttk.Label(self.tr_row, textvariable=self.v_tr_note, justify="left", style="Hint.TLabel",
                                wraplength=1)
        self.lbl_tr.grid(row=1, column=0, columnspan=4, sticky="ew", pady=(2, 0))
        self.lbl_tr.bind("<Configure>", lambda e: self.lbl_tr.configure(wraplength=max(200, e.width)))
        self.tr_actions = ttk.Frame(self.tr_row)
        self.tr_actions.grid(row=2, column=0, columnspan=4, sticky="w", pady=(4, 0))
        self.tr_action = ttk.Button(self.tr_actions)
        self.tr_action.pack(side="left")
        self.tr_details = ttk.Button(self.tr_actions, text=tr("Details"))
        self.tr_row.grid_remove()
        labels = [model_label(e) for e in CATALOG]
        self.cb_model = ttk.Combobox(g1, textvariable=self.v_model, state="readonly", values=labels, width=28)
        self.cb_voice = ttk.Combobox(g1, textvariable=self.v_voice, state="readonly", width=20)
        for row, label, combo in ((2, "Voice engine", self.cb_model), (4, "Speaker", self.cb_voice)):
            ttk.Label(g1, text=tr(label), style="Bold.TLabel").grid(row=row, column=0, sticky="w")
            combo.grid(row=row+1, column=0, sticky="ew", pady=(4, 10))
        hint_box = ttk.Frame(g1)
        hint_box.grid(row=6, column=0, sticky="w")
        ttk.Label(hint_box, textvariable=self.v_engine_hint, justify="left", style="Hint.TLabel",
                  wraplength=self.wrap_px(312)).grid(row=0, column=0, sticky="w")
        # RPTTS 0.9.1: whether the picked model can run on this PC (only when it isn't simply ready)
        self.v_pc_status = tk.StringVar()
        self.lbl_pc_status = ttk.Label(hint_box, textvariable=self.v_pc_status, justify="left", style="Warn.TLabel",
                                       wraplength=self.wrap_px(312))
        self.lbl_pc_status.grid(row=1, column=0, sticky="w", pady=(2, 0))
        self.lbl_pc_status.grid_remove()
        character_line = ttk.Frame(g1)
        character_line.grid(row=8, column=0, sticky="w", pady=(10, 0))
        ttk.Label(character_line, text=tr("Character:"), style="Bold.TLabel").pack(side="left")
        ttk.Label(character_line, textvariable=self.v_char, width=28).pack(side="left", padx=6)
        self.lbl_lang_note = ttk.Label(g1, textvariable=self.v_lang_note, justify="left", style="Warn.TLabel",
                                       wraplength=self.wrap_px(312))
        self.lbl_lang_note.grid(row=7, column=0, sticky="w", pady=(4, 0))
        route = ttk.Frame(audio)
        route.grid(row=0, column=0, sticky="ew")
        route.columnconfigure(0, weight=1)
        ttk.Label(route, text=tr("Where should the voice play?"), style="Title.TLabel").grid(
            row=0, column=0, sticky="w")
        self.cb_out = ttk.Combobox(route, textvariable=self.v_output, state="readonly", width=36)
        self.cb_out.grid(row=1, column=0, sticky="ew", pady=8)
        ttk.Button(route, text=tr("Refresh devices"), command=self.refresh_devices).grid(row=1, column=1, padx=8)
        ttk.Button(route, text=tr("Get VB-Cable"),
                   command=lambda: webbrowser.open("https://vb-audio.com/Cable/")).grid(row=1, column=2)
        ttk.Label(route, text=tr("For voice chat, choose CABLE Input here and CABLE Output as your Roblox microphone."),
                  style="Hint.TLabel").grid(row=2, column=0, columnspan=3, sticky="w")
        ttk.Button(route, text=tr("Setup guide"), command=lambda: self.open_info("setup")).grid(
            row=3, column=0, sticky="w", pady=8)

        # Character voice (RVC): turns the voice above into an imported character's voice before it plays
        ttk.Label(character, text=tr("Give your speaker a character voice"), style="Title.TLabel").grid(
            row=0, column=0, sticky="w")
        gc = ttk.Frame(character, padding=(0, 10))
        gc.grid(row=1, column=0, sticky="ew", pady=(0, 6))
        gc.columnconfigure(1, weight=1)
        ttk.Label(gc, text=tr("Character:")).grid(row=0, column=0, sticky="w", pady=2)
        self.cb_char = ttk.Combobox(gc, textvariable=self.v_char, state="readonly", width=24)
        self.cb_char.grid(row=0, column=1, sticky="ew", padx=(8, 0), pady=2)
        cbf = ttk.Frame(gc)
        cbf.grid(row=0, column=2, sticky="e", padx=(6, 0))
        self.btn_import = ttk.Button(cbf, text=tr("Import..."), command=self.import_character)
        self.btn_import.pack(side="left")
        self.btn_remove = ttk.Button(cbf, text=tr("Remove"), command=self.remove_character)
        self.btn_remove.pack(side="left", padx=(6, 0))
        sf = ttk.Frame(gc)                         # pitch and index strength side by side
        sf.grid(row=1, column=0, columnspan=3, sticky="ew", pady=2)
        sf.columnconfigure(1, weight=1)
        sf.columnconfigure(4, weight=1)
        ttk.Label(sf, text=tr("Pitch")).grid(row=0, column=0, sticky="w")
        sl_pitch = FlatSlider(sf, -24, 24, self.v_pitch, self.on_char_slider)
        sl_pitch.grid(row=0, column=1, sticky="ew", padx=(8, 4))
        ttk.Label(sf, textvariable=self.v_pitch_txt, width=6).grid(row=0, column=2, sticky="w")
        ttk.Label(sf, text=tr("Index strength")).grid(row=0, column=3, sticky="w", padx=(10, 0))
        sl_index = FlatSlider(sf, 0, 100, self.v_index, self.on_char_slider)
        sl_index.grid(row=0, column=4, sticky="ew", padx=(8, 4))
        ttk.Label(sf, textvariable=self.v_index_txt, width=5).grid(row=0, column=5, sticky="w")
        ttk.Label(gc, text=tr("Profile:")).grid(row=2, column=0, sticky="w", pady=(4, 2))
        self.cb_profile = ttk.Combobox(gc, textvariable=self.v_profile, state="readonly", width=24)
        self.cb_profile.grid(row=2, column=1, sticky="ew", padx=(8, 0), pady=(4, 2))
        pbf = ttk.Frame(gc)
        pbf.grid(row=2, column=2, sticky="e", padx=(6, 0), pady=(4, 2))
        ttk.Button(pbf, text=tr("Save..."), command=self.save_profile).pack(side="left")
        ttk.Button(pbf, text=tr("Delete"), command=self.delete_profile).pack(side="left", padx=(6, 0))
        self.lbl_char_info = ttk.Label(gc, textvariable=self.v_char_info, justify="left", style="Hint.TLabel",
                                       wraplength=1)
        self.lbl_char_info.grid(row=3, column=0, columnspan=3, sticky="ew", pady=(2, 0))
        self.lbl_char_info.bind("<Configure>", lambda e: self.lbl_char_info.configure(wraplength=max(200, e.width)))
        self.cb_char.bind("<<ComboboxSelected>>", lambda e: self.on_char_change())
        self.cb_profile.bind("<<ComboboxSelected>>", lambda e: self.on_profile_change())
        ttk.Label(gc, style="Hint.TLabel", wraplength=self.wrap_px(630), text=tr(
            "Choose Off to keep the original speaker. Pitch raises or lowers the voice. Index strength controls "
            "how much detail comes from the imported voice index. Save a profile to reuse this combination."
        )).grid(row=4, column=0, columnspan=3, sticky="w", pady=10)
        self.char_sliders = [sl_pitch, sl_index]

        # Voice options
        g2 = ttk.LabelFrame(voice, text=tr("Voice Options"), padding=(8, 8))
        g2.grid(row=0, column=1, sticky="new", padx=(8, 0), pady=(0, 10))
        g2.columnconfigure(1, weight=1)
        ttk.Label(g2, text=tr("Speed")).grid(row=0, column=0, sticky="w", pady=2)
        sl_speed = FlatSlider(g2, 60, 160, self.v_speed, self.on_slider)
        sl_speed.grid(row=0, column=1, sticky="ew", padx=8, pady=2)
        ttk.Label(g2, textvariable=self.v_speed_txt, width=6).grid(row=0, column=2)
        ttk.Label(g2, text=tr("Volume")).grid(row=1, column=0, sticky="w", pady=2)
        sl_volume = FlatSlider(g2, 0, 100, self.v_volume, self.on_slider)
        sl_volume.grid(row=1, column=1, sticky="ew", padx=8, pady=2)
        ttk.Label(g2, textvariable=self.v_vol_txt, width=6).grid(row=1, column=2)
        # RPTTS 0.9.2: the finished voice raised or lowered (rtts_pitch), with or without a character voice
        ttk.Label(g2, text=tr("Output pitch")).grid(row=2, column=0, sticky="w", pady=2)
        sl_out_pitch = FlatSlider(g2, rtts_pitch.SLIDER_MIN, rtts_pitch.SLIDER_MAX, self.v_out_pitch, self.on_slider)
        sl_out_pitch.grid(row=2, column=1, sticky="ew", padx=8, pady=2)
        sl_out_pitch.bind("<Double-Button-1>", lambda e: sl_out_pitch._key_to(rtts_pitch.SLIDER_NEUTRAL))
        ttk.Label(g2, textvariable=self.v_out_pitch_txt, width=6).grid(row=2, column=2)
        if CUSTOM_BUILD:                   # RTTS Custom (session 7): the speaking tone (Qwen3-TTS 1.7B)
            ttk.Label(g2, text=tr("Tone")).grid(row=3, column=0, sticky="w", pady=2)
            tf = ttk.Frame(g2)
            tf.grid(row=3, column=1, columnspan=2, sticky="ew", padx=8, pady=2)
            self.cb_tone = ttk.Combobox(tf, textvariable=self.v_tone, state="readonly", width=14,
                                        values=[tr(label) for _key, label in TONE_CHOICES])
            self.cb_tone.pack(side="left")
            ttk.Label(tf, textvariable=self.v_tone_note, style="Hint.TLabel").pack(side="left", padx=(8, 0))
            self.cb_tone.bind("<<ComboboxSelected>>", lambda e: self.on_tone_change())
        self.build_filters_tab(filters)
        self.sliders = [sl_speed, sl_volume, sl_out_pitch] + self.char_sliders + self.filter_sliders   # (apply_theme)

        # Chat options
        g3 = ttk.LabelFrame(audio, text=tr("Chat Options"), padding=(10, 6))
        g3.grid(row=3, column=0, sticky="ew", pady=(0, 6))
        ttk.Label(g3, text=tr("Chat key:")).grid(row=0, column=0, sticky="w")
        self.ed_key = ttk.Entry(g3, textvariable=self.v_key, width=6)
        self.ed_key.grid(row=0, column=1, sticky="w", padx=(6, 8))
        ttk.Label(g3, text=tr("Press this in Roblox to open chat")).grid(row=0, column=2, sticky="w")
        self.ed_key.bind("<FocusOut>", lambda e: self.apply_chat_key())
        self.ed_key.bind("<Return>", lambda e: self.apply_chat_key())
        ttk.Checkbutton(g3, text=tr("Only work while Roblox is the active window"),
                        variable=self.v_only, command=self.sync_snap).grid(
            row=1, column=0, columnspan=3, sticky="w", pady=(6, 0))
        ttk.Checkbutton(g3, text=tr(MONITOR_CHECKBOX_LABEL),
                        variable=self.v_mon).grid(row=2, column=0, columnspan=3, sticky="w", pady=(2, 0))
        ttk.Checkbutton(g3, text=tr("A new message stops the one that is playing"),
                        variable=self.v_interrupt).grid(row=3, column=0, columnspan=3, sticky="w", pady=(2, 0))

        # Test
        ttk.Separator(outer).grid(row=2, column=0, sticky="ew", pady=6)
        routing = ttk.Frame(outer)
        routing.grid(row=3, column=0, sticky="ew")
        ttk.Label(routing, text=tr("Output"), style="Badge.TLabel").pack(side="left")
        ttk.Button(routing, text=tr("Change output"), command=lambda: nb.select(audio)).pack(side="right")
        ttk.Label(routing, textvariable=self.v_output, style="Hint.TLabel", width=48).pack(
            side="left", padx=10, fill="x", expand=True)
        g4 = ttk.Frame(outer, padding=(0, 10))
        g4.grid(row=4, column=0, sticky="ew", pady=(0, 6))
        g4.columnconfigure(0, weight=1)
        e = ttk.Entry(g4, textvariable=self.v_test)
        e.grid(row=0, column=0, sticky="ew")
        e.bind("<Return>", lambda ev: self.test_speak())
        ttk.Button(g4, text=tr("Speak"), command=self.test_speak).grid(row=0, column=1, padx=(6, 0))
        g5 = ttk.Frame(recent)
        g5.grid(row=0, column=0, sticky="nsew")
        recent.rowconfigure(0, weight=1)
        g5.rowconfigure(0, weight=1)
        g5.columnconfigure(0, weight=1)
        box = ttk.Frame(g5, style="Field.TFrame", padding=2 * pixel_scale(r))   # sunken box: text + scroll bar
        box.grid(row=0, column=0, sticky="nsew")
        box.rowconfigure(0, weight=1)
        box.columnconfigure(0, weight=1)
        self.txt_log = tk.Text(box, height=4, width=46, wrap="word", state="disabled", font=ui_font(),
                               relief="flat", borderwidth=0, highlightthickness=0, padx=4, pady=2)
        sb = ttk.Scrollbar(box, orient="vertical", command=self.txt_log.yview)
        self.txt_log.configure(yscrollcommand=sb.set)
        self.txt_log.grid(row=0, column=0, sticky="nsew")
        sb.grid(row=0, column=1, sticky="ns")

        # Buttons
        bb = ttk.Frame(outer)
        bb.grid(row=6, column=0, sticky="ew", pady=(0, 8))
        for c in range(2):
            bb.columnconfigure(c, weight=1)
        # Start / Stop are filled by state (show_run_state picks their styles): Start accent while running, Stop
        # muted red while stopped, the other one an ordinary button.
        self.btn_start = ttk.Button(bb, command=self.start_app, style=run_styles(self.running)[0])
        self.btn_start.grid(row=0, column=0, sticky="ew", padx=(0, 4))
        self.btn_stop = ttk.Button(bb, command=self.stop_app, style=run_styles(self.running)[1])
        self.btn_stop.grid(row=0, column=1, sticky="ew", padx=4)
        self.update_hotkey_labels()
        ttk.Button(bb, text=tr("Save Settings"), command=self.save_settings).grid(row=0, column=2, sticky="ew", padx=4)
        # Download progress: at the bottom, just above the status bar. Percentage and speed on the left.
        # Only shown while a voice file is downloading (show_progress_row); the window shrinks back after.
        pf = self.pf = ttk.Frame(r, padding=(12, 0, 12, 6))
        pf.grid(row=1, column=0, sticky="ew")
        pf.columnconfigure(1, weight=1)
        ttk.Label(pf, textvariable=self.v_pct, width=19).grid(row=0, column=0, sticky="w")
        self.pb = ttk.Progressbar(pf, orient="horizontal", mode="determinate", maximum=100)
        self.pb.grid(row=0, column=1, sticky="ew")
        pf.grid_remove()

        sf = ttk.Frame(r, padding=(22, 2, 22, 12))
        sf.grid(row=2, column=0, sticky="ew")
        sf.columnconfigure(0, weight=1)
        ttk.Label(sf, textvariable=self.v_status, wraplength=self.wrap_px(515),
                  style="Status.TLabel", anchor="w").grid(row=0, column=0, sticky="ew")
        ttk.Label(sf, text="Custom build of RTTS", style="Credit.TLabel").grid(row=0, column=1, sticky="e")

        self.cb_voice.bind("<<ComboboxSelected>>", self.on_voice_change)
        self.cb_model.bind("<<ComboboxSelected>>", self.on_model_change)
        self.cb_lang.bind("<<ComboboxSelected>>", self.on_language_change)
        default = CATALOG_BY_ID[DEFAULT_MODEL]
        self.v_model.set(model_label(default))
        self.fill_voice_list(catalog_voices(default, DEFAULT_LANGUAGE), prefer=DEFAULT_VOICE)
        self.fill_devices(self.v_output.get())

    # ---------------- look: icon, light/dark theme, settings window ----------------
    def apply_icon(self, win):
        """Use the beta waveform icon in source and packaged windows."""
        ico = resource_path("rptts.ico")
        if IS_WIN and ico is not None:
            try:
                win.iconbitmap(str(ico))
            except Exception:
                log_error(traceback.format_exc())

    def current_theme(self):
        """(colours, key) of the chosen theme. "system" follows Windows; "custom" is built from the picked colour."""
        key = self.v_theme.get()
        if key == "system":
            key = "midnight" if system_uses_dark() else "classic"
        if key == "custom":
            accent = self.v_custom_accent.get()
            accent = accent.upper() if HEX_COLOR.match(accent) else DEFAULTS["custom_accent"]
            base = "dark" if self.v_custom_base.get() == "dark" else "light"
            return custom_theme(accent, base), "custom-%s-%s" % (accent[1:].lower(), base)
        if key not in THEMES:
            key = DEFAULT_THEME
        return THEMES[key], key

    def apply_theme(self):
        t, key = self.current_theme()
        self.theme = t
        st = ttk.Style(self.root)
        for image, colour in zip(self.tab_fills, ("face", "light2", "hot")):
            image.put(t[colour], to=(0, 0, 8, 8))
        self.tab_fills[1].put(t["heading"], to=(0, 6, 8, 8))
        style_theme(st, t)
        self.logo.configure(bg=t["face"])
        rptts_ui.mark(self.logo, t["heading"])
        self.guide_menu.configure(bg=t["field"], fg=t["text"], activebackground=t["accent"],
                                  activeforeground=on_color(t["accent"]))
        self.root.configure(bg=t["face"])
        for s in self.sliders:
            s.set_theme(t)
        self.txt_log.configure(bg=t["field"], fg=t["text"], insertbackground=t["text"],
                               selectbackground=t["accent_dark"], selectforeground=on_color(t["accent_dark"]),
                               inactiveselectbackground=t["accent_dark"])
        tags_open = getattr(self, "tags_text", None) is not None and self.tags_text.winfo_exists()
        if tags_open:
            self.tags_win.configure(bg=t["face"])
            set_titlebar_dark(self.tags_win, t["dark"])
            self.style_tags_text(t)
        # the drop-down list of the comboboxes is a plain Tk listbox
        combos = [self.cb_lang, self.cb_voice, self.cb_model, self.cb_out, self.cb_char, self.cb_profile, self.cb_tr_target, self.cb_tone]
        if self.tiles:                     # Settings is open: its menus too
            combos += [self.cb_base, self.cb_ui_lang, self.cb_rvc_device]
        if tags_open:
            combos.append(self.cb_tags)
        for cb in combos:
            try:
                lb = "%s.f.l" % self.root.tk.call("ttk::combobox::PopdownWindow", cb)
                self.root.tk.call(lb, "configure", "-background", t["field"], "-foreground", t["text"],
                                  "-selectbackground", t["accent_dark"],
                                  "-selectforeground", on_color(t["accent_dark"]), "-font", ui_font())
            except Exception:
                pass
        set_titlebar_dark(self.root, t["dark"])
        if self.settings_win is not None and self.settings_win.winfo_exists():
            self.settings_win.configure(bg=t["face"])
            set_titlebar_dark(self.settings_win, t["dark"])
            self.update_tiles()
        if getattr(self, "tutorial", None) is not None:      # session 31
            self.tutorial.restyle()

    def wrap_px(self, px):
        """A label's wrap width for `px` at 100 % display scaling, grown with Windows' scaling like the text is
        (RTTS Custom, session 8: a fixed width in pixels wrapped the Settings text into 2.3x the lines at 175 %)."""
        return int(round(px * max(1.0, self.root.winfo_fpixels("1i") / 96.0)))

    def open_settings(self):
        if self.settings_win is not None and self.settings_win.winfo_exists():
            self.settings_win.lift()
            self.settings_win.focus_force()
            return
        w = tk.Toplevel(self.root)
        self.settings_win = w
        w.title(tr("%s - Settings") % APP_TITLE)
        w.resizable(False, False)
        w.transient(self.root)
        self.apply_icon(w)
        w.protocol("WM_DELETE_WINDOW", self.close_settings)

        outer = ttk.Frame(w, padding=(12, 8, 12, 8))
        outer.grid(row=0, column=0)
        nb = ttk.Notebook(outer)
        nb.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        self.settings_pages = nb
        general = ttk.Frame(nb, padding=(8, 8, 8, 2))
        appearance = ttk.Frame(nb, padding=(8, 8, 8, 2))
        keybinds = ttk.Frame(nb, padding=(8, 8, 8, 2))
        characters = ttk.Frame(nb, padding=(8, 8, 8, 2))
        models = ttk.Frame(nb, padding=(8, 8, 8, 2))
        nb.add(general, text=tr("General"))
        nb.add(appearance, text=tr("Appearance"))
        nb.add(keybinds, text=tr("Keybinds"))
        nb.add(characters, text=tr("Character voices"))
        nb.add(models, text=tr("Models and Languages"))     # session 32 (page 4: the tutorial selects it by number)
        characters.columnconfigure(0, weight=1)
        self.build_appearance_tab(appearance)
        self.build_keybinds_tab(keybinds)
        self.build_models_tab(models)
        nb.bind("<<NotebookTabChanged>>", lambda _e: self.refresh_models_tab() if nb.index("current") == 4 else None,
                add="+")
        # RTTS Custom (session 8): General in two columns, and wrap widths that grow with Windows' display scaling.
        # Stacked, with fixed 380-pixel text columns, the window was 1059 px tall at 100 % and 2392 px at 175 %: it
        # didn't fit a 1366x768 screen, nor 1920x1080 at any scaling (benchmarks/checks/window_fit.py)
        wl = self.wrap_px
        # session 42: General's text columns are 480 px wide at 100 % (were 380), and the AMD setting has a frame of
        # its own in whichever column is shorter: the window was 723 px tall of a 1366x768 screen's 720 at 100 % and
        # 1019 of 1008 at 1920x1080 150 % (Hindi / Arabic / Chinese fonts: up to 797 / 1112), and ~45 / 75 px more
        # with the AMD setting in Experimental (benchmarks/checks/window_fit.py, also with RPTTS_TEST_GPU)
        gw = wl(480)
        left, right = ttk.Frame(general), ttk.Frame(general)
        left.grid(row=0, column=0, sticky="new")
        right.grid(row=0, column=1, sticky="new", padx=(10, 0))
        left.columnconfigure(0, weight=1)
        right.columnconfigure(0, weight=1)

        g1 = ttk.LabelFrame(left, text=tr("Language"), padding=(10, 6))
        g1.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        ttk.Label(g1, text=branded("RTTS in:")).grid(row=0, column=0, sticky="w")
        choices = [tr("Match Windows")] + [name for _code, name in UI_LANGUAGES]
        self.cb_ui_lang = ttk.Combobox(g1, values=choices, state="readonly", width=22)
        self.cb_ui_lang.set(self.ui_language_name(self.ui_language_setting))
        self.cb_ui_lang.grid(row=0, column=1, sticky="w", padx=(8, 0))
        self.cb_ui_lang.bind("<<ComboboxSelected>>", self.on_ui_language_change)
        ttk.Label(g1, style="Hint.TLabel", wraplength=gw, justify="left",
                  text=branded("The language of RTTS's buttons and messages. The language the voice speaks is "
                          "picked in the main window, under Voice.")).grid(row=1, column=0, columnspan=2,
                                                                          sticky="w", pady=(4, 0))

        g2 = ttk.LabelFrame(left, text=tr("Window"), padding=(10, 6))
        g2.grid(row=1, column=0, sticky="ew", pady=(0, 6))
        ttk.Checkbutton(g2, text=tr("Keep this window on top of other windows"),
                        variable=self.v_top, command=self.on_topmost_change).grid(row=0, column=0, sticky="w")

        g3 = ttk.LabelFrame(left, text=tr("Experimental"), padding=(10, 6))
        g3.grid(row=2, column=0, sticky="ew", pady=(0, 6))
        ttk.Checkbutton(g3, text=tr('Roblox types a "/" in the chat box when I press "/"'),
                        variable=self.v_slash, command=self.on_slash_change).grid(row=0, column=0, sticky="w")
        ttk.Label(g3, text=branded('Lets RTTS skip emote commands such as "/e dance" instead of speaking them.'),
                  wraplength=gw, justify="left").grid(row=1, column=0, sticky="w", pady=(2, 0))
        ttk.Label(g3, style="Warn.TLabel", wraplength=gw, justify="left",
                  text=tr("Warning: this might not work. Most versions of Roblox do not type the \"/\", "
                          "and if yours doesn't, none of your messages will be spoken. "
                          "If that happens, turn this off.")).grid(row=2, column=0, sticky="w", pady=(4, 0))
        ttk.Checkbutton(g3, text=tr("Skip emojis"), variable=self.v_emoji,
                        command=self.save_ui_prefs).grid(row=3, column=0, sticky="w", pady=(10, 0))
        ttk.Label(g3, text=tr("Emojis are left out instead of being read out. A message that is only emojis "
                              "isn't spoken."), wraplength=gw, justify="left").grid(row=4, column=0, sticky="w",
                                                                                         pady=(2, 0))
        ttk.Checkbutton(g3, text=tr("Don't speak roleplay actions (*like this*)"), variable=self.v_actions,
                        command=self.on_mute_actions).grid(row=5, column=0, sticky="w", pady=(10, 0))
        ttk.Label(g3, text=tr("Text between asterisks is left out of speech and translation; the chat message itself "
                              "stays as you typed it. A message that is only actions isn't spoken."),
                  wraplength=gw, justify="left").grid(row=6, column=0, sticky="w", pady=(2, 0))
        ttk.Button(g3, text=tr("Speech muting rules..."), command=self.open_mute_rules).grid(
            row=7, column=0, sticky="w", pady=(6, 0))
        ttk.Label(g3, text=tr("Your own markers: mute a message that starts or ends with one, such as // or OOC:, or "
                              "the text between two, such as (( and )). With a preview."),
                  wraplength=gw, justify="left").grid(row=8, column=0, sticky="w", pady=(2, 0))

        gr = ttk.LabelFrame(characters, text=tr("Character voices (RVC)"), padding=(10, 6))
        gr.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        ttk.Label(gr, text=tr("Run them on:")).grid(row=0, column=0, sticky="w")
        labels = [tr(RVC_AMD_LABEL if key == "cuda" and on_amd("rvc") else label) for key, label in RVC_DEVICES]
        self.cb_rvc_device = ttk.Combobox(gr, values=labels, state="readonly", width=34)
        self.cb_rvc_device.set(labels[next((i for i, (k, _l) in enumerate(RVC_DEVICES) if k == self.rvc_device), 0)])
        self.cb_rvc_device.grid(row=0, column=1, sticky="w", padx=(8, 0))
        self.cb_rvc_device.bind("<<ComboboxSelected>>", self.on_rvc_device_change)
        ttk.Checkbutton(gr, text=tr("Speak while converting (Orpheus and the PyTorch voices)"), variable=self.v_stream,
                        command=self.on_stream_change).grid(row=1, column=0, columnspan=2, sticky="w", pady=(6, 0))
        ttk.Label(gr, text=tr("Speed preset:")).grid(row=2, column=0, sticky="w", pady=(6, 0))
        self.cb_preset = ttk.Combobox(gr, values=[tr(label) for _key, label in rtts_stream.PRESET_CHOICES],
                                      state="readonly", width=34)
        self.cb_preset.set(tr(dict(rtts_stream.PRESET_CHOICES)[self.perf_preset]))
        self.cb_preset.grid(row=2, column=1, sticky="w", padx=(8, 0), pady=(6, 0))
        self.cb_preset.bind("<<ComboboxSelected>>", self.on_preset_change)
        rbf = ttk.Frame(gr)
        rbf.grid(row=3, column=0, columnspan=2, sticky="w", pady=(6, 0))
        ttk.Button(rbf, text=tr("Open voices folder"),
                   command=lambda: self.open_folder(self.character.library.folder)).pack(side="left")
        ttk.Button(rbf, text=tr("Open worker log"),
                   command=lambda: self.open_folder(self.character.log_path)).pack(side="left", padx=(6, 0))
        ttk.Label(gr, style="Hint.TLabel", wraplength=wl(380), justify="left",
                  text=tr("Character voices run on this PC in a separate helper process that RPTTS starts and stops "
                          "itself. Your AMD graphics card is used through ROCm (experimental); if it can't be, the "
                          "processor is used, which is much slower. With speaking while converting off, each message "
                          "is converted whole before it plays.") if on_amd("rvc") else
                  branded("Character voices run on this PC in a separate helper process that RTTS starts and stops "
                          "itself. NVIDIA graphics cards are used when they work; otherwise the processor is used, "
                          "which is much slower. Speaking while converting needs an NVIDIA card; with it off, each "
                          "message is converted whole before it plays (as before).")).grid(
            row=4, column=0, columnspan=2, sticky="w", pady=(6, 0))
        if CUSTOM_BUILD:
            ttk.Label(gr, style="Hint.TLabel", wraplength=wl(380), justify="left",
                      text=tr("The speed preset applies to Orpheus and the PyTorch voices, with or without a "
                              "character voice. Gaming: the graphics card is woken only when the chat box opens "
                              "(not while you type), 0.3 s more speech is ready before it plays, and the helpers "
                              "run at normal priority. Performance starts soonest. To leave a game more video "
                              "memory, pick Chatterbox Nano or Turbo, or Qwen3-TTS 1.7B int8 instead of 1.7B.")).grid(
                row=5, column=0, columnspan=2, sticky="w", pady=(6, 0))

        g4 = ttk.LabelFrame(right, text=tr("About and updates"), padding=(10, 6))
        g4.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        if CUSTOM_BUILD:
            ttk.Label(g4, text="%s %s  ·  Beta" % (APP_TITLE, RPTTS_VERSION), style="Bold.TLabel").grid(
                row=0, column=0, sticky="w")
            ttk.Label(g4, wraplength=gw, justify="left",
                      text=tr("Based on RTTS %s. No data collection: nothing you type leaves this PC.")
                      % APP_VERSION).grid(row=1, column=0, sticky="w", pady=(2, 0))
            bf = ttk.Frame(g4)
            bf.grid(row=2, column=0, sticky="w", pady=(6, 0))
            ttk.Button(bf, text=tr("Check for updates"),
                       command=lambda: self.start_update_check(manual=True)).pack(side="left")
            ttk.Button(bf, text=tr("About RPTTS"), command=lambda: self.open_info("about")).pack(
                side="left", padx=(6, 0))
            if not UPDATES_ENABLED:
                # a test build kept off the public update channel: the update ticks would do nothing, so say so
                ttk.Label(g4, style="Hint.TLabel", wraplength=gw, justify="left",
                          text=self.test_build_update_text()).grid(row=3, column=0, sticky="w", pady=(8, 0))
        if CUSTOM_BUILD and UPDATES_ENABLED:
            ttk.Checkbutton(g4, text=tr("Check for updates when RPTTS starts"), variable=self.v_check,
                            command=self.save_ui_prefs).grid(row=3, column=0, sticky="w", pady=(8, 0))
            ttk.Checkbutton(g4, text=tr("Install updates automatically"), variable=self.v_auto,
                            command=self.save_ui_prefs).grid(row=4, column=0, sticky="w", pady=(2, 0))
            ttk.Label(g4, style="Hint.TLabel", wraplength=gw, justify="left",
                      text=tr("The check asks GitHub for the latest RPTTS release. GitHub sees your IP address, as "
                              "with any website; nothing else is sent. Automatic installs skip the question.")).grid(
                row=5, column=0, sticky="w", pady=(2, 0))
        elif not CUSTOM_BUILD:
            ttk.Label(g4, text="RTTS %s" % APP_VERSION, style="Bold.TLabel").grid(row=0, column=0, sticky="w")
            bf = ttk.Frame(g4)
            bf.grid(row=1, column=0, sticky="w", pady=(4, 0))
            ttk.Button(bf, text=tr("Check for updates"), command=lambda: self.start_update_check(manual=True)).pack(side="left")
            ttk.Button(bf, text=tr("GitHub page"), command=lambda: webbrowser.open(REPO_URL)).pack(side="left", padx=(6, 0))
            ttk.Checkbutton(g4, text=tr("Install updates automatically"), variable=self.v_auto,
                            command=self.save_ui_prefs).grid(row=2, column=0, sticky="w", pady=(8, 0))
            ttk.Label(g4, text=branded("RTTS checks GitHub for a new version every time it starts. With this on, it updates "
                                  "without asking first."), wraplength=gw, justify="left").grid(
                row=3, column=0, sticky="w", pady=(2, 0))
            ttk.Checkbutton(g4, text=tr("Send anonymous voice stats"), variable=self.v_stats,
                            command=self.save_ui_prefs).grid(row=4, column=0, sticky="w", pady=(8, 0))
            ttk.Label(g4, text=tr("Only which voice you use is sent, so popular voices can be improved. Nothing you type "
                                  "is ever sent."), wraplength=gw, justify="left").grid(
                row=5, column=0, sticky="w", pady=(2, 0))

        if CUSTOM_BUILD:
            g5 = ttk.LabelFrame(right, text=tr("Diagnostics"), padding=(10, 6))
            g5.grid(row=1, column=0, sticky="ew", pady=(0, 6))
            ttk.Checkbutton(g5, text=tr("Record performance diagnostics"), variable=self.v_diag,
                            command=self.on_diag_change).grid(row=0, column=0, sticky="w")
            dbf = ttk.Frame(g5)
            dbf.grid(row=1, column=0, sticky="w", pady=(4, 0))
            ttk.Button(dbf, text=tr("Open folder"), command=lambda: self.open_folder(DIAG_DIR)).pack(side="left")
            ttk.Button(dbf, text=tr("Make report"), command=self.make_diag_report).pack(side="left", padx=(6, 0))
            ttk.Label(g5, style="Hint.TLabel", wraplength=gw, justify="left",
                      text=tr("Saves how long each message took at each step and, every 5 seconds, the graphics "
                              "card and memory use, to find slowdowns in long sessions. What you type is never "
                              "saved, so the files can be shared.")).grid(row=2, column=0, sticky="w", pady=(4, 0))
            # RTTS Custom (session 7): Resource Protection (rtts_guard)
            g6 = ttk.LabelFrame(right, text=tr("Resource Protection"), padding=(10, 6))
            g6.grid(row=2, column=0, sticky="ew", pady=(0, 6))
            ttk.Checkbutton(g6, text=tr("Warn me when the graphics card is overloaded"), variable=self.v_guard,
                            command=self.on_guard_change).grid(row=0, column=0, sticky="w")
            ttk.Label(g6, style="Hint.TLabel", wraplength=gw, justify="left",
                      text=branded("While RTTS is in use: if its graphics memory is pushed into system RAM, speech "
                              "stalls or the card runs out of memory for 5 seconds, a small notice offers a lighter "
                              "voice engine, a pause or to carry on. It never takes the keyboard from your game. A "
                              "precaution: it can't prevent every graphics driver problem.")).grid(
                row=1, column=0, sticky="w", pady=(4, 0))
        if amd_relevant():           # session 39: only on a PC with a Radeon card worth using (or an AMD build set up)
            # (session 42: a second Experimental frame, so "Settings > General > Experimental > Use my AMD graphics
            # card" still holds, at the end of the shorter column; the tutorial points at the first one)
            g7 = ttk.LabelFrame(general, text=tr("Experimental"), padding=(10, 6))
            ttk.Checkbutton(g7, text=tr("Use my AMD graphics card (experimental)"), variable=self.v_amd,
                            command=self.on_amd_change).grid(row=0, column=0, sticky="w")
            ttk.Label(g7, text=tr(self.amd_hint()), wraplength=gw, justify="left").grid(
                row=1, column=0, sticky="w", pady=(2, 0))
            general.update_idletasks()
            col = right if right.winfo_reqheight() <= left.winfo_reqheight() else left
            g7.grid(in_=col, row=9, column=0, sticky="ew", pady=(0, 6))
            g7.lift(col)

        # (session 42: the note sits between the buttons, a row less: every page is ~25 px shorter at 100 %)
        ttk.Label(outer, text=tr("Changes here are saved automatically.")).grid(row=2, column=0)
        ttk.Button(outer, text=tr("Reset Settings"), command=self.reset_settings).grid(row=2, column=0, sticky="w")
        ttk.Button(outer, text=tr("Close"), command=self.close_settings).grid(row=2, column=0, sticky="e")

        self.root.update_idletasks()
        w.geometry("+%d+%d" % (self.root.winfo_x() + 40, self.root.winfo_y() + 40))
        self.apply_theme()
        w.focus_force()

    def open_appearance(self):
        self.open_settings()
        self.settings_pages.select(1)

    def build_appearance_tab(self, tab):
        tab.columnconfigure(0, weight=1)
        g = ttk.LabelFrame(tab, text=tr("Theme"), padding=(10, 6))
        g.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        self.tiles = {}
        self.tile_labels = {}
        for i, key in enumerate(THEME_TILES):
            cell = ttk.Frame(g)
            cell.grid(row=i // 3, column=i % 3, padx=4, pady=(2, 6))
            tile = self.tiles[key] = ThemeTile(cell, key, self.pick_theme)
            tile.grid(row=0, column=0)
            lbl = self.tile_labels[key] = ttk.Label(cell, text=self.theme_name(key), cursor="hand2")
            lbl.grid(row=1, column=0, pady=(2, 0))
            lbl.bind("<Button-1>", lambda e, k=key: self.pick_theme(k))

        g2 = ttk.LabelFrame(tab, text=tr("Custom theme"), padding=(10, 6))
        g2.grid(row=0, column=1, sticky="new", padx=(12, 0))
        g2.columnconfigure(1, weight=1)
        ttk.Label(g2, text=tr("Base:")).grid(row=0, column=0, sticky="w")
        self.cb_base = ttk.Combobox(g2, values=(tr("Light"), tr("Dark")), state="readonly", width=6)
        self.cb_base.set(tr("Dark") if self.v_custom_base.get() == "dark" else tr("Light"))
        self.cb_base.bind("<<ComboboxSelected>>", lambda e: self.set_custom_base(self.cb_base.get()))
        self.cb_base.grid(row=0, column=1, sticky="ew", padx=(8, 0))
        self.wheel = rptts_ui.ColourWheel(g2, self.wrap_px(180), self.set_accent, tr)
        self.wheel.grid(row=1, column=0, columnspan=2, sticky="ew", pady=8)
        ttk.Label(g2, style="Hint.TLabel", wraplength=self.wrap_px(245),
                  text=tr("Drag around the wheel to pick a colour. Move toward the centre for softer shades.")
                  ).grid(row=2, column=0, columnspan=2, sticky="w")
        self.update_tiles()

    @staticmethod
    def theme_name(key):
        return tr({"system": "Match Windows", "custom": "Custom"}.get(key) or THEMES[key]["name"])

    def update_tiles(self):
        """Refresh the palette previews, selection and wheel."""
        if not self.tiles:
            return
        try:
            chosen = self.v_theme.get()
            accent = self.v_custom_accent.get()
            custom = custom_theme(accent if HEX_COLOR.match(accent) else DEFAULTS["custom_accent"],
                                  self.v_custom_base.get())
            for key, tile in self.tiles.items():
                preview = custom if key == "custom" else THEMES.get(key, THEMES["classic"])
                tile.update_look(self.theme, preview, key == chosen)
                self.tile_labels[key].configure(style="Bold.TLabel" if key == chosen else "TLabel")
            self.cb_base.set(tr("Dark") if self.v_custom_base.get() == "dark" else tr("Light"))
            self.wheel.sync(custom["accent"], self.theme["face"])
        except tk.TclError:                # the Settings window is closing
            pass

    def pick_theme(self, key):
        self.v_theme.set(key)
        self.on_theme_change()

    def set_accent(self, colour):
        self.v_custom_accent.set(colour)
        self.pick_theme("custom")

    def set_custom_base(self, label):
        self.v_custom_base.set("dark" if label == tr("Dark") else "light")
        self.pick_theme("custom")

    @staticmethod
    def ui_language_name(code):
        """What the Settings > Language menu shows for a ui_language setting ("" = match Windows)."""
        return dict(UI_LANGUAGES).get(code) or tr("Match Windows")

    def on_ui_language_change(self, _event=None):
        """A new language for RTTS's text: it applies when RTTS starts, so offer to restart now."""
        name = self.cb_ui_lang.get()
        code = next((c for c, n in UI_LANGUAGES if n == name), "")
        if code == self.ui_language_setting:
            return
        if not messagebox.askyesno(APP_TITLE, branded("RTTS restarts to change its language. Restart now?"),
                                   parent=self.settings_win or self.root):
            self.cb_ui_lang.set(self.ui_language_name(self.ui_language_setting))
            return
        self.ui_language_setting = code
        self.save_ui_prefs()
        self.restart_app()

    def restart_app(self):
        """Start a new RTTS, then close this one (the new one waits for nothing: settings are already saved)."""
        args = [sys.executable] if FROZEN else [sys.executable, str(Path(__file__).resolve())]
        try:
            subprocess.Popen(args, cwd=str(APP_DIR), close_fds=True,
                             creationflags=getattr(subprocess, "DETACHED_PROCESS", 0)
                             | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
        except Exception as e:
            log_error(traceback.format_exc())
            messagebox.showerror(APP_TITLE, branded("Couldn't restart RTTS. Close it and open it again.\n\n%s") % e)
            return
        self.on_close()

    def build_keybinds_tab(self, tab):
        g = ttk.LabelFrame(tab, text=tr("Start / Stop"), padding=(10, 6))
        g.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        tab.columnconfigure(0, weight=1)
        self.bind_btns = {}
        self.v_bind = {}
        for row, (which, label) in enumerate((("start", branded("Start RTTS:")), ("stop", branded("Stop RTTS:")))):
            ttk.Label(g, text=label).grid(row=row, column=0, sticky="w", pady=2)
            v = self.v_bind[which] = tk.StringVar(value=key_display(self.hotkeys[which]))
            ttk.Label(g, textvariable=v, width=16).grid(row=row, column=1, sticky="w", padx=(8, 8))
            b = self.bind_btns[which] = ttk.Button(g, text=tr("Change..."), command=lambda x=which: self.begin_bind(x))
            b.grid(row=row, column=2, pady=2)
        ttk.Label(g, wraplength=self.wrap_px(380), justify="left", style="Hint.TLabel",
                  text=branded("Click Change, then press the key you want (Esc cancels). These keys work in every "
                          "program, even while RTTS is in the background, and the program you're in still "
                          "gets the key too.")).grid(row=2, column=0, columnspan=3, sticky="w", pady=(6, 0))
        # RPTTS 0.9.2 phase 3: an optional key for Translate my speech
        gt = ttk.LabelFrame(tab, text=tr("Translation"), padding=(10, 6))
        gt.grid(row=1, column=0, sticky="ew", pady=(0, 6))
        ttk.Label(gt, text=tr("Translate my speech on / off:")).grid(row=0, column=0, sticky="w", pady=2)
        v = self.v_bind["translate"] = tk.StringVar(value=self.hotkey_text("translate"))
        ttk.Label(gt, textvariable=v, width=16).grid(row=0, column=1, sticky="w", padx=(8, 8))
        b = self.bind_btns["translate"] = ttk.Button(gt, text=tr("Change..."),
                                                     command=lambda: self.begin_bind("translate"))
        b.grid(row=0, column=2, pady=2)
        ttk.Button(gt, text=tr("Clear"), command=self.clear_translate_key).grid(row=0, column=3, padx=(6, 0), pady=2)
        ttk.Label(gt, wraplength=self.wrap_px(380), justify="left", style="Hint.TLabel",
                  text=tr("Ticks or unticks Translate my speech, also while you play. The next message you send "
                          "uses the new setting.")).grid(row=1, column=0, columnspan=4, sticky="w", pady=(6, 0))
        ttk.Label(tab, wraplength=self.wrap_px(400), justify="left",
                  text=tr("The chat key is set in the main window, under Chat Options.")).grid(
            row=2, column=0, sticky="w", pady=(0, 6))

    def hotkey_text(self, which):
        k = self.hotkeys.get(which)
        return key_display(k) if k is not None else tr("Not set")

    def clear_translate_key(self):
        """RPTTS 0.9.2 phase 3: no Translate key."""
        if self.binding == "translate":
            self.end_bind()
        self.hotkeys["translate"] = None
        if "translate" in self.v_bind:
            self.v_bind["translate"].set(self.hotkey_text("translate"))
        self.sync_snap()
        self.save_ui_prefs()

    def toggle_translation_key(self):
        """RPTTS 0.9.2 phase 3: the Translate key ticks / unticks Translate my speech (Tk thread). It is pressed during
        play, so it never opens a window: a language whose model isn't installed yet is only named in the status bar."""
        if self.closing:
            return
        on = not self.v_translate.get()
        if on:
            mid = rtts_translate.model_for(self.translation_target())
            if mid and not rtts_translate.installed(MODEL_DIR, mid):
                self.set_status(tr("Translation isn't set up for that language yet: tick Translate my speech in "
                                   "RPTTS once to download it"))
                return
        self.v_translate.set(on)
        self.on_translate_toggle()
        self.set_status(tr("Translate my speech: on") if on else tr("Translate my speech: off"))

    def begin_bind(self, which):
        """Wait for the next key press to become the Start or Stop key (clicking Change again cancels)."""
        if self.binding == which:
            self.end_bind()
            return
        self.binding = which
        for w, b in self.bind_btns.items():
            b.configure(text=tr("Press a key...") if w == which else tr("Change..."))
        self.settings_win.focus_set()      # so the key you press doesn't also work a button in this window

    def end_bind(self):
        self.binding = None
        for b in self.bind_btns.values():
            try:
                b.configure(text=tr("Change..."))
            except tk.TclError:            # the Settings window is already gone
                pass

    def on_bind_key(self, which, key):
        """The key pressed after Change was clicked. Runs on the Tk thread."""
        self.end_bind()
        win = self.settings_win
        if win is None or not win.winfo_exists() or key == keyboard.Key.esc:
            return
        name = hotkey_name(key)
        shown = key_display(key)
        if name is None and which == "translate":
            messagebox.showwarning(
                APP_TITLE,
                tr("%s can't be used as the Translate key.\n\nIt works in every program, so a key you type, move or "
                   "edit chat with would keep switching translation.\n\nPick a key like F1-F12, Insert or Pause.")
                % shown, parent=win)
            return
        if name is None:
            messagebox.showwarning(
                APP_TITLE,
                branded("%s can't be used as a Start / Stop key.\n\nThese keys work in every program, so a key you "
                   "type, move or edit chat with would keep starting or stopping RTTS.\n\n"
                   "Pick a key like F1-F12, Insert or Pause.") % shown, parent=win)
            return
        if key == self.hotkeys[which]:
            return
        other = next((o for o, k in self.hotkeys.items() if o != which and k is not None and k == key), None)
        if other is not None:
            messagebox.showwarning(APP_TITLE, tr("%s is already your %s key.") % (shown, tr(other.capitalize())), parent=win)
            return
        if self.snap["keyspec"] == ("key", key):
            messagebox.showwarning(
                APP_TITLE, tr("%s is your chat key. Pick another key, or change the chat key first.") % shown, parent=win)
            return
        if name in ROBLOX_KEYS:
            if not messagebox.askyesno(
                    APP_TITLE,
                    tr("This keybind is already in use.\n\n%s is a Roblox key (it %s), and Roblox still gets the key "
                       "when you press it.\n\nAre you sure you want to use it? (Not recommended)")
                    % (shown, tr(ROBLOX_KEYS[name])), icon="warning", default="no", parent=win):
                return
        self.hotkeys[which] = key
        self.v_bind[which].set(shown)
        self.sync_snap()
        self.update_hotkey_labels()   # (Start / Stop buttons; the Translate key has none)
        self.save_ui_prefs()
        self.refresh_ready_status()

    def update_hotkey_labels(self):
        self.btn_start.configure(text=tr("Start (%s)") % key_display(self.hotkeys["start"]))
        self.btn_stop.configure(text=tr("Stop (%s)") % key_display(self.hotkeys["stop"]))

    def close_settings(self):
        self.end_bind()
        if self.settings_win is not None:
            try:
                self.settings_win.destroy()
            except Exception:
                pass
        self.settings_win = None
        self.tiles = {}
        self.wheel = None

    def confirm_large_model(self, entry):
        """The "are you sure" popup before a large (1B+) model's first download, with a check of this PC.

        Returns True to go ahead. Warnings never block it (the button becomes "Use anyway"); only a lack of
        disk space does, because the download couldn't finish."""
        checks, download, can = large_model_check(entry)
        warned = any(c.level == "warn" for c in checks)
        dark = self.theme["dark"]
        parent = self.root
        win = tk.Toplevel(parent)
        win.withdraw()
        win.title(tr("%s - Large model") % APP_TITLE)
        win.resizable(False, False)
        win.transient(parent)
        self.apply_icon(win)
        win.configure(bg=self.theme["face"])
        answer = []

        def finish(ok):
            answer.append(ok)
            win.destroy()

        f = ttk.Frame(win, padding=(18, 14, 18, 14))
        f.grid(row=0, column=0, sticky="nsew")
        f.columnconfigure(1, weight=1)
        ttk.Label(f, text=tr("%s  %s is a large model (%s)") % (LARGE_MARK, entry["name"], tr(entry["params"])),
                  style="Title.TLabel").grid(row=0, column=0, columnspan=2, sticky="w")
        ttk.Label(f, text=tr("Are you sure you want to use this model?"), style="Bold.TLabel").grid(
            row=1, column=0, columnspan=2, sticky="w", pady=(10, 0))
        ttk.Label(f, wraplength=430, justify="left",
                  text=tr("Models like this need a lot of computing power: a strong graphics card (GPU) with plenty "
                          "of video memory. They are slow on lower-end devices, and can lower your FPS in "
                          "Roblox while they speak.")).grid(row=2, column=0, columnspan=2, sticky="w", pady=(6, 0))
        ttk.Label(f, wraplength=430, justify="left",
                  text=tr("It is also a large file: %s to download.") % size_text(download / 1e6)).grid(
            row=3, column=0, columnspan=2, sticky="w", pady=(6, 0))
        ttk.Separator(f).grid(row=4, column=0, columnspan=2, sticky="ew", pady=(12, 8))
        ttk.Label(f, text=tr("Your PC"), style="Hint.TLabel").grid(row=5, column=0, columnspan=2, sticky="w",
                                                                pady=(0, 4))
        symbols = {"ok": "✔", "warn": "⚠", "bad": "✖"}
        styles = {"ok": "Good", "warn": "Warn", "bad": "Bad"}
        row = 6
        for c in checks:
            ttk.Label(f, text=symbols[c.level], style="%sBold.TLabel" % styles[c.level]).grid(
                row=row, column=0, sticky="nw", padx=(2, 8))
            ttk.Label(f, text=c.text, style="%sBold.TLabel" % styles[c.level]).grid(row=row, column=1, sticky="w")
            ttk.Label(f, text=c.detail, style="Hint.TLabel", wraplength=400, justify="left").grid(
                row=row + 1, column=1, sticky="w", pady=(0, 6))
            row += 2

        bf = ttk.Frame(f)
        bf.grid(row=row, column=0, columnspan=2, sticky="e", pady=(10, 0))
        go = ttk.Button(bf, text=tr("Use anyway (not recommended)") if warned else tr("Download and use"),
                        command=lambda: finish(True))
        go.pack(side="left")
        cancel = ttk.Button(bf, text=tr("Cancel"), command=lambda: finish(False))
        cancel.pack(side="left", padx=(8, 0))
        if not can:
            go.configure(state="disabled")
        win.protocol("WM_DELETE_WINDOW", lambda: finish(False))
        win.bind("<Escape>", lambda e: finish(False))
        win.bind("<Return>", lambda e: e.widget.invoke() if isinstance(e.widget, ttk.Button) else None)

        win.update_idletasks()
        x = parent.winfo_rootx() + (parent.winfo_width() - win.winfo_reqwidth()) // 2
        y = parent.winfo_rooty() + max(0, (parent.winfo_height() - win.winfo_reqheight()) // 3)
        win.geometry("+%d+%d" % (max(0, x), max(0, y)))
        if self.v_top.get():
            win.attributes("-topmost", True)
        win.deiconify()
        set_titlebar_dark(win, dark)
        win.lift()
        cancel.focus_set()                 # Enter on its own never starts a 3 GB download
        try:
            win.grab_set()
        except tk.TclError:
            pass
        win.wait_window()
        return bool(answer and answer[0])

    # ---------------- session 32: the download prompt, Settings > Models and Languages ----------------
    DOWNLOAD_POLICY_LABELS = (("ask", "Ask me first (shows the size)"), ("always", "Download without asking"),
                              ("never", "Don't download (install them here instead)"))

    def set_download_policy(self, value):
        self.model_downloads = value if value in rptts_models.PROMPT_CHOICES else "ask"
        cb = getattr(self, "cb_dl_policy", None)
        if cb is not None and cb.winfo_exists():
            cb.set(tr(dict(self.DOWNLOAD_POLICY_LABELS)[self.model_downloads]))

    def model_packs(self):
        """Every pack (rptts_models): the voice models, then a translation model per Voice > Into language."""
        if getattr(self, "_packs", None) is None:
            packs = voice_model_packs()
            for tgt, mid in rtts_translate.pair_models():
                m = rtts_translate.MODELS[mid]
                name = self.TR_TARGET_NAMES.get(tgt) or LANGUAGE_NAMES.get(tgt, tgt)
                packs.append(rptts_models.TranslationPack(
                    "translate/" + mid, tr("Translation into %s") % name, tgt, mid,
                    int(rtts_translate.download_mb(mid) * 1e6), int(m.get("disk_mb", 0) * 1e6), rtts_translate.installed,
                    ["translate/" + mid, "translate/downloads/" + mid], note=m["name"]))
            self._packs = packs
        return self._packs

    def model_inventory(self):
        return rptts_models.Inventory(MODEL_DIR, self.model_packs(), remote_ready)

    def keys_in_use(self):
        """engine_key()s RPTTS loads, is loading or has picked: their packs can't be uninstalled."""
        keys = set()
        if self.engine is not None and self.loaded_key:
            keys.add(self.loaded_key)
        if self.loading and self.loading_key:
            keys.add(self.loading_key)
        try:
            keys.add(engine_key(self.current_entry(), self.voice_id()))
        except Exception:
            pass
        return keys

    def pack_busy(self, p, keys=None):
        """Why pack p can't be uninstalled now ("in use", "downloading") or ""."""
        task = getattr(self, "model_task", None)
        if task is not None and task.running and p.id in getattr(self, "model_task_ids", ()):
            return "downloading"
        if p.kind == "translation":
            t = self.tr_installs.get(p.mid)
            if t is not None and t.running:
                return "downloading"
            if self.v_translate.get() and rtts_translate.model_for(self.translation_target()) == p.mid:
                return "in use"
            return ""
        return "in use" if getattr(p, "keys", set()) & (keys if keys is not None else self.keys_in_use()) else ""

    def files_in_use(self):
        """Names of the files RPTTS needs now, never deleted by an uninstall even when no installed pack lists them:
        the loaded, loading and picked voice's (a model still downloading shares files with the one removed: Chatterbox
        Nano's load and Turbo's uninstall), and a running download's."""
        sels = [(self.current_entry(), self.voice_id())]
        if self.engine is not None and self.loaded_entry is not None:
            sels.append((self.loaded_entry, self.loaded_voice))
        if self.loading and self.loading_sel:
            sels.append(self.loading_sel)
        names = {r.name for e, v in sels for r in entry_files(e, v)}
        task = getattr(self, "model_task", None)
        if task is not None and task.running:
            names |= {r.name for p in self.model_packs() if p.id in self.model_task_ids for r in p.files}
        return names

    @staticmethod
    def missing_files(entry, voice):
        return [r for r in entry_files(entry, voice) if not remote_ready(r)]

    @staticmethod
    def usable_here(entry):
        """Installed models that can't run here (no NVIDIA card) or need their engine's setup aren't offered as the
        fallback for a language."""
        if entry["kind"] != "worker":
            return True
        if entry.get("device") == "cuda" and not gpu_ready(entry["engine"]):
            return False
        return not setup_worker(entry["engine"]).missing()

    def installed_voice(self, entry, lang):
        """A voice of `entry` in `lang` whose files are all on this PC, or None."""
        for vid, _label in catalog_voices(entry, lang):
            if not entry_files(entry, vid) or files_ready(entry_files(entry, vid)):
                return vid
        return None

    LANGUAGE_FALLBACK = ("kokoro-best", "kokoro-fast", "piper-medium", "piper-high", "piper-low", "espeak",
                         "qwen3-1.7b-int8", "qwen3-1.7b", "qwen3-0.6b")
    # (among installed ones: Pocket TTS, also on the processor, before eSpeak; the graphics card models last)
    INSTALLED_FALLBACK = ("kokoro-best", "kokoro-fast", "piper-medium", "piper-high", "piper-low", "pocket-tts",
                          "espeak", "qwen3-1.7b-int8", "qwen3-1.7b", "qwen3-0.6b")

    def installed_choice(self, lang, exclude=None):
        """(entry, voice) already on this PC that speaks `lang` (the closest kind first, like show_language), or None."""
        models = models_for(lang)
        order = [CATALOG_BY_ID[i] for i in self.INSTALLED_FALLBACK] + models
        for e in order:
            if e is exclude or e not in models or not self.usable_here(e):
                continue
            vid = self.installed_voice(e, lang)
            if vid is not None:
                return e, vid
        return None

    @staticmethod
    def download_label(entry, voice):
        """What the prompt names: "Pocket TTS · Italiano", "Piper Medium · Serena (female)", "Kokoro Best"."""
        if entry["kind"] == "piper":
            return "%s · %s" % (entry["name"], dict(catalog_voices(entry)).get(voice, voice))
        lang = model_language(entry, voice)
        return "%s · %s" % (entry["name"], LANGUAGE_NAMES.get(lang, lang)) if lang else entry["name"]

    def check_download(self, reason):
        """The language / model / voice now picked in the main window needs files this PC doesn't have: ask (or follow
        the remembered answer) before anything downloads. Not downloading switches a language change to a voice that
        is already installed (else, and for a model or voice change, back to what was loaded): returns False when the
        selection was changed. Large models ask with their own dialog (confirm_large_model) first."""
        entry, voice = self.current_entry(), self.voice_id()
        need = self.missing_files(entry, voice)
        if not need:
            return True
        policy = rptts_models.prompt_policy(self.model_downloads)
        if policy == "always":
            return True
        sel = getattr(self, "loading_sel", None) if self.loading else (
            (self.loaded_entry, self.loaded_voice) if self.engine is not None else None)
        lang = self.language()
        alt = self.installed_choice(lang, exclude=entry) if reason == "language" else None
        if sel is not None and alt is None and engine_key(*sel) == engine_key(entry, voice):
            return True
        if sel is None and alt is None:
            return True                          # nothing to fall back on (first start): load it as before
        label = self.download_label(entry, voice)
        size = sum(r.size or r.approx for r in need)
        if policy == "ask":
            answer, remember = self.ask_download(label, size, alt, sel)
            if remember:
                self.set_download_policy("always" if answer else "never")
                self.save_ui_prefs()
            if answer:
                return True
        if alt is not None:
            ae, av = alt
            self.v_model.set(model_label(ae))
            self.chosen_entry = ae
            self.fill_voice_list(catalog_voices(ae, lang), prefer=av)
            self.update_lang_note()
            note = tr("%s isn't downloaded (%s): speaking %s with %s, which is installed. Install it in Settings > "
                      "Models and Languages.") % (label, rptts_models.size_text(size),
                                                  LANGUAGE_NAMES.get(lang, lang), ae["name"])
        else:
            pe, pv = sel
            self.v_model.set(model_label(pe))
            self.chosen_entry = pe
            self.show_language(voice_language(pe, pv), prefer_voice=pv)
            note = tr("%s wasn't downloaded (%s): still using %s. Install it in Settings > Models and Languages.") % (
                label, rptts_models.size_text(size), self.download_label(pe, pv))
        self.download_note = note if alt is not None else ""     # (shown again once the installed voice is ready)
        self.root.after(10, self.set_status, note)
        return False

    def ask_download(self, label, size, alt, sel):
        """The prompt: (download?, remember the answer?). Like the large-model question: modal over RPTTS's window
        (only ever opened by a pick in that window), the focus on the button that doesn't download."""
        parent = self.root
        win = tk.Toplevel(parent)
        win.withdraw()
        win.title(tr("%s - Download a voice model?") % APP_TITLE)
        win.resizable(False, False)
        win.transient(parent)
        self.apply_icon(win)
        win.configure(bg=self.theme["face"])
        answer = []
        remember = tk.BooleanVar(value=False)

        def finish(ok):
            answer.append(ok)
            win.destroy()

        try:
            free = shutil.disk_usage(MODEL_DIR if MODEL_DIR.exists() else APP_DIR).free
        except OSError:
            free = None
        can = free is None or free > size + 200 * 10 ** 6
        f = ttk.Frame(win, padding=(18, 14, 18, 14))
        f.grid(row=0, column=0, sticky="nsew")
        wl = self.wrap_px(430)
        ttk.Label(f, text=tr("Download %s?") % label, style="Title.TLabel", wraplength=wl).grid(row=0, column=0,
                                                                                               sticky="w")
        ttk.Label(f, wraplength=wl, justify="left",
                  text=tr("This voice needs files that aren't on this PC yet: %s to download.") %
                  rptts_models.size_text(size)).grid(row=1, column=0, sticky="w", pady=(10, 0))
        if free is not None:
            ttk.Label(f, style="Hint.TLabel" if can else "BadBold.TLabel", wraplength=wl, justify="left",
                      text=(tr("Free space on this drive: %s.") if can else
                            tr("Not enough free space on this drive (%s free).")) % rptts_models.size_text(free)).grid(
                row=2, column=0, sticky="w", pady=(4, 0))
        if alt is not None:
            other = tr("Don't download: speak %s with %s, which is already installed.") % (
                self.v_lang.get(), self.download_label(*alt))
        else:
            other = tr("Don't download: keep using %s.") % self.download_label(*sel)
        ttk.Label(f, wraplength=wl, justify="left", text=other).grid(row=3, column=0, sticky="w", pady=(8, 0))
        ttk.Label(f, style="Hint.TLabel", wraplength=wl, justify="left",
                  text=tr("Settings > Models and Languages installs and uninstalls models and languages any time, "
                          "with their sizes.")).grid(row=4, column=0, sticky="w", pady=(8, 0))
        ttk.Checkbutton(f, text=tr("Don't ask again (remember my answer)"), variable=remember).grid(
            row=5, column=0, sticky="w", pady=(10, 0))
        bf = ttk.Frame(f)
        bf.grid(row=6, column=0, sticky="e", pady=(12, 0))
        go = ttk.Button(bf, text=tr("Download (%s)") % rptts_models.size_text(size), command=lambda: finish(True))
        go.pack(side="left")
        no = ttk.Button(bf, text=tr("Use %s instead") % alt[0]["name"] if alt is not None else tr("Don't download"),
                        command=lambda: finish(False))
        no.pack(side="left", padx=(8, 0))
        if not can:
            go.configure(state="disabled")
        win.protocol("WM_DELETE_WINDOW", lambda: finish(False))
        win.bind("<Escape>", lambda e: finish(False))
        win.bind("<Return>", lambda e: e.widget.invoke() if isinstance(e.widget, ttk.Button) else None)
        self.download_win = win
        win.update_idletasks()
        x = parent.winfo_rootx() + (parent.winfo_width() - win.winfo_reqwidth()) // 2
        y = parent.winfo_rooty() + max(0, (parent.winfo_height() - win.winfo_reqheight()) // 3)
        win.geometry("+%d+%d" % (max(0, x), max(0, y)))
        if self.v_top.get():
            win.attributes("-topmost", True)
        win.deiconify()
        set_titlebar_dark(win, self.theme["dark"])
        win.lift()
        no.focus_set()                     # Enter on its own never starts a download
        try:
            win.grab_set()
        except tk.TclError:
            pass
        win.wait_window()
        self.download_win = None
        return bool(answer and answer[0]), bool(remember.get())

    # ---- the Settings tab
    def build_models_tab(self, tab):
        wl = self.wrap_px
        tab.columnconfigure(0, weight=1)
        top = ttk.Frame(tab)
        top.grid(row=0, column=0, sticky="ew")
        top.columnconfigure(4, weight=1)
        ttk.Label(top, text=tr("Show:")).grid(row=0, column=0, sticky="w")
        self.v_models_view = tk.StringVar(value=getattr(self, "models_view", "model"))
        # session 34: the voice engines (programs, set up once) beside the voice models (downloads they speak with)
        self.rb_models_engines = ttk.Radiobutton(top, text=tr("Voice engines"), value="engine",
                                                 variable=self.v_models_view, command=self.refresh_models_tab)
        self.rb_models_engines.grid(row=0, column=1, sticky="w", padx=(8, 0))
        ttk.Radiobutton(top, text=tr("Voice models"), value="model", variable=self.v_models_view,
                        command=self.refresh_models_tab).grid(row=0, column=2, sticky="w", padx=(8, 0))
        ttk.Radiobutton(top, text=tr("Languages"), value="lang", variable=self.v_models_view,
                        command=self.refresh_models_tab).grid(row=0, column=3, sticky="w", padx=(8, 0))
        self.v_models_total = tk.StringVar()
        ttk.Label(top, textvariable=self.v_models_total, style="Hint.TLabel").grid(row=0, column=4, sticky="e")

        box = ttk.Frame(tab)
        box.grid(row=1, column=0, sticky="nsew", pady=(6, 0))
        box.columnconfigure(0, weight=1)
        px = tab.winfo_fpixels("1i") / 96.0
        tv = self.models_tv = ttk.Treeview(box, columns=("size", "status"), height=12, selectmode="extended")
        tv.heading("#0", text=tr("Name"), anchor="w")
        tv.heading("size", text=tr("Size"), anchor="e")
        tv.heading("status", text=tr("Status"), anchor="w")
        tv.column("#0", width=int(330 * px), stretch=True)
        tv.column("size", width=int(120 * px), anchor="e", stretch=False)
        tv.column("status", width=int(170 * px), stretch=False)
        tv.grid(row=0, column=0, sticky="nsew")
        sb = ttk.Scrollbar(box, orient="vertical", command=tv.yview)
        sb.grid(row=0, column=1, sticky="ns")
        tv.configure(yscrollcommand=sb.set)
        tv.bind("<<TreeviewSelect>>", lambda _e: self.show_models_selection())
        self.v_models_detail = tk.StringVar()
        ttk.Label(tab, textvariable=self.v_models_detail, wraplength=wl(640), justify="left").grid(
            row=2, column=0, sticky="w", pady=(6, 0))
        bf = ttk.Frame(tab)
        bf.grid(row=3, column=0, sticky="w", pady=(6, 0))
        self.btn_models_install = ttk.Button(bf, text=tr("Install"), command=self.models_install)
        self.btn_models_install.pack(side="left")
        self.btn_models_remove = ttk.Button(bf, text=tr("Uninstall"), command=self.models_uninstall)
        self.btn_models_remove.pack(side="left", padx=(6, 0))
        ttk.Button(bf, text=tr("Open models folder"), command=lambda: self.open_folder(MODEL_DIR)).pack(
            side="left", padx=(6, 0))

        g = ttk.LabelFrame(tab, text=tr("When a language or voice needs a download"), padding=(10, 6))
        g.grid(row=4, column=0, sticky="ew", pady=(8, 0))
        self.cb_dl_policy = ttk.Combobox(g, state="readonly", width=40,
                                         values=[tr(label) for _k, label in self.DOWNLOAD_POLICY_LABELS])
        self.cb_dl_policy.grid(row=0, column=0, sticky="w")
        self.cb_dl_policy.bind("<<ComboboxSelected>>", self.on_download_policy_change)
        self.set_download_policy(self.model_downloads)
        ttk.Label(g, style="Hint.TLabel", wraplength=wl(640), justify="left",
                  text=branded("Picking a language, voice engine or speaker in the main window that isn't on this PC "
                               "yet: RTTS asks first and shows the size. Not downloading keeps a voice that is already "
                               "installed. Large models (%s) always ask. Uninstalled models download again when you "
                               "install them here or pick them.") % LARGE_MARK).grid(row=1, column=0, sticky="w",
                                                                                     pady=(4, 0))
        self.refresh_models_tab()

    def on_download_policy_change(self, _event=None):
        label = self.cb_dl_policy.get()
        self.set_download_policy(next((k for k, lbl in self.DOWNLOAD_POLICY_LABELS if tr(lbl) == label), "ask"))
        self.save_ui_prefs()

    def models_tab_alive(self):
        tv = getattr(self, "models_tv", None)
        return tv is not None and tv.winfo_exists()

    def pack_row(self, inv, p, keys):
        """(size text, status text, state) of one pack for the tree."""
        state = inv.state(p)
        busy = self.pack_busy(p, keys)
        prog = getattr(self, "model_task_progress", {}).get(p.id)
        if state == "installed":
            size = rptts_models.size_text(inv.disk_bytes(p) or p.total_bytes())
            status = tr("Installed · in use") if busy == "in use" else tr("Installed")
        elif state == "partial":
            size = tr("%s of %s") % (rptts_models.size_text(max(0, p.total_bytes() - inv.missing_bytes(p))),
                                     rptts_models.size_text(p.total_bytes()))
            status = tr("Partly downloaded")
        else:
            size = rptts_models.size_text(p.total_bytes())
            status = tr("Not installed")
        if prog is not None:
            status = prog
        elif busy == "downloading":
            status = tr("Downloading ...")
        return size, status, state

    def models_layout(self):
        """[(group iid, group text, [packs])] for the picked view. eSpeak (built in) is its own row."""
        packs = self.model_packs()
        if getattr(self, "v_models_view", None) is not None and self.v_models_view.get() == "lang":
            out = []
            codes = [c for c, _n in LANGUAGES] + [t for (_s, t) in rtts_translate.PAIRS if t not in LANGUAGE_NAMES]
            for code in codes:
                mine = [p for p in packs if p.langs == (code,)]
                if mine:
                    name = self.TR_TARGET_NAMES.get(code) if code not in LANGUAGE_NAMES else LANGUAGE_NAMES[code]
                    out.append(("lang:" + code, name, mine))
            out.append(("lang:several", tr("Models that speak several languages"),
                        [p for p in packs if len(p.langs) > 1]))
            return out
        groups = []
        for p in packs:
            if not groups or groups[-1][0] != "g:" + p.group:
                groups.append(("g:" + p.group, tr(p.group), []))
            groups[-1][2].append(p)
        return groups

    def refresh_models_tab(self):
        if not self.models_tab_alive():
            return
        self.models_view = self.v_models_view.get()
        if self.models_view == "engine":
            self.refresh_engines_tab()
            return
        tv = self.models_tv
        inv = self.model_inventory()
        keys = self.keys_in_use()
        open_rows = {i for i in tv.get_children() if tv.item(i, "open")}
        selected = set(tv.selection())
        tv.delete(*tv.get_children())
        self.models_rows = {}
        self.models_iids = {}
        if self.models_view == "model":
            tv.insert("", "end", iid="builtin:espeak", text="eSpeak", values=(tr("built in"), tr("Built in")))
        for gid, gname, packs in self.models_layout():
            rows = [(p, self.pack_row(inv, p, keys)) for p in packs]
            if len(rows) == 1 and self.models_view == "model":
                p, (size, status, _st) = rows[0]
                iid = "p:" + p.id
                tv.insert("", "end", iid=iid, text=p.name, values=(size, status))
                self.models_rows[iid] = [p]
                self.models_iids.setdefault(p.id, []).append(iid)
                continue
            n_inst = sum(1 for _p, r in rows if r[2] == "installed")
            disk = sum(inv.disk_bytes(p) for p, r in rows if r[2] != "missing")
            gsize = rptts_models.size_text(disk) if disk else rptts_models.size_text(
                sum(p.total_bytes() for p in packs))
            tv.insert("", "end", iid=gid, text=gname, open=gid in open_rows,
                      values=(gsize, tr("%d of %d installed") % (n_inst, len(rows))))
            self.models_rows[gid] = packs
            for p, (size, status, _st) in rows:
                iid = "%s|%s" % (gid, p.id)
                tv.insert(gid, "end", iid=iid, text=self.pack_text(p), values=(size, status))
                self.models_rows[iid] = [p]
                self.models_iids.setdefault(p.id, []).append(iid)
        keep = [i for i in selected if tv.exists(i)]
        if keep:
            tv.selection_set(keep)
        try:
            free = rptts_models.size_text(shutil.disk_usage(MODEL_DIR if MODEL_DIR.exists() else APP_DIR).free)
        except OSError:
            free = "?"
        self.v_models_total.set(tr("On this PC: %s of models · %s free on this drive") % (
            rptts_models.size_text(inv.total_disk()), free))
        self.show_models_selection(inv, keys)

    def pack_text(self, p):
        """A pack's row text: by model, its name; by language (under the language's row), what it is: "Pocket TTS",
        "Piper Medium · Serena (female)", "Translation into Italiano", "Qwen3-TTS 1.7B (+ int8)"."""
        if self.models_view != "lang" or p.kind == "translation" or len(p.langs) > 1:
            return p.name
        if p.voice is not None:
            return "%s · %s" % (p.group, p.name.split(" · ")[0])
        return p.group if p.name.startswith(p.group + " ·") else p.name

    def show_pack_status(self, pid, text):
        """One pack's Status cell while it downloads (the tree isn't rebuilt on every progress step)."""
        if not self.models_tab_alive():
            return
        for iid in getattr(self, "models_iids", {}).get(pid, []):
            if self.models_tv.exists(iid):
                self.models_tv.set(iid, "status", text)

    def models_targets(self):
        """The packs the selected rows stand for (a group row = all of its packs), each once."""
        out = []
        for iid in self.models_tv.selection():
            for p in getattr(self, "models_rows", {}).get(iid, []):
                if p not in out:
                    out.append(p)
        return out

    def show_models_selection(self, inv=None, keys=None):
        if not self.models_tab_alive():
            return
        if self.models_view == "engine":
            self.show_engine_selection()
            return
        inv = inv or self.model_inventory()
        keys = self.keys_in_use() if keys is None else keys
        targets = self.models_targets()
        can_add = [p for p in targets if inv.state(p) != "installed" and not self.pack_busy(p, keys)]
        can_remove = [p for p in targets if inv.state(p) != "missing" and not self.pack_busy(p, keys)]
        self.btn_models_install.configure(state="normal" if can_add else "disabled")
        self.btn_models_remove.configure(state="normal" if can_remove else "disabled")
        sel = self.models_tv.selection()
        if not targets:
            text = tr("Select a model or language to install or uninstall it (Ctrl+click picks several). "
                      "eSpeak is built in.") if "builtin:espeak" not in sel else tr(
                "eSpeak is built into RPTTS: always there, nothing to download.")
        elif len(targets) == 1:
            p = targets[0]
            parts = [p.name + (" (%s)" % p.note if p.note else "") + "."]
            if len(p.langs) > 1:
                parts.append(tr("Speaks: %s.") % ", ".join(LANGUAGE_NAMES.get(c, c) for c in p.langs))
            state = inv.state(p)
            if state == "installed":
                parts.append(tr("On disk: %s.") % rptts_models.size_text(inv.disk_bytes(p)))
            else:
                parts.append(tr("To download: %s.") % rptts_models.size_text(inv.missing_bytes(p)))
            shared = inv.shares(p)
            if shared:
                parts.append(tr("Shares %s with %s: kept while they are installed.") % (
                    rptts_models.size_text(max(shared.values())), ", ".join(sorted(shared))))
            busy = self.pack_busy(p, keys)
            if busy == "in use":
                parts.append(tr("In use: pick another voice in the main window (or switch translation off) to "
                                "uninstall it."))
            text = " ".join(parts)
        else:
            n_inst = [p for p in targets if inv.state(p) == "installed"]
            text = tr("%d selected: %d installed (%s on disk), %d to download (%s).") % (
                len(targets), len(n_inst), rptts_models.size_text(sum(inv.disk_bytes(p) for p in targets)),
                len(targets) - len(n_inst), rptts_models.size_text(self.batch_missing(inv, targets)))
        self.v_models_detail.set(text)

    @staticmethod
    def batch_missing(inv, packs):
        """Bytes a batch still downloads, a file shared by several packs counted once."""
        seen, total = set(), 0
        for p in packs:
            if p.kind == "translation":
                total += inv.missing_bytes(p)
                continue
            for r in p.files:
                if r.name not in seen and not inv.ready(r):
                    seen.add(r.name)
                    total += r.size or r.approx
        return total

    def models_install(self):
        if self.models_view == "engine":
            self.engines_install()
            return
        inv = self.model_inventory()
        keys = self.keys_in_use()
        todo = [p for p in self.models_targets() if inv.state(p) != "installed" and not self.pack_busy(p, keys)]
        if not todo:
            return
        size = self.batch_missing(inv, todo)
        try:
            free = shutil.disk_usage(MODEL_DIR if MODEL_DIR.exists() else APP_DIR).free
        except OSError:
            free = None
        parent = self.settings_win if self.settings_win is not None and self.settings_win.winfo_exists() else self.root
        if free is not None and free < size + 200 * 10 ** 6:
            messagebox.showwarning(APP_TITLE, tr("Not enough free space: %s to download, %s free on this drive.") % (
                rptts_models.size_text(size), rptts_models.size_text(free)), parent=parent)
            return
        names = "\n".join("  • " + p.name for p in todo[:12]) + ("\n  ..." if len(todo) > 12 else "")
        if not messagebox.askyesno(APP_TITLE, tr("Download and install?\n\n%s\n\n%s to download (%s free on this "
                                                 "drive).") % (names, rptts_models.size_text(size),
                                                               rptts_models.size_text(free or 0)), parent=parent):
            return
        files = [p for p in todo if p.kind == "files"]
        for p in todo:
            if p.kind == "translation":
                if setup_worker("translate").missing():
                    if messagebox.askyesno(APP_TITLE, tr("Translation needs a one-time setup first (%s). Set it up "
                                                         "now?") % SETUP_ENGINES["translate"][1], parent=parent):
                        self.run_engine_setup("translate", None)
                    continue
                self.tr_asked.add(p.mid)
                self.install_translation_model(p.mid)
        if files:
            self.install_packs(files)
        self.refresh_models_tab()

    def install_packs(self, packs):
        """Download packs on a thread, one progress window for the batch (Cancel stops after the current piece)."""
        task = getattr(self, "model_task", None)
        if task is not None and task.running:
            task.open()
            messagebox.showinfo(APP_TITLE, tr("A download is already running: wait for it to finish."),
                                parent=task.win if task.win is not None else self.root)
            return
        stop = threading.Event()
        name = packs[0].name if len(packs) == 1 else tr("Installing %d items") % len(packs)
        task = self.model_task = InstallProgress(self, name, lambda: self.install_packs(packs), cancel=stop.set)
        self.model_task_ids = {p.id for p in packs}
        self.model_task_progress = {p.id: tr("Waiting ...") for p in packs}
        task.restart()

        def progress(pid, label, n, pct):
            if pid not in self.model_task_ids:
                return
            self.model_task_progress[pid] = tr("Downloading %d%%") % pct
            if pct >= 100:
                self.model_task_progress[pid] = tr("Installed")
            task.update(tr("Downloading %s (%d of %d) ...") % (label, n, len(packs)), pct)
            self.show_pack_status(pid, self.model_task_progress[pid])

        def run():
            done, error = [], None
            try:
                for n, p in enumerate(packs, 1):
                    if stop.is_set() or self.closing:
                        break
                    self.post(progress, p.id, p.name, n, 0)
                    fetch_files(p.files, p.name, lambda _t: None,
                                lambda pct, pid=p.id, lb=p.name, k=n: self.post(progress, pid, lb, k, pct),
                                cancelled=lambda: stop.is_set() or self.closing)
                    done.append(p)
            except DownloadCancelled:
                pass
            except Exception as e:
                error = e
                log_error(traceback.format_exc())
            self.post(self.on_packs_installed, task, packs, done, error)

        threading.Thread(target=run, daemon=True).start()

    def on_packs_installed(self, task, packs, done, error):
        self.model_task_progress = {}
        self.model_task_ids = set()
        if error is not None:
            if isinstance(error, EngineProblem):
                task.finish(error.summary, error.details or error.summary)
            else:
                task.finish(tr("Couldn't install it."), "%s: %s" % (type(error).__name__, error))
        elif len(done) < len(packs):
            task.finish(tr("Stopped: %d of %d installed (finished files are kept).") % (len(done), len(packs)))
        else:
            task.finish(tr("Installed.") if len(packs) == 1 else tr("All %d installed.") % len(packs))
        if done:
            self.set_status(tr("Installed %s.") % ", ".join(p.name for p in done[:3]) +
                            ("" if len(done) <= 3 else " (+%d)" % (len(done) - 3)))
        self.refresh_models_tab()
        self.update_info()

    def models_uninstall(self):
        if self.models_view == "engine":
            self.engines_uninstall()
            return
        inv = self.model_inventory()
        keys = self.keys_in_use()
        targets = [p for p in self.models_targets() if inv.state(p) != "missing"]
        busy = [p for p in targets if self.pack_busy(p, keys)]
        todo = [p for p in targets if p not in busy]
        keep = self.files_in_use()
        parent = self.settings_win if self.settings_win is not None and self.settings_win.winfo_exists() else self.root
        if not todo:
            if busy:
                messagebox.showinfo(APP_TITLE, tr("%s is in use: pick another voice in the main window (or switch "
                                                  "translation off) first.") % busy[0].name, parent=parent)
            return
        freed = 0
        for p in todo:
            freed += inv.removal(p, keep)[1]
        names = "\n".join("  • " + p.name for p in todo[:12]) + ("\n  ..." if len(todo) > 12 else "")
        kept = ("\n\n" + tr("Kept (in use or downloading): %s.") % ", ".join(p.name for p in busy)) if busy else ""
        if not messagebox.askyesno(APP_TITLE, tr(
                "Uninstall?\n\n%s\n\nThis deletes %s from this PC. Files that other installed models still use are "
                "kept. You can install them again here (they download again).") % (
                names, rptts_models.size_text(freed)) + kept, icon="warning", parent=parent):
            return
        total, errors = 0, []
        for p in todo:
            n, errs = self.model_inventory().uninstall(p, keep)
            total += n
            errors += ["%s: %s" % (p.name, e) for e in errs]
        self.set_status(tr("Uninstalled %d item(s): %s freed.") % (len(todo), rptts_models.size_text(total)))
        if errors:
            messagebox.showwarning(APP_TITLE, tr("Some files couldn't be deleted (maybe still open). Try again after "
                                                 "restarting RPTTS.\n\n%s") % "\n".join(errors[:8]), parent=parent)
        self.refresh_models_tab()
        self.update_info()
        if any(p.kind == "translation" for p in todo):
            self.on_translate_state(*self.tr_state)

    # ---------------- session 34: voice engines in Models and Languages ----------------
    @staticmethod
    def engines_root():
        """Where the engines' environments are: beside RPTTS.exe (tests: RPTTS_TEST_ENGINE_DIR, a scratch folder)."""
        test = os.environ.get("RPTTS_TEST_ENGINE_DIR")
        return Path(test) if test else APP_DIR

    @staticmethod
    def engines_removable():
        """Uninstalling is for an installed RPTTS: from the source code the environments are the developer's own."""
        return FROZEN or bool(os.environ.get("RPTTS_TEST_ENGINE_DIR"))

    def engine_busy(self, e):
        """Why engine e can't be uninstalled now ("setting up", "removing", "in use") or ""."""
        proc = SETUP_RUNNING.get(e.key)
        if proc is not None and proc.poll() is None:
            return "setting up"
        if e.key in getattr(self, "engines_removing", ()):
            return "removing"
        if e.key in ("rvc", "rvc-amd"):        # (session 39: the environment the character voice runs in)
            return "in use" if self.char_id() and self.character.env_key == e.key else ""
        if e.key == "translate":
            return "in use" if self.v_translate.get() else ""
        if e.key == "languages":
            return "in use" if self.kokoro_langs() else ""
        if e.key == "kokoro-amd":
            return "in use" if getattr(self.engine, "dml", None) is not None else ""
        # the environments the picked / loading model would start in and the loaded one runs in (session 39: its
        # AMD build's, when the AMD card runs it)
        sels = [self.current_entry()] + ([self.loading_sel[0]] if self.loading and self.loading_sel else [])
        used = {setup_key(ent["engine"]) for ent in sels if ent.get("engine")}
        if self.engine is not None and self.loaded_entry is not None and self.loaded_entry.get("engine"):
            used.add(getattr(self.engine, "backend", None) or self.loaded_entry.get("engine"))
        return "in use" if e.key in used else ""

    def engine_installable(self, e):
        return (rptts_models.engine_state(self.engines_root(), e) != "installed" and not self.engine_busy(e)
                and self.engine_hardware_ok(e) and engine_setup_command(e.key) is not None)

    @staticmethod
    def engine_hardware_ok(e):
        """Engine e can run on this PC's hardware: the CUDA builds need an NVIDIA card; session 39: the ROCm builds a
        Radeon card on AMD's list, Kokoro's DirectML build an AMD card (any DirectX 12 card works; it is for AMD)."""
        if e.gpu == "required":
            return nvidia_present()
        if e.gpu in ("amd", "directx"):
            card, rocm = amd_hardware()
            return rocm if e.gpu == "amd" else card is not None
        return True

    @staticmethod
    def engine_shown(e, state):
        """Session 39: the AMD builds are listed on a PC where they matter (amd_relevant) or when installed."""
        return not e.amd or state != "missing" or amd_relevant()

    def refresh_engines_tab(self):
        tv = self.models_tv
        root = self.engines_root()
        size = rptts_models.size_text
        sizes = self.__dict__.setdefault("engine_sizes", {})
        selected = set(tv.selection())
        tv.delete(*tv.get_children())
        self.models_rows, self.models_iids = {}, {}
        tv.insert("", "end", iid="builtin:engines", text=tr("Built in: %s") % rptts_models.BUILT_IN_ENGINES,
                  values=(tr("built in"), tr("Built in")))
        measure, total = False, 0
        for e in rptts_models.ENGINES:
            state = rptts_models.engine_state(root, e)
            if not self.engine_shown(e, state):
                continue
            busy = self.engine_busy(e)
            if state == "missing":
                shown, status = size(e.download), tr("Not installed")
                if e.gpu == "required" and not nvidia_present():
                    status = tr("Needs an NVIDIA card")
                elif e.amd and not self.engine_hardware_ok(e):
                    status = tr("Needs a supported AMD card")
            else:
                n = sizes.get(e.key)
                measure |= n is None
                total += n or 0
                shown = "..." if n is None else size(n)
                status = tr("Installed") if state == "installed" else tr("Setup unfinished")
                if busy == "in use":
                    status = tr("Installed · in use")
            if busy == "setting up":
                status = tr("Setting up ...")
            elif busy == "removing":
                status = tr("Uninstalling ...")
            tv.insert("", "end", iid="e:" + e.key, text=tr(e.name), values=(shown, status))
        keep = [i for i in selected if tv.exists(i)]
        if keep:
            tv.selection_set(keep)
        try:
            free = size(shutil.disk_usage(root).free)
        except OSError:
            free = "?"
        self.v_models_total.set(tr("On this PC: %s of voice engines · %s free on this drive") % (size(total), free))
        if measure:
            self.measure_engines()
        self.show_engine_selection()

    def measure_engines(self):
        """The installed engines' sizes on a thread (each is a walk over thousands of files), then the list again."""
        if getattr(self, "engine_sizing", False):
            return
        self.engine_sizing = True
        root = self.engines_root()
        todo = [e for e in rptts_models.ENGINES if e.key not in self.engine_sizes
                and rptts_models.engine_state(root, e) != "missing"]

        def run():
            found = {}
            for e in todo:
                try:
                    found[e.key] = rptts_models.engine_disk(root, e)
                except Exception:
                    found[e.key] = 0
            self.post(done, found)

        def done(found):
            self.engine_sizing = False
            self.engine_sizes.update(found)
            if self.models_tab_alive() and self.models_view == "engine":
                self.refresh_engines_tab()

        threading.Thread(target=run, daemon=True).start()

    def selected_engines(self):
        return [rptts_models.ENGINES_BY_KEY[i[2:]] for i in self.models_tv.selection()
                if i.startswith("e:") and i[2:] in rptts_models.ENGINES_BY_KEY]

    def show_engine_selection(self):
        root = self.engines_root()
        size = rptts_models.size_text
        targets = self.selected_engines()
        can_add = [e for e in targets if self.engine_installable(e)]
        can_remove = [e for e in targets if self.engines_removable() and not self.engine_busy(e)
                      and rptts_models.engine_state(root, e) != "missing"]
        self.btn_models_install.configure(state="normal" if can_add else "disabled")
        self.btn_models_remove.configure(state="normal" if can_remove else "disabled")
        if not targets:
            text = tr("Voice engines are the programs that make speech. Voice models are what they speak with: they "
                      "download separately (Show: Voice models). Select an engine to install or uninstall it. %s are "
                      "built in.") % rptts_models.BUILT_IN_ENGINES
        elif len(targets) == 1:
            e = targets[0]
            state = rptts_models.engine_state(root, e)
            parts = ["%s: %s" % (tr(e.name), tr(e.what)), tr(e.hardware)]
            if state == "missing":
                parts.append(tr("Setting it up downloads about %s and needs about %s of disk space.") % (
                    size(e.download), size(e.disk)))
            elif e.key in self.engine_sizes:
                parts.append(tr("On disk: %s.") % size(self.engine_sizes[e.key]))
            if e.models:
                parts.append(tr("Its voice models download separately (Show: Voice models > %s).") % e.models)
            if e.key == "rvc":
                parts.append(tr("Uninstalling keeps your imported character voices and profiles."))
            busy = self.engine_busy(e)
            if busy == "in use":
                parts.append({"rvc": tr("In use: set Character to Off in the main window to uninstall it."),
                              "translate": tr("In use: switch translation off to uninstall it.")}.get(
                    e.key, tr("In use: pick a voice of another engine in the main window to uninstall it.")))
            elif state != "missing" and not self.engines_removable():
                parts.append(tr("Running from the source code: engines are uninstalled only in an installed RPTTS."))
            if state == "missing" and e.gpu == "required" and not nvidia_present():
                parts.append(tr("This PC has no NVIDIA graphics card, so it can't be installed here."))
            elif state == "missing" and e.amd and not self.engine_hardware_ok(e):
                parts.append(tr("This PC has no AMD graphics card that this build supports, so it can't be installed "
                                "here."))
            elif e.amd:
                parts.append(tr("Experimental: report problems with Info & guides > Diagnostics. Settings > General > "
                                "Experimental > Use my AMD graphics card turns it on and off."))
            text = " ".join(parts)
        else:
            text = tr("%d engines selected. Engines install one at a time; uninstalling takes them all.") % len(targets)
        self.v_models_detail.set(text)

    def engines_install(self):
        todo = [e for e in self.selected_engines() if self.engine_installable(e)]
        if not todo:
            return
        if SETUP_RUNNING:
            self.component_installs[next(iter(SETUP_RUNNING))].open()
            return
        e = todo[0]
        parent = self.settings_win if self.settings_win is not None and self.settings_win.winfo_exists() else self.root
        root = self.engines_root()
        try:
            free = shutil.disk_usage(root).free
        except OSError:
            free = None
        size = rptts_models.size_text
        if free is not None and free < e.disk:
            messagebox.showwarning(APP_TITLE, tr("Not enough free space: %s needs about %s, %s free on this drive.") % (
                tr(e.name), size(e.disk), size(free)), parent=parent)
            return
        more = ("\n\n" + tr("Engines install one at a time: install the others when this one is done.")
                if len(todo) > 1 else "")
        if not messagebox.askyesno(APP_TITLE, tr(
                "Install %s?\n\n%s\n\nIt downloads about %s (about %s on disk) and takes a few minutes; you can keep "
                "using RPTTS meanwhile.") % (tr(e.name), tr(e.hardware), size(e.download), size(e.disk)) + more,
                parent=parent):
            return
        entry = self.current_entry()
        self.run_engine_setup(e.key, entry if entry.get("engine") == e.key else None)
        self.refresh_models_tab()

    def engines_uninstall(self):
        if not self.engines_removable():
            return
        root = self.engines_root()
        targets = [e for e in self.selected_engines() if rptts_models.engine_state(root, e) != "missing"]
        busy = [e for e in targets if self.engine_busy(e)]
        todo = [e for e in targets if e not in busy]
        parent = self.settings_win if self.settings_win is not None and self.settings_win.winfo_exists() else self.root
        if not todo:
            if busy:
                messagebox.showinfo(APP_TITLE, tr("%s is in use or being set up: it can't be uninstalled now.") %
                                    tr(busy[0].name), parent=parent)
            return
        names = "\n".join("  • " + tr(e.name) for e in todo)
        freed = sum(self.engine_sizes.get(e.key, e.disk) for e in todo)
        kept = ("\n\n" + tr("Kept (in use or being set up): %s.") % ", ".join(tr(e.name) for e in busy)) if busy else ""
        if not messagebox.askyesno(APP_TITLE, tr(
                "Uninstall these voice engines?\n\n%s\n\nThis deletes about %s from this PC. Kept: your voice models, "
                "character voices, profiles and settings, and what other engines share. You can install them again "
                "here (they download again).") % (names, rptts_models.size_text(freed)) + kept,
                icon="warning", parent=parent):
            return
        self.__dict__.setdefault("engines_removing", set()).update(e.key for e in todo)
        eng = self.engine
        readers = eng.readers if isinstance(eng, KokoroEngine) and any(e.key == "languages" for e in todo) else None
        stop_rvc = any(e.key in ("rvc", "rvc-amd") for e in todo)

        def run():
            if stop_rvc:
                try:
                    self.character.close()        # (Character is Off: an idle worker may still run)
                except Exception:
                    log_error(traceback.format_exc())
            if readers is not None:
                readers.close()
            results = []
            for e in todo:
                for _try in range(20):            # a worker that was just asked to end needs a moment to let go
                    freed, err = rptts_models.remove_engine(root, e)
                    if not err.startswith("in use"):
                        break
                    time.sleep(0.5)
                results.append((e, freed, err))
            self.post(self.on_engines_removed, results)

        threading.Thread(target=run, daemon=True).start()
        self.refresh_models_tab()

    def on_engines_removed(self, results):
        total, errors = 0, []
        for e, freed, err in results:
            self.engines_removing.discard(e.key)
            self.engine_sizes.pop(e.key, None)
            total += freed
            if err:
                errors.append("%s: %s" % (tr(e.name), err))
            rtts_diag.event("engine_removed", engine=e.key, ok=not err)
        if self.closing:
            return
        self.set_status(tr("Uninstalled %d voice engine(s): %s freed.") % (len(results), rptts_models.size_text(total)))
        if errors:
            parent = self.settings_win if self.settings_win is not None and self.settings_win.winfo_exists() else self.root
            messagebox.showwarning(APP_TITLE, tr("Not everything could be deleted (an engine may still be running). "
                                                 "Restart RPTTS and try again.\n\n%s") % "\n".join(errors),
                                   parent=parent)
        if any(e.amd for e, _f, _err in results):
            self.apply_amd()                     # session 39: route back to the regular builds where needed
        if any(e.key in ("rvc", "rvc-amd") for e, _f, _err in results):
            self.rvc_problem = self.character.setup_problem()
            self.fill_char_list()
        self.update_info()
        self.refresh_models_tab()

    def on_theme_change(self):
        self.apply_theme()
        self.save_ui_prefs()

    def on_slash_change(self):
        if self.v_slash.get():
            ok = messagebox.askokcancel(
                APP_TITLE,
                tr('Experimental feature\n\n'
                   'This only works if Roblox types a "/" into the chat box when you press "/". '
                   'Many versions do not. If yours does not, NONE of your messages will be spoken.\n\n'
                   'You can turn it off again here at any time.\n\nTurn it on?'),
                icon="warning", parent=self.settings_win or self.root)
            if not ok:
                self.v_slash.set(False)
        self.sync_snap()
        self.save_ui_prefs()

    def on_topmost_change(self):
        self.apply_topmost()
        self.save_ui_prefs()

    def apply_topmost(self):
        try:
            self.root.attributes("-topmost", bool(self.v_top.get()))
        except Exception:
            pass

    def save_ui_prefs(self):
        """Write just the look settings, leaving any other saved settings untouched."""
        data = {}
        try:
            with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
                loaded = json.load(f)
            if isinstance(loaded, dict):
                data = loaded
        except Exception:
            pass
        data["theme"] = self.v_theme.get()
        data["custom_accent"] = self.v_custom_accent.get()
        data["custom_base"] = self.v_custom_base.get()
        data["ui_language"] = self.ui_language_setting
        data["topmost"] = bool(self.v_top.get())
        data["slash_typed"] = bool(self.v_slash.get())
        data["skip_emojis"] = bool(self.v_emoji.get())
        data["auto_update"] = bool(self.v_auto.get())
        data["update_check"] = bool(self.v_check.get())
        data["voice_stats"] = bool(self.v_stats.get())
        data["start_key"] = self.hotkeys["start"].name
        data["stop_key"] = self.hotkeys["stop"].name
        data["translate_key"] = self.translate_key_name()
        data["skip_actions"] = bool(self.v_actions.get())
        data["rvc_device"] = self.rvc_device
        data["rvc_streaming"] = self.rvc_streaming
        data["diagnostics"] = self.diag_saved
        data["perf_preset"] = self.perf_preset
        data["guard"] = self.guard_on
        data["model_downloads"] = self.model_downloads
        data["amd_gpu"] = self.amd_on
        try:
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
        except Exception as e:
            self.set_status(tr("Couldn't save look settings: %s") % e)

    def on_slider(self, *_):
        self.v_speed_txt.set("%d%%" % round(self.v_speed.get()))
        self.v_vol_txt.set("%d" % round(self.v_volume.get()))
        self.v_out_pitch_txt.set(str(round(self.v_out_pitch.get())))

    def out_pitch(self):
        """Return the pitch in semitones for playback, settings and profiles."""
        return rtts_pitch.slider_to_semitones(self.v_out_pitch.get())

    # ---------------- RPTTS 0.9.2 phase 2: the Filters tab (rtts_filters) ----------------
    FILTER_HINTS = {"gasmask": "Muffled and enclosed, as if through a respirator.",
                    "robot": "Metallic, synthetic and mechanical.",
                    "glitch": "Stutters, dropouts and digital crackle now and then.",
                    "double": "A second, lower voice speaks along with yours."}

    def build_filters_tab(self, page):
        self.v_filters = {k: (tk.BooleanVar(value=False), tk.DoubleVar(value=rtts_filters.AMOUNT_DEFAULT),
                              tk.StringVar(value=str(rtts_filters.AMOUNT_DEFAULT))) for k in rtts_filters.KEYS}
        self.filter_sliders = []
        ttk.Label(page, text=tr("Add effects to the finished voice"), style="Title.TLabel").grid(
            row=0, column=0, sticky="w")
        ttk.Label(page, style="Hint.TLabel", wraplength=self.wrap_px(630), text=tr(
            "Tick any filters to combine them; Amount sets how strong each one is. They work with every voice "
            "engine and character voice, after Output pitch, and are saved with your settings and profiles."
        )).grid(row=1, column=0, sticky="w", pady=(2, 8))
        box = ttk.LabelFrame(page, text=tr("Filters"), padding=(10, 6))
        box.grid(row=2, column=0, sticky="ew")
        box.columnconfigure(2, weight=1)
        for i, (key, label) in enumerate(rtts_filters.FILTERS):
            on, amount, txt = self.v_filters[key]
            ttk.Checkbutton(box, text=tr(label), variable=on, command=self.on_filter_change).grid(
                row=2 * i, column=0, sticky="w", pady=(4 if i else 0, 0))
            ttk.Label(box, text=tr("Amount")).grid(row=2 * i, column=1, sticky="e", padx=(16, 0))
            sl = FlatSlider(box, rtts_filters.AMOUNT_MIN, rtts_filters.AMOUNT_MAX, amount, self.on_filter_change)
            sl.grid(row=2 * i, column=2, sticky="ew", padx=8)
            sl.bind("<Double-Button-1>", lambda e, s=sl: s._key_to(rtts_filters.AMOUNT_DEFAULT))
            ttk.Label(box, textvariable=txt, width=4).grid(row=2 * i, column=3, sticky="w")
            ttk.Label(box, text=tr(self.FILTER_HINTS[key]), style="Hint.TLabel").grid(
                row=2 * i + 1, column=0, columnspan=4, sticky="w")
            self.filter_sliders.append(sl)
        foot = ttk.Frame(page)
        foot.grid(row=3, column=0, sticky="ew", pady=(8, 0))
        foot.columnconfigure(0, weight=1)
        ttk.Label(foot, style="Hint.TLabel", wraplength=self.wrap_px(500), text=tr(
            "Combined filters always run in this order: Double Voice, Robotic, Glitch, then Gas Mask. "
            "Use Speak below to hear them.")).grid(row=0, column=0, sticky="w")
        ttk.Button(foot, text=tr("All off"), command=lambda: self.set_filters(None)).grid(row=0, column=1, sticky="e")

    def on_filter_change(self, *_):
        for on, amount, txt in self.v_filters.values():
            txt.set(str(int(round(amount.get()))))

    def filter_settings(self):
        """{key: {"on": bool, "amount": 1-100}} for settings and profiles."""
        if not hasattr(self, "v_filters"):
            return rtts_filters.defaults()
        return rtts_filters.normalize({k: {"on": on.get(), "amount": amount.get()}
                                       for k, (on, amount, _txt) in self.v_filters.items()})

    def set_filters(self, cfg):
        """Show a saved filter setting (None = all off, amounts kept)."""
        if not hasattr(self, "v_filters"):
            return
        if cfg is None:
            for on, _amount, _txt in self.v_filters.values():
                on.set(False)
        else:
            for k, v in rtts_filters.normalize(cfg).items():
                self.v_filters[k][0].set(v["on"])
                self.v_filters[k][1].set(v["amount"])
        self.on_filter_change()

    def filters_for_job(self):
        """The message's filters ({key: amount 0-1}), or None when none is on (the audio isn't processed)."""
        return rtts_filters.for_message(self.filter_settings())

    # ---------------- posting to the Tk thread ----------------
    def post(self, fn, *args):
        self.ui_q.put((fn, args))

    def pump(self):
        try:
            while True:
                fn, args = self.ui_q.get_nowait()
                try:
                    fn(*args)
                except Exception:
                    log_error(traceback.format_exc())
        except queue.Empty:
            pass
        if not self.closing:
            self.root.after(40, self.pump)

    def set_status(self, text):
        # RTTS Custom: a note that must stay visible for a while (a failed translation) rides along
        note = getattr(self, "status_note", None)
        if note and time.time() < note[1] and note[2] not in text:      # (not twice: the note's own message)
            text = "%s  (%s)" % (text, note[0])
        self.v_status.set(text)

    def ready_text(self):
        if not self.running:
            return tr("Stopped")
        return tr("Running - press %s in Roblox to chat") % self.v_key.get().strip()

    def refresh_ready_status(self):
        if self.loading or (self.engine is None and not self.engine_ready.is_set()):
            return  # a loading/download message is showing
        self.set_status(self.ready_text())

    def set_progress(self, pct):
        pct = max(0, min(100, int(pct)))
        self.pb["value"] = pct
        self._pct = pct
        self.show_download_info()

    def set_speed(self, text, gen=None):
        """Download speed such as "4.2 MB/s" ("" clears it). A speed from a load that has since been replaced is ignored."""
        if gen is not None and gen != self.load_gen:
            return
        self._speed = text
        self.show_download_info()

    def show_download_info(self):
        """The label left of the progress bar: percentage and download speed, e.g. "42% - 4.2 MB/s"."""
        parts = []
        if self._pct:
            parts.append("%d%%" % self._pct)
        if self._speed:
            parts.append(self._speed)
        self.v_pct.set("  \u00b7  ".join(parts))

    def show_progress_row(self, visible):
        """Show the progress bar row (only while downloading); hiding it lets the window shrink to fit."""
        self.progress_shown = bool(visible)
        if visible:
            self.pf.grid()
        else:
            self.pf.grid_remove()

    def download_progress(self, pct, gen=None):
        """Progress of a voice file download (0-99 while it runs, 100 when it is finished)."""
        if gen is not None and gen != self.load_gen:
            return
        self.set_progress(pct)
        self.show_progress_row(pct < 100)

    # ---------------- voices / devices ----------------
    def voice_id(self):
        return self.voice_map.get(self.v_voice.get(), "")

    def fill_voice_list(self, pairs, prefer=None):
        """pairs: [(voice_id, label)]. Keeps the chosen voice if the list has it, else picks the first."""
        want = prefer if prefer is not None else self.voice_id()
        pairs = [(vid, voice_display(label)) for vid, label in pairs]
        self.voice_map = {label: vid for vid, label in pairs}
        self.cb_voice["values"] = [label for _vid, label in pairs]
        ids = [vid for vid, _label in pairs]
        pick = want if want in ids else (ids[0] if ids else "")
        self.v_voice.set(next((label for vid, label in pairs if vid == pick), ""))

    def current_entry(self):
        label = self.v_model.get()
        for e in CATALOG:
            if model_label(e) == label:
                return e
        return CATALOG_BY_ID[DEFAULT_MODEL]

    def show_engine_details(self):
        messagebox.showinfo(tr("Current voice engine"), self.current_entry()["name"] + "\n\n" + self.v_info.get(),
                            parent=self.root)

    def open_engine_overview(self):
        """RPTTS 0.9.1: Info & guides > Voice engines on this PC: every model, whether it runs here (ready, not set up
        yet, slow without an NVIDIA card, not available), with a Set up button for an engine that isn't set up. So a
        PC without an NVIDIA card finds the models that run on the processor at a glance."""
        old = getattr(self, "overview_win", None)
        if old is not None and old.winfo_exists():
            old.destroy()
        t = self.theme
        parent = self.root
        win = tk.Toplevel(parent)
        self.overview_win = win
        win.withdraw()
        win.title(tr("%s - Voice engines on this PC") % APP_TITLE)
        win.resizable(False, False)
        win.transient(parent)
        self.apply_icon(win)
        win.configure(bg=t["face"])
        f = ttk.Frame(win, padding=(18, 14, 18, 14))
        f.grid(row=0, column=0, sticky="nsew")
        gpu = best_gpu()
        card = gpu["name"] or tr("No graphics card found")
        if gpu["name"] and gpu["vram"]:
            card += " \u00b7 " + tr("%d GB video memory") % max(1, round(gpu["vram"] / GIB))
        ram = total_ram() / GIB
        ttk.Label(f, text=tr("Voice engines on this PC"), style="Title.TLabel").grid(row=0, column=0, columnspan=4,
                                                                                    sticky="w")
        ttk.Label(f, text=card + ((" \u00b7 " + tr("%d GB RAM") % max(1, round(ram))) if ram else ""),
                  style="Hint.TLabel").grid(row=1, column=0, columnspan=4, sticky="w", pady=(2, 10))
        symbols = {"ok": "\u2714", "warn": "\u26a0", "bad": "\u2716"}
        styles = {"ok": "Good", "warn": "Warn", "bad": "Bad"}
        row = 2
        last_kokoro = max(i for i, e in enumerate(CATALOG) if e["kind"] == "kokoro")
        lines = [(e, e["name"]) + pc_status(e) for e in CATALOG]
        # RPTTS 0.9.1: Kokoro's Japanese and Mandarin readers (their own setup), after the Kokoro models
        reader = KokoroReaders.missing()
        busy = "languages" in SETUP_RUNNING
        lines.insert(last_kokoro + 1, (dict(CATALOG[last_kokoro], engine="languages"),
                                       tr("Kokoro: Japanese, Mandarin")) + (
            ("warn", tr("Being set up right now.")) if busy else
            ("warn", tr("Not set up on this PC yet (%s): Kokoro's Japanese and Mandarin voices need it.") %
             SETUP_ENGINES["languages"][1]) if reader == "environment" else
            ("bad", tr("Some of RPTTS's files are missing: run the RPTTS installer again.")) if reader else
            ("ok", tr("Set up. Reads Kokoro's Japanese and Mandarin voices, on the processor."))))
        for component, missing in (("translate", setup_worker("translate").missing()), ("rvc", self.rvc_problem)):
            name, size = SETUP_ENGINES[component]
            level, status = (("warn", tr("Needs a one-time setup (%s).") % size) if missing else
                             ("ok", tr("Set up and ready on this PC.")))
            lines.append((dict(engine=component), tr(name), level, status))
        shown_tasks = set()
        # (session 42: wrap widths grow with Windows' scaling, like Settings: at 150 % the fixed 340 px wrapped the
        # Hindi / Arabic / Chinese statuses into a window 1148 px tall, of 1008)
        for e, name, level, text in lines:  # one line per model, so the window fits small screens
            engine = e.get("engine")
            task = self.component_installs.get(engine)
            show_task = task is not None and (task.running or task.failed)
            if show_task:
                level = "warn"
                text = tr("Installation failed.") if task.failed else tr("Installation in progress.")
            ttk.Label(f, text=symbols[level], style="%sBold.TLabel" % styles[level]).grid(
                row=row, column=0, sticky="nw", padx=(0, 6), pady=2)
            ttk.Label(f, text=name, style="Bold.TLabel").grid(row=row, column=1, sticky="nw", padx=(0, 12),
                                                               pady=2)
            ttk.Label(f, text=text, style="Hint.TLabel", wraplength=self.wrap_px(340), justify="left").grid(
                row=row, column=2, sticky="nw", pady=2)
            needs_setup = engine in SETUP_ENGINES and (
                self.rvc_problem if engine == "rvc" else setup_worker(engine).missing() == "environment")
            if show_task and engine not in shown_tasks:
                shown_tasks.add(engine)
                ttk.Button(f, text=tr("Details") if task.failed else tr("Progress"), command=task.open).grid(
                    row=row, column=3, sticky="ne", padx=(12, 0))
            elif not show_task and level == "warn" and needs_setup and engine_setup_command(engine):
                ttk.Button(f, text=tr("Set up"), command=lambda en=engine, ent=e: (
                    self.run_engine_setup(en, ent if "id" in ent else None), win.destroy())).grid(
                                                                         row=row, column=3, sticky="ne",
                                                                         padx=(12, 0))
            row += 1
        ttk.Label(f, text=tr("Pick a model in the Voice engine list to use it. Models that run on the processor work "
                             "on any PC; the others need a graphics card."), style="Hint.TLabel", wraplength=self.wrap_px(520),
                  justify="left").grid(row=row, column=0, columnspan=4, sticky="w", pady=(10, 0))
        close = ttk.Button(f, text=tr("Close"), command=win.destroy)
        close.grid(row=row + 1, column=0, columnspan=4, sticky="e", pady=(12, 0))
        win.protocol("WM_DELETE_WINDOW", win.destroy)
        win.bind("<Escape>", lambda e: win.destroy())
        win.update_idletasks()
        x = parent.winfo_rootx() + (parent.winfo_width() - win.winfo_reqwidth()) // 2
        y = parent.winfo_rooty() + max(0, (parent.winfo_height() - win.winfo_reqheight()) // 4)
        win.geometry("+%d+%d" % (max(0, x), max(0, y)))
        if self.v_top.get():
            win.attributes("-topmost", True)
        win.deiconify()
        set_titlebar_dark(win, t["dark"])
        win.lift()
        close.focus_set()

    def update_info(self):
        """Keep technical details in the guide, with important memory warnings visible on Voice."""
        e = self.current_entry()
        files = entry_files(e, self.voice_id())
        mb = entry_mb(e)
        if model_language(e, self.voice_id()):      # RPTTS 0.9.1: that language's own download (Pocket TTS)
            mb = int(round(sum(r.size for r in files) / 1e6))
        facts = [(size_text(mb) + (tr(" per voice") if e["kind"] == "piper" else "")) if mb else tr("built in")]
        if e.get("params"):
            facts.append(tr(e["params"]))
        if files:
            facts.append(tr("downloaded") if files_ready(files) else tr("not downloaded yet"))
        weights = self.loaded_weights(e)
        if weights:
            facts.append(weights)
        amd = bool(e.get("engine")) and on_amd(e["engine"])        # session 39: it runs on the AMD card here
        self.v_info.set("%s\n%s" % (amd_model_note(e["note"]) if amd else tr(e["note"]), " \u00b7 ".join(facts)))
        hint = {
            "kokoro-best": "A natural everyday voice. Try Kokoro Faster if you need quicker replies.",
            "kokoro-fast": "A natural voice tuned for quick replies.",
            "qwen3-1.7b": "Supports speaking tones and expressions. Needs an NVIDIA graphics card.",
            "qwen3-1.7b-int8": "Supports tones and expressions with less graphics memory. Needs an NVIDIA card.",
        }.get(e["id"], e["note"])
        self.v_engine_hint.set((amd_model_note(hint) if amd else tr(hint)) +
                               ("\n" + weights if weights and "bf16" in weights else ""))
        level, text = pc_status(e, self.kokoro_langs())
        if level == "ok" or not text:
            self.lbl_pc_status.grid_remove()
        else:
            self.v_pc_status.set(("\u2716 " if level == "bad" else "\u26a0 ") + text)
            self.lbl_pc_status.configure(style="Bad.TLabel" if level == "bad" else "Warn.TLabel")
            self.lbl_pc_status.grid()
        self.update_tone_state()
        self.on_translate_state(*self.tr_state)      # (session 8: whether this model speaks the Into language)

    def loaded_weights(self, e):
        """RTTS Custom: for the loaded int8 entry, whether the int8 kernel really runs or it fell back to bf16 (the
        worker reports what it loaded: "int8-g128" or "bf16")."""
        if e is not self.loaded_entry or str((e.get("options") or {}).get("weights", "")).lower() != "int8":
            return ""
        got = str(getattr(self.engine, "info", {}).get("weights") or "")
        if got.startswith("int8"):
            return tr("int8 weights active")
        return tr("int8 kernel missing: running the normal bf16 weights (more video memory)")

    @staticmethod
    def needs_large_confirm(entry):
        """Large (1B+) models ask before their first download, and only then."""
        return is_large(entry) and not files_ready(entry_files(entry, ""))

    def confirm_startup_model(self):
        """The saved model is a large one that isn't downloaded: ask, or fall back to the default model."""
        if self.closing:
            return
        entry = self.current_entry()
        if not self.confirm_large_model(entry):
            entry = CATALOG_BY_ID[DEFAULT_MODEL]
            self.v_model.set(model_label(entry))
            self.fill_voice_list(catalog_voices(entry, self.language()), prefer=DEFAULT_VOICE)
        self.chosen_entry = entry
        self.update_info()
        self.start_engine_load(entry, self.voice_id())

    def on_model_change(self, _event=None):
        entry = self.current_entry()
        large = entry is not self.chosen_entry and self.needs_large_confirm(entry)
        if large:
            if not self.confirm_large_model(entry):
                self.v_model.set(model_label(self.chosen_entry))
                return
        before = self.chosen_entry
        self.chosen_entry = entry
        self.fill_voice_list(catalog_voices(entry, self.language()))
        if not large and entry is not before:
            self.check_download("model")      # session 32: ask before downloading it (may keep the old model)
        self.update_info()
        self.request_engine()

    # ---------------- voice language ----------------
    def language(self):
        """The code of the language picked under Voice > Language."""
        name = self.v_lang.get()
        return next((code for code, n in LANGUAGES if n == name), DEFAULT_LANGUAGE)

    def show_language(self, lang, prefer_voice=None):
        """Offer only the models and voices that speak `lang`; switch model if the current one can't.

        Doesn't load anything (callers do). Returns the entry that is now picked."""
        self.v_lang.set(LANGUAGE_NAMES.get(lang, LANGUAGE_NAMES[DEFAULT_LANGUAGE]))
        models = models_for(lang)
        self.cb_model["values"] = [model_label(e) for e in models]
        entry = self.current_entry()
        if entry not in models:
            # the closest kind of model that speaks it: Kokoro if it can, else Piper Medium, else eSpeak. Session 32:
            # one that is already on this PC first (a voice of it in that language downloaded), so a language change
            # downloads nothing when it doesn't have to
            have = self.installed_choice(lang)
            entry = have[0] if have else next(
                (CATALOG_BY_ID[i] for i in self.LANGUAGE_FALLBACK if CATALOG_BY_ID[i] in models), models[0])
            if have and prefer_voice is None:
                prefer_voice = have[1]
            self.v_model.set(model_label(entry))
        self.chosen_entry = entry
        pairs = catalog_voices(entry, lang)
        if prefer_voice is None:
            # RTTS Custom: keep the speaker. Qwen3-TTS voices are "<language>/<speaker>" (en/vivian -> ja/vivian);
            # RPTTS 0.9.1: Pocket TTS's English voices have plain ids (alba -> it/alba -> alba)
            cur = self.voice_id()
            speaker = cur.split("/", 1)[1] if "/" in cur else cur
            ids = {v for v, _label in pairs}
            prefer_voice = next((c for c in ("%s/%s" % (lang, speaker), speaker) if c in ids), None)
        self.fill_voice_list(pairs, prefer=prefer_voice)
        self.update_lang_note()
        return entry

    def update_lang_note(self):
        """Tell the user which models can't speak the picked language (and how to type it, where that matters)."""
        lang = self.language()
        lines = []
        missing = [e["name"] for e in CATALOG if e not in models_for(lang)]
        if missing:
            lines.append(tr("Not every voice speaks this language. Not available in it: %s.") % ", ".join(missing))
        tip = LANGUAGE_TIPS.get(lang)
        if tip:
            lines.append(branded(tip))
        self.v_lang_note.set("\n".join(lines))
        if lines:
            self.lbl_lang_note.grid()
        else:
            self.lbl_lang_note.grid_remove()

    def on_language_change(self, _event=None):
        self.show_language(self.language())
        self.check_download("language")       # session 32: ask before downloading (may pick an installed voice)
        self.update_info()
        self.request_engine()
        self.update_translation()

    def on_voice_change(self, _event=None):
        entry, voice = self.current_entry(), self.voice_id()
        piper = entry["kind"] == "piper"   # each Piper voice is its own file
        key = engine_key(entry, voice)
        if (not piper and not self.loading and self.engine is not None
                and entry is self.loaded_entry and key == self.loaded_key):
            self.loaded_voice = voice
        self.update_info()
        # RPTTS 0.9.1: a Pocket TTS voice in another language is another model (loaded the same way)
        current = self.loading_key if self.loading else self.loaded_key
        if piper or (current is not None and current[0] == key[0] and current != key):
            if not self.check_download("voice"):      # session 32: not downloaded: the old voice stays picked
                self.update_info()
            self.request_engine()

    # ---------------- RTTS Custom (session 7): speaking tone ----------------
    def tone_key(self):
        """The tone picked under Voice Options ("off", "plain", ... : TONE_CHOICES keys)."""
        label = self.v_tone.get()
        return next((key for key, lbl in TONE_CHOICES if tr(lbl) == label), "off")

    def set_tone(self, key):
        key = key if key in dict(TONE_CHOICES) else "off"
        self.v_tone.set(tr(dict(TONE_CHOICES)[key]))

    def tone_supported(self, entry=None):
        """The model takes a speaking tone (Qwen3-TTS 1.7B, bf16 or int8)."""
        return (entry or self.current_entry())["id"] in TONE_MODELS

    def tone_for_job(self):
        """The tone a message carries: None when it is Off or the model can't take one (then nothing is sent)."""
        key = self.tone_key()
        return key if key != "off" and self.tone_supported() else None

    def on_tone_change(self):
        self.update_tone_state()            # (takes effect with the next message; nothing reloads)

    def update_tone_state(self):
        """The Tone menu is greyed out for models that can't take a tone; the choice stays for when one is picked."""
        cb = getattr(self, "cb_tone", None)
        if cb is None:
            return
        ok = self.tone_supported()
        cb.configure(state="readonly" if ok else "disabled")
        self.v_tone_note.set("" if ok else tr("Qwen3-TTS 1.7B only"))

    def output_name(self):
        """Keep saving the original Windows name, even when we expand its truncated display label."""
        i = self.cb_out.current()
        return self.out_devices[i][1] if 0 <= i < len(self.out_devices) else ""

    def fill_devices(self, preferred):
        try:
            self.out_devices, self.default_out = list_outputs()
        except Exception as e:
            self.out_devices, self.default_out = [], None
            self.set_status(tr("Couldn't list audio devices: %s") % e)
        names = [n for _, n in self.out_devices]
        self.cb_out["values"] = ["CABLE Input  ·  VB-Audio Virtual Cable"
                                 if n == "CABLE Input (VB-Audio Virtual C" else n for n in names]
        idx = find_index(names, preferred)
        if idx < 0:
            idx = find_index(names, "CABLE Input")
        if idx < 0 and names:
            idx = 0
        if idx >= 0:
            self.cb_out.current(idx)
        else:
            self.v_output.set(tr("No output selected"))
        if find_index(names, "CABLE") < 0:
            self.set_status(tr("VB-Cable not found - install it, restart, then press Refresh devices")
                            if self.running else tr("Stopped - VB-Cable not found (see Get VB-Cable)"))

    def refresh_devices(self):
        keep = self.output_name()
        with self.audio_lock:              # no stream can open while PortAudio restarts
            if self._streams == 0:
                try:
                    sd._terminate()
                    sd._initialize()
                except Exception:
                    log_error(traceback.format_exc())
            self.fill_devices(keep)
        if find_index([n for _, n in self.out_devices], "CABLE") >= 0:
            self.refresh_ready_status()

    def target_devices(self):
        devs = []
        i = self.cb_out.current()
        if 0 <= i < len(self.out_devices):
            devs.append(self.out_devices[i][0])
        if self.v_mon.get() and self.default_out is not None and self.default_out not in devs:
            devs.append(self.default_out)
        return devs

    # ---------------- chat key ----------------
    def apply_chat_key(self):
        spec = parse_chat_key(self.v_key.get())
        taken = self.is_hotkey(spec)
        if spec is None or taken:
            messagebox.showwarning(
                APP_TITLE,
                (tr("%s is your Start / Stop key, so it can't open chat too. Pick another chat key, or change "
                    "the Start / Stop keys in Settings > Keybinds.") % key_display(spec[1])) if taken else
                (tr("That isn't a key I recognise: %r\n\nUse a single character (like /) or a key name "
                    "such as tab, enter or f2.") % self.v_key.get()))
            prev = self.snap["keyspec"]
            self.v_key.set(prev[1] if prev[0] == "char" else getattr(prev[1], "name", "/"))
            return False
        self.v_key.set(self.v_key.get().strip())
        self.sync_snap()
        self.refresh_ready_status()
        return True

    def is_hotkey(self, spec):
        """True if a parsed chat key is one of the Start / Stop keys."""
        return spec is not None and spec[0] == "key" and spec[1] in self.hotkeys.values()

    def sync_snap(self):
        spec = parse_chat_key(self.v_key.get())
        if spec is None or self.is_hotkey(spec):
            spec = self.snap["keyspec"]
        self.snap = {"keyspec": spec, "only": bool(self.v_only.get()),
                     "slash": bool(self.v_slash.get()),
                     "chat_scan": US_SCAN_CODES.get(spec[1].lower()) if spec[0] == "char" else None,
                     "start": self.hotkeys["start"], "stop": self.hotkeys["stop"],
                     "translate": self.hotkeys.get("translate")}

    # ---------------- settings ----------------
    def load_settings(self):
        data = dict(DEFAULTS)
        try:
            with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
                loaded = json.load(f)
            if isinstance(loaded, dict):
                data.update({k: v for k, v in loaded.items() if k in DEFAULTS})
                # (session 37) "spanish_model" (session 36's Faster / Best) is no setting any more: dropped here,
                # so Spanish is OPUS-MT whatever an older file says
        except Exception:
            pass
        self.apply_settings(data)

    def apply_settings(self, d):
        # session 39: where the engines run comes first (the character voice picked below loads in its environment)
        self.amd_on = bool(d.get("amd_gpu", True))
        self.v_amd.set(self.amd_on)
        self.apply_amd(reload=False)
        mid = LEGACY_MODELS.get(d.get("model"), d.get("model"))
        entry = CATALOG_BY_ID.get(mid) or CATALOG_BY_ID[DEFAULT_MODEL]
        lang = d.get("language") if d.get("language") in LANGUAGE_NAMES else DEFAULT_LANGUAGE
        self.v_model.set(model_label(entry))
        self.show_language(lang, prefer_voice=str(d.get("voice") or ""))   # may swap a model that can't speak it
        self.wanted_voice = str(d.get("voice") or "")   # a voice only the loaded model lists (e.g. a made one)
        self.v_speed.set(min(160, max(60, self._int(d.get("speed"), 100))))
        self.v_volume.set(min(100, max(0, self._int(d.get("volume"), 100))))
        self.v_out_pitch.set(rtts_pitch.semitones_to_slider(d.get("output_pitch")))
        self.set_filters(d.get("audio_filters"))
        self.hotkeys = self.load_hotkeys(d)
        self.update_hotkey_labels()
        key = str(d.get("key") or "/")
        spec = parse_chat_key(key)
        self.v_key.set(key if spec and not self.is_hotkey(spec) else "/")
        self.v_only.set(bool(d.get("only_roblox", True)))
        self.v_mon.set(bool(d.get("speakers", True)))
        self.v_interrupt.set(bool(d.get("interrupt", False)))
        self.v_slash.set(bool(d.get("slash_typed", False)))
        self.v_emoji.set(bool(d.get("skip_emojis", False)))
        self.v_actions.set(bool(d.get("skip_actions", False)))
        self.v_auto.set(bool(d.get("auto_update", False)))
        self.v_check.set(bool(d.get("update_check", True)))
        self.v_stats.set(bool(d.get("voice_stats", False)) and not CUSTOM_BUILD)  # RPTTS never sends stats
        self.rvc_device = d.get("rvc_device") if d.get("rvc_device") in dict(RVC_DEVICES) else "auto"
        self.rvc_streaming = bool(d.get("rvc_streaming", True))
        self.v_stream.set(self.rvc_streaming)
        preset = d.get("perf_preset")
        self.perf_preset = preset if preset in dict(rtts_stream.PRESET_CHOICES) else "auto"
        self.rvc_protect = min(50, max(0, self._int(d.get("rvc_protect"), 33))) / 100.0
        self.v_pitch.set(min(24, max(-24, self._int(d.get("rvc_pitch"), 0))))
        self.v_index.set(min(100, max(0, self._int(d.get("rvc_index"), 75))))
        self.on_char_slider()
        self.fill_char_list(prefer=str(d.get("rvc_voice") or ""))
        self.fill_profile_list(prefer=str(d.get("rvc_profile") or ""))
        theme = LEGACY_THEMES.get(d.get("theme"), d.get("theme"))
        self.v_theme.set(theme if theme in THEME_TILES else DEFAULT_THEME)
        accent = str(d.get("custom_accent") or "")
        self.v_custom_accent.set(accent.upper() if HEX_COLOR.match(accent) else DEFAULTS["custom_accent"])
        self.v_custom_base.set("dark" if d.get("custom_base") == "dark" else "light")
        ui = d.get("ui_language")
        self.ui_language_setting = ui if ui in {c for c, _n in UI_LANGUAGES} else ""
        self.v_top.set(bool(d.get("topmost", False)))
        self.diag_saved = bool(d.get("diagnostics", False))
        self.v_translate.set(bool(d.get("translate", False)))
        self.set_tr_target(d.get("translate_to"))
        self.update_translation()
        self.set_tone(d.get("tone"))
        self.guard_on = bool(d.get("guard", True))
        self.v_guard.set(self.guard_on)
        self.set_download_policy(d.get("model_downloads"))
        self.apply_theme()
        self.apply_topmost()
        self.fill_devices(str(d.get("output") or ""))
        self.on_slider()
        self.sync_snap()
        self.update_info()
        self.apply_diagnostics()
        self.apply_guard()

    @staticmethod
    def load_hotkeys(d):
        """Start / Stop keys from saved settings; anything unusable (or both the same) falls back to F6 / F7."""
        keys = {}
        for which, default in DEFAULT_HOTKEYS.items():
            k = keyboard.Key.__members__.get(str(d.get(which + "_key") or default).lower())
            keys[which] = k if hotkey_name(k) else keyboard.Key[default]
        if keys["start"] == keys["stop"]:
            keys = {w: keyboard.Key[n] for w, n in DEFAULT_HOTKEYS.items()}
        # RPTTS 0.9.2 phase 3: the Translate key is optional ("" = none); unusable or taken = none
        t = keyboard.Key.__members__.get(str(d.get("translate_key") or "").lower())
        keys["translate"] = t if hotkey_name(t) and t not in (keys["start"], keys["stop"]) else None
        return keys

    def translate_key_name(self):
        k = self.hotkeys.get("translate")
        return k.name if k is not None else ""

    @staticmethod
    def _int(v, default):
        try:
            return int(round(float(v)))
        except Exception:
            return default

    def save_settings(self):
        d = {
            "voice": self.voice_id(),
            "model": self.current_entry()["id"],
            "language": self.language(),
            "ui_language": self.ui_language_setting,
            "output": self.output_name(),
            "speed": round(self.v_speed.get()),
            "volume": round(self.v_volume.get()),
            "output_pitch": self.out_pitch(),
            "audio_filters": self.filter_settings(),
            "key": self.v_key.get().strip(),
            "only_roblox": bool(self.v_only.get()),
            "speakers": bool(self.v_mon.get()),
            "interrupt": bool(self.v_interrupt.get()),
            "slash_typed": bool(self.v_slash.get()),
            "skip_emojis": bool(self.v_emoji.get()),
            "auto_update": bool(self.v_auto.get()),
            "update_check": bool(self.v_check.get()),
            "voice_stats": bool(self.v_stats.get()),
            "theme": self.v_theme.get(),
            "custom_accent": self.v_custom_accent.get(),
            "custom_base": self.v_custom_base.get(),
            "topmost": bool(self.v_top.get()),
            "start_key": self.hotkeys["start"].name,
            "stop_key": self.hotkeys["stop"].name,
            "translate_key": self.translate_key_name(),
            "skip_actions": bool(self.v_actions.get()),
            "rvc_voice": self.char_id(),
            "rvc_pitch": round(self.v_pitch.get()),
            "rvc_index": round(self.v_index.get()),
            "rvc_protect": round(self.rvc_protect * 100),
            "rvc_profile": self.v_profile.get(),
            "rvc_device": self.rvc_device,
            "rvc_streaming": self.rvc_streaming,
            "perf_preset": self.perf_preset,
            "diagnostics": self.diag_saved,
            "translate": bool(self.v_translate.get()),
            "translate_to": self.tr_target_key(),
            "tone": self.tone_key(),
            "guard": self.guard_on,
            "model_downloads": self.model_downloads,
            "amd_gpu": self.amd_on,
        }
        try:
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
                json.dump(d, f, indent=2)
            self.set_status(tr("Settings saved"))
        except Exception as e:
            messagebox.showwarning(APP_TITLE, tr("Couldn't save settings.\n\n%s") % e)

    def reset_settings(self):
        keep_model = self.current_entry()["id"]
        d = dict(DEFAULTS)
        d["model"] = keep_model          # don't trigger a re-download/reload on reset
        d["language"] = self.language()  # nor switch the voice to another language
        d["ui_language"] = self.ui_language_setting
        d["theme"] = self.v_theme.get()  # looks are chosen in Settings, not reset here
        d["custom_accent"] = self.v_custom_accent.get()
        d["custom_base"] = self.v_custom_base.get()
        d["topmost"] = bool(self.v_top.get())
        d["auto_update"] = bool(self.v_auto.get())
        d["update_check"] = bool(self.v_check.get())  # privacy choices, so Reset doesn't change them
        d["voice_stats"] = bool(self.v_stats.get())
        d["start_key"] = self.hotkeys["start"].name   # keybinds are chosen in Settings too
        d["stop_key"] = self.hotkeys["stop"].name
        d["translate_key"] = self.translate_key_name()
        d["rvc_voice"] = self.char_id()               # keep the loaded character (pitch / index go back to default)
        d["rvc_device"] = self.rvc_device
        d["rvc_streaming"] = self.rvc_streaming       # chosen in Settings too
        d["perf_preset"] = self.perf_preset
        d["diagnostics"] = self.diag_saved
        d["guard"] = self.guard_on                    # chosen in Settings too (the tone goes back to Off)
        d["model_downloads"] = self.model_downloads   # ... and so is the download prompt (session 32)
        d["amd_gpu"] = self.amd_on                    # ... and the AMD card (session 39)
        self.apply_settings(d)
        self.request_engine()                      # the default voice may need another Piper file
        self.set_status(tr("Settings reset"))

    # ---------------- engine loading ----------------
    def request_engine(self):
        """Load the model / voice that is selected, unless it is already loaded (or loading)."""
        entry = self.current_entry()
        voice = self.voice_id()
        key = engine_key(entry, voice)
        if self.loading:
            if key == self.loading_key:
                return
        elif self.engine is not None and key == self.loaded_key and not self.backend_stale():
            return
        self.start_engine_load(entry, voice)

    def backend_stale(self):
        """Session 39: the loaded engine runs elsewhere than the AMD choice now says (the setting was switched, an AMD
        build was installed or uninstalled): request_engine loads it again."""
        eng, entry = self.engine, getattr(self, "loaded_entry", None)
        if eng is None or entry is None or getattr(eng, "backend", None) is None:
            return False
        return eng.backend != engine_backend(entry)

    # ---------------- session 39: the experimental AMD graphics card support ----------------
    def apply_amd(self, reload=True):
        """Route Kokoro, Chatterbox, Qwen3-TTS and the character voices to their AMD builds (or back) as the setting and
        the installed environments say. reload: load the voice model and the character voice again where they would
        now run elsewhere."""
        try:
            changed = apply_amd_choice(self.amd_on, self.character)
        except Exception:
            log_error(traceback.format_exc())
            return
        rtts_diag.event("amd_choice", use=AMD["use"], rocm=AMD["rocm"], envs=sorted(AMD["envs"].values()),
                        why=AMD["why"])
        if changed:
            had = self.char_id()
            try:
                self.rvc_problem = self.character.setup_problem()
            except Exception as e:
                log_error(traceback.format_exc())
                self.rvc_problem = str(e)
            if self.rvc_problem and self.character.worker.alive():
                threading.Thread(target=self.character.deactivate, daemon=True).start()
            if reload:
                self.fill_char_list(prefer=had)
                if had:
                    self.on_char_change()        # (CharacterVoice.activate restarts its worker in the new place)
        if reload:
            if self.engine is not None and not self.loading and self.backend_stale():
                self.request_engine()
            self.update_info()

    def on_amd_change(self):
        self.amd_on = bool(self.v_amd.get())
        self.save_ui_prefs()
        self.apply_amd()
        self.refresh_models_tab()

    def amd_hint(self):
        """The line under Use my AMD graphics card: the card and what can use it."""
        card, rocm = amd_hardware()
        if card is None:
            return "No AMD graphics card found. Off: everything runs as it did before."
        name = "%s (%s)" % (card.name, card.arch) if card.arch else card.name
        if rocm:
            return ("Graphics card: %s. Kokoro, Chatterbox, Qwen3-TTS and character voices run on it once their AMD "
                    "builds are installed (Settings > Models and Languages > Show: Voice engines). Off: they run as "
                    "before." % name)
        return ("Graphics card: %s. It isn't on AMD's list for PyTorch on Windows (Radeon RX 7000 and RX 9000), so "
                "only Kokoro can use it, through DirectML. Off: Kokoro runs on the processor." % name)

    def start_engine_load(self, entry, voice):
        self.load_gen += 1
        gen = self.load_gen
        self.loading = True
        self.loading_key = engine_key(entry, voice)
        self.loading_sel = (entry, voice)
        self.engine_ready.clear()          # speech jobs wait here until the new model is ready
        self.set_progress(0)
        self.set_speed("")
        self.show_progress_row(False)
        self.load_t0 = time.time()
        self.load_text = tr("Loading %s ...") % entry["name"]
        self.set_status(self.load_text)
        self.root.after(1000, self.tick_load, gen)
        threading.Thread(target=self._load_engine, args=(entry, voice, gen), daemon=True).start()

    def load_status(self, text, gen):
        """A loading thread's status message; one from a load that has since been replaced is ignored (RPTTS 0.9.1: a
        cancelled download kept showing its percentage under the next model's name)."""
        if gen != self.load_gen:
            return
        self.load_text = text
        self.set_status(text)

    def tick_load(self, gen):
        """RPTTS 0.9.1: how many seconds the load has taken, after its status message (a long first start looked
        stuck). Not while a download shows its own progress."""
        if gen != self.load_gen or not self.loading or self.closing:
            return
        secs = int(time.time() - self.load_t0)
        if secs >= 3 and not getattr(self, "progress_shown", False) and self.load_text:
            self.set_status("%s  %s" % (self.load_text, tr("(%d s)") % secs))
        self.root.after(1000, self.tick_load, gen)

    def _load_engine(self, entry, voice, gen):
        with self.load_lock:
            if gen != self.load_gen:
                return                     # a newer choice replaced this one while it waited
            lk = engine_key(entry, voice)
            if self.engine is not None and lk == self.loaded_key:
                self.engine_ready.set()
                self.post(self.on_engine_ready, gen)
                return
            status = lambda t: self.post(self.load_status, t, gen)
            prog = lambda p: self.post(self.download_progress, p, gen)
            spd = lambda t: self.post(self.set_speed, t, gen)
            cancelled = lambda: gen != self.load_gen or self.closing
            previous = (self.loaded_entry, self.loaded_voice) if self.engine is not None else None
            t_load = time.perf_counter()
            rtts_diag.event("load_start", model=entry["id"], voice=voice,
                            previous=previous[0]["id"] if previous else None)
            try:
                # RTTS Custom: the old engine leaves before the new one loads (once its files are downloaded), so
                # two models are never in memory together. Loading the new one first put both on the graphics card:
                # measured with a game's share of the card held, every switch to or from Qwen3-TTS filled the
                # 8 GB card (7.8 GB) and pushed up to 1.2 GB into system RAM, which slows everything that uses it.
                # Messages wait during a load either way (engine_ready is cleared when it starts).
                eng = build_engine(entry, voice, status, prog, cancelled, spd,
                                   before_load=lambda: self.release_engine(entry))
                if cancelled():
                    eng.close()
                    rtts_diag.event("load_cancelled", model=entry["id"])
                    return
                self.set_engine(eng, entry, voice)
                info = getattr(eng, "info", None) or {}
                rtts_diag.event("load_done", model=entry["id"], seconds=round(time.perf_counter() - t_load, 2),
                                **{k: info.get(k) for k in ("load_seconds", "warmup_seconds", "weights", "lean",
                                                            "vram_allocated_mb", "vram_reserved_mb", "vram_peak_mb",
                                                            "decoder_graphs", "device") if k in info})
                self.post(self.on_engine_ready, gen)
            except DownloadCancelled:
                rtts_diag.event("load_cancelled", model=entry["id"])
                return
            except Exception as e:
                problem = classify_engine_error(e, entry)      # RPTTS 0.9.1: what the message says helps
                rtts_diag.event("load_failed", model=entry["id"], error=error_text(e), kind=problem.kind,
                                seconds=round(time.perf_counter() - t_load, 2))
                log_error(traceback.format_exc())
                if previous is not None and self.engine is None and not cancelled():
                    # the old model had already left: put it back, so a failed switch doesn't leave RTTS mute
                    pe, pv = previous
                    status(tr("Couldn't load %s - going back to %s ...") % (entry["name"], pe["name"]))
                    try:
                        old = build_engine(pe, pv, status, prog, cancelled, spd)
                        if cancelled():
                            old.close()
                            return
                        self.set_engine(old, pe, pv)
                    except DownloadCancelled:
                        return
                    except Exception:
                        log_error(traceback.format_exc())
                if problem.kind in ("download", "disk"):
                    problem.retry = lambda: self.retry_voice_download(entry, voice)
                self.post(self.on_engine_failed, problem, gen, entry)

    def retry_voice_download(self, entry, voice):
        self.v_model.set(model_label(entry))
        self.show_language(voice_language(entry, voice), prefer_voice=voice)
        self.update_info()
        self.request_engine()
        self.update_translation()

    def set_engine(self, eng, entry, voice):
        self.engine = eng
        self.loaded_key = engine_key(entry, voice)
        self.loaded_entry = entry
        self.loaded_voice = voice
        self.engine_ready.set()

    def release_engine(self, coming=None):
        """End the loaded engine and free its memory (RAM and video memory), after the message it is making: that
        message is given up to ENGINE_RELEASE_WAIT seconds to finish being made (what is made keeps playing), then
        it is stopped. Runs on the loading thread."""
        old = self.engine
        if old is None:
            return
        if coming is not None:
            self.post(self.set_status, tr("Loading %s ...") % coming["name"])
        t = time.perf_counter()
        locked = SYNTH_LOCK.acquire(timeout=ENGINE_RELEASE_WAIT)
        stopped = not locked
        if not locked:
            self.cancel_speech()           # a long message is still being made: stop it
            locked = SYNTH_LOCK.acquire(timeout=5)
        rtts_diag.event("release", model=getattr(old, "entry", {}).get("id") or old.__class__.__name__,
                        waited_s=round(time.perf_counter() - t, 2), stopped_message=stopped)
        try:
            self.engine = None
            self.loaded_key = None
            try:
                old.close()                # ends its process (if it was still making a message, that ends it too)
            except Exception:
                log_error(traceback.format_exc())
        finally:
            if locked:
                SYNTH_LOCK.release()

    def on_engine_ready(self, gen):
        if gen != self.load_gen:
            return
        self.loading = False
        self.set_progress(0)
        self.set_speed("")
        self.show_progress_row(False)
        self.apply_priority()
        # a PyTorch voice streams plain audio to the character voice: make sure the character voice is ready for it
        # (a voice loaded for Kokoro without Orpheus's files wasn't prepared for streaming)
        audio = getattr(self.engine, "stream_kind", "") == "audio"
        ch = self.character
        if ch.audio_streams != audio:
            ch.audio_streams = audio
            if audio and self.char_id() and self.rvc_streaming and not self.rvc_problem and ch.voice_id and \
                    not ch.stream_tried:
                self.on_char_change()
        pairs = self.menu_voices()                          # e.g. Kokoro: only voices the file really has
        want = getattr(self, "wanted_voice", "")
        self.fill_voice_list(pairs, prefer=want if want in [v for v, _l in pairs] else None)
        self.wanted_voice = ""
        self.update_info()
        weights = self.loaded_weights(self.loaded_entry)
        self.refresh_models_tab()                           # (session 32: what is in use changed)
        note, self.download_note = getattr(self, "download_note", ""), ""
        gpu_note = getattr(self.engine, "gpu_note", "")
        if note:
            self.set_status(note)                           # (session 32: what wasn't downloaded, and why this voice)
        elif gpu_note:
            self.set_status(tr(gpu_note))                   # (session 39: Kokoro couldn't use the graphics card)
        elif find_index([n for _, n in self.out_devices], "CABLE") < 0:
            self.set_status(tr("Voice engine ready - VB-Cable not found (see Get VB-Cable)"))
        elif weights and not self.engine.info.get("weights", "").startswith("int8"):
            self.set_status(tr("Voice engine ready, but %s") % weights)      # the int8 entry fell back to bf16
        else:
            self.set_status(self.ready_text() if self.running else
                            tr("Voice engine ready - press Start (%s)") % key_display(self.hotkeys["start"]))

    def menu_voices(self):
        """Voices to offer for the loaded engine. A Piper engine holds just one voice, so offer the model's full list."""
        lang = self.language()
        if self.loaded_entry["kind"] == "piper":
            return catalog_voices(self.loaded_entry, lang)
        got = [p for p in self.engine.voice_list() if voice_language(self.loaded_entry, p[0]) == lang]
        return got or catalog_voices(self.loaded_entry, lang)

    def on_engine_failed(self, problem, gen, entry=None):
        """A load failed (problem: an EngineProblem). RPTTS 0.9.1: one sentence in the status bar, and a message that
        says what helps (with Details, and a Set up button when that fixes it). It never shows over the game (it would
        take the keyboard, and Enter would press its button): with the old model still loaded, only when RPTTS's
        window has the keyboard; with no voice left, then or as soon as the player comes back to RPTTS."""
        if gen != self.load_gen:
            return
        if not isinstance(problem, EngineProblem):
            problem = classify_engine_error(problem, entry or self.current_entry())
        entry = entry or self.current_entry()
        self.loading = False
        self.set_progress(0)
        self.set_speed("")
        self.show_progress_row(False)
        if self.engine is not None:        # keep using the model that works (put back if it had already left)
            self.engine_ready.set()
            self.apply_priority()
            self.chosen_entry = self.loaded_entry
            self.v_model.set(model_label(self.loaded_entry))
            self.fill_voice_list(self.menu_voices(), prefer=self.loaded_voice)
            self.update_info()
            self.set_status(tr("Couldn't load that model: %s") % problem.summary)
            if self.app_focused():
                self.show_engine_problem(problem, entry, still_using=self.loaded_entry["name"])
            elif getattr(problem, "retry", None):
                self.pending_problem = (problem, entry, gen)
            return
        self.cancel_speech()               # don't speak messages queued for the load that failed later on
        self.set_status(tr("Voice engine failed to load: %s") % problem.summary)
        if self.app_focused():
            self.show_engine_problem(problem, entry)
        else:
            self.pending_problem = (problem, entry, gen)

    def show_pending_problem(self, event=None):
        """RPTTS 0.9.1: the failure message of a load that failed while the player was in the game, once one of
        RPTTS's windows has the keyboard; dropped if another load has started or a voice is loaded since."""
        pending = getattr(self, "pending_problem", None)
        if pending is None:
            return
        self.pending_problem = None
        problem, entry, gen = pending
        if gen == self.load_gen and not self.loading and not self.closing:
            if self.engine is None or getattr(problem, "retry", None):
                active = self.loaded_entry["name"] if self.engine is not None else None
                self.root.after_idle(lambda: self.show_engine_problem(problem, entry, still_using=active))

    def app_focused(self):
        """RPTTS 0.9.1: one of RPTTS's windows has the keyboard (the player is looking at it, not playing)."""
        try:
            return self.root.focus_get() is not None
        except (KeyError, tk.TclError):
            return True                    # (a combobox's open list has it: Tk can't name that widget)

    def show_engine_problem(self, problem, entry, still_using=None):
        """RPTTS 0.9.1: why a voice engine couldn't start in one sentence, what helps, the technical part behind
        Details, and a Set up button when setting the engine up (again) fixes it. Not modal: RPTTS stays usable."""
        old = getattr(self, "problem_win", None)
        if old is not None and old.winfo_exists():
            old.destroy()
        t = self.theme
        parent = self.root
        win = tk.Toplevel(parent)
        self.problem_win = win
        win.withdraw()
        win.title(APP_TITLE)
        win.resizable(False, False)
        win.transient(parent)
        self.apply_icon(win)
        win.configure(bg=t["face"])
        f = ttk.Frame(win, padding=(18, 14, 18, 14))
        f.grid(row=0, column=0, sticky="nsew")
        f.columnconfigure(0, weight=1)
        ttk.Label(f, text=problem.summary, style="Bold.TLabel", wraplength=430, justify="left").grid(
            row=0, column=0, sticky="w")
        row = 1
        for text in ([tr("RPTTS keeps using %s.") % still_using] if still_using else []) + [problem.action]:
            if text:
                ttk.Label(f, text=text, wraplength=430, justify="left").grid(row=row, column=0, sticky="w",
                                                                              pady=(6, 0))
                row += 1
        box = ttk.Frame(f, style="Field.TFrame", padding=2)
        box.columnconfigure(0, weight=1)
        txt = tk.Text(box, height=7, width=58, wrap="word", font=ui_font(), relief="flat", borderwidth=0,
                      highlightthickness=0, padx=6, pady=4, bg=t["field"], fg=t["text"],
                      selectbackground=t["accent_dark"], selectforeground=on_color(t["accent_dark"]),
                      inactiveselectbackground=t["accent_dark"])
        sb = ttk.Scrollbar(box, orient="vertical", command=txt.yview)
        txt.configure(yscrollcommand=sb.set)
        txt.grid(row=0, column=0, sticky="nsew")
        sb.grid(row=0, column=1, sticky="ns")
        txt.insert("1.0", "\n\n".join(p for p in (problem.details, tr("Error log: %s") % ERROR_LOG) if p))
        txt.configure(state="disabled")      # (still selectable, to copy into a bug report)
        box_row = row
        bf = ttk.Frame(f)
        bf.grid(row=row + 1, column=0, sticky="e", pady=(12, 0))

        def details():
            if box.winfo_ismapped():
                box.grid_remove()
                det.configure(text=tr("Details"))
            else:
                box.grid(row=box_row, column=0, sticky="nsew", pady=(10, 0))
                det.configure(text=tr("Hide details"))

        first = None
        if problem.setup and engine_setup_command(problem.setup):
            first = ttk.Button(bf, text=tr("Set up %s") % SETUP_ENGINES[problem.setup][0],
                               command=lambda: self.run_engine_setup(problem.setup, entry, win))
            first.pack(side="left", padx=(0, 8))
        elif getattr(problem, "retry", None):
            def retry():
                win.destroy()
                problem.retry()

            first = ttk.Button(bf, text=tr("Retry Download"), command=retry)
            first.pack(side="left", padx=(0, 8))
        det = ttk.Button(bf, text=tr("Details"), command=details)
        det.pack(side="left")
        ok = ttk.Button(bf, text=tr("OK"), command=win.destroy)
        ok.pack(side="left", padx=(8, 0))
        win.protocol("WM_DELETE_WINDOW", win.destroy)
        win.bind("<Escape>", lambda e: win.destroy())
        win.bind("<Return>", lambda e: e.widget.invoke() if isinstance(e.widget, ttk.Button) else None)
        win.update_idletasks()
        x = parent.winfo_rootx() + (parent.winfo_width() - win.winfo_reqwidth()) // 2
        y = parent.winfo_rooty() + max(0, (parent.winfo_height() - win.winfo_reqheight()) // 3)
        win.geometry("+%d+%d" % (max(0, x), max(0, y)))
        if self.v_top.get():
            win.attributes("-topmost", True)
        win.deiconify()
        set_titlebar_dark(win, t["dark"])
        win.lift()
        (first or ok).focus_set()

    def run_engine_setup(self, engine, entry, win=None):
        """Start one optional component and report its output inside RPTTS."""
        if SETUP_RUNNING:
            self.component_installs[next(iter(SETUP_RUNNING))].open()
            return
        cmd = engine_setup_command(engine)
        if not cmd:
            return
        if win is not None and win.winfo_exists():
            win.destroy()
        name = SETUP_ENGINES[engine][0]
        task = self.component_installs.get(engine)
        if task is None:
            task = self.component_installs[engine] = InstallProgress(
                self, tr(name), lambda: self.run_engine_setup(engine, entry))
        task.restart()
        path = DATA_DIR / ("component-%s.log" % engine)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            output = path.open("w", encoding="utf-8")
        except OSError as e:
            task.finish(tr("Couldn't open the installation log."), "%s: %s" % (path, e))
            return
        try:
            proc = popen_outside_bundle(cmd, dict(os.environ), cwd=str(APP_DIR),
                                        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                        errors="replace", **rtts_install.hidden_setup_options())
        except OSError as e:
            output.close()
            log_error(traceback.format_exc())
            task.finish(tr("Couldn't start the installation."), str(e))
            return
        SETUP_RUNNING[engine] = proc
        job = end_with_rtts(proc)
        self.set_status(tr("Setting up %s ...") % name)
        rtts_diag.event("engine_setup", engine=engine)

        def capture():
            from collections import deque

            tail = deque(maxlen=40)
            with output, proc.stdout:
                for line in proc.stdout:
                    if line.startswith("@@ "):           # session 33: a progress line (setup_common.ps1)
                        shown = setup_progress(line)
                        if shown:
                            self.post(task.update, *shown)
                        continue
                    try:
                        output.write(line)
                        output.flush()
                    except OSError:
                        pass       # keep draining the pipe even if the log drive fills
                    line = line.strip()
                    if line:
                        tail.append(line)
                    if line.startswith("== "):
                        self.post(task.update, line[3:])
            code = proc.wait()
            if job:
                _kernel32.CloseHandle(job)
            self.post(self.on_engine_setup_done, engine, entry, code, path, list(tail))

        threading.Thread(target=capture, daemon=True).start()

    def on_engine_setup_done(self, engine, entry, code, log_path, tail):
        SETUP_RUNNING.pop(engine, None)
        if self.closing:
            return
        getattr(self, "engine_sizes", {}).pop(engine, None)
        self.refresh_models_tab()
        name = SETUP_ENGINES[engine][0]
        if engine in AMD_SETUP:                  # session 39: an AMD build: the engines go to it now (if it is used)
            ready = amd_env_ready(engine)
            self.apply_amd(reload=False)
            if engine == "rvc-amd":
                self.rvc_problem = self.character.setup_problem()
                ready = ready and (self.character.env_key != "rvc-amd" or self.rvc_problem is None)
        elif engine == "rvc":
            self.rvc_problem = self.character.setup_problem()
            ready = self.rvc_problem is None
        else:
            ready = setup_worker(engine).missing() is None
        rtts_diag.event("engine_setup_done", engine=engine, code=code, ready=ready)
        task = self.component_installs[engine]
        if code != 0 or not ready:
            heading = tr("Couldn't install %s.") % tr(name)
            reason = next((line.removeprefix("[ERROR] ") for line in reversed(tail) if line.startswith("[ERROR] ")),
                          tr("Open Details for the setup output."))
            task.finish(heading + " " + reason,
                        "\n".join([tr("Exit code: %d") % code, tr("Setup log: %s") % log_path, "", *tail]))
            self.set_status(heading)
        else:
            done = tr("%s is ready.") % tr(name)
            task.finish(done)
            self.set_status(done)
        if code == 0 and ready and entry is not None and engine not in ("languages", "translate", "rvc", "rvc-amd",
                                                                        "kokoro-amd") and \
                self.engine is None and not self.loading and self.current_entry()["id"] == entry["id"]:
            self.set_status(tr("%s is set up - loading %s ...") % (name, entry["name"]))
            self.request_engine()
        elif code == 0 and ready and engine in AMD_SETUP:
            self.apply_amd()                     # (a model loaded on the processor moves to the card)
        self.update_info()
        if engine in ("rvc", "rvc-amd") and ready:
            self.fill_char_list()
        if engine == "translate" and code == 0 and ready:
            self.update_translation()

    # ---------------- RPTTS 0.9.1: Kokoro's Japanese and Mandarin readers (KokoroReaders) ----------------
    def kokoro_langs(self):
        """The languages Kokoro's readers will read for the picked voice and Voice > Into (translation on): a set of
        KOKORO_READERS, empty for another model."""
        e = self.current_entry()
        if e["kind"] != "kokoro":
            return set()
        langs = {voice_language(e, self.voice_id())}
        if hasattr(self, "v_translate") and self.v_translate.get():
            langs.add(self.translation_target())
        return langs & set(KOKORO_READERS)

    def update_readers(self):
        """Kokoro's readers for what is picked: started in the background when they are set up (so the first message
        doesn't wait for them); if they aren't, the setup message once per run, and only while RPTTS's window has the
        keyboard (never over the game: it would take the keyboard). Never waits."""
        langs = self.kokoro_langs()
        if not langs or self.closing:
            return
        if KokoroReaders.missing():
            if not getattr(self, "readers_prompted", False) and self.app_focused():
                problem = KokoroReaders.problem()
                if problem is not None:
                    self.readers_prompted = True
                    self.show_engine_problem(problem, self.current_entry())
            return
        eng = getattr(self, "engine", None)
        if isinstance(eng, KokoroEngine) and not self.loading:
            eng.readers.prepare_soon(langs)

    # ---------------- character voice (RVC) ----------------
    @staticmethod
    def char_off_label():
        return tr("Off")

    def char_id(self):
        """The character voice picked in the menu ("" = off)."""
        return self.char_map.get(self.v_char.get(), "")

    def fill_char_list(self, prefer=None):
        """Fill the Character menu from the voice library; keep `prefer` (a voice id) picked if it is there."""
        want = self.char_id() if prefer is None else prefer
        off = self.char_off_label()
        try:
            voices = [] if self.rvc_problem else self.character.library.voices()
        except Exception:
            log_error(traceback.format_exc())
            voices = []
        self.char_map = {off: ""}
        for v in voices:
            label = v["name"]
            while label in self.char_map:          # two voices with one name both stay pickable
                label += " "
            self.char_map[label] = v["id"]
        self.cb_char["values"] = list(self.char_map)
        self.v_char.set(next((label for label, vid in self.char_map.items() if vid == want), off))
        self.update_char_buttons()

    def update_char_buttons(self):
        off = bool(self.rvc_problem) or self.char_busy
        self.btn_import.configure(state="disabled" if off else "normal")
        self.btn_remove.configure(state="normal" if self.char_id() and not off else "disabled")
        self.cb_char.configure(state="disabled" if off else "readonly")

    def on_char_slider(self, *_):
        p = round(self.v_pitch.get())
        self.v_pitch_txt.set("%s %s" % ("%+d" % p if p else "0", tr("st")))
        self.v_index_txt.set("%d%%" % round(self.v_index.get()))

    def on_char_change(self, startup=False):
        """A character (or Off) was picked: load it in the worker in the background, or end the worker."""
        self.char_gen += 1
        gen = self.char_gen
        vid = self.char_id()
        self.update_char_buttons()
        if self.rvc_problem:
            self.set_char_info(tr(self.rvc_problem), warn=True)
            return
        if not vid:
            if not startup:
                threading.Thread(target=self.character.deactivate, daemon=True).start()
            self.set_char_info(tr("Using your regular speaker. Choose a character or import a voice (.pth and .index)."))
            return
        name = self.v_char.get().strip()
        self.set_char_info(tr("Loading %s ... (the first start takes a few seconds)") % name)
        device = self.rvc_device
        stream = rtts_stream.worker_stream_config() if self.rvc_streaming else None
        if not self.character.audio_streams:          # the model picked streams plain audio (PyTorch voices)
            self.character.audio_streams = self.current_entry()["kind"] == "worker"
        self.apply_priority()

        def work():
            t = time.perf_counter()
            try:
                info = self.character.activate(vid, device, stream)
            except Exception as e:
                if not isinstance(e, RVCError):
                    log_error(traceback.format_exc())
                rtts_diag.event("char_failed", character=vid, error=error_text(e))
                self.post(self.on_char_failed, gen, str(e))
                return
            if info is not None:
                rtts_diag.event("char_load", character=vid, seconds=round(time.perf_counter() - t, 2),
                                stream=bool(self.character.stream_ready), device=device)
                self.post(self.on_char_ready, gen)

        threading.Thread(target=work, daemon=True).start()

    def on_char_ready(self, gen):
        if gen == self.char_gen:
            self.show_char_info()

    def on_char_failed(self, gen, err):
        if gen != self.char_gen:
            return
        self.set_char_info(tr("The character voice couldn't load: %s") % err, warn=True)
        self.set_status(tr("Character voice unavailable. Using your regular speaker."))

    def set_char_info(self, text, warn=False):
        self.v_char_info.set(text)
        self.lbl_char_info.configure(style="Warn.TLabel" if warn else "Hint.TLabel")

    def show_char_info(self):
        """The line under the character controls: the voice, where it runs, how long the last message took."""
        vid = self.char_id()
        ch = self.character
        if not vid or ch.voice_id != vid or ch.state != "ready":
            return
        info = ch.voice_info or {}
        v = ch.library.get(vid) or {}
        meta = v.get("meta") or {}
        facts = ["RVC %s" % meta.get("version", "?"), "%d kHz" % (int(meta.get("sr") or 0) // 1000),
                 tr("with index") if info.get("index") else tr("no index")]
        where = tr("Runs on %s") % (info.get("device_text") or ch.device_text)
        if self.rvc_streaming:
            where += " · " + (tr("speaks while converting") if ch.stream_ready else tr("no streaming here"))
        t = ch.last_times
        if t:
            if "first" in t:
                where += " · " + tr("last message: first sound after %.2f s") % t["first"]
            else:
                where += " · " + tr("last message %.2f s") % t.get("total", 0)
        self.set_char_info("%s · %s\n%s" % (v.get("name", vid), " · ".join(facts), where))

    def character_job(self):
        """What say() needs to convert a message: None while the character voice is off."""
        vid = self.char_id()
        if not vid or self.rvc_problem:
            return None
        return {"voice": vid, "name": self.v_char.get().strip(), "pitch": round(self.v_pitch.get()),
                "index_rate": round(self.v_index.get()) / 100.0, "protect": self.rvc_protect}

    def convert_character(self, audio, sr, rvc, job):
        """The character voice stage (worker thread): TTS audio -> the character's voice.

        Waits while the voice is still loading. If it can't be used, the message keeps the TTS voice (with a
        warning in the status bar) rather than not being spoken. Returns (audio, sr), or (None, sr) if cancelled."""
        ch = self.character
        while not ch.ready.wait(0.2):
            if self.closing or job["gen"] != self.gen:
                return None, sr
            if ch.want != rvc["voice"] or ch.state in ("error", "off"):
                break
        if ch.ready.is_set() and ch.voice_id == rvc["voice"]:
            self.post(self.set_status, tr("Converting to %s ...") % rvc["name"])
            try:
                out, osr = ch.convert(audio, sr, rvc["voice"], rvc["pitch"], rvc["index_rate"], rvc["protect"])
                self.post(self.show_char_info)
                return out, osr
            except Exception as e:
                if not isinstance(e, RVCError):
                    log_error(traceback.format_exc())
                log_error("Character voice conversion failed: %s" % e)
                self.post(self.on_convert_failed, rvc["voice"], str(e))
        else:
            self.post(self.set_status, tr("Character voice is still loading. Used your regular speaker."))
        return audio, sr

    def on_convert_failed(self, vid, err):
        """A conversion failed (e.g. the worker crashed): say so, and restart it, but not over and over."""
        rtts_diag.event("convert_failed", character=vid, error=str(err)[:160],
                        worker_alive=self.character.worker.alive())
        self.set_char_info(tr("The last message couldn't be converted (%s). It used your regular speaker.")
                           % err, warn=True)
        self.set_status(tr("Character voice failed. The last message used your regular speaker."))
        now = time.time()
        self.char_restarts = [t for t in self.char_restarts if now - t < 300] + [now]
        if vid == self.char_id() and len(self.char_restarts) <= 3 and not self.character.worker.alive():
            self.on_char_change()              # starts the worker again (its info line says so)
            self.set_status(tr("Restarting the character voice. The last message used your regular speaker."))

    def import_character(self):
        """Import an RVC voice: pick its .pth (and .index), name it, then check + copy it in the background."""
        from tkinter import filedialog, simpledialog
        if self.rvc_problem or self.char_busy:
            return
        pth = filedialog.askopenfilename(parent=self.root, title=tr("%s - Pick an RVC voice model (.pth)") % APP_TITLE,
                                         filetypes=[(tr("RVC voice model"), "*.pth"), (tr("All files"), "*.*")])
        if not pth:
            return
        index = self.choose_character_index(pth)
        if index is False:
            return
        name = simpledialog.askstring(APP_TITLE, tr("Name for this character voice:"), initialvalue=guess_name(pth),
                                      parent=self.root)
        if name is None:
            return
        name = name.strip()[:40] or guess_name(pth)
        self.start_character_import(pth, index, name)

    def choose_character_index(self, pth, bad=None):
        """The .index to import with pth: a valid, populated one found beside it (detect_index), one the player
        picks, or None (import without one). False = the player cancelled the import. `bad` = (file name, reason)
        of an index already refused (the worker's check): the three-way question comes first."""
        from tkinter import filedialog
        if bad is None:
            best, valid, problems = detect_index(pth)
            if best is not None:
                return str(best)
            if not valid and problems:
                bad = (problems[0][0].name, problems[0][1])
            elif not messagebox.askyesno(
                    APP_TITLE,
                    tr("Several .index files are next to the model and it isn't clear which one belongs to it. Pick "
                       "it yourself?\n\nThe .index makes the voice sound more like the character. Without it the "
                       "voice still works.") if valid else
                    tr("No .index file was found next to the model. Pick it yourself?\n\n"
                       "The .index makes the voice sound more like the character. Without it the voice still works."),
                    parent=self.root):
                return None
        while True:
            if bad is not None:
                ans = messagebox.askyesnocancel(
                    APP_TITLE, tr("The index file %s can't be used: %s.\n\nYes: pick another .index file.\nNo: import "
                                  "the voice without an index (Index is set to 0%%; the voice still works).\nCancel: "
                                  "don't import it.") % (bad[0], tr(bad[1]).rstrip(".")),
                    icon="warning", parent=self.root)
                if ans is None:
                    return False
                if not ans:
                    return None
            picked = filedialog.askopenfilename(parent=self.root, initialdir=str(Path(pth).parent),
                                                title=tr("%s - Pick the voice's .index file") % APP_TITLE,
                                                filetypes=[(tr("RVC index"), "*.index"), (tr("All files"), "*.*")])
            if not picked:
                if bad is None:
                    return None            # as before: no index picked = import without one
                continue                   # back to the question (pick / without / cancel)
            why = index_problem(picked)
            if why is None:
                return picked
            bad = (os.path.basename(picked), why)

    def start_character_import(self, pth, index, name):
        self.char_busy = True
        self.update_char_buttons()
        self.set_char_info(tr("Checking and importing %s ...") % os.path.basename(pth))

        def work():
            try:
                vid = self.character.import_voice(pth, index, name)
            except Exception as e:
                if not isinstance(e, RVCError):
                    log_error(traceback.format_exc())
                self.post(self.on_import_done, None, str(e), (pth, index, name))
                return
            self.post(self.on_import_done, vid, None, (pth, index, name))

        threading.Thread(target=work, daemon=True).start()

    def on_import_done(self, vid, err, request=None):
        self.char_busy = False
        pth, index, name = request or (None, None, None)
        if err and index and ".index" in err:
            # The worker refused the index (damaged, empty, or made for another RVC version): the voice itself may
            # be fine, so offer another index, the voice without one, or cancel.
            self.update_char_buttons()
            again = self.choose_character_index(pth, bad=(os.path.basename(index), err))
            if again is not False:
                self.start_character_import(pth, again, name)
                return
            self.set_char_info(tr("Import cancelled."))
            if not self.char_id():
                threading.Thread(target=self.character.deactivate, daemon=True).start()
            return
        if err:
            self.update_char_buttons()
            self.set_char_info(tr("Import failed: %s") % err, warn=True)
            messagebox.showerror(APP_TITLE, tr("That voice couldn't be imported.\n\n%s") % err)
            if not self.char_id():                 # the worker was only started to check the file
                threading.Thread(target=self.character.deactivate, daemon=True).start()
            return
        self.fill_char_list(prefer=vid)
        self.on_char_change()
        if request is not None and not index:
            # Imported without an index: the Index slider has nothing to blend in, so it shows 0% (Save Settings or
            # a profile keeps it, like any slider change).
            self.v_index.set(0)
            self.on_char_slider()
            self.set_status(tr("Imported %s without an index (Index set to 0%%)") % self.v_char.get().strip())
            return
        self.set_status(tr("Imported %s") % self.v_char.get().strip())

    def remove_character(self):
        vid = self.char_id()
        if not vid or self.char_busy:
            return
        name = self.v_char.get().strip()
        if not messagebox.askyesno(APP_TITLE, branded("Remove the character voice %s from RTTS?\n\nThis deletes RTTS's copy "
                                                 "of it. Your original .pth and .index files are not touched.") % name,
                                   icon="warning", default="no"):
            return
        self.char_busy = True
        self.update_char_buttons()

        def work():
            err = None
            try:
                self.character.deactivate()
                self.character.library.remove(vid)
            except Exception as e:
                log_error(traceback.format_exc())
                err = str(e)
            self.post(self.on_remove_done, err)

        threading.Thread(target=work, daemon=True).start()

    def on_remove_done(self, err):
        self.char_busy = False
        self.fill_char_list(prefer="")
        self.on_char_change(startup=True)          # already off: just show it
        if err:
            messagebox.showerror(APP_TITLE, tr("Couldn't remove it.\n\n%s") % err)

    def fill_profile_list(self, prefer=None):
        names = self.profiles.names()
        self.cb_profile["values"] = names
        want = self.v_profile.get() if prefer is None else prefer
        self.v_profile.set(want if want in names else "")

    def current_profile(self):
        return {"rvc_voice": self.char_id(), "pitch": round(self.v_pitch.get()), "index": round(self.v_index.get()),
                "protect": round(self.rvc_protect * 100), "speed": round(self.v_speed.get()),
                "model": self.current_entry()["id"], "voice": self.voice_id(), "language": self.language(),
                "translate": bool(self.v_translate.get()), "translate_to": self.tr_target_key(),
                "tone": self.tone_key(), "output_pitch": self.out_pitch(), "audio_filters": self.filter_settings(),
                "dictionary": self.dict_lib.active if self.dict_lib else rtts_translate.DEFAULT_ID}

    def save_profile(self):
        """Save the character voice, pitch, index strength, speed and base voice under a name."""
        from tkinter import simpledialog
        default = self.v_profile.get() or (self.v_char.get().strip() if self.char_id() else tr("My voice"))
        name = simpledialog.askstring(APP_TITLE, tr("Save the character, pitch, index, speed and base voice as the "
                                                    "profile:"), initialvalue=default, parent=self.root)
        if not name or not name.strip():
            return
        name = name.strip()[:40]
        if name in self.profiles.names() and name != self.v_profile.get():
            if not messagebox.askyesno(APP_TITLE, tr("Replace the profile %s?") % name, default="no"):
                return
        try:
            self.profiles.save(name, self.current_profile())
        except Exception as e:
            messagebox.showwarning(APP_TITLE, tr("Couldn't save the profile.\n\n%s") % e)
            return
        self.fill_profile_list(prefer=name)
        self.set_status(tr("Profile %s saved") % name)

    def delete_profile(self):
        name = self.v_profile.get()
        if not name or not messagebox.askyesno(APP_TITLE, tr("Delete the profile %s?") % name, default="no"):
            return
        try:
            self.profiles.delete(name)
        except Exception as e:
            messagebox.showwarning(APP_TITLE, tr("Couldn't delete the profile.\n\n%s") % e)
        self.fill_profile_list(prefer="")

    def on_profile_change(self):
        """A profile was picked: apply its base voice, speed, character voice, pitch and index strength."""
        p = self.profiles.get(self.v_profile.get())
        if not p:
            return
        lang = p.get("language") if p.get("language") in LANGUAGE_NAMES else self.language()
        entry = CATALOG_BY_ID.get(p.get("model")) or self.current_entry()
        if entry is not self.current_entry() and self.needs_large_confirm(entry) and not self.confirm_large_model(entry):
            entry = self.current_entry()
        self.v_model.set(model_label(entry))
        self.show_language(lang, prefer_voice=str(p.get("voice") or ""))
        self.wanted_voice = str(p.get("voice") or "")
        if not self.check_download("profile"):    # session 32: not downloaded: the voice loaded stays
            self.wanted_voice = self.voice_id()
        self.update_info()
        self.request_engine()
        if "translate" in p:                   # (profiles saved before session 6 leave it as it is)
            self.v_translate.set(bool(p.get("translate")))
        if "translate_to" in p:                # (... and before session 8)
            self.set_tr_target(p.get("translate_to"))
        # (session 37) a profile's "spanish_model" (session 36) is ignored: Spanish is always OPUS-MT now
        self.update_translation()
        if "tone" in p:                        # (profiles saved before session 7 leave it as it is)
            self.set_tone(p.get("tone"))
            self.update_tone_state()
        self.v_speed.set(min(160, max(60, self._int(p.get("speed"), 100))))
        if "output_pitch" in p:                # (RPTTS 0.9.2; older profiles leave it as it is)
            self.v_out_pitch.set(rtts_pitch.semitones_to_slider(p.get("output_pitch")))
        if "audio_filters" in p:               # (RPTTS 0.9.2 phase 2; older profiles leave the filters as they are)
            self.set_filters(p.get("audio_filters"))
        dict_note = ""
        if "dictionary" in p and self.dict_lib:   # (session 29; older profiles leave the dictionary as it is)
            did = str(p.get("dictionary") or "")
            if self.dict_lib.get(did) is None:
                dict_note = tr(" (its dictionary isn't in the library any more: kept %s)") % self.dictionary.name
            elif did != self.dict_lib.active:
                self.use_dictionary(did)
        self.on_slider()
        self.v_pitch.set(min(24, max(-24, self._int(p.get("pitch"), 0))))
        self.v_index.set(min(100, max(0, self._int(p.get("index"), 75))))
        self.rvc_protect = min(50, max(0, self._int(p.get("protect"), 33))) / 100.0
        self.on_char_slider()
        vid = str(p.get("rvc_voice") or "")
        if vid and self.character.library.get(vid) is None:
            messagebox.showwarning(APP_TITLE, branded("This profile's character voice isn't in RTTS any more, so the "
                                                 "profile was loaded without it."))
            vid = ""
        if vid != self.char_id() or (vid and self.character.voice_id != vid):
            self.fill_char_list(prefer=vid)
            self.on_char_change()
        self.set_status(tr("Profile %s loaded") % self.v_profile.get() + dict_note)

    def on_stream_change(self):
        self.rvc_streaming = bool(self.v_stream.get())
        self.save_ui_prefs()
        if self.char_id():
            self.on_char_change()                  # prepares (or drops) streaming for the voice

    # ---------------- RTTS Custom: session diagnostics (rtts_diag) ----------------
    def on_diag_change(self):
        self.diag_saved = bool(self.v_diag.get())
        self.save_ui_prefs()
        self.apply_diagnostics()

    def apply_diagnostics(self):
        """Start or stop the diagnostics recorder to match the setting (or --diagnostics for this run)."""
        want = self.diag_saved or DIAG_FORCED
        if want and not rtts_diag.enabled():
            rtts_diag.KNOWN_TAGS = set(KNOWN_TAGS)
            d = rtts_diag.start(DIAG_DIR, info=self.diag_info(), pids_fn=self.diag_pids)
            if d is None:
                self.set_status(tr("Couldn't start the diagnostics recorder"))
                want = False
        elif not want and rtts_diag.enabled():
            rtts_diag.stop("turned off")
        self.v_diag.set(bool(want))

    def diag_info(self):
        """The session record: versions and the settings that change speed (no device or voice-file names)."""
        try:
            entry = self.current_entry()
        except Exception:
            entry = {}
        return {"app": CURRENT_VERSION, "base": APP_VERSION, "commit": git_commit(), "frozen": FROZEN, "forced": DIAG_FORCED,
                "model": entry.get("id"), "voice": self.voice_id() if entry else None,
                "character": self.char_id() or None, "preset": self.perf_preset, "rvc_streaming": self.rvc_streaming,
                "interrupt": bool(self.v_interrupt.get()), "speed": round(self.v_speed.get()),
                "output_pitch": self.out_pitch() if hasattr(self, "v_out_pitch") else 0,
                "filters": rtts_filters.describe(self.filters_for_job()) if hasattr(self, "v_filters") else "",
                "speakers_too": bool(self.v_mon.get()), "lead_s": LEAD_SILENCE, "tail_s": TAIL_SILENCE,
                "translate": bool(self.v_translate.get()) if hasattr(self, "v_translate") else False,
                "translate_to": self.tr_target_key() if hasattr(self, "v_tr_target") else None,
                "language": self.language() if hasattr(self, "v_lang") else None,
                "idle_release_s": os.environ.get("RTTS_TTS_IDLE_RELEASE") or "20",
                "amd": self.diag_amd()}

    @staticmethod
    def diag_amd():
        """Session 39: the AMD choice (the card's model and architecture, which builds run what): no paths."""
        card = AMD.get("card")
        return {"use": AMD.get("use"), "rocm": AMD.get("rocm"), "why": AMD.get("why"),
                "envs": dict(AMD.get("envs") or {}), "override": gpu_backend_override(),
                "card": card.as_dict() if card is not None else None}

    def diag_pids(self):
        """{name: pid} of RTTS and the helpers that are running (the venv launchers' real worker processes)."""
        out = {"app": os.getpid()}
        eng = self.engine
        w = getattr(eng, "worker", None)
        if w is not None and getattr(w, "pid", None) and w.alive():
            out["tts"] = w.pid
        if getattr(eng, "proc", None) is not None:
            out["llama"] = eng.proc.pid
        tpid = self.translator.pid()
        if tpid:
            out["translate"] = tpid
        cw = self.character.worker
        if cw.alive():
            pid = cw.info.get("pid")
            if not pid:                                  # an older RVC worker doesn't say: its launcher's child
                key = cw.proc.pid
                if getattr(self, "_rvc_pid", (None, None))[0] != key:
                    self._rvc_pid = (key, rtts_diag.child_pid(key))
                pid = self._rvc_pid[1]
            out["rvc"] = pid
        return out

    # ---------------- RTTS Custom (session 7): Resource Protection (rtts_guard) ----------------
    def on_guard_change(self):
        self.guard_on = bool(self.v_guard.get())
        self.save_ui_prefs()
        self.apply_guard()

    def apply_guard(self):
        """Start or stop the watch to match the setting. Its thread opens the card's counters itself; stopping waits
        for that thread, so it is done off the Tk thread."""
        want = bool(self.guard_on) and CUSTOM_BUILD and not self.closing
        if want and self.guard is None:
            g = rtts_guard.Guard(self.guard_state, lambda notice: self.post(self.show_guard_notice, notice))
            g.start()
            self.guard = g
        elif not want and self.guard is not None:
            g, self.guard = self.guard, None
            self.close_guard_notice()
            threading.Thread(target=g.stop, daemon=True).start()

    def guard_state(self):
        """What Resource Protection needs from RTTS, read on the guard's thread: attributes only (never a worker's
        request lock, never Tk). "running": RTTS is in use (Start on, speaking, or a message in the last minutes)."""
        pids = self.diag_pids()
        eng = self.engine
        w = getattr(eng, "worker", None)
        stall = w.stall_s() if w is not None and hasattr(w, "stall_s") else 0.0
        info = getattr(eng, "info", None) or {}
        entry = getattr(eng, "entry", None) or {}
        loading = bool(self.loading) or getattr(self.character, "state", "") == "loading" or bool(self.char_busy)
        active = (bool(self.running) or self.speaking or self._streams > 0
                  or time.time() - self.last_job_t < rtts_guard.RECENT_S)
        return {"pids": {"tts": pids.get("tts") or pids.get("llama"), "rvc": pids.get("rvc")}, "stall_s": stall,
                "loading": loading, "running": active,
                "cpu": str(info.get("device") or entry.get("device") or "").lower() == "cpu"}

    def guard_options(self):
        """The voice engines RTTS could switch to without changing the language (so translation keeps its target):
        installed here (files, environment, the int8 kernel), not the current one, with the voice each would use."""
        lang = self.language()
        current = self.loaded_entry or self.current_entry()
        voice = self.voice_id()
        kernel = any((APP_DIR / "tts_worker" / "kernels").glob("rtts_w8a16*.pyd"))
        out = {}
        for e in models_for(lang):
            if e is current or e["id"] not in rtts_guard.CARD_MB or e["kind"] == "orpheus":
                continue
            if str((e.get("options") or {}).get("weights", "")).lower() == "int8" and not kernel:
                continue                          # (without its kernel it loads the normal weights: no saving)
            if e["kind"] == "worker":
                env = rtts_tts.ENVIRONMENTS.get(e.get("engine"))
                if not env or not (APP_DIR / env / "Scripts" / "python.exe").is_file():
                    continue
            pairs = catalog_voices(e, lang)
            if not pairs:
                continue
            ids = [vid for vid, _label in pairs]
            pick = voice if voice in ids else ids[0]
            files = entry_files(e, pick)
            if files and not files_ready(files):
                continue
            out[e["id"]] = {"name": e["name"], "voice": pick, "voice_label": voice_display(dict(pairs)[pick]),
                            "same_voice": pick == voice}
        return out

    def show_guard_notice(self, notice):
        """On the Tk thread: the card stayed overloaded. One small notice that never takes the keyboard, with a
        lighter engine to switch to (if one is installed), Pause speech and Continue anyway."""
        g = self.guard
        if self.closing or g is None:
            return
        if self.guard_notice is not None:          # (the monitor never sends two; just in case)
            return
        current = self.loaded_entry or self.current_entry()
        rec = None
        try:
            rec = rtts_guard.recommend(current["id"], (notice.get("ded") or {}).get("tts") or None,
                                       self.guard_options(), notice.get("total"), notice.get("used"))
        except Exception:
            log_error(traceback.format_exc())
        tone_lost = bool(rec) and self.tone_key() != "off" and self.tone_supported(current) and \
            not self.tone_supported(CATALOG_BY_ID[rec["id"]])
        lines = rtts_guard.notice_lines(notice, branded) + rtts_guard.suggestion_lines(rec, branded, tone_lost)
        buttons = []
        if rec:
            buttons.append(("switch", tr("Switch to %s") % rec["name"], lambda: self.guard_answer("switch", rec)))
        buttons += [("pause", tr("Pause speech"), lambda: self.guard_answer("pause")),
                    ("continue", tr("Continue anyway"), lambda: self.guard_answer("continue"))]
        self.guard_last = {"notice": notice, "rec": rec, "lines": lines}
        try:
            self.guard_notice = rtts_guard.Notice(
                self.root, branded("RTTS: the graphics card is overloaded"), lines, buttons,
                footer=branded("A precaution, not a guarantee: graphics driver problems can have causes RTTS can't see."),
                on_timeout=lambda: self.guard_answer("ignored"))
        except Exception:
            log_error(traceback.format_exc())
            self.guard_notice = None
            g.answered("ignored")
            return
        log_error("Resource Protection: notice (%s for %s s; suggestion %s)" % (
            ", ".join("%s %s" % kv for kv in sorted((notice.get("reasons") or {}).items())), notice.get("seconds"),
            (rec or {}).get("id")))
        rtts_diag.event("guard_notice", reasons=notice.get("reasons"), seconds=notice.get("seconds"),
                        free_mb=notice.get("free"), suggestion=(rec or {}).get("id"))

    def guard_answer(self, choice, rec=None):
        """The notice was answered ("switch", "pause", "continue") or hid itself unanswered ("ignored")."""
        self.guard_notice = None
        g = self.guard
        if g is not None:
            g.answered(choice)
        rtts_diag.event("guard_choice", choice=choice, suggestion=(rec or {}).get("id"))
        if choice == "switch" and rec:
            self.guard_switch(rec)
        elif choice == "pause":
            self.guard_pause()

    def guard_switch(self, rec):
        """Switch to the suggested model the way picking it in the menu does: the old model is released before the
        new one loads (request_engine -> _load_engine). The language and the character voice stay; the voice is
        the same speaker when that model has it (the notice said which)."""
        e = CATALOG_BY_ID.get(rec.get("id"))
        lang = self.language()
        if e is None or self.closing or e not in models_for(lang):
            return
        self.v_model.set(model_label(e))
        self.chosen_entry = e
        self.fill_voice_list(catalog_voices(e, lang), prefer=rec.get("voice"))
        self.update_info()
        self.request_engine()
        self.status_note = (tr("switched to %s by Resource Protection; Save Settings keeps it") % e["name"],
                            time.time() + 120, e["name"])

    def guard_pause(self):
        """Stop speaking chat (like the Stop button) until the player presses Start again."""
        self.last_job_t = 0.0
        self.stop_app()
        self.set_status(branded("Speech paused by Resource Protection. Press Start when you want RTTS to speak again."))

    def close_guard_notice(self):
        n, self.guard_notice = self.guard_notice, None
        if n is not None:
            n.close()

    def make_diag_report(self):
        """benchmarks\\session_report.py on the newest session file (with RTTS's own Python), then open it."""
        py = APP_DIR / ".venv" / "Scripts" / "python.exe"
        script = APP_DIR / "benchmarks" / "session_report.py"
        if not (py.is_file() and script.is_file()):
            messagebox.showinfo(APP_TITLE, tr("The report maker isn't in this folder (benchmarks\\session_report.py). "
                                              "The diagnostics files are in:\n%s") % DIAG_DIR)
            return
        try:
            subprocess.Popen([str(py), "-I", str(script), "--latest", "--open"], cwd=str(APP_DIR),
                             creationflags=0x08000000 if IS_WIN else 0)
            self.set_status(tr("Making the diagnostics report ..."))
        except Exception as e:
            self.set_status(tr("Couldn't make the report: %s") % e)

    def on_preset_change(self, _event=None):
        label = self.cb_preset.get()
        self.perf_preset = next((k for k, lbl in rtts_stream.PRESET_CHOICES if tr(lbl) == label), "auto")
        self.save_ui_prefs()
        self.apply_priority()                      # every chunk size is already prepared: nothing reloads

    def on_rvc_device_change(self, _event=None):
        i = self.cb_rvc_device.current()        # (by position: "cuda" has another name on the AMD card, session 39)
        key = RVC_DEVICES[i][0] if 0 <= i < len(RVC_DEVICES) else "auto"
        if key == self.rvc_device:
            return
        self.rvc_device = key
        self.save_ui_prefs()
        if self.char_id():
            self.on_char_change()                  # loads it again on the new device

    def open_folder(self, path):
        """Show a folder (or a file, selected in its folder) in Explorer."""
        path = Path(path)
        try:
            if path.is_file():
                subprocess.Popen(["explorer", "/select,", str(path)])
            else:
                path.mkdir(parents=True, exist_ok=True)
                os.startfile(str(path))
        except Exception as e:
            messagebox.showwarning(APP_TITLE, tr("Couldn't open %s\n\n%s") % (path, e))

    def warn_if_original_running(self):
        """With the regular RTTS also running, every message would be spoken twice: say so (background thread).
        Session 41: the same for another RPTTS (the AMD Experimental edition installs beside the public one)."""
        if not IS_WIN:
            return
        try:
            out = subprocess.run(["tasklist", "/FO", "CSV", "/NH"],
                                 capture_output=True, text=True, timeout=15, creationflags=0x08000000).stdout
        except Exception:
            return
        original = other = False
        for line in out.splitlines():
            cells = [c.strip('"') for c in line.split('","')]
            if len(cells) < 2:
                continue
            image = cells[0].lower()
            if image == "rtts.exe":
                original = True
            elif image == "rptts.exe" and cells[1].strip() != str(os.getpid()):
                other = True
        if original:
            self.post(lambda: messagebox.showwarning(
                APP_TITLE, tr("The regular RTTS is running too. Close it while you use RPTTS, or both will "
                              "speak your chat messages.")))
        elif other:
            self.post(lambda: messagebox.showwarning(
                APP_TITLE, tr("Another RPTTS is running too (the public RPTTS or a test build). Close one of them, "
                              "or both will speak your chat messages.")))

    # ---------------- speed ----------------
    def preset(self):
        return rtts_stream.preset_settings(self.perf_preset, self.char_ratio)

    def apply_priority(self):
        """Windows priority of Orpheus's server and the RVC worker for the speed preset."""
        level = self.preset()["priority"]
        self.character.set_priority(level)
        if hasattr(self.engine, "set_priority"):
            self.engine.set_priority(level)

    def keep_warm(self, reason):
        """A chat message is being typed: wake the graphics card so the answer starts right away (it saves about
        0.3 s after a few idle seconds). reason: "open" (chat box opened) or "typing"."""
        if reason == "typing" and self.preset()["keep_warm"] != "typing":
            return
        now = time.time()
        if now - self.warm_at < 0.9 or not self.engine_ready.is_set() or self.jobs.qsize():
            return
        self.warm_at = now
        engine, character = self.engine, self.character
        use_character = bool(self.char_id())

        def work():
            if hasattr(engine, "prewarm"):
                engine.prewarm()
            if use_character:
                character.warm()

        threading.Thread(target=work, daemon=True).start()

    # ---------------- RTTS Custom (session 6): "Translate my speech" ----------------
    TR_NAMES = {"en": "English", "es": "Spanish", "fr": "French", "pt": "Portuguese", "de": "German", "hi": "Hindi",
                "ru": "Russian", "ar": "Arabic", "zh": "Mandarin Chinese", "ja": "Japanese", "pl": "Polish",
                "it": "Italian", "ko": "Korean", "id": "Indonesian"}
    # (session 8) Into: names of languages that aren't a voice language (session 37: Spanish is general Spanish again,
    # OPUS-MT, so it uses the Language list's own name)
    TR_TARGET_NAMES = {"pl": "Polski"}

    def tr_target_choices(self):
        """Voice > Into: [(key, label)]: the voice's own language (as before), then every language there is a
        translator for (rtts_translate.PAIRS), by its own name like the Language list."""
        out = [("voice", tr("Same as the voice"))]
        for src, tgt in rtts_translate.PAIRS:
            if src == rtts_translate.SOURCE and tgt not in dict(out):
                out.append((tgt, self.TR_TARGET_NAMES.get(tgt) or LANGUAGE_NAMES.get(tgt, tgt)))
        return out

    def tr_target_key(self):
        label = self.v_tr_target.get() if hasattr(self, "v_tr_target") else ""
        return next((key for key, lbl in self.tr_target_choices() if lbl == label), "voice")

    def set_tr_target(self, key):
        choices = dict(self.tr_target_choices())
        self.v_tr_target.set(choices.get(key, choices["voice"]))

    def translation_target(self):
        """The language messages are translated into: Voice > Into, or the voice's language ("Same as the voice")."""
        key = self.tr_target_key()
        return self.language() if key == "voice" else key

    def on_tr_target_change(self, _event=None):
        self.update_translation()
        self.update_info()      # (RPTTS 0.9.1: Kokoro's readers line; it ends with on_translate_state: the note names
        #                          the language at once)

    def translating(self):
        """The language to translate into when translation is on and has something to do for it, else None."""
        if not self.v_translate.get():
            return None
        lang = self.translation_target()
        return lang if lang == rtts_translate.SOURCE or rtts_translate.model_for(lang) else None

    def update_translation(self):
        """Tell the translator what the box and the language say (it starts / swaps / ends its worker on its own
        thread; nothing here waits)."""
        if not hasattr(self, "v_translate"):
            return
        on, lang = bool(self.v_translate.get()), self.translation_target()
        self.translator.configure(on, lang)
        if not on:
            self.on_translate_state("off", "")
            return
        mid = rtts_translate.model_for(lang)
        if mid and not rtts_translate.installed(MODEL_DIR, mid) and mid not in self.tr_asked:
            self.root.after(50, lambda: self.offer_translation_model(mid, automatic=True))

    def on_translate_toggle(self):
        self.update_translation()
        self.update_info()      # (RPTTS 0.9.1: Into Japanese / Mandarin may need Kokoro's readers)

    def offer_translation_model(self, mid, automatic=False):
        """The language's translation model isn't here yet: ask once, then download and prepare it."""
        if self.closing or not self.v_translate.get() or rtts_translate.model_for(self.translation_target()) != mid:
            return
        if rtts_translate.installed(MODEL_DIR, mid) or mid in self.tr_installs or setup_worker("translate").missing():
            return
        if automatic and mid in self.tr_asked:
            return
        self.tr_asked.add(mid)
        m = rtts_translate.MODELS[mid]
        name = self.TR_NAMES.get(m["tgt"], m["tgt"])
        ok = messagebox.askyesno(APP_TITLE, tr(
            "Translate what you type into %s on this PC?\n\nThis downloads the %s translation model once: %s, %s, "
            "%d MB (about %d MB on disk once prepared). After that translation works offline, on the processor "
            "(no graphics card memory), using about %d MB of memory while it is on.") % (
            name, name, m["name"], tr("licence %s") % m["licence"], round(rtts_translate.download_mb(mid)),
            m.get("disk_mb", 0), m.get("ram_mb", 0)), parent=self.root)
        if not ok:
            self.v_translate.set(False)
            self.update_translation()
            self.set_status(tr("Translation is off (the model wasn't downloaded)"))
            return
        self.install_translation_model(mid)

    def install_translation_model(self, mid):
        m = rtts_translate.MODELS[mid]
        task = self.tr_installs.get(mid)
        if task is not None and task.running:
            task.open()
            return
        if task is None:
            task = self.tr_installs[mid] = InstallProgress(
                self, m["name"], lambda: self.install_translation_model(mid))
        task.restart()
        self.on_translate_state(*self.tr_state)

        def done(error):
            self.post(self.on_translation_installed, mid, error)

        def fetch(files):
            rs = [remote(f["name"], f["url"], f["size"], f.get("sha"), unpack=f.get("unpack")) for f in files]
            self.post(task.update, tr("Checking downloaded files ..."))
            fetch_files(rs, m["name"], lambda message: self.post(task.update, message),
                        lambda pct: self.post(task.update, None, pct), cancelled=lambda: self.closing,
                        verify_cached=True)
        self.translator.install(mid, fetch, done)

    def on_translation_installed(self, mid, error):
        if self.closing:
            return
        task = self.tr_installs[mid]
        if error is None:
            task.finish(tr("Translation model installed."))
        elif isinstance(error, EngineProblem):
            task.finish(error.summary, error.details or error.summary)
        else:
            task.finish(tr("Couldn't prepare the translation model."),
                        "%s: %s\n\n%s" % (type(error).__name__, error,
                                           tr("Worker log: %s") % (DATA_DIR / "translate-worker.log")))
        self.on_translate_state(*self.tr_state)
        self.refresh_models_tab()            # (session 32: Settings > Models and Languages shows it installed)

    def on_translate_state(self, state, detail):
        """The line under the language: what translation is doing (Tk thread)."""
        self.tr_state = (state, detail)
        if not hasattr(self, "lbl_tr"):
            return
        if state == "converting" and detail in self.tr_installs:
            task = self.tr_installs[detail]
            if task.running:
                task.update(tr("Preparing the translation model for offline use ..."))
        self.update_readers()                        # (RPTTS 0.9.1: Kokoro's Japanese / Mandarin, for voice and Into)
        lang = self.translation_target()
        mid = rtts_translate.model_for(lang)
        name = self.TR_NAMES.get(lang, LANGUAGE_NAMES.get(lang, lang))
        m = rtts_translate.MODELS.get(detail) or {}
        warn = False
        if not self.v_translate.get():
            self.tr_row.grid_remove()
            return
        self.tr_actions.grid_remove()
        self.tr_details.pack_forget()
        task = self.tr_installs.get(mid)
        component = self.component_installs.get("translate")
        action = None
        if task and (task.failed or task.running):
            text = (task.message + " " + tr("Messages are spoken in English.")) if task.failed else (
                tr("Installing the %s translation model ...") % name)
            warn = task.failed
            if task.failed:
                action = (tr("Retry Download"), task.retry)
                self.tr_details.configure(command=task.show_details)
                self.tr_details.pack(side="left", padx=(6, 0))
            else:
                action = (tr("Installation progress"), task.open)
        elif mid and component and (component.failed or component.running):
            text, warn = component.message, component.failed
            if component.failed:
                action = (tr("Retry Download"), component.retry)
                self.tr_details.configure(command=component.show_details)
                self.tr_details.pack(side="left", padx=(6, 0))
            else:
                action = (tr("Installation progress"), component.open)
        elif mid and setup_worker("translate").missing() == "environment":
            text = tr("Translation needs a one-time setup. Messages are spoken in English.")
            warn = True
            if engine_setup_command("translate"):
                action = (tr("Set up translation"), lambda: self.run_engine_setup("translate", None))
        elif state == "ready" and mid == detail:
            text = tr("Translating English into %s on this PC (%s).") % (name, m.get("name", detail).split(" (")[0])
            # (session 8) Into a language the model has no voice for: it tries (Qwen3-TTS in its automatic mode)
            entry = self.current_entry()
            if lang != self.language() and not speaks_language(entry, lang, self.voice_id()):
                text += " " + tr("%s doesn't officially speak %s: it will try (experimental pronunciation).") % (
                    entry["name"], name)
        elif state == "loading":
            text = tr("Translation: loading %s ...") % m.get("name", detail)
        elif state == "passthrough":
            text = tr("English is spoken as typed (nothing to translate).")
        elif state == "unsupported":
            text = tr("Translation isn't available for %s yet: messages are spoken as typed.") % name
            warn = True
        elif mid and not rtts_translate.installed(MODEL_DIR, mid):
            text = tr("The %s translation model isn't downloaded: messages are spoken in English.") % name
            warn = True
            action = (tr("Download"), lambda: self.offer_translation_model(mid))
        elif state in ("off", "ready", "installing", "converting", "missing"):
            text = tr("Preparing translation ...")
        else:
            text = tr("Translation isn't working: %s. Messages are spoken in English.") % detail
            warn = True
        failed = getattr(self, "tr_failed", None)
        if failed and state == "ready" and time.time() - failed[1] < 120:
            text += " " + tr("Last failure: %s at %s (spoken in English).") % (failed[0], time.strftime(
                "%H:%M:%S", time.localtime(failed[1])))
            warn = True
        self.v_tr_note.set(text)
        self.lbl_tr.configure(style="Warn.TLabel" if warn else "Hint.TLabel")
        if action:
            self.tr_action.configure(text=action[0], command=action[1])
            self.tr_actions.grid()
        self.tr_row.grid()

    def translation_for(self, text):
        """At Enter: start translating the finished message (a queued message is translated while the one before
        it plays). Returns (text, Pending or None): English passthrough applies English dictionary entries here;
        a message with nothing English to translate (only sounds / tags) is left alone."""
        lang = self.translating()
        if lang is None:
            return text, None
        if lang == rtts_translate.SOURCE:
            return rtts_translate.apply_passthrough(text, self.dictionary.for_language(lang)), None
        plain, _tags = rtts_translate.without_tags(text)
        if not rtts_translate.LATIN.search(plain):
            return text, None
        return text, self.translator.submit(text, lang, self.dictionary.for_language(lang), self.gen)

    @staticmethod
    def english_voice(engine, voice):
        """The same voice speaking English (the fallback for a failed translation): Qwen3-TTS "ja/vivian" ->
        "en/vivian", eSpeak "cmn+f3" -> "en-us+f3"; otherwise the voice as it is."""
        ids = getattr(engine, "voice_ids", ()) or ()
        if "/" in voice:
            cand = "en/" + voice.split("/", 1)[1]
            if cand in ids:
                return cand
        if isinstance(engine, ESpeakEngine):
            variant = voice.partition("+")[2]
            cand = "en-us+" + variant if variant else "en-us"
            if cand in ids:
                return cand
        return voice

    TR_REASONS = {"timeout": "it took too long", "unreliable": "the translation looked broken",
                  "missing": "the model isn't downloaded", "unsupported": "no translator for this language"}

    def finish_translation(self, job, engine, voice, trace):
        """The message's translation (started at Enter): wait for it if it isn't ready yet. On failure the typed
        English is spoken with the voice's English setting, and the status bar says so. Returns the voice."""
        p = job["translate"]
        t0 = time.perf_counter()
        while not p.wait(0.05):
            if self.closing or job["gen"] != self.gen:
                return voice
            if time.perf_counter() - t0 > rtts_translate.WAIT_S:
                break
        rep = dict(p.report or {})
        fields = {"tr_lang": p.lang, "tr_wait_s": round(time.perf_counter() - t0, 4),
                  "tr_total_s": round((p.t_end or time.perf_counter()) - p.t_submit, 4)}
        if p.t_start is not None:
            fields["tr_queue_s"] = round(p.t_start - p.t_submit, 4)
        for k in ("model", "cold", "worker_ms", "cpu_ms", "calls", "units", "inner_tags", "tags", "protected",
                  "replaced", "fallback_style", "fallback_split", "suspect_retry", "suspect_left", "chars_in",
                  "chars_out", "tok_in", "tok_out", "limit"):
            if k in rep:
                fields["tr_" + k] = rep[k]
        if p.done.is_set() and p.error is None and p.result:
            job["text"] = p.result
            fields["tr_outcome"] = "ok"
            # RTTS Custom (session 8): the language it was translated into needn't be the voice's (Voice > Into):
            # the same speaker in that language where the model speaks it, else the text as it is (experimental)
            voice, engine.speech_lang = translated_voice(engine, voice, p.lang)
            fields["tr_voice"] = voice
            if engine.speech_lang:
                fields["tr_speech_lang"] = engine.speech_lang
            if p.t_end is not None:
                trace.mark("translated", at=p.t_end)
            self.post(self.note_translation, job.get("original", ""), p.result)
        else:
            why = p.error or "timeout"
            fields["tr_outcome"] = why
            english = self.english_voice(engine, voice)
            fields["tr_english_voice"] = english != voice
            voice = english
            reason = tr(self.TR_REASONS.get(why, why))
            self.tr_failed = (reason, time.time())
            self.status_note = (tr("translation failed: spoken in English"), time.time() + 12,
                                tr("spoken in English"))
            self.post(self.set_status, tr("Translation failed (%s): this message is spoken in English") % reason)
            self.post(self.on_translate_state, *self.tr_state)
            log_error("Translation failed (%s); the message was spoken in English" % why)   # (never the text)
        trace.set(**fields)
        return voice

    def note_translation(self, original, translated):
        """Recent Messages: the spoken translation under the message it came from (on screen only)."""
        for item in self.recent:
            if item[2] is None and original and (item[1].strip() == original or original in item[1]):
                item[2] = translated
                break
        else:
            self.recent.insert(0, [time.strftime("%H:%M:%S"), original, translated])
            del self.recent[8:]
        self.render_recent()

    # ---------------- speaking ----------------
    def speech_text(self, text):
        """(what say() goes on with, a status note when nothing is left to speak or None). Skip emojis, then the
        speech muting rules and roleplay actions (rtts_mute.mute). With no rule on and actions off the text is the
        old one byte for byte; the Speech muting window's preview calls this too."""
        text = (text or "").strip()
        if self.v_emoji.get():
            text = strip_emojis(text)
        rules = self.mute_rules.active()
        actions = bool(self.v_actions.get()) and "*" in text
        if not text or not (rules or actions):
            return text, None
        out, hit = rtts_mute.mute(text, rules, actions)
        if hit is not None:
            return "", tr("Message muted (%s) - nothing to speak") % rtts_mute.describe(hit)
        if (out != text or actions) and not any(c.isalnum() for c in out) and not rtts_translate.TAG.search(out):
            return "", (tr("Only roleplay actions - nothing to speak") if actions and strip_actions(text) == out
                        else tr("Everything was muted - nothing to speak"))
        return out, None

    def say(self, text, purge=None, src="chat"):
        """purge=True stops what is playing first; None (chat messages) follows the "new message stops" option."""
        if purge is None:
            purge = bool(self.v_interrupt.get())
        text = (text or "").strip()
        text, muted = self.speech_text(text)    # before translation, so muted text is never translated nor spoken
        if muted:
            self.set_status(muted)
            return
        if not text:
            return
        if self.engine is None and not self.loading:
            self.set_status(tr("No voice engine is loaded - pick a model to try again"))
            return
        if isinstance(self.engine, (KokoroEngine, ESpeakEngine, PiperEngine, OrpheusEngine)):
            try:                    # a message of tags the engine can't voice: say so now, nothing to queue
                if isinstance(self.engine, OrpheusEngine):
                    chat_tags(text, ORPHEUS_TAGS, "<%s>", ORPHEUS_TAG_ALIASES)
                else:
                    chat_tags(text)
            except ValueError:
                self.set_status(tr("Nothing speakable in that message"))
                return
        if purge:
            self.cancel_speech()
        original = text
        text, translation = self.translation_for(text)      # RTTS Custom: started now, used by run_job
        speed = round(self.v_speed.get()) / 100.0
        job = {
            "text": text,
            "original": original,
            "translate": translation,          # rtts_translate.Pending, or None (translation off / nothing to do)
            "voice": self.voice_id(),
            "speed": min(2.0, max(0.5, speed)),
            "volume": min(1.0, max(0.0, round(self.v_volume.get()) / 100.0)),
            "devices": self.target_devices(),
            "gen": self.gen,
            # RPTTS 0.9.1: the model this message is for, and when it was sent: if another model is loaded when its
            # turn comes (the load it waited for was replaced, or failed and the old model came back), or it waited
            # MAX_LOAD_WAIT_S for a load, it is skipped (beta feedback: a Test message waited through two cancelled
            # loads and was spoken 145 s later by a third model)
            "want": self.loading_key if self.loading else self.loaded_key,
            "sent": time.time(),
            "rvc": self.character_job(),       # the character voice stage (None = off)
            "stream": self.rvc_streaming,      # ... converted while Orpheus makes it
            "preset": self.perf_preset,
            "tone": self.tone_for_job(),       # RTTS Custom (session 7): the speaking tone, or None (never in the text)
            "pitch": self.out_pitch(),         # RPTTS 0.9.2: Output pitch in semitones (0 = not processed)
            "filters": self.filters_for_job(),  # RPTTS 0.9.2 phase 2: {key: amount 0-1}, None = none on (not processed)
        }
        if not job["devices"]:
            self.set_status(tr("No audio output device selected"))
            return
        # RTTS Custom: this message's timeline for the diagnostics file (a no-op object when they are off)
        job["trace"] = rtts_diag.message(src, text, queued=self.jobs.qsize(), playing=self._streams > 0,
                                         loading=bool(self.loading), purge=bool(purge))
        self.jobs.put(job)

    def test_speak(self):
        self.say(self.v_test.get(), purge=True, src="test")

    # ---------------- RTTS Custom: the Info window (Tags, Translation) ----------------
    def open_tags(self):
        self.open_info("tags")

    # ---------------- session 31: the interactive tutorial (rptts_tutorial) ----------------
    def tutorial_helpers(self):
        from types import SimpleNamespace
        return SimpleNamespace(tr=tr, branded=branded, ui_font=ui_font, titlebar=set_titlebar_dark,
                               key_name=lambda which: key_display(self.hotkeys[which]),
                               monitor_label=MONITOR_CHECKBOX_LABEL, scale=pixel_scale(self.root),
                               focused=self.app_focused, version=RPTTS_VERSION,
                               edition=EDITION["name"] if EDITION else None,
                               edition_id=EDITION["id"] if EDITION else None)

    def start_tutorial(self):
        """Info & guides > Interactive tutorial (and the offer's Start tutorial). Changes no setting."""
        if self.closing:
            return
        if self.tutorial is not None:
            self.tutorial.show(self.tutorial.i)
            return
        self.tutorial = rptts_tutorial.Tutorial(self, self.tutorial_helpers())
        self.tutorial_on = True
        try:
            self.tutorial.start()
        except Exception:
            log_error(traceback.format_exc())
            t, self.tutorial = self.tutorial, None
            self.tutorial_on = False
            try:
                t.exit()
            except Exception:
                pass

    def tutorial_ended(self, tut):
        if self.tutorial is tut:
            self.tutorial = None
            self.tutorial_on = False

    def maybe_offer_tutorial(self, _event=None):
        """Offer the tutorial once (per rptts_tutorial.TUTORIAL_VERSION), only while RPTTS's window has the keyboard
        (never over the game) and nothing else is showing: What's New, Settings, Info or an engine problem first."""
        edition_due = bool(getattr(self, "edition_tour_due", False))
        if not (getattr(self, "tutorial_due", False) or edition_due) or self.closing or self.tutorial is not None:
            return
        if self.whats_new_pending or not self.app_focused():
            return
        for name in ("settings_win", "tags_win", "problem_win", "dict_win", "mute_win", "overview_win"):
            w = getattr(self, name, None)
            try:
                if w is not None and w.winfo_exists():
                    return
            except tk.TclError:
                pass
        self.tutorial_due = self.edition_tour_due = False
        if edition_due:          # the edition's tour holds the whole tutorial: one offer, both markers
            rptts_tutorial.mark_edition_offered(DATA_DIR, EDITION["id"])
        rptts_tutorial.mark_offered(DATA_DIR)
        self.tutorial_offer = rptts_tutorial.show_offer(
            self, self.tutorial_helpers(), self.tutorial_revised and not edition_due, self.start_tutorial,
            lambda: None, edition=EDITION["name"] if edition_due else None)

    def show_updated_release(self, _event=None):
        """Show the installed release notes once, when the user is looking at RPTTS."""
        if not self.whats_new_pending or self.closing or not self.app_focused():
            return
        self.whats_new_pending = False     # opening Info can itself cause more FocusIn events
        try:
            WHATS_NEW_FILE.unlink()
        except FileNotFoundError:          # another RPTTS window already showed it
            return
        except OSError as e:
            log_error("Couldn't clear the What's New marker: %s" % e)
            return
        self.open_info("whats-new")
        self.whats_new_text.yview("current_release")

    def open_info(self, tab=None):
        """Open an Info & guides tab in the shared, nonmodal window."""
        if getattr(self, "tags_win", None) is not None and self.tags_win.winfo_exists():
            if tab is not None:
                self.info_nb.select(INFO_TABS.get(tab, 0))
            self.tags_win.lift()
            self.tags_win.focus_force()
            if tab == "whats-new":
                self.whats_new_text.focus_set()
            return
        w = tk.Toplevel(self.root)
        self.tags_win = w
        w.title(tr("%s - Info") % APP_TITLE)
        w.resizable(False, True)
        w.transient(self.root)
        self.apply_icon(w)
        w.bind("<Escape>", lambda _e: w.destroy())
        frame = ttk.Frame(w, padding=(12, 8, 12, 8))
        frame.grid(row=0, column=0, sticky="nsew")
        w.rowconfigure(0, weight=1)
        frame.rowconfigure(0, weight=1)
        self.info_nb = nb = ttk.Notebook(frame)
        nb.grid(row=0, column=0, sticky="nsew")
        outer = ttk.Frame(nb, padding=(8, 8, 8, 4))
        nb.add(outer, text=tr("Tags"))
        tr_tab = ttk.Frame(nb, padding=(8, 8, 8, 4))
        nb.add(tr_tab, text=tr("Translation"))
        ttk.Button(frame, text=tr("Close"), command=w.destroy).grid(row=1, column=0, sticky="e", pady=(6, 0))
        self.build_translation_tab(tr_tab)
        setup = ttk.Frame(nb, padding=16)
        nb.add(setup, text=tr("Setup guide"))
        for title, detail in (
            ("1   Pick a speaker", "Open Voice. Speaking language filters the engines. The engine makes the speech "
             "and Speaker chooses who you hear. Type a short line and press Speak to try it."),
            ("2   Connect Roblox", "Open Audio & chat. Install VB-Cable with Get VB-Cable if needed, restart Windows "
             "and refresh devices. Select CABLE Input here. In Roblox, select CABLE Output as the microphone and "
             "enable voice chat. For private playback, choose your headphones here instead."),
            ("3   Check the sound", "Use Speak again. Turn on speaker playback if you want to hear yourself too. "
             "If friends hear nothing, check the selected microphone and whether Roblox is muted."),
            ("4   Start chatting", "Match the chat key in Audio & chat to your Roblox key. Press Start, open chat "
             "in Roblox, type and press Enter. Stop pauses chat speech. Change shortcuts in Settings."),
            ("5   Make it yours", "Character voices can change the sound of your speaker. For Polish, turn on "
             "Translate my speech in Voice and choose Polski under Into. Use Save Settings to keep your choices.")
        ):
            ttk.Label(setup, text=tr(title), style="Title.TLabel").pack(anchor="w")
            ttk.Label(setup, text=tr(detail), wraplength=self.wrap_px(450), justify="left").pack(
                anchor="w", pady=(3, 14))
        if CUSTOM_BUILD:
            about = ttk.Frame(nb, padding=16)
            nb.add(about, text=tr("About RPTTS"))
            self.build_about_tab(about)
            whats_new = ttk.Frame(nb, padding=(8, 8, 8, 4))
            nb.add(whats_new, text=tr("What's New"))
            self.build_whats_new_tab(whats_new)
            help_tab = ttk.Frame(nb, padding=16)
            nb.add(help_tab, text=tr("Help & Support"))
            self.build_help_support_tab(help_tab)

        outer.rowconfigure(2, weight=1)
        top = ttk.Frame(outer)
        top.grid(row=0, column=0, sticky="w")
        ttk.Label(top, text=tr("Voice model:")).pack(side="left")
        self.cb_tags = ttk.Combobox(top, values=[tr(name) for _k, name, _m in rtts_tags.GROUPS], state="readonly",
                                    width=30)
        self.cb_tags.pack(side="left", padx=(8, 0))
        self.v_tags_note = tk.StringVar()
        ttk.Label(outer, textvariable=self.v_tags_note, style="Hint.TLabel", wraplength=560, justify="left").grid(
            row=1, column=0, sticky="w", pady=(6, 4))
        box = ttk.Frame(outer, style="Field.TFrame", padding=2 * pixel_scale(w))
        box.grid(row=2, column=0, sticky="nsew")
        box.rowconfigure(0, weight=1)
        box.columnconfigure(0, weight=1)
        self.tags_text = tk.Text(box, height=24, width=78, wrap="word", font=ui_font(), relief="flat", borderwidth=0,
                                 highlightthickness=0, padx=6, pady=4, cursor="arrow")
        sb = ttk.Scrollbar(box, orient="vertical", command=self.tags_text.yview)
        self.tags_text.configure(yscrollcommand=sb.set)
        self.tags_text.grid(row=0, column=0, sticky="nsew")
        sb.grid(row=0, column=1, sticky="ns")
        self.tags_text.tag_configure("head", font=ui_font(bold=True), spacing1=8, spacing3=2)
        col = 130 * pixel_scale(w)                 # the descriptions' column
        self.tags_text.configure(tabs=(col,))
        self.tags_text.tag_configure("what", lmargin2=col)
        self.tags_text.tag_bind("link", "<Enter>", lambda e: self.tags_text.configure(cursor="hand2"))
        self.tags_text.tag_bind("link", "<Leave>", lambda e: self.tags_text.configure(cursor="arrow"))
        self.tags_text.tag_bind("link", "<Button-1>", self.on_tag_click)
        ttk.Label(outer, text=tr("Type tags in chat as [laugh] or <laugh>. Click a tag to add it to the Test box."),
                  wraplength=560, justify="left").grid(row=3, column=0, sticky="w", pady=(6, 0))
        current = (self.loaded_entry or self.current_entry())["id"]
        keys = [k for k, _n, _m in rtts_tags.GROUPS]
        self.cb_tags.current(keys.index(rtts_tags.group_for(current)))
        self.cb_tags.bind("<<ComboboxSelected>>", lambda e: self.fill_tags())
        self.fill_tags()
        nb.select(INFO_TABS.get(tab, 0))
        self.root.update_idletasks()
        w.geometry("+%d+%d" % (self.root.winfo_x() + 60, self.root.winfo_y() + 60))
        self.apply_theme()
        w.focus_force()
        if tab == "whats-new":
            self.whats_new_text.focus_set()

    def build_whats_new_tab(self, tab):
        tab.rowconfigure(0, weight=1)
        tab.columnconfigure(0, weight=1)
        txt = self.whats_new_text = tk.Text(tab, height=24, width=78, wrap="word", font=ui_font(), relief="flat",
                                            borderwidth=0, highlightthickness=0, padx=8, pady=6, cursor="arrow")
        sb = ttk.Scrollbar(tab, orient="vertical", command=txt.yview)
        txt.configure(yscrollcommand=sb.set)
        txt.grid(row=0, column=0, sticky="nsew")
        sb.grid(row=0, column=1, sticky="ns")
        txt.tag_configure("head", font=ui_font(bold=True), spacing1=10, spacing3=5)
        txt.tag_configure("bold", font=ui_font(bold=True))
        txt.tag_configure("bullet", lmargin1=self.wrap_px(6), lmargin2=self.wrap_px(20), spacing3=4)
        txt.tag_configure("paragraph", spacing3=6)
        txt.mark_set("current_release", "1.0")
        txt.mark_gravity("current_release", "left")
        path = resource_path("CHANGELOG.md")
        try:
            notes = path.read_text(encoding="utf-8") if path else ""
        except (OSError, UnicodeError):
            notes = ""
        releases = re.findall(r"^## ([^\n]+)\n(.*?)(?=^## |\Z)", notes, re.M | re.S)
        if not releases:
            txt.insert("end", tr("Release notes are unavailable."), "paragraph")
        # a test build's edition ("0.9.3 AMD Experimental") shows the notes of the release it is built from
        current_titles = {f"RPTTS {RPTTS_VERSION}", f"RPTTS {RPTTS_BASE_VERSION}"}
        for title, body in releases:
            if any(title == t or title.startswith(t + " (") for t in current_titles):
                txt.mark_set("current_release", "end-1c")
            txt.insert("end", title + "\n", "head")
            for block in re.split(r"\n(?:[ \t]*\n)+|\n(?=- )", body.strip()):
                line = " ".join(block.split())
                if not line:
                    continue
                kind = "bullet" if line.startswith("- ") else "paragraph"
                if kind == "bullet":
                    line = "• " + line[2:]
                line = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", line).replace("`", "")
                for part in re.split(r"(\*\*[^*]+\*\*)", line):
                    bold = part.startswith("**") and part.endswith("**")
                    txt.insert("end", part[2:-2] if bold else part, (kind, "bold") if bold else kind)
                txt.insert("end", "\n", kind)
        txt.configure(state="disabled")

    TRANSLATION_HELP = [
        ("head", "Translating what you type"),
        ("text", "In Voice, tick \"Translate my speech\", pick the language under \"Into\" "
                 "and type in English as usual. When you press Enter, RTTS translates the finished message on this "
                 "PC, and your voice (and character voice) speaks the translation. Nothing is translated while you "
                 "are still typing. Untick the box to speak exactly what you type again; both work at once, without "
                 "restarting RTTS."),
        ("head", "Languages"),
        ("text", "English to Japanese (日本語): FuguMT. English to Mandarin Chinese (中文, simplified characters): "
                 "OPUS-MT. English to Polish (Polski): OPUS-MT. English to Italian (Italiano): OPUS-MT. English to "
                 "Portuguese (Português, Brazilian): OPUS-MT. English to Russian (Русский): OPUS-MT. English to "
                 "German (Deutsch): OPUS-MT. English to Arabic (العربية, Modern Standard Arabic): OPUS-MT. \"Into: "
                 "Same as the voice\" translates into the language picked under Language, as before: English is "
                 "spoken as typed, and the languages there that have no translator yet are spoken as typed (RTTS says "
                 "so). Japanese is spoken natively by the Qwen3-TTS models, Pocket TTS and Kokoro; Mandarin by "
                 "Qwen3-TTS, Kokoro, Piper (Huayan) or eSpeak; Italian by Qwen3-TTS, Pocket TTS, Kokoro, Piper "
                 "(Serena) or eSpeak; Portuguese by Qwen3-TTS, Pocket TTS, Kokoro, Piper (Faber) or eSpeak; Russian "
                 "by Qwen3-TTS, Pocket TTS, Piper (Irina, Ruslan) or eSpeak (Kokoro's voices read it with eSpeak's "
                 "Russian pronunciation, experimental); German by Qwen3-TTS, Pocket TTS, Piper (Thorsten) or eSpeak; "
                 "Arabic by Piper (Kareem) only; Polish by eSpeak only. Kokoro's Japanese and Mandarin need a one-time "
                 "setup (Info & guides > Voice engines on this PC). Pocket TTS's German, Portuguese and Russian voices "
                 "are listed under Language and download their model (about 360 / 360 / 440 MB) the first time one "
                 "is picked."),
        ("head", "Translation and language conditioning"),
        ("text", "Picking a language without translation only changes how the voice speaks: Qwen3-TTS reads your "
                 "English words with that language's accent and rhythm (language conditioning). With translation "
                 "on, the words themselves become that language first, then they are spoken. If a translation "
                 "fails, that message is spoken in English with the voice's English setting, and the status bar "
                 "says so."),
        ("head", "Translating into a language the voice doesn't speak"),
        ("text", "\"Into\" never changes your model, voice or character voice. A model that speaks the language uses "
                 "its own setting for it with the same voice (a Qwen3-TTS English voice speaks a Japanese "
                 "translation as that voice's Japanese setting). A model that doesn't is given the translated text "
                 "to try: Qwen3-TTS reads it with the same speaker's English setting, the others as they read "
                 "English. The pronunciation is experimental (Polish has an accent and some words come out "
                 "wrong), and English-only voices can't read Japanese or Chinese characters (expect gibberish, "
                 "sometimes much longer than the message). Look for the note under Into."),
        ("head", "On your PC, offline"),
        ("text", "Each language's model downloads once (Japanese 124 MB, Chinese 289 MB, Polish 289 MB, Italian "
                 "267 MB) and is "
                 "prepared on this PC. "
                 "After that nothing goes over the internet: translation runs in a small helper process on the "
                 "processor (no graphics card memory), using about 110-130 MB of memory while translation is on and "
                 "none when it is off. Messages are never kept: each one is translated on its own and forgotten."),
        ("head", "What to expect"),
        ("text", "Translation is for immersion, not professional accuracy. Idioms, sarcasm, slang and radio jargon "
                 "can come out literal or odd (\"Copy that\" may become \"copy this\"), very short exclamations can "
                 "miss, and the voice may mispronounce some words. Chat shorthand (u, ur, idk, brb, lol ...) is "
                 "written out before translating. Tags such as [laugh], [whispering], [laugh:long], [sing], [jsing] "
                 "or [random] are never translated: they stay where you put them (a tag in the middle of a sentence "
                 "moves to the nearest pause of the translated sentence), and a message of only sounds plays as it "
                 "is."),
        ("head", "Protected words and your own translations"),
        ("text", "The dictionary keeps names, callsigns, factions and setting words exactly as typed (Protect), or "
                 "puts your own translation or a spelling the voice says well in place of a word (Replace, e.g. "
                 "Night City -> ナイトシティ for Japanese). Each entry is for all translated languages or one; an "
                 "entry for English also applies when English is picked. Phrases of several words work, and case "
                 "is ignored unless you tick \"Match case\". Import and Export share dictionaries as readable JSON "
                 "files. Changes apply to the next message."),
        ("text", "You can keep several dictionaries (for example one per language, one for regional slang, one per "
                 "character): pick one at the top of the Dictionary window, or create, rename, duplicate and delete "
                 "them there. Only the dictionary picked is used. A character profile remembers the dictionary that "
                 "was picked when you saved it and switches to it when you load the profile. Import as new adds a "
                 "shared file as its own dictionary; Import... adds a file's entries to the dictionary picked."),
    ]

    # RPTTS: the Info window's About tab. The same statements as the installer's "Before you install" page and the
    # README (keep the three in step).
    ABOUT_SECTIONS = [
        ("A small project for roleplay",
         "RPTTS started as a small project for roleplay, and I hope you enjoy it. It is a beta: expect rough edges, "
         "and please report problems on its GitHub page."),
        ("Built on RTTS",
         "RPTTS is a custom build of RTTS (Roblox Text-to-Speech), an open-source project under the MIT licence. It "
         "isn't made or endorsed by the RTTS team. If you like RPTTS, please support the original project on GitHub."),
        ("Made with AI assistance",
         "Most of RPTTS (code, tests and documentation) was made with the help of AI coding assistants: Claude Code "
         "by Anthropic and Codex by OpenAI. The voices are AI speech models that run on this PC."),
        ("Your data",
         "No account, no ads, no analytics, no telemetry. Speech, translation and character voices are made on this "
         "PC. RPTTS reads your keyboard only to catch the chat messages you type (by default only while Roblox is in "
         "front). It goes online only for downloads you choose and, if turned on, to ask GitHub for a new version."),
    ]

    def build_about_tab(self, tab):
        """RPTTS: version, where it comes from, how it was made and what happens to your data (Info > About)."""
        ttk.Label(tab, text="%s %s  ·  Beta" % (APP_TITLE, RPTTS_VERSION), style="Title.TLabel").pack(anchor="w")
        ttk.Label(tab, text=tr(APP_DESCRIPTION), style="Hint.TLabel").pack(anchor="w", pady=(0, 10))
        for title, detail in self.ABOUT_SECTIONS:
            ttk.Label(tab, text=tr(title), style="Bold.TLabel").pack(anchor="w")
            ttk.Label(tab, text=tr(detail), wraplength=self.wrap_px(450), justify="left").pack(
                anchor="w", pady=(2, 10))
        links = ttk.Frame(tab)
        links.pack(anchor="w", pady=(2, 0))
        readme = APP_DIR / "README.html"      # the installed copy; from source, the README on GitHub
        for text, target in (("README", readme.as_uri() if readme.is_file() else README_URL),
                             ("RPTTS on GitHub", REPO_URL), ("Original RTTS project", ORIGINAL_REPO_URL)):
            ttk.Button(links, text=tr(text), command=lambda t=target: webbrowser.open(t)).pack(
                side="left", padx=(0, 6))

    def build_help_support_tab(self, tab):
        wrap = self.wrap_px(450)
        ttk.Label(tab, text=tr("Audio Troubleshooting"), style="Title.TLabel").pack(anchor="w")
        ttk.Label(tab, text=tr('If you cannot hear your own generated speech despite verifying your input and output '
                              'devices and enabling "%s", we recommend restarting your PC. This may resolve certain '
                              'audio routing issues.') % tr(MONITOR_CHECKBOX_LABEL),
                  wraplength=wrap, justify="left").pack(anchor="w", pady=(3, 0))

        ttk.Label(tab, text=tr("Community Support"), style="Title.TLabel").pack(anchor="w", pady=(14, 3))
        ttk.Label(tab, text=tr("Need additional help? Join the official RPTTS Discord server for technical support, "
                              "bug reporting, feature suggestions and development updates."),
                  wraplength=wrap, justify="left").pack(anchor="w")
        ttk.Button(tab, text=tr("Join the Official Discord"),
                   command=lambda: webbrowser.open(RPTTS_DISCORD_URL)).pack(anchor="w", pady=(6, 0))

        ttk.Label(tab, text=tr("Support Development"), style="Title.TLabel").pack(anchor="w", pady=(14, 3))
        ttk.Label(tab, text=tr("RPTTS is free and will remain free. Every feature is available to everyone, "
                              "without subscriptions or paywalls."),
                  wraplength=wrap, justify="left").pack(anchor="w")
        ttk.Label(tab, text=tr("If you enjoy using RPTTS and would like to support its continued development, "
                              "voluntary contributions are greatly appreciated."),
                  wraplength=wrap, justify="left").pack(anchor="w", pady=(6, 0))
        ttk.Button(tab, text=tr("Support on Ko-fi"),
                   command=lambda: webbrowser.open(RPTTS_KOFI_URL)).pack(anchor="w", pady=(6, 0))
        ttk.Label(tab, text=tr("Entirely optional. Thank you for using RPTTS!"), style="Hint.TLabel",
                  wraplength=wrap, justify="left").pack(anchor="w", pady=(6, 0))

    def build_translation_tab(self, tab):
        tab.rowconfigure(0, weight=1)
        tab.columnconfigure(0, weight=1)
        box = ttk.Frame(tab, style="Field.TFrame", padding=2 * pixel_scale(tab))
        box.grid(row=0, column=0, sticky="nsew")
        box.rowconfigure(0, weight=1)
        box.columnconfigure(0, weight=1)
        self.tr_help = txt = tk.Text(box, height=24, width=78, wrap="word", font=ui_font(), relief="flat",
                                     borderwidth=0, highlightthickness=0, padx=6, pady=4, cursor="arrow")
        sb = ttk.Scrollbar(box, orient="vertical", command=txt.yview)
        txt.configure(yscrollcommand=sb.set)
        txt.grid(row=0, column=0, sticky="nsew")
        sb.grid(row=0, column=1, sticky="ns")
        txt.tag_configure("head", font=ui_font(bold=True), spacing1=8, spacing3=2)
        txt.tag_configure("text", spacing3=2)
        for kind, text in self.TRANSLATION_HELP:
            txt.insert("end", branded(text) + "\n", kind)
        txt.configure(state="disabled")
        bf = ttk.Frame(tab)
        bf.grid(row=1, column=0, sticky="w", pady=(6, 0))
        ttk.Button(bf, text=tr("Dictionary..."), command=self.open_dictionary).pack(side="left")
        ttk.Button(bf, text=tr("Translation models folder"),
                   command=lambda: self.open_folder(MODEL_DIR / "translate")).pack(side="left", padx=(6, 0))

    # ---------------- RTTS Custom: the translation dictionary ----------------
    DICT_LANG_LABELS = [("all", "All translated languages"), ("ja", "Japanese"), ("zh", "Chinese"),
                        ("pl", "Polish"), ("it", "Italian"), ("pt", "Portuguese"), ("ru", "Russian"),
                        ("de", "German"), ("ar", "Arabic"), ("es", "Spanish"), ("ko", "Korean"),
                        ("id", "Indonesian"), ("en", "English (as typed)")]

    def open_dictionary(self):
        """Protected words and custom replacements (rtts_translate.Dictionary): add, edit, remove, import, export.
        Saved at once; the next message uses them."""
        if getattr(self, "dict_win", None) is not None and self.dict_win.winfo_exists():
            self.dict_win.lift()
            self.dict_win.focus_force()
            return
        w = tk.Toplevel(self.root)
        self.dict_win = w
        w.title(tr("%s - Translation dictionary") % APP_TITLE)
        w.transient(self.root)
        self.apply_icon(w)
        outer = ttk.Frame(w, padding=(12, 8, 12, 8))
        outer.grid(row=0, column=0, sticky="nsew")
        w.rowconfigure(0, weight=1)
        w.columnconfigure(0, weight=1)
        outer.rowconfigure(2, weight=1)
        outer.columnconfigure(0, weight=1)
        lf = ttk.Frame(outer)                  # session 29: the dictionary library
        lf.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 8))
        ttk.Label(lf, text=tr("Dictionary:")).pack(side="left")
        self.v_dict_name = tk.StringVar()
        self.cb_dict = ttk.Combobox(lf, textvariable=self.v_dict_name, state="readonly", width=24)
        self.cb_dict.pack(side="left", padx=(6, 8))
        self.cb_dict.bind("<<ComboboxSelected>>", lambda e: self.on_dict_pick())
        self.dict_lib_buttons = []
        for label, fn in (("New...", self.new_dictionary), ("Rename...", self.rename_dictionary),
                          ("Duplicate...", self.duplicate_dictionary), ("Delete", self.delete_dictionary),
                          ("Import as new...", self.import_new_dictionary)):
            b = ttk.Button(lf, text=tr(label), command=fn)
            b.pack(side="left", padx=(0, 6))
            self.dict_lib_buttons.append(b)
        if self.dict_lib is None:              # (the library couldn't be read: the old single dictionary)
            for b in self.dict_lib_buttons:
                b.state(["disabled"])
            self.cb_dict.state(["disabled"])
        ttk.Label(outer, text=tr("Protect keeps a word or phrase exactly as typed (names, callsigns, factions). "
                                 "Replace puts your own text in the translation (a preferred translation, or a "
                                 "spelling the voice says well). Only the dictionary picked above is used; a "
                                 "character profile remembers it. Saved at once."), wraplength=660,
                  justify="left").grid(row=1, column=0, columnspan=2, sticky="w", pady=(0, 6))
        cols = ("type", "term", "replacement", "language", "case")
        tv = ttk.Treeview(outer, columns=cols, show="headings", height=14, selectmode="extended")
        for c, label, width in (("type", "Type", 80), ("term", "Word or phrase", 200),
                                ("replacement", "Replacement", 200), ("language", "Language", 150),
                                ("case", "Match case", 80)):
            tv.heading(c, text=tr(label))
            tv.column(c, width=width * pixel_scale(w), stretch=c in ("term", "replacement"))
        tv.grid(row=2, column=0, sticky="nsew")
        sb = ttk.Scrollbar(outer, orient="vertical", command=tv.yview)
        tv.configure(yscrollcommand=sb.set)
        sb.grid(row=2, column=1, sticky="ns")
        self.dict_tv = tv
        tv.bind("<Double-1>", lambda e: self.edit_dict_entry())
        tv.bind("<Delete>", lambda e: self.remove_dict_entries())
        bf = ttk.Frame(outer)
        bf.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(6, 0))
        for label, fn in (("Add...", self.add_dict_entry), ("Edit...", self.edit_dict_entry),
                          ("Remove", self.remove_dict_entries), ("Import...", self.import_dictionary),
                          ("Export...", self.export_dictionary)):
            ttk.Button(bf, text=tr(label), command=fn).pack(side="left", padx=(0, 6))
        ttk.Button(bf, text=tr("Close"), command=w.destroy).pack(side="right")
        self.v_dict_note = tk.StringVar()
        ttk.Label(outer, textvariable=self.v_dict_note, style="Hint.TLabel").grid(row=4, column=0, columnspan=2,
                                                                                  sticky="w", pady=(4, 0))
        self.fill_dictionary()
        self.root.update_idletasks()
        w.geometry("+%d+%d" % (self.root.winfo_x() + 80, self.root.winfo_y() + 80))
        self.apply_theme()
        w.focus_force()

    def fill_dictionary(self):
        if getattr(self, "dict_win", None) is None or not self.dict_win.winfo_exists():
            return
        if self.dict_lib is not None:
            self.cb_dict["values"] = self.dict_lib.names()
            self.v_dict_name.set(self.dictionary.name or "")
        tv = self.dict_tv
        tv.delete(*tv.get_children())
        labels = dict(self.DICT_LANG_LABELS)
        self.dict_rows = {}
        for e in self.dictionary.entries:
            iid = tv.insert("", "end", values=(tr("Protect") if e["type"] == "protect" else tr("Replace"), e["term"],
                                               e.get("replacement", ""), tr(labels.get(e["language"], e["language"])),
                                               tr("yes") if e.get("match_case") else ""))
            self.dict_rows[iid] = e
        n = len(self.dictionary.entries)
        self.v_dict_note.set(tr("%d entries, saved in %s") % (n, self.dictionary.path))

    # ---------------- session 29: the dictionary library ----------------
    def use_dictionary(self, did):
        """Make a library dictionary the one used (the next message reads it); refresh the window if open."""
        try:
            self.dict_lib.open(did)
        except (OSError, rtts_translate.DictionaryError) as e:
            self.set_status(tr("Couldn't switch the dictionary: %s") % tr(str(e)))
            return False
        self.dictionary = self.dict_lib.current
        for note in self.dict_lib.notes:
            log_error(note)
        self.dict_lib.notes = []
        self.fill_dictionary()
        self.set_status(tr("Dictionary: %s") % self.dictionary.name)
        return True

    def on_dict_pick(self):
        item = self.dict_lib.find_name(self.v_dict_name.get())
        if item is not None and item["id"] != self.dict_lib.active:
            self.use_dictionary(item["id"])
        else:
            self.fill_dictionary()

    def ask_dict_name(self, prompt, initial):
        from tkinter import simpledialog
        name = simpledialog.askstring(APP_TITLE, prompt, initialvalue=initial, parent=self.dict_win)
        return name.strip() if name and name.strip() else None

    def dict_lib_action(self, fn, *args):
        """Run a library change; a problem is shown in the window. Returns the result or None."""
        try:
            return fn(*args)
        except (OSError, rtts_translate.DictionaryError) as e:
            messagebox.showwarning(APP_TITLE, tr("That didn't work: %s.") % tr(str(e)).rstrip("."),
                                   parent=self.dict_win)
            return None

    def new_dictionary(self):
        name = self.ask_dict_name(tr("Name of the new dictionary (e.g. Japanese, Regional slang, a character):"),
                                  self.dict_lib.unique_name(tr("New dictionary")))
        did = name and self.dict_lib_action(self.dict_lib.create, name)
        if did:
            self.use_dictionary(did)

    def rename_dictionary(self):
        name = self.ask_dict_name(tr("New name for the dictionary %s:") % self.dictionary.name, self.dictionary.name)
        if name and self.dict_lib_action(self.dict_lib.rename, self.dict_lib.active, name):
            self.fill_dictionary()

    def duplicate_dictionary(self):
        name = self.ask_dict_name(tr("Name of the copy of %s:") % self.dictionary.name,
                                  self.dict_lib.unique_name(tr("%s copy") % self.dictionary.name))
        did = name and self.dict_lib_action(self.dict_lib.duplicate, self.dict_lib.active, name)
        if did:
            self.use_dictionary(did)

    def delete_dictionary(self):
        if len(self.dict_lib.items) <= 1:
            messagebox.showinfo(APP_TITLE, tr("This is your only dictionary, so it can't be deleted. Remove its "
                                              "entries instead."), parent=self.dict_win)
            return
        name, n = self.dictionary.name, len(self.dictionary.entries)
        if not messagebox.askyesno(APP_TITLE, tr("Delete the dictionary %s and its %d entries? This can't be undone "
                                                 "(Export... first to keep a copy).\n\nProfiles that use it will "
                                                 "keep the dictionary picked when they load.") % (name, n),
                                   default="no", parent=self.dict_win):
            return
        did = self.dict_lib.active
        self.dict_lib_action(self.dict_lib.delete, did)
        if self.dict_lib.get(did) is None:
            self.dictionary = self.dict_lib.current
            self.fill_dictionary()
            self.set_status(tr("Dictionary %s deleted; now using %s") % (name, self.dictionary.name))

    def import_new_dictionary(self):
        from tkinter import filedialog
        path = filedialog.askopenfilename(parent=self.dict_win, title=tr("Import a dictionary as a new dictionary"),
                                          filetypes=[(tr("Dictionary (JSON)"), "*.json"), (tr("All files"), "*.*")])
        if not path:
            return
        res = self.dict_lib_action(self.dict_lib.import_new, path)
        if res and self.use_dictionary(res[0]):
            messagebox.showinfo(APP_TITLE, tr("Imported as %s: %d entries, %d skipped (not usable).") % (
                self.dictionary.name, len(self.dictionary.entries), res[1]), parent=self.dict_win)

    def save_dictionary(self):
        try:
            self.dictionary.save()
        except OSError as e:
            messagebox.showwarning(APP_TITLE, tr("Couldn't save the dictionary.\n\n%s") % e, parent=self.dict_win)
        self.fill_dictionary()

    def add_dict_entry(self):
        self.dict_entry_dialog(None)

    def edit_dict_entry(self):
        sel = self.dict_tv.selection()
        if sel:
            self.dict_entry_dialog(self.dict_rows.get(sel[0]))

    def remove_dict_entries(self):
        sel = [self.dict_rows[i] for i in self.dict_tv.selection() if i in self.dict_rows]
        if not sel or not messagebox.askyesno(APP_TITLE, tr("Remove %d entries from the dictionary?") % len(sel),
                                              default="no", parent=self.dict_win):
            return
        for e in sel:
            self.dictionary.remove(e)
        self.save_dictionary()

    def dict_entry_dialog(self, entry):
        """Add (entry None) or edit one dictionary entry."""
        d = tk.Toplevel(self.dict_win)
        d.title(tr("Edit entry") if entry else tr("Add entry"))
        d.transient(self.dict_win)
        d.resizable(False, False)
        self.apply_icon(d)
        f = ttk.Frame(d, padding=(12, 10, 12, 10))
        f.grid(row=0, column=0, sticky="nsew")
        e = entry or {"type": "protect", "term": "", "language": "all", "match_case": False}
        v_type = tk.StringVar(value=e["type"])
        v_term = tk.StringVar(value=e["term"])
        v_rep = tk.StringVar(value=e.get("replacement", ""))
        labels = [tr(label) for _c, label in self.DICT_LANG_LABELS]
        codes = [c for c, _label in self.DICT_LANG_LABELS]
        v_lang = tk.StringVar(value=labels[codes.index(e["language"])] if e["language"] in codes else labels[0])
        v_case = tk.BooleanVar(value=bool(e.get("match_case")))
        v_note = tk.StringVar(value=e.get("note", ""))
        rf = ttk.Frame(f)
        rf.grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 6))
        ttk.Radiobutton(rf, text=tr("Protect (keep exactly as typed)"), value="protect", variable=v_type).pack(
            side="left")
        ttk.Radiobutton(rf, text=tr("Replace (use my text)"), value="replace", variable=v_type).pack(
            side="left", padx=(12, 0))
        ttk.Label(f, text=tr("Word or phrase (English):")).grid(row=1, column=0, sticky="w", pady=2)
        e_term = ttk.Entry(f, textvariable=v_term, width=40)
        e_term.grid(row=1, column=1, sticky="ew", pady=2)
        ttk.Label(f, text=tr("Replacement:")).grid(row=2, column=0, sticky="w", pady=2)
        e_rep = ttk.Entry(f, textvariable=v_rep, width=40)
        e_rep.grid(row=2, column=1, sticky="ew", pady=2)
        ttk.Label(f, text=tr("Language:")).grid(row=3, column=0, sticky="w", pady=2)
        ttk.Combobox(f, textvariable=v_lang, values=labels, state="readonly", width=28).grid(
            row=3, column=1, sticky="w", pady=2)
        ttk.Checkbutton(f, text=tr("Match case"), variable=v_case).grid(row=4, column=1, sticky="w", pady=2)
        ttk.Label(f, text=tr("Note (optional):")).grid(row=5, column=0, sticky="w", pady=2)
        ttk.Entry(f, textvariable=v_note, width=40).grid(row=5, column=1, sticky="ew", pady=2)

        def sync(*_a):
            e_rep.configure(state="normal" if v_type.get() == "replace" else "disabled")
        v_type.trace_add("write", sync)
        sync()

        def ok():
            new = {"type": v_type.get(), "term": v_term.get(), "language": codes[labels.index(v_lang.get())],
                   "match_case": bool(v_case.get()), "note": v_note.get()}
            if new["type"] == "replace":
                new["replacement"] = v_rep.get()
            try:
                self.dictionary.put(new, old=entry)
            except rtts_translate.DictionaryError as err:
                messagebox.showwarning(APP_TITLE, tr("This entry can't be used: %s.") % tr(str(err)), parent=d)
                return
            d.destroy()
            self.save_dictionary()
        bf = ttk.Frame(f)
        bf.grid(row=6, column=0, columnspan=2, sticky="e", pady=(8, 0))
        ttk.Button(bf, text=tr("OK"), command=ok, style="Accent.TButton").pack(side="left")
        ttk.Button(bf, text=tr("Cancel"), command=d.destroy).pack(side="left", padx=(6, 0))
        d.bind("<Return>", lambda ev: ok())
        d.bind("<Escape>", lambda ev: d.destroy())
        self.root.update_idletasks()
        d.geometry("+%d+%d" % (self.dict_win.winfo_x() + 40, self.dict_win.winfo_y() + 40))
        e_term.focus_set()
        d.grab_set()

    def import_dictionary(self):
        from tkinter import filedialog
        path = filedialog.askopenfilename(parent=self.dict_win, title=tr("Import a translation dictionary"),
                                          filetypes=[(tr("Dictionary (JSON)"), "*.json"), (tr("All files"), "*.*")])
        if not path:
            return
        replace = False
        if self.dictionary.entries:
            ans = messagebox.askyesnocancel(APP_TITLE, tr("Add the imported entries to your dictionary?\n\nYes: add "
                                                          "them (the same word for the same language is updated)."
                                                          "\nNo: replace your dictionary with the file."),
                                            parent=self.dict_win)
            if ans is None:
                return
            replace = not ans
        try:
            added, updated, skipped = self.dictionary.import_file(path, replace=replace)
        except rtts_translate.DictionaryError as e:
            messagebox.showwarning(APP_TITLE, tr(str(e)), parent=self.dict_win)
            return
        self.save_dictionary()
        messagebox.showinfo(APP_TITLE, tr("Imported: %d new, %d updated, %d skipped (not usable).") % (
            added, updated, skipped), parent=self.dict_win)

    def export_dictionary(self):
        from tkinter import filedialog
        stem = re.sub(r"[^0-9A-Za-z_-]+", "-", self.dictionary.name or "").strip("-")
        path = filedialog.asksaveasfilename(parent=self.dict_win, title=tr("Export the translation dictionary"),
                                            defaultextension=".json",
                                            initialfile=("rtts-dictionary-%s.json" % stem) if stem else
                                            "rtts-dictionary.json",
                                            filetypes=[(tr("Dictionary (JSON)"), "*.json")])
        if not path:
            return
        try:
            n = self.dictionary.export_file(path)
        except OSError as e:
            messagebox.showwarning(APP_TITLE, tr("Couldn't export the dictionary.\n\n%s") % e, parent=self.dict_win)
            return
        self.set_status(tr("Dictionary exported (%d entries)") % n)

    # ---------------- session 28: speech muting rules ----------------
    MUTE_MODES = [("start", "At the start"), ("end", "At the end"), ("both", "Both (between markers)")]
    MUTE_MODE_HELP = {"start": "The whole message is muted when it begins with the marker.",
                      "end": "The whole message is muted when it ends with the marker.",
                      "both": "Text from the opening marker to the closing marker is muted; the rest is spoken."}

    def open_mute_rules(self):
        """The user's speech muting rules (rtts_mute.MuteRules) + roleplay actions, with a preview. Saved at once;
        the next message uses them. Global, like the roleplay actions setting (not part of character profiles)."""
        if getattr(self, "mute_win", None) is not None and self.mute_win.winfo_exists():
            self.mute_win.lift()
            self.mute_win.focus_force()
            return
        w = tk.Toplevel(self.root)
        self.mute_win = w
        w.title(tr("%s - Speech muting") % APP_TITLE)
        w.transient(self.root)
        self.apply_icon(w)
        outer = ttk.Frame(w, padding=(12, 8, 12, 8))
        outer.grid(row=0, column=0, sticky="nsew")
        w.rowconfigure(0, weight=1)
        w.columnconfigure(0, weight=1)
        outer.rowconfigure(2, weight=1)
        outer.columnconfigure(0, weight=1)
        ttk.Label(outer, text=tr("Muted text is left out of translation and speech; the chat message itself stays as "
                                 "you typed it. Markers can be one or more characters, for example // or OOC: at the "
                                 "start, (( and )) around out-of-character text, and match whatever the letter case. "
                                 "Saved at once."), wraplength=620, justify="left").grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 4))
        ttk.Checkbutton(outer, text=tr("Don't speak roleplay actions (*like this*)"), variable=self.v_actions,
                        command=self.on_mute_actions).grid(row=1, column=0, columnspan=2, sticky="w", pady=(0, 6))
        cols = ("on", "mode", "markers", "note")
        tv = ttk.Treeview(outer, columns=cols, show="headings", height=10, selectmode="extended")
        for c, label, width in (("on", "On", 50), ("mode", "Mode", 170), ("markers", "Markers", 180),
                                ("note", "Note", 200)):
            tv.heading(c, text=tr(label))
            tv.column(c, width=width * pixel_scale(w), stretch=c in ("markers", "note"))
        tv.grid(row=2, column=0, sticky="nsew")
        sb = ttk.Scrollbar(outer, orient="vertical", command=tv.yview)
        tv.configure(yscrollcommand=sb.set)
        sb.grid(row=2, column=1, sticky="ns")
        self.mute_tv = tv
        tv.bind("<Double-1>", lambda e: self.edit_mute_rule())
        tv.bind("<Delete>", lambda e: self.remove_mute_rules())
        tv.bind("<space>", lambda e: self.toggle_mute_rules())
        bf = ttk.Frame(outer)
        bf.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(6, 0))
        for label, fn in (("Add...", self.add_mute_rule), ("Edit...", self.edit_mute_rule),
                          ("Enable / Disable", self.toggle_mute_rules), ("Remove", self.remove_mute_rules)):
            ttk.Button(bf, text=tr(label), command=fn).pack(side="left", padx=(0, 6))
        ttk.Button(bf, text=tr("Close"), command=w.destroy).pack(side="right")
        pv = ttk.LabelFrame(outer, text=tr("Preview"), padding=(10, 6))
        pv.grid(row=4, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        pv.columnconfigure(1, weight=1)
        ttk.Label(pv, text=tr("Message:")).grid(row=0, column=0, sticky="w", pady=2)
        self.v_mute_test = tk.StringVar(value=getattr(self, "mute_test_text", "") or
                                        "Hello! *waves* ((brb, dinner)) See you soon.")
        e_test = ttk.Entry(pv, textvariable=self.v_mute_test)
        e_test.grid(row=0, column=1, sticky="ew", pady=2, padx=(6, 0))
        ttk.Label(pv, text=tr("Spoken:")).grid(row=1, column=0, sticky="nw", pady=2)
        self.v_mute_spoken = tk.StringVar()
        ttk.Label(pv, textvariable=self.v_mute_spoken, wraplength=560, justify="left").grid(
            row=1, column=1, sticky="w", pady=2, padx=(6, 0))
        ttk.Label(pv, text=tr("This is the text before translation. Skip emojis applies too."),
                  style="Hint.TLabel").grid(row=2, column=0, columnspan=2, sticky="w", pady=(2, 0))
        self.v_mute_test.trace_add("write", lambda *_a: self.update_mute_preview())
        self.v_mute_note = tk.StringVar()
        ttk.Label(outer, textvariable=self.v_mute_note, style="Hint.TLabel").grid(row=5, column=0, columnspan=2,
                                                                                  sticky="w", pady=(4, 0))
        self.fill_mute_rules()
        self.root.update_idletasks()
        w.geometry("+%d+%d" % (self.root.winfo_x() + 80, self.root.winfo_y() + 80))
        self.apply_theme()
        w.focus_force()

    def update_mute_preview(self):
        if getattr(self, "mute_win", None) is None or not self.mute_win.winfo_exists():
            return
        self.mute_test_text = self.v_mute_test.get()
        text, note = self.speech_text(self.mute_test_text)
        self.v_mute_spoken.set(note if note else (text if text else tr("(nothing)")))

    def on_mute_actions(self):
        self.save_ui_prefs()
        self.update_mute_preview()

    def fill_mute_rules(self):
        tv = self.mute_tv
        tv.delete(*tv.get_children())
        modes = dict(self.MUTE_MODES)
        self.mute_rows = {}
        for r in self.mute_rules.rules:
            iid = tv.insert("", "end", values=("✓" if r["enabled"] else "", tr(modes[r["mode"]]),
                                               rtts_mute.describe(r), r.get("note", "")))
            self.mute_rows[iid] = r
        n, on = len(self.mute_rules.rules), len(self.mute_rules.active())
        self.v_mute_note.set(tr("%d rules (%d on), saved in %s") % (n, on, self.mute_rules.path))
        self.update_mute_preview()

    def save_mute_rules(self):
        try:
            self.mute_rules.save()
        except OSError as e:
            messagebox.showwarning(APP_TITLE, tr("Couldn't save the muting rules.\n\n%s") % e, parent=self.mute_win)
        self.fill_mute_rules()

    def selected_mute_rules(self):
        return [self.mute_rows[i] for i in self.mute_tv.selection() if i in self.mute_rows]

    def add_mute_rule(self):
        self.mute_rule_dialog(None)

    def edit_mute_rule(self):
        sel = self.selected_mute_rules()
        if sel:
            self.mute_rule_dialog(sel[0])

    def toggle_mute_rules(self):
        sel = self.selected_mute_rules()
        if not sel:
            return
        on = not all(r["enabled"] for r in sel)       # any off -> all on; all on -> all off
        for r in sel:
            self.mute_rules.set_enabled(r, on)
        keys = [rtts_mute.key(r) for r in sel]
        self.save_mute_rules()
        self.mute_tv.selection_set([i for i, r in self.mute_rows.items() if rtts_mute.key(r) in keys])

    def remove_mute_rules(self):
        sel = self.selected_mute_rules()
        if not sel or not messagebox.askyesno(APP_TITLE, tr("Remove %d muting rules?") % len(sel), default="no",
                                              parent=self.mute_win):
            return
        for r in sel:
            self.mute_rules.remove(r)
        self.save_mute_rules()

    def mute_rule_dialog(self, rule):
        """Add (rule None) or edit one muting rule."""
        d = tk.Toplevel(self.mute_win)
        d.title(tr("Edit muting rule") if rule else tr("Add muting rule"))
        d.transient(self.mute_win)
        d.resizable(False, False)
        self.apply_icon(d)
        f = ttk.Frame(d, padding=(12, 10, 12, 10))
        f.grid(row=0, column=0, sticky="nsew")
        r = rule or {"mode": "both", "marker": "", "close": "", "enabled": True, "note": ""}
        v_mode = tk.StringVar(value=r["mode"])
        v_marker = tk.StringVar(value=r["marker"])
        v_close = tk.StringVar(value=r.get("close", ""))
        v_on = tk.BooleanVar(value=bool(r.get("enabled", True)))
        v_note = tk.StringVar(value=r.get("note", ""))
        v_help = tk.StringVar()
        rf = ttk.Frame(f)
        rf.grid(row=0, column=0, columnspan=2, sticky="w")
        for code, label in self.MUTE_MODES:
            ttk.Radiobutton(rf, text=tr(label), value=code, variable=v_mode).pack(side="left", padx=(0, 12))
        ttk.Label(f, textvariable=v_help, style="Hint.TLabel", wraplength=420, justify="left").grid(
            row=1, column=0, columnspan=2, sticky="w", pady=(2, 8))
        l_marker = ttk.Label(f)
        l_marker.grid(row=2, column=0, sticky="w", pady=2)
        e_marker = ttk.Entry(f, textvariable=v_marker, width=24)
        e_marker.grid(row=2, column=1, sticky="w", pady=2)
        ttk.Label(f, text=tr("Closing marker:")).grid(row=3, column=0, sticky="w", pady=2)
        e_close = ttk.Entry(f, textvariable=v_close, width=24)
        e_close.grid(row=3, column=1, sticky="w", pady=2)
        ttk.Checkbutton(f, text=tr("On"), variable=v_on).grid(row=4, column=1, sticky="w", pady=2)
        ttk.Label(f, text=tr("Note (optional):")).grid(row=5, column=0, sticky="w", pady=2)
        ttk.Entry(f, textvariable=v_note, width=40).grid(row=5, column=1, sticky="ew", pady=2)

        def sync(*_a):
            both = v_mode.get() == "both"
            l_marker.configure(text=tr("Opening marker:") if both else tr("Marker:"))
            e_close.configure(state="normal" if both else "disabled")
            v_help.set(tr(self.MUTE_MODE_HELP[v_mode.get()]))
        v_mode.trace_add("write", sync)
        sync()

        def ok():
            new = {"mode": v_mode.get(), "marker": v_marker.get(), "close": v_close.get(),
                   "enabled": bool(v_on.get()), "note": v_note.get()}
            try:
                self.mute_rules.put(new, old=rule)
            except rtts_mute.MuteRuleError as err:
                messagebox.showwarning(APP_TITLE, tr("This rule can't be used: %s.") % tr(str(err)), parent=d)
                return
            d.destroy()
            self.save_mute_rules()
        bf = ttk.Frame(f)
        bf.grid(row=6, column=0, columnspan=2, sticky="e", pady=(8, 0))
        ttk.Button(bf, text=tr("OK"), command=ok, style="Accent.TButton").pack(side="left")
        ttk.Button(bf, text=tr("Cancel"), command=d.destroy).pack(side="left", padx=(6, 0))
        d.bind("<Return>", lambda ev: ok())
        d.bind("<Escape>", lambda ev: d.destroy())
        self.root.update_idletasks()
        d.geometry("+%d+%d" % (self.mute_win.winfo_x() + 40, self.mute_win.winfo_y() + 40))
        e_marker.focus_set()
        d.grab_set()

    def fill_tags(self):
        key = rtts_tags.GROUPS[self.cb_tags.current()][0]
        txt = self.tags_text
        txt.configure(state="normal")
        txt.delete("1.0", "end")
        rows = rtts_tags.guide(key)
        for status in rtts_tags.STATUS_ORDER:
            part = [r for r in rows if r[0] == status]
            if not part:
                continue
            txt.insert("end", tr(rtts_tags.STATUS_NAMES[status]) + "\n", "head")
            if status == "dropped" and len(part) > 8:          # a long list: one wrapped line
                txt.insert("end", "  ")
                for i, (_s, tag, _w) in enumerate(part):
                    txt.insert("end", "[%s]" % tag)                  # (not clickable: nothing to try)
                    txt.insert("end", "  " if i < len(part) - 1 else "\n")
                txt.insert("end", tr("These are left out, never read out loud.") + "\n", "what")
                continue
            for _s, tag, what in part:
                label = tr("any tag") if tag == "any tag" else "[%s]" % tag
                txt.insert("end", "  ")
                txt.insert("end", label, () if tag == "any tag" else ("link",))
                txt.insert("end", "\t" + tr(what) + "\n", "what")
        txt.configure(state="disabled")
        self.v_tags_note.set(tr(rtts_tags.unknown_words_note(key)))
        self.style_tags_text(self.theme)

    def style_tags_text(self, t):
        for txt in (self.tags_text, getattr(self, "tr_help", None), getattr(self, "whats_new_text", None)):
            if txt is None or not txt.winfo_exists():
                continue
            txt.configure(bg=t["field"], fg=t["text"], selectbackground=t["accent_dark"],
                          selectforeground=on_color(t["accent_dark"]), inactiveselectbackground=t["accent_dark"])
            txt.tag_configure("head", foreground=t["text"])
        self.tags_text.tag_configure("link", foreground=readable_on(
            t["field"], t["accent"], "#FFFFFF" if t["dark"] else "#000000"), underline=True)

    def on_tag_click(self, event):
        idx = self.tags_text.index("@%d,%d" % (event.x, event.y))
        rng = self.tags_text.tag_prevrange("link", idx + "+1c")
        if not rng:
            return
        tag = self.tags_text.get(*rng)
        cur = self.v_test.get().strip()
        self.v_test.set(("%s %s" % (tag, cur)).strip() if cur else tag)

    def cancel_speech(self):
        self.gen += 1
        dropped = 0
        try:
            while True:
                job = self.jobs.get_nowait()
                dropped += 1
                job.get("trace", rtts_diag.NULL).finish("dropped")
        except queue.Empty:
            pass
        rtts_diag.event("cancel", dropped=dropped, playing=self._streams > 0)

    def skip_job(self, job, why):
        """RPTTS 0.9.1: a waiting message that isn't spoken after all ("model_changed" or "load_wait"): the reason goes
        to its diagnostics record and, for a few seconds, the status bar."""
        job["skipped"] = why
        rtts_diag.event("skipped", why=why, waited_s=round(time.time() - job.get("sent", time.time()), 1))
        self.post(self.note_skipped, why)

    def note_skipped(self, why):
        text = (tr("a message sent for the previous model was skipped") if why == "model_changed" else
                tr("a message that waited too long for the model was skipped"))
        self.status_note = (text, time.time() + 10, text)
        self.set_status(self.v_status.get())

    def worker_loop(self):
        while not self.closing:
            try:
                job = self.jobs.get(timeout=0.3)
            except queue.Empty:
                continue
            try:
                self.run_job(job)
            except Exception as e:
                log_error(traceback.format_exc())
                self.post(self.set_status, tr("Speech error: %s") % e)

    def run_job(self, job):
        # RTTS Custom: diagnostics (rtts_diag): the message's timeline, written when it is done, whatever happens
        trace = job.get("trace") or rtts_diag.message("job", job.get("text") or "")
        job["trace"] = trace
        trace.mark("dequeued")
        self.last_job_t = time.time()       # RTTS Custom (session 7): Resource Protection watches while RTTS speaks

        def played():                       # (a message whose audio played out after run_job returned)
            finish_trace(trace, job, "cancelled" if job["gen"] != self.gen or self.closing else "ok")
            if self.jobs.empty() and not self.closing:
                self.post(self.refresh_ready_status)

        job["on_played"] = played
        try:
            self._run_job_body(job, trace)
        except Exception as e:
            trace.finish("error", error=error_text(e))
            raise
        finally:
            self.last_job_t = time.time()
            if not job.get("handed_over"):
                finish_trace(trace, job, ("skipped_" + job["skipped"]) if job.get("skipped") else
                             "dropped" if job["gen"] != self.gen else "ok")

    @property
    def speaking(self):
        """A message's audio is still playing out (while the next one may already be made)."""
        prev = getattr(self, "last_playback", None)
        return prev is not None and not prev.done.is_set()

    def wait_playback(self, gen):
        """RTTS Custom: wait until the previous message has finished playing (it plays out in the background while
        the next one is made: rtts_stream._Playback); never open a second output stream over it."""
        prev = getattr(self, "last_playback", None)
        while prev is not None and not prev.done.wait(0.05):
            if self.closing:
                return

    def _run_job_body(self, job, trace):
        if job["gen"] != self.gen:
            return
        while not self.engine_ready.wait(0.3):
            if self.closing or job["gen"] != self.gen:
                return
            if time.time() - job.get("sent", time.time()) > MAX_LOAD_WAIT_S:
                return self.skip_job(job, "load_wait")
        trace.mark("engine_ready")
        engine = self.engine
        if engine is None:
            return
        if job.get("want") is not None and self.loaded_key != job["want"]:
            return self.skip_job(job, "model_changed")
        voice = job["voice"] if job["voice"] in engine.voice_ids else engine.default_voice
        rvc = job.get("rvc")
        # RTTS Custom (session 7): the speaking tone rides on the engine for this message (WorkerEngine sends it as the
        # request's option to a model that takes it; the others ignore it). None = Off: the request is as before.
        engine.tone = job.get("tone")
        engine.speech_lang = None           # (session 8: set by finish_translation for a translated message)
        if trace:
            info = getattr(engine, "info", None) or {}
            trace.set(engine=getattr(engine, "entry", {}).get("id") or engine.__class__.__name__, voice=voice,
                      weights=info.get("weights"), character=(rvc or {}).get("voice"), preset=job.get("preset"),
                      lead_s=LEAD_SILENCE, gpu0=rtts_diag.gpu_brief(), tone=job.get("tone"),
                      pitch=rtts_pitch.clamp(job.get("pitch")))
        if job.get("translate") is not None:  # RTTS Custom: the translation started at Enter (normally ready now)
            voice = self.finish_translation(job, engine, voice, trace)
            if job["gen"] != self.gen or self.closing:
                return
        try:
            # Orpheus with a character voice: convert and play while it is still being made (falls back to the whole
            # message below when streaming is off or can't be used). The PyTorch engines stream plain audio, which
            # goes to the character voice the same way (speak_character_audio).
            speak = rtts_stream.speak_character_audio if getattr(engine, "stream_kind", "") == "audio" else \
                rtts_stream.speak_character
            if rvc and job.get("stream") and getattr(engine, "streams", False):
                trace.set(path="rvc-stream")
                if speak(self, engine, job, voice, rvc, SYNTH_LOCK, LEAD_SILENCE, TAIL_SILENCE, log_error):
                    if self.jobs.empty() and not job.get("handed_over"):    # (else when it has played)
                        self.post(self.refresh_ready_status)
                    return
            # without a character voice, a streaming voice (Orpheus) plays while it is made
            if getattr(engine, "streams", False) and not rvc:
                trace.set(path="stream")
                self.speak_streamed(engine, job, voice)
                if self.jobs.empty():
                    self.post(self.refresh_ready_status)
                return
            trace.set(path="rvc-whole" if rvc else "whole")
            engine.trace = trace                 # (WorkerEngine notes its timings here; others ignore it)
            audio, sr = engine.speak(job["text"], voice, job["speed"])
            trace.mark("tts_done")
        except ValueError as e:
            trace.set(outcome="nothing")
            self.post(self.set_status, tr("Nothing speakable in that message"))
            log_error("create() rejected %r: %s" % (job["text"], e))
            self.post(self.refresh_ready_status)
            return
        if job["gen"] != self.gen:
            return
        if rvc:                                 # TTS voice -> character voice, before volume and playback
            audio, sr = self.convert_character(np.asarray(audio, dtype=np.float32).reshape(-1), sr, rvc, job)
            trace.mark("rvc_done")
            if audio is None or job["gen"] != self.gen:
                return
        # RPTTS 0.9.2: Output pitch, after the character voice and before the volume (nothing at 0 semitones)
        audio = rtts_pitch.run(rtts_filters.after_voice(job, sr), np.asarray(audio, dtype=np.float32).reshape(-1))
        rtts_filters.note(trace, job)
        audio = np.asarray(audio, dtype=np.float32).reshape(-1) * job["volume"]
        np.clip(audio, -1.0, 1.0, out=audio)
        audio = np.concatenate([
            np.zeros(int(sr * LEAD_SILENCE), dtype=np.float32),
            audio,
            np.zeros(int(sr * TAIL_SILENCE), dtype=np.float32),
        ])
        self.wait_playback(job["gen"])
        if job["gen"] != self.gen:
            return
        self.post(self.set_status, tr("Speaking..."))
        trace.mark("play_start")
        trace.set(out_audio_s=round(len(audio) / float(sr), 3))
        self.play(audio, sr, job["devices"], job["gen"], trace)
        trace.mark("play_end")
        if self.jobs.empty():
            self.post(self.refresh_ready_status)

    def play(self, audio, sr, devices, gen, trace=None):
        cancelled = lambda: self.gen != gen or self.closing
        threads = [threading.Thread(target=self.play_one, args=(audio, sr, d, cancelled, trace if i == 0 else None),
                                    daemon=True)
                   for i, d in enumerate(devices)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

    def speak_streamed(self, engine, job, voice):
        """Play a voice that is made while it plays (Orpheus). Sound starts after a short buffer instead of only
        once the whole message is made. The buffer is sized from how fast this PC is making speech right now, so
        playback doesn't catch up with it and stutter; if it does anyway, it gathers audio again (one pause)."""
        gen = job["gen"]
        cancelled = lambda: self.gen != gen or self.closing
        trace = job.get("trace") or rtts_diag.NULL
        self.wait_playback(gen)              # (a character-voice message may still be playing out)
        sr = engine.RATE
        feeds = [queue.Queue() for _ in job["devices"]]
        players = [threading.Thread(target=self.play_feed, args=(q, sr, d, cancelled, "low", trace if i == 0 else None),
                                    daemon=True)
                   for i, (q, d) in enumerate(zip(feeds, job["devices"]))]
        held = [np.zeros(int(sr * LEAD_SILENCE), dtype=np.float32)]   # audio waiting until playback (re)starts
        held_s = made_s = 0.0
        expected_s = rtts_stream.expected_seconds(job["text"])
        started = holding = False
        play_end = 0.0                                                 # when the audio sent so far ends
        # audio held before playback starts: 0.3 s for Orpheus; the PyTorch engines say what they need (measured)
        refill, refills = getattr(engine, "start_buffer", 0.3), 0
        # RTTS Custom: the speed preset's buffer holds here too (it only did with a character voice): Gaming plays
        # steadier next to a game without a character voice as well
        refill = max(refill, rtts_stream.preset_settings(job.get("preset"), self.char_ratio)["buffer_s"])
        pitch = rtts_filters.after_voice(job, sr)    # Output pitch, then the filters (None when both are off: not processed)

        def send(piece):
            nonlocal play_end
            play_end = max(play_end, time.time()) + len(piece) / float(sr)
            for q in feeds:
                q.put(piece)

        decision = {}                                                  # the start buffer's numbers (diagnostics)

        def start():
            nonlocal started, holding, held, held_s
            if not started:
                trace.mark("play_start")
                if trace:
                    trace.set(start_held_s=round(held_s, 3), gpu1=rtts_diag.gpu_brief(), **decision)
                for t in players:
                    t.start()
                started = True
                self.post(self.set_status, tr("Speaking..."))
            for p in held:
                send(p)
            held, held_s, holding = [], 0.0, False

        try:
            with SYNTH_LOCK:
                trace.mark("lock")
                engine.trace = trace             # (WorkerEngine notes its timings here; others ignore it)
                for piece in engine.stream(job["text"], voice, job["speed"], cancelled):
                    piece = np.asarray(piece, dtype=np.float32).reshape(-1)
                    made_s += len(piece) / float(sr)
                    if pitch is not None:            # (keeps ~50 ms of each piece for the next one)
                        piece = pitch.process(piece)
                        if not len(piece):
                            continue
                    piece = np.clip(piece * job["volume"], -1.0, 1.0)
                    if started and not holding and time.time() > play_end + 0.05:
                        refills += 1                                   # ran dry: gather audio again
                        holding, refill = True, rtts_stream.refill_size(refills)
                    if started and not holding:
                        send(piece)
                        continue
                    held.append(piece)
                    held_s += len(piece) / float(sr)
                    # (re)start once the buffer covers what playback would gain on the voice before it is finished
                    live = engine.live_ratio() if hasattr(engine, "live_ratio") else None
                    ratio = max(0.2, 0.97 * live if live is not None else getattr(engine, "ratio", 1.0))
                    need = rtts_stream.start_need(refill, expected_s, made_s, ratio)
                    if not started:
                        decision.update(start_need_s=round(need, 3), ratio=round(ratio, 3),
                                        ratio_src="live" if live is not None else "engine")
                    if held_s >= need:
                        start()
            if cancelled():
                trace.set(outcome="cancelled")
                return
            if pitch is not None:                                      # the pitch shifter's last ~50 ms
                rest = np.clip(pitch.flush() * job["volume"], -1.0, 1.0)
                if started and not holding:
                    send(rest)
                else:
                    held.append(rest)
            start()                                                    # short message: all made before the start
            send(np.zeros(int(sr * TAIL_SILENCE), dtype=np.float32))
        finally:
            trace.set(refills=refills, made_s=round(made_s, 3), engine_ratio=round(getattr(engine, "ratio", 0) or 0, 3))
            rtts_filters.note(trace, job)
            for q in feeds:
                q.put(None)                                            # tells each player there is no more
            if started:
                for t in players:
                    t.join()
            trace.mark("play_end")

    def play_feed(self, feed, sr, device, cancelled, latency=None, trace=None):
        """Play pieces of audio from `feed` on one device until it sends None (or the message is cancelled).
        latency="low" opens the device with a short buffer (about 90 ms instead of 180 ms), for live speech.
        trace (diagnostics, first device only): when the device was ready, its buffer, real underflows."""
        trace = trace or rtts_diag.NULL
        threading.current_thread().rtts_trace = trace or None      # (benchmarks' simulated device reads it)
        with self.audio_lock:
            self._streams += 1
        try:
            trace.mark("dev_open")
            stream, rate, ch = self.open_output(sr, device, latency)
            try:
                stream.start()
                trace.mark("dev_ready")
                if trace:
                    trace.set(dev_latency_s=round(float(getattr(stream, "latency", 0) or 0), 4))
                aborted = False
                while not aborted:
                    try:
                        piece = feed.get(timeout=0.1)
                    except queue.Empty:
                        aborted = cancelled()
                        continue
                    if piece is None:
                        break
                    data = piece if rate == sr else resample_linear(piece, sr, rate)
                    for i in range(0, len(data), CHUNK_FRAMES):
                        if cancelled():
                            aborted = not self.fade_out(stream, data[i:], rate, ch)
                            break
                        chunk = data[i:i + CHUNK_FRAMES]
                        block = np.repeat(chunk[:, None], ch, axis=1) if ch > 1 else chunk[:, None]
                        if stream.write(np.ascontiguousarray(block, dtype=np.float32)):
                            trace.incr("dev_underflows")      # the device ran out of audio before this write
                    else:
                        continue
                    break
                if aborted:
                    stream.abort()
                else:
                    stream.stop()      # lets the last bit finish playing
            finally:
                stream.close()
        except Exception as e:
            log_error("Audio error on device %s:\n%s" % (device, traceback.format_exc()))
            self.post(self.set_status, tr("Audio error: %s") % e)
        finally:
            with self.audio_lock:
                self._streams = max(0, self._streams - 1)

    def open_output(self, sr, device, latency=None):
        """Open an output stream on `device`, trying a few formats; return (stream, sample_rate, channels)."""
        last = None
        extra = [{"latency": latency}, {}] if latency else [{}]
        for options in extra:
            for rate in (sr, 48000):
                for ch in (2, 1):
                    try:
                        return (sd.OutputStream(samplerate=rate, device=device, channels=ch, dtype="float32",
                                                **options), rate, ch)
                    except Exception as e:
                        last = e
        raise last

    resample_linear = staticmethod(resample_linear)          # used by rtts_stream

    def speaking_text(self):
        return tr("Speaking...")

    def open_stream(self, audio, sr, device):
        """Try a few formats; return (stream, audio_for_that_stream, channels)."""
        stream, rate, ch = self.open_output(sr, device)
        return stream, (audio if rate == sr else resample_linear(audio, sr, rate)), ch

    def play_one(self, audio, sr, device, cancelled, trace=None):
        stream = None
        trace = trace or rtts_diag.NULL
        with self.audio_lock:
            self._streams += 1
        try:
            trace.mark("dev_open")
            stream, data, ch = self.open_stream(audio, sr, device)
            try:
                stream.start()
                trace.mark("dev_ready")
                if trace:
                    trace.set(dev_latency_s=round(float(getattr(stream, "latency", 0) or 0), 4))
                aborted = False
                for i in range(0, len(data), CHUNK_FRAMES):
                    if cancelled():
                        aborted = not self.fade_out(stream, data[i:], getattr(stream, "samplerate", sr) or sr, ch)
                        break
                    chunk = data[i:i + CHUNK_FRAMES]
                    block = np.repeat(chunk[:, None], ch, axis=1) if ch > 1 else chunk[:, None]
                    stream.write(np.ascontiguousarray(block, dtype=np.float32))
                if aborted:
                    stream.abort()
                else:
                    stream.stop()      # lets the last bit finish playing
            finally:
                stream.close()
        except Exception as e:
            log_error("Audio error on device %s:\n%s" % (device, traceback.format_exc()))
            self.post(self.set_status, tr("Audio error: %s") % e)
        finally:
            with self.audio_lock:
                self._streams = max(0, self._streams - 1)

    def fade_out(self, stream, rest, rate, ch):
        """RTTS Custom: a message stopped part-way (Stop, the Test button, or a new message that interrupts) ends
        with a short fade instead of a cut: the next CANCEL_FADE_S of its audio, faded to silence, then the device
        plays out what it holds (about 0.1-0.2 s) instead of dropping it mid-sound, which clicked. Returns False
        when the stream should be dropped at once instead (RTTS is closing)."""
        if self.closing:
            return False
        n = min(len(rest), max(1, int(rate * CANCEL_FADE_S)))
        tail = np.asarray(rest[:n], dtype=np.float32) * (0.5 + 0.5 * np.cos(np.linspace(0.0, np.pi, n,
                                                                                       dtype=np.float32)))
        block = np.repeat(tail[:, None], ch, axis=1) if ch > 1 else tail[:, None]
        stream.write(np.ascontiguousarray(block, dtype=np.float32))
        return True

    # ---------------- start / stop ----------------
    @property
    def running(self):
        """True while chat is being captured and spoken (Start), False when stopped."""
        return self.__dict__.get("_running", False)

    @running.setter
    def running(self, on):
        # Every change shows on the buttons, whichever way it came: the buttons, the Start / Stop keys (posted to
        # the Tk thread), Resource Protection's pause, a Start refused by a bad chat key.
        self.__dict__["_running"] = bool(on)
        if threading.current_thread() is threading.main_thread():
            self.show_run_state()
        else:
            self.post(self.show_run_state)

    def show_run_state(self):
        """Fill Start (accent) while chat is captured, Stop (muted red) while it isn't. Styles, so the theme's own
        colours follow theme changes by themselves (style_theme defines Stop.TButton)."""
        start, stop = getattr(self, "btn_start", None), getattr(self, "btn_stop", None)
        if start is None or stop is None:
            return
        s_start, s_stop = run_styles(self.running)
        start.configure(style=s_start)
        stop.configure(style=s_stop)

    def start_app(self):
        if not self.apply_chat_key():
            return
        self.running = True
        self.report_voice()
        if self.engine is None and not self.engine_ready.is_set():
            self.set_status(tr("Running - voice engine is still loading, messages will be spoken once it's ready"))
        else:
            self.set_status(self.ready_text())

    def report_voice(self):
        """With voice stats on, send the model and voice once per launch for each voice that is started."""
        if not self.v_stats.get():
            return
        pick = (self.current_entry()["id"], self.voice_id())
        if pick in self.stats_sent:
            return
        self.stats_sent.add(pick)
        threading.Thread(target=send_voice_stat, args=pick, daemon=True).start()

    def stop_app(self):
        self.running = False
        self.cancel_capture()
        self.cancel_speech()
        self.set_status(self.ready_text() if self.engine_ready.is_set() else tr("Stopped"))

    # ---------------- chat capture (runs on the keyboard listener thread) ----------------
    def on_key_press(self, key, *_):
        try:
            self._handle_key(key)
        except Exception:
            log_error(traceback.format_exc())

    def _handle_key(self, key):
        # Settings > Keybinds is waiting for a new Start / Stop key: this press is it, and does nothing else.
        which = self.binding
        if which is not None:
            self.binding = None
            self.post(self.on_bind_key, which, key)
            return
        # Global start/stop hotkeys (work any time, keys still reach other programs).
        snap = self.snap
        if key == snap["start"]:
            self.post(self.start_app)
            return
        if key == snap["stop"]:
            self.post(self.stop_app)
            return
        if snap.get("translate") is not None and key == snap["translate"]:
            self.post(self.toggle_translation_key)
            return
        if not self.running:
            return
        if getattr(self, "tutorial_on", False) and not roblox_active():
            # session 31: the tutorial's arrows / Esc (in RPTTS's windows) never start, move or end a chat capture
            return

        with self.cap_lock:
            if self.cap_active:
                self._capture_key(key)
                return
            if self.snap["only"] and not roblox_active():
                return
            if self._is_chat_key(key):
                held = self.cap_held
                self.cap_active = True
                self.cap_held = False
                self.cap_sel = False
                # If Roblox types the "/" into the box when it opens, mirror that so slash commands
                # (/e dance, /mute ...) are recognised and not spoken.
                kind, val = self.snap["keyspec"]
                typed_slash = self.snap["slash"] and kind == "char" and val == "/"
                if held:        # RPTTS 0.9.2 phase 3: carry on with the draft on hold, the cursor at its end
                    self.cap_pos = len(self.cap_buf)
                    if typed_slash:
                        self._insert("/")
                else:
                    self.cap_buf = ["/"] if typed_slash else []
                    self.cap_pos = len(self.cap_buf)
                self.cap_started = self.cap_last = time.time()
                self.post(self.set_status, tr("Listening to your chat message (carrying on with your draft)...")
                          if held else tr("Listening to your chat message..."))
                self.post(self.keep_warm, "open")
            elif self.cap_held and key == keyboard.Key.enter:
                # Enter with the draft on hold: the chat box was most likely clicked and the message sent from there,
                # so the draft no longer matches the box. Dropping it never speaks a stale or wrong message.
                self._end_capture_locked(None, tr("Chat draft dropped (Enter was pressed while it was on hold)"))

    def _is_chat_key(self, key):
        kind, val = self.snap["keyspec"]
        if kind == "key":
            return key == val
        ch = getattr(key, "char", None)
        if ch and not getattr(key, "is_dead", False) and ch.lower() == val.lower():
            return True
        # With a non-Latin keyboard (Russian, Arabic, Hindi ...) the chat key's spot types another character: the
        # "/" key types "." on a Russian keyboard. Roblox still opens chat with that key, so match where it is.
        # Latin layouts (German, French ...) keep matching the character only, as before.
        scan = self.snap.get("chat_scan")
        return bool(scan) and self.non_latin_layout and getattr(key, "_scan", None) == scan

    def _capture_key(self, key):
        # caller holds cap_lock
        if self.snap["only"] and not roblox_active():
            self._hold_capture_locked()     # RPTTS 0.9.2 phase 3: kept for the chat key (was: dropped)
            return
        self.cap_last = time.time()
        K = keyboard.Key
        if key == K.enter:
            self._end_capture_locked(self._finish_text())
            return
        if key == K.esc:
            self._end_capture_locked(None)
            return

        ctrl = ctrl_only_down()
        shift = shift_down()

        # Keys that move the cursor somewhere we can't follow (or select text): give up on this
        # message rather than speak something different from what ends up in the chat box.
        if key in (K.up, K.down, K.page_up, K.page_down) or (
                shift and key in (K.left, K.right, K.home, K.end)):
            self._end_capture_locked(None, tr("Message cancelled (cursor/selection keys aren't supported)"))
            return

        if key == K.left:
            self._move_cursor(self._word_start(self.cap_pos) if ctrl else self.cap_pos - 1, -1)
            return
        if key == K.right:
            self._move_cursor(self._word_end(self.cap_pos) if ctrl else self.cap_pos + 1, 1)
            return
        if key == K.home:
            self._move_cursor(0, -1)
            return
        if key == K.end:
            self._move_cursor(len(self.cap_buf), 1)
            return
        if key == K.backspace:
            if self._clear_selection():
                return
            start = self._word_start(self.cap_pos) if ctrl else max(0, self.cap_pos - 1)
            del self.cap_buf[start:self.cap_pos]
            self.cap_pos = start
            return
        if key == K.delete:
            if self._clear_selection():
                return
            end = self._word_end(self.cap_pos) if ctrl else min(len(self.cap_buf), self.cap_pos + 1)
            del self.cap_buf[self.cap_pos:end]
            return
        if key == K.space:
            self._insert(" ")
            return

        vk = getattr(key, "vk", None)
        if ctrl:
            if vk == 0x41:        # Ctrl+A
                self.cap_sel = bool(self.cap_buf)
            elif vk == 0x56:      # Ctrl+V
                text = " ".join(clipboard_text().split())    # one line, tabs/newlines -> spaces
                text = "".join(c for c in text if c.isprintable())
                if text:
                    self._clear_selection()
                    self._insert(text)
            elif vk == 0x58:      # Ctrl+X cuts the selection (if any)
                self._clear_selection()
            return                # every other Ctrl shortcut: no text

        ch = getattr(key, "char", None)
        if not ch or getattr(key, "is_dead", False) or not ch.isprintable():
            return
        if len(ch) == 1 and ch.isalpha() and caps_lock_on():
            ch = ch.swapcase()   # pynput's layout table ignores Caps Lock
        self._clear_selection()
        self._insert(ch)

    # ---- tiny text-box model (all callers hold cap_lock) ----
    def _insert(self, text):
        room = MAX_CHAT_CHARS - len(self.cap_buf)
        text = text[:max(0, room)]
        if text:
            self.cap_buf[self.cap_pos:self.cap_pos] = list(text)
            self.cap_pos += len(text)

    def _clear_selection(self):
        """If everything is selected (Ctrl+A), delete it. Returns True if something was selected."""
        if not self.cap_sel:
            return False
        self.cap_sel = False
        self.cap_buf = []
        self.cap_pos = 0
        return True

    def _move_cursor(self, pos, direction):
        """Move the cursor. direction is -1 (left/home) or +1 (right/end)."""
        sel = self.cap_sel
        self.cap_sel = False
        if sel:                             # collapsing a selection jumps to its start or end
            pos = 0 if direction < 0 else len(self.cap_buf)
        self.cap_pos = max(0, min(len(self.cap_buf), pos))

    def _word_start(self, pos):
        i = pos
        while i > 0 and self.cap_buf[i - 1] == " ":
            i -= 1
        while i > 0 and self.cap_buf[i - 1] != " ":
            i -= 1
        return i

    def _word_end(self, pos):
        n, i = len(self.cap_buf), pos
        while i < n and self.cap_buf[i] == " ":
            i += 1
        while i < n and self.cap_buf[i] != " ":
            i += 1
        return i

    def _finish_text(self):
        return "".join(self.cap_buf).strip()

    def _hold_capture_locked(self):
        """RPTTS 0.9.2 phase 3: the chat box lost the keyboard (a click, another window): keep the draft until the chat
        key carries on with it (Enter then speaks it once). Nothing typed yet = nothing to keep."""
        draft = "".join(self.cap_buf).strip()
        if not draft or draft == "/":
            self._end_capture_locked(None)
            return
        self.cap_active = False
        self.cap_held = True
        self.cap_sel = False                # (a selection doesn't survive the box losing the keyboard)
        self.cap_last = time.time()
        self.post(self.set_status, tr("Chat message on hold - press the chat key to carry on typing it"))

    def hold_capture(self):
        with self.cap_lock:
            if self.cap_active:
                self._hold_capture_locked()

    def _end_capture_locked(self, text, note=None):
        self.cap_active = False
        self.cap_held = False
        self.cap_buf = []
        self.cap_pos = 0
        self.cap_sel = False
        self.post(self.refresh_ready_status)
        if note:
            self.post(self.set_status, note)
        if text and not text.startswith("/"):
            self.post(self.say, text)
            self.post(self.add_recent, text)

    def cancel_capture(self):
        with self.cap_lock:
            if self.cap_active or self.cap_held:
                self._end_capture_locked(None)

    def on_mouse_click(self, x, y, button, pressed):
        if pressed and self.cap_active:
            self.hold_capture()             # RPTTS 0.9.2 phase 3: a click puts the draft on hold (was: dropped it)

    def _tick_capture(self, now):
        """The 250 ms check of chat capture; True while a message is being typed (keeps the engine warm)."""
        with self.cap_lock:
            if self.cap_active:
                if now - self.cap_last > CAPTURE_TIMEOUT:
                    self._end_capture_locked(None)
                elif self.snap["only"] and not roblox_active():
                    self._hold_capture_locked()
                else:
                    return True
            elif self.cap_held and now - self.cap_last > DRAFT_KEEP_S:
                self._end_capture_locked(None)
        return False

    def watch_window(self):
        """RTTS Custom: if this (the window's) thread stops answering for UI_STALL_DUMP_S seconds, Python's
        faulthandler writes every thread's stack to ui-stall.log: what the window was waiting for. Re-armed on every
        tick, so it only ever fires during a real freeze. Costs nothing measurable."""
        now = time.time()
        last, self.tick_at = getattr(self, "tick_at", None), now
        if last is not None and now - last > UI_STALL_DUMP_S:
            log_error("The window didn't answer for %.0f s (the stack of every thread then is in %s)"
                      % (now - last, DATA_DIR / "ui-stall.log"))
        try:
            import faulthandler
            if getattr(self, "stall_log", None) is None:
                DATA_DIR.mkdir(parents=True, exist_ok=True)
                self.stall_log = open(DATA_DIR / "ui-stall.log", "a", encoding="utf-8")
            faulthandler.dump_traceback_later(UI_STALL_DUMP_S, repeat=False, file=self.stall_log)
        except Exception:
            self.stall_log = False             # (not available: skip it from now on)

    def tick(self):
        if self.closing:
            return
        if getattr(self, "stall_log", None) is not False:
            self.watch_window()
        try:
            typing = self._tick_capture(time.time())
            if typing:
                self.keep_warm("typing")
            self.follow_keyboard_layout()
        except Exception:
            log_error(traceback.format_exc())
        self.root.after(250, self.tick)

    def follow_keyboard_layout(self):
        """Keep the key listener's letters in step with the keyboard layout of the window in front.

        pynput works out which letter a key types from a table it builds for one layout: the layout of the
        thread that builds it, never the window in front. Without this, Russian / Arabic / Hindi typing would be
        read as English letters. The table is rebuilt here, on the Tk thread (building it must not happen inside
        the keyboard hook), for the layout of the window in front."""
        if not IS_WIN:
            return
        hwnd = _user32.GetForegroundWindow()
        if not hwnd:
            return
        pid = wintypes.DWORD()
        thread = _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        layout = _user32.GetKeyboardLayout(thread)
        if not layout or layout == self.last_layout:
            return
        self.last_layout = layout
        self.non_latin_layout = (layout & 0x3FF) in NON_LATIN_LANGUAGE_IDS     # low word = the language id
        translator = getattr(self.kb_listener, "_translator", None)
        if translator is None or not hasattr(translator, "_thread_input"):
            return

        @contextlib.contextmanager
        def front_thread():                        # pynput asks this for the thread whose layout to use
            h = _user32.GetForegroundWindow()
            yield _user32.GetWindowThreadProcessId(h, ctypes.byref(wintypes.DWORD())) if h else thread

        translator._thread_input = front_thread
        translator.update_layout()                 # a few ms: ~2000 ToUnicodeEx calls

    # ---------------- recent messages ----------------
    def add_recent(self, text):
        self.recent.insert(0, [time.strftime("%H:%M:%S"), text, None])   # [time, text, translation or None]
        del self.recent[8:]
        self.render_recent()

    def render_recent(self):
        lines = []
        for when, text, translated in self.recent:
            lines.append("%s  %s" % (when, text))
            if translated:
                lines.append("          \u2192 %s" % translated)          # what was spoken (RTTS Custom)
        self.txt_log.configure(state="normal")
        self.txt_log.delete("1.0", "end")
        self.txt_log.insert("1.0", "\n".join(lines))
        self.txt_log.configure(state="disabled")

    # ---------------- updates ----------------
    def test_build_update_text(self):
        """What a test build kept off the public update channel says instead of checking (Settings, Check for
        updates)."""
        return tr("RPTTS %s is a test build: it doesn't check for updates or install them, and the public RPTTS "
                  "updates never replace it by themselves. When the test ends, install the public release from "
                  "github.com/%s/releases over it: your voices and settings are kept.") % (RPTTS_VERSION, RPTTS_REPO)

    def start_update_check(self, manual=False):
        """Ask GitHub for the latest release on a background thread. manual=True also reports "up to date" and errors.
        RPTTS asks its own repo (RPTTS_REPO): only the version is compared, nothing about this PC is sent.
        A test build kept off the public channel (UPDATES_ENABLED False) asks nothing: it explains how to move on."""
        if self.closing or self.update_busy or self.update_checking:
            return
        if not UPDATES_ENABLED:
            if manual:
                parent = self.settings_win if self.settings_win is not None else self.root
                messagebox.showinfo(tr("%s update") % APP_TITLE, self.test_build_update_text(), parent=parent)
            return
        self.update_checking = True
        if not manual:
            shutil.rmtree(UPDATE_DIR, ignore_errors=True)     # the installer from the last update is done by now

        def work():
            try:
                rel, err = fetch_latest_release(), None
            except Exception as e:
                rel, err = None, e
            self.post(self.on_update_result, rel, err, manual)

        threading.Thread(target=work, daemon=True).start()

    def on_update_result(self, rel, err, manual):
        self.update_checking = False
        if self.closing or self.update_busy:
            return
        parent = self.settings_win if manual and self.settings_win is not None else self.root
        if err is not None:
            if manual:
                messagebox.showwarning(APP_TITLE, tr("Couldn't check for updates.\n\n%s") % err, parent=parent)
            return
        if rel is None or version_key(rel["version"]) <= version_key(RPTTS_RELEASE if CUSTOM_BUILD else CURRENT_VERSION):
            if manual:
                messagebox.showinfo(APP_TITLE, branded("You have the latest version (RTTS %s).") % CURRENT_VERSION,
                                    parent=parent)
            return
        if self.v_auto.get() and not manual and FROZEN and rel["asset"]:
            self.install_update(rel)
            return
        text = branded("RTTS %s is out. You have %s.\n\nDo you want to update now?\n\n"
                       "Yes (recommended): updates keep RTTS stable and fix bugs. RTTS closes, updates, "
                       "and opens again, and your voices and settings are kept.\n\n"
                       "No: keep using this version. RTTS asks again next time it starts.") % (
            rel["version"], CURRENT_VERSION)
        if CUSTOM_BUILD:
            text += "\n\n" + tr("The installer comes from the RPTTS releases on GitHub (%s), and its size and "
                                "checksum are checked before it runs.") % ("github.com/" + RPTTS_REPO)
        if messagebox.askyesno(tr("%s update") % APP_TITLE, text, icon="question", parent=parent):
            self.install_update(rel)

    def install_update(self, rel):
        """Download the new installer with a progress window, then run it and close RTTS (it reopens after).
        RPTTS: RPTTS-Setup-<version>.exe from RPTTS_REPO's release; download_file checks its size and the SHA-256
        GitHub lists for it, and RPTTS.iss handles /SILENT /RELAUNCH=1."""
        if not UPDATES_ENABLED:
            return                            # a test build never installs a release by itself
        if not (FROZEN and rel["asset"]):
            webbrowser.open(rel["url"])       # running from source, or the release has no installer: show the page
            return
        self.update_busy = True
        name, url, size, sha = rel["asset"]
        win = tk.Toplevel(self.root)
        win.title(tr("Updating %s") % APP_TITLE)
        win.resizable(False, False)
        win.transient(self.root)
        win.configure(bg=self.theme["face"])
        self.apply_icon(win)
        f = ttk.Frame(win, padding=(14, 12))
        f.grid(row=0, column=0)
        set_titlebar_dark(win, self.theme["dark"])
        v_text = tk.StringVar(value=branded("Downloading RTTS %s ...") % rel["version"])
        ttk.Label(f, textvariable=v_text, width=46).grid(row=0, column=0, sticky="w")
        pb = ttk.Progressbar(f, length=320, maximum=100)
        pb.grid(row=1, column=0, sticky="ew", pady=(8, 8))
        cancelled = [False]

        def cancel():
            cancelled[0] = True

        ttk.Button(f, text=tr("Cancel"), command=cancel).grid(row=2, column=0, sticky="e")
        win.protocol("WM_DELETE_WINDOW", cancel)
        self.root.update_idletasks()
        win.geometry("+%d+%d" % (self.root.winfo_x() + 40, self.root.winfo_y() + 60))
        shown = [-1]

        def show(pct):
            pb["value"] = pct
            v_text.set(branded("Downloading RTTS %s: %d%%") % (rel["version"], pct))

        def progress(done, total):
            if cancelled[0] or self.closing:
                raise DownloadCancelled()
            pct = int(done * 100 // total) if total else 0
            if pct != shown[0]:
                shown[0] = pct
                self.post(show, pct)

        def finish(path, err):
            self.update_busy = False
            try:
                win.destroy()
            except Exception:
                pass
            if path is None:
                if err is not None and messagebox.askyesno(
                        APP_TITLE, tr("Couldn't download the update.\n\n%s\n\nOpen the download page on GitHub instead?")
                        % err, icon="warning"):
                    webbrowser.open(rel["url"])
                return
            try:
                # /RELAUNCH=1 makes the installer open RTTS again when it's done (see RPTTS.iss)
                subprocess.Popen([str(path), "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/RELAUNCH=1"],
                                 creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP,
                                 close_fds=True)
            except Exception as e:
                log_error(traceback.format_exc())
                messagebox.showerror(APP_TITLE, tr("Couldn't start the update.\n\n%s") % e)
                return
            self.on_close()

        def work():
            path = UPDATE_DIR / name
            try:
                UPDATE_DIR.mkdir(parents=True, exist_ok=True)
                download_file(url, path, size, sha, progress)
            except DownloadCancelled:
                self.post(finish, None, None)
                return
            except Exception as e:
                log_error(traceback.format_exc())
                self.post(finish, None, e)
                return
            self.post(finish, path, None)

        threading.Thread(target=work, daemon=True).start()

    # ---------------- shutdown ----------------
    def on_close(self):
        self.closing = True
        if self.tutorial is not None:               # session 31
            try:
                self.tutorial.exit()
            except Exception:
                pass
        try:
            import faulthandler
            faulthandler.cancel_dump_traceback_later()     # closing may take a few seconds: not a freeze
        except Exception:
            pass
        self.cancel_speech()
        rtts_diag.stop("RTTS closed")
        g, self.guard = self.guard, None           # RTTS Custom (session 7): Resource Protection's watch
        if g is not None:
            self.close_guard_notice()
            threading.Thread(target=g.stop, daemon=True).start()
        for lst in (self.kb_listener, self.ms_listener):
            try:
                lst.stop()
            except Exception:
                pass
        if self.engine is not None:
            try:
                self.engine.close()            # e.g. stops Orpheus's llama-server right away
            except Exception:
                pass
        try:
            self.character.close()             # ends the RVC worker (and frees its graphics card memory)
        except Exception:
            pass
        try:
            self.translator.close()            # ends the translation worker
        except Exception:
            pass
        self.root.destroy()


def saved_ui_language():
    """RTTS's text language: the one picked in Settings, else Windows' own language if RTTS has it, else English."""
    code = ""
    try:
        with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
            code = str(json.load(f).get("ui_language") or "")
    except Exception:
        pass
    known = {c for c, _name in UI_LANGUAGES}
    return code if code in known else windows_ui_language()


def rptts_import_offered():
    import rptts_import
    return rptts_import.offered(DATA_DIR)


def offer_public_import(root):
    """Session 41, a side-by-side edition's first start (before the main window): offer once to copy the public
    RPTTS's settings, character profiles and dictionaries, and to share its imported character voices and downloaded
    models (hard links, rptts_import.py). Asked only when there is something to take; the public RPTTS is only read."""
    import rptts_import
    if SETTINGS_FILE.exists():                 # started before (e.g. set up from the command line): never ask
        rptts_import.mark_offered(DATA_DIR, "settings already there")
        return
    pub_dir = rptts_import.public_install_dir(APP_DIR)
    data_names = rptts_import.data_present(PUBLIC_DATA_DIR) if PUBLIC_DATA_DIR.is_dir() else []
    models = rptts_import.models_present(pub_dir / "models") if pub_dir else (0, 0)
    if not data_names and not models[0]:
        rptts_import.mark_offered(DATA_DIR, "nothing to import")
        return
    same = bool(pub_dir) and rptts_import.same_volume(pub_dir / "models", MODEL_DIR)
    root.withdraw()
    try:
        choice = rptts_import.ask(root, APP_TITLE, EDITION["name"], data_names, models, same, tr)
    finally:
        root.deiconify()
    if choice is None:
        rptts_import.mark_offered(DATA_DIR, "start fresh")
        return
    want_data, want_models = choice
    notes = []
    if want_data and data_names:
        notes.append("data: " + ", ".join(rptts_import.copy_data(PUBLIC_DATA_DIR, DATA_DIR)))
    if want_models and pub_dir:
        root.config(cursor="watch")
        try:
            r = rptts_import.share_models(pub_dir / "models", MODEL_DIR)
        finally:
            root.config(cursor="")
        notes.append("models: " + json.dumps(r))
    rptts_import.mark_offered(DATA_DIR, "\n".join(notes) or "nothing chosen")


def self_test(report_path):
    """--self-test <report.json>: check this build without opening a window. Speaks nothing out loud.

    Makes speech with eSpeak and Kokoro, converts it with the saved (or first) character voice, and opens the
    output device with a moment of silence. Never downloads. Returns 0 if every step worked."""
    report = {"frozen": FROZEN, "version": CURRENT_VERSION, "updates": UPDATES_ENABLED, "app_dir": str(APP_DIR),
              "ok": False, "steps": {}}
    character = CharacterVoice(APP_DIR, MODEL_DIR, DATA_DIR, job_fn=end_with_rtts)

    def step(name, fn):
        t = time.perf_counter()
        try:
            report["steps"][name] = {"ok": True, "result": fn(), "seconds": round(time.perf_counter() - t, 2)}
        except Exception:
            report["steps"][name] = {"ok": False, "error": traceback.format_exc()}

    made = {}

    def espeak():
        audio, sr = ESpeakEngine().speak("Testing.", "en-us", 1.0)
        return "%.2f s at %d Hz" % (len(audio) / sr, sr)

    def kokoro():
        entry = CATALOG_BY_ID[DEFAULT_MODEL]
        if not files_ready(entry_files(entry, DEFAULT_VOICE)):
            raise RuntimeError("the Kokoro files aren't in %s" % MODEL_DIR)
        engine = build_engine(entry, DEFAULT_VOICE, lambda t: None, lambda p: None, lambda: False)
        made["audio"], made["sr"] = engine.speak("This is the character voice test.", DEFAULT_VOICE, 1.0)
        return "%.2f s at %d Hz" % (len(made["audio"]) / made["sr"], made["sr"])

    def rvc():
        problem = character.setup_problem()
        if problem:
            raise RuntimeError(problem)
        voices = character.library.voices()
        if not voices:
            raise RuntimeError("no character voice has been imported")
        try:
            with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
                saved = json.load(f).get("rvc_voice")
        except Exception:
            saved = None
        voice = next((v for v in voices if v["id"] == saved), voices[0])
        info = character.activate(voice["id"])
        audio, sr = character.convert(made["audio"], made["sr"], voice["id"], index_rate=0.75)
        if not len(audio) or not float(np.max(np.abs(audio))) > 0.01:
            raise RuntimeError("the converted audio is silent")
        made["voice"], made["device"] = voice, info["device_text"]
        return "%s: %.2f s at %d Hz, converted in %.2f s on %s" % (
            voice["name"], len(audio) / sr, sr, character.last_times["total"], info["device_text"])

    def rvc_streaming():
        voice = made["voice"]
        if "CPU" in made["device"]:
            return "skipped: streaming needs an NVIDIA graphics card"
        character.snac_path = MODEL_DIR / SNAC_DECODER.name
        if not character.snac_path.is_file():
            return "skipped: Orpheus's sound decoder isn't downloaded"
        character.activate(voice["id"], stream=rtts_stream.worker_stream_config())
        if not character.stream_ready:
            raise RuntimeError("streaming didn't start: %s" % character.stream_error)
        speech = resample_linear(np.asarray(made["audio"], np.float32), made["sr"], 24000)
        session = character.begin_stream(voice["id"], index_rate=0.75, source="audio")
        try:
            pieces = [session.push(speech[i:i + 2048])[0] for i in range(0, len(speech), 2048)]
            last, _consumed, reply = session.finish()
        finally:
            session.close()
        audio = np.concatenate(pieces + [last])
        if not len(audio) or not float(np.max(np.abs(audio))) > 0.01:
            raise RuntimeError("the streamed audio is silent")
        return "%.2f s at %d Hz in %d chunks" % (len(audio) / session.sr, session.sr, reply["stats"]["chunks"])

    def output():
        outs, default = list_outputs()
        names = [n for _, n in outs]
        i = find_index(names, "CABLE Input")
        device = outs[i][0] if i >= 0 else default
        with sd.OutputStream(samplerate=48000, device=device, channels=2, dtype="float32") as stream:
            stream.write(np.zeros((4800, 2), dtype=np.float32))
        return "opened %s" % dict(outs).get(device, device)

    def pytorch_voices():
        """Each PyTorch voice engine whose environment is installed: its worker starts (no model is loaded)."""
        got = {}
        # Translation shares the pipe protocol but uses its own CPU worker, tested separately below.
        for engine in sorted({e["engine"] for e in CATALOG if e["kind"] == "worker"}):
            w = rtts_tts.TTSWorker(APP_DIR, engine, DATA_DIR / "tts-worker.log", job_fn=end_with_rtts)
            problem = w.setup_problem()
            if problem:
                got[engine] = "not installed"
                continue
            try:
                info = w.start()
                got[engine] = "worker starts (Python %s, PyTorch %s)" % (info.get("python"), info.get("torch"))
            finally:
                w.stop()
        return got

    def polish():
        if not rtts_translate.installed(MODEL_DIR, "opus-mt-en-pl"):
            return "optional Polish model not installed"
        translator = rtts_translate.Translator(APP_DIR, MODEL_DIR, DATA_DIR / "translate-worker.log",
                                               job_fn=end_with_rtts)
        try:
            translator.configure(True, "pl")
            pending = translator.submit("Good morning.", "pl", [], 0)
            if not pending.wait(30) or pending.error or not pending.result or pending.result == pending.text:
                raise RuntimeError(pending.error or "Polish translation failed")
            return pending.result
        finally:
            translator.close()

    step("polish", polish)
    step("espeak", espeak)
    step("kokoro", kokoro)
    step("character_voice", rvc)
    step("character_voice_streaming", rvc_streaming)
    step("pytorch_voices", pytorch_voices)
    step("audio_output", output)
    character.close()
    report["ok"] = all(s["ok"] for s in report["steps"].values())
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    return 0 if report["ok"] else 1


def main():
    global UI_FAMILY, FONT_SIZE
    if IS_WIN:
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    ui_lang = saved_ui_language()
    set_ui_language(ui_lang)
    load_bundled_fonts()
    root = tk.Tk()
    if SIDE_BY_SIDE and not rptts_import_offered():
        try:
            offer_public_import(root)
        except Exception:
            log_error(traceback.format_exc())
        import_original_settings()          # nothing copied: the regular RTTS's settings, as on any first start
        ui_lang = saved_ui_language()
        set_ui_language(ui_lang)
    try:
        families = set(tkfont.families(root))
        if ui_lang in UI_FONTS:
            # Keep the language-specific Windows fonts for these scripts.
            family, size = UI_FONTS[ui_lang]
            if family in families:
                UI_FAMILY, FONT_SIZE = family, size
        if UI_FAMILY not in families:
            UI_FAMILY = "Consolas"      # the bundled font is missing; Consolas comes with Windows
    except Exception:
        log_error(traceback.format_exc())
    try:
        app = App(root)
        if sys.argv[1:2] == ["--components"]:
            component = sys.argv[2] if len(sys.argv) > 2 else None
            if component in ("rvc", "languages") and (
                    app.rvc_problem if component == "rvc" else KokoroReaders.missing() == "environment"):
                root.after_idle(lambda: app.run_engine_setup(component, None))
            else:
                root.after_idle(app.open_engine_overview)
    except Exception:
        log_error(traceback.format_exc())
        messagebox.showerror(APP_TITLE, tr("The app hit an error while starting.\n\nDetails are in:\n%s") % ERROR_LOG)
        raise SystemExit(1)
    root.mainloop()


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "--self-test":
        sys.exit(self_test(sys.argv[2]))
    if sys.argv[1:2] == ["--amd-check"]:        # session 39: the AMD testers' check (rptts_amdcheck.py)
        import rptts_amdcheck
        sys.exit(rptts_amdcheck.run(sys.modules[__name__], sys.argv[2] if len(sys.argv) > 2 else None))
    main()
