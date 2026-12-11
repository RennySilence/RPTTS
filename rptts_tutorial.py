"""RPTTS's interactive tutorial (session 31).

A step card beside RPTTS's own windows, and an accent ring around the control each step explains. Steps move with
the card's arrows or the keyboard's Left / Right arrows (Esc exits). Moving between steps only selects tabs and opens
RPTTS's existing windows (Settings, Info & guides, Dictionary, Speech muting): it never changes or saves a setting,
never presses a button and never starts a download.

Rules (measured / required):
- Keys: a bind tag put first on every RPTTS widget while the tutorial runs, so Left / Right / Esc never reach a slider,
  a list or the Info window's Esc; text fields keep their own Left / Right (a cursor), menus keep their keys, and a
  key being bound in Settings > Keybinds is left alone. RPTTS's global key listener ignores keys while the tutorial
  runs and Roblox isn't the front window (App._handle_key), so they never start, move or end a chat capture; Start /
  Stop / Translate keys keep working.
- The ring is four borderless windows owned (Windows' owner, `set_owner`) by the window they point into, so they stay
  just above it and behind a game that covers it; the card is owned by RPTTS's main window. Nothing here uses Tk's
  -topmost (it activates a window). Both are moved / raised only while an RPTTS window has the keyboard.
- The offer: once per TUTORIAL_VERSION (raise it when tutorials are added or revised), recorded in its own marker
  file in the data folder, never in settings.json.
- Session 41, test-build editions (AMD Experimental): the tour starts with the edition's introduction
  (`build_steps(edition)`, topic -1), and the edition's tour is offered on its own (EDITION_TUTORIAL_VERSION, marker
  EDITION_MARKER holding "<edition id> <version>"), whatever the regular marker says. The public build never sees it.
"""

import ctypes
import os
import tkinter as tk
from tkinter import ttk

TUTORIAL_VERSION = 3        # 2 (session 32): + Settings > Models and Languages, downloads ask first
                            # 3 (session 34): + voice engines (install / uninstall in Models and Languages)
MARKER_NAME = "tutorial_offered.txt"
EDITION_TUTORIAL_VERSION = 1   # session 41: the AMD Experimental introduction (raise it when it is revised)
EDITION_MARKER = "edition_tutorial_offered.txt"
NO_OFFER_ENV = "RPTTS_NO_TUTORIAL_OFFER"     # tests: never offer
TAG = "RPTTSTutorial"
TICK_MS = 150

TOPICS = ("Audio setup", "Start, Stop and chat capture", "Speaking language", "Voice engines", "Voice options",
          "Translation", "Dictionary libraries", "RVC and character voices", "Filters and character profiles",
          "Speech muting", "Settings", "Diagnostics and troubleshooting", "Help & Support")


# ---------------------------------------------------------------- the offer marker
def offered_version(data_dir):
    try:
        with open(os.path.join(str(data_dir), MARKER_NAME), encoding="ascii") as f:
            return int(f.read().strip() or 0)
    except (OSError, ValueError, UnicodeError):
        return 0


def offer_due(data_dir):
    """(due, revised): offer the tutorial (first launch, or an update with new / revised tutorials)?"""
    if os.environ.get(NO_OFFER_ENV) == "1":
        return False, False
    seen = offered_version(data_dir)
    return seen < TUTORIAL_VERSION, seen > 0


def edition_offer_due(data_dir, edition_id):
    """A test-build edition's tour (its introduction first): offered once per edition and EDITION_TUTORIAL_VERSION,
    independently of the regular tutorial's marker."""
    if os.environ.get(NO_OFFER_ENV) == "1" or not edition_id:
        return False
    try:
        with open(os.path.join(str(data_dir), EDITION_MARKER), encoding="ascii") as f:
            eid, _sep, ver = f.read().strip().partition(" ")
        return not (eid == edition_id and int(ver or 0) >= EDITION_TUTORIAL_VERSION)
    except (OSError, ValueError, UnicodeError):
        return True


def mark_edition_offered(data_dir, edition_id):
    try:
        os.makedirs(str(data_dir), exist_ok=True)
        path = os.path.join(str(data_dir), EDITION_MARKER)
        with open(path + ".part", "w", encoding="ascii") as f:
            f.write("%s %d" % (edition_id, EDITION_TUTORIAL_VERSION))
        os.replace(path + ".part", path)
        return True
    except OSError:
        return False


def mark_offered(data_dir):
    try:
        os.makedirs(str(data_dir), exist_ok=True)
        path = os.path.join(str(data_dir), MARKER_NAME)
        with open(path + ".part", "w", encoding="ascii") as f:
            f.write(str(TUTORIAL_VERSION))
        os.replace(path + ".part", path)
        return True
    except OSError:
        return False


# ---------------------------------------------------------------- finding RPTTS's controls
def _text(w):
    try:
        return str(w.cget("text"))
    except (tk.TclError, AttributeError):
        return None


def _walk(w, into_toplevels=False):
    yield w
    if w.winfo_class() == "TCombobox":         # (its drop-down list)
        return
    for c in w.winfo_children():
        if isinstance(c, tk.Toplevel) and not into_toplevels:
            continue
        yield from _walk(c, into_toplevels)


def find_text(top, text, up=0):
    """The first widget in window `top` (not its other windows) showing `text`, `up` parents up."""
    if top is None:
        return None
    try:
        if not top.winfo_exists():
            return None
    except tk.TclError:
        return None
    for w in _walk(top):
        if _text(w) == text:
            for _ in range(up):
                w = w.master
            return w
    return None


def work_area(x, y):
    """The work area (screen minus taskbar) of the monitor at (x, y): (left, top, right, bottom), or None."""
    try:
        class RECT(ctypes.Structure):
            _fields_ = [("l", ctypes.c_long), ("t", ctypes.c_long), ("r", ctypes.c_long), ("b", ctypes.c_long)]

        class MONITORINFO(ctypes.Structure):
            _fields_ = [("size", ctypes.c_ulong), ("mon", RECT), ("work", RECT), ("flags", ctypes.c_ulong)]

        class POINT(ctypes.Structure):
            _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]

        user32 = ctypes.WinDLL("user32")       # (its own copy: other code's argtypes aren't touched)
        user32.MonitorFromPoint.restype = ctypes.c_void_p
        user32.MonitorFromPoint.argtypes = [POINT, ctypes.c_ulong]
        user32.GetMonitorInfoW.argtypes = [ctypes.c_void_p, ctypes.POINTER(MONITORINFO)]
        mon = user32.MonitorFromPoint(POINT(int(x), int(y)), 2)    # MONITOR_DEFAULTTONEAREST
        info = MONITORINFO()
        info.size = ctypes.sizeof(MONITORINFO)
        if mon and user32.GetMonitorInfoW(mon, ctypes.byref(info)):
            return info.work.l, info.work.t, info.work.r, info.work.b
    except Exception:
        pass
    return None


def set_owner(win, owner):
    """Make Windows keep `win` (a borderless ring piece) just above `owner`'s window, and behind whatever covers
    it, a game included. Tk's `transient` doesn't do it for borderless windows (measured: no owner)."""
    try:
        u = ctypes.WinDLL("user32")
        fn = getattr(u, "SetWindowLongPtrW", None) or u.SetWindowLongW
        fn.restype = ctypes.c_void_p
        fn.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p]
        fn(ctypes.c_void_p(int(win.wm_frame(), 16)), -8,                 # GWLP_HWNDPARENT = the owner
           ctypes.c_void_p(int(owner.wm_frame(), 16)))
        return True
    except Exception:
        return False


def place_beside(rect, size, area, gap):
    """Where a card of `size` goes beside `rect` inside `area`: right, below, left or above it (sliding along that
    side to stay on the screen, never over the control), else the nearest spot below it on the screen."""
    x1, y1, x2, y2 = rect
    cw, ch = size
    l, t, r, b = area

    def clamp(v, lo, hi):
        return max(lo, min(v, hi))

    for x, y in ((x2 + gap, clamp(y1, t, b - ch)), (clamp(x1, l, r - cw), y2 + gap),
                 (x1 - gap - cw, clamp(y1, t, b - ch)), (clamp(x1, l, r - cw), y1 - gap - ch)):
        fits = l <= x and x + cw <= r and t <= y and y + ch <= b
        over = x < x2 and x + cw > x1 and y < y2 and y + ch > y1
        if fits and not over:
            return int(x), int(y)
    return int(clamp(x1, l, r - cw)), int(clamp(y2 + gap, t, b - ch))


# ---------------------------------------------------------------- the steps
def _main(tab):
    def go(t):
        t.app.pages.select(tab)
    return "main", go


def _settings(page):
    def go(t):
        t.app.open_settings()
        t.app.settings_pages.select(page)
    return "settings", go


def _info(tab):
    return "info", lambda t: t.app.open_info(tab)


def _in(win_attr, text, up=0):
    """Target: the widget showing tr(text) in the window app.<win_attr> (None = the main window)."""
    def target(t):
        top = t.app.root if win_attr is None else getattr(t.app, win_attr, None)
        return find_text(top, t.tr(text), up)
    return target


def _attr(name, up=0):
    def target(t):
        w = getattr(t.app, name, None)
        for _ in range(up):
            w = w.master if w is not None else None
        return w
    return target


def _all(*targets):
    return lambda t: [w for w in (f(t) for f in targets) if w is not None]


ENGINE_TABLE = (
    ("Engine", "Runs on", "Starts talking*", "Graphics memory", "Good to know"),
    ("eSpeak, Piper", "CPU", "instantly", "none", "Light and simple: robotic (eSpeak) to clear (Piper)"),
    ("Kokoro", "CPU", "0.7-2.3 s", "none", "Natural; makes the whole message before playing it"),
    ("Pocket TTS", "CPU", "0.5 s", "none", "Speaks as it goes; English, Italian, Japanese, German, Portuguese, "
     "Russian"),
    ("Chatterbox Nano / Turbo / standard", "NVIDIA GPU", "0.55-0.7 s", "about 2.3-3.2 GB",
     "English; real laughs, sighs and other sound tags. Turbo is the all-rounder"),
    ("Qwen3-TTS 0.6B", "NVIDIA GPU (required)", "0.8 s", "about 2.6 GB", "Several languages"),
    ("Qwen3-TTS 1.7B / 1.7B int8", "NVIDIA GPU (required)", "0.7 s", "about 4.5 / 2.8 GB",
     "Several languages, Tone and style tags; int8 is the lighter one"),
    ("Orpheus", "graphics card", "1.1 s", "about 2.6 GB", "English; laughs and sighs"),
)
ENGINE_NOTE = ("* From pressing Enter, measured on the test PC with no game running. With Roblox running, voices "
               "started later (Pocket TTS 0.8 s, Chatterbox Turbo 1.5 s, Qwen3-TTS 1.7B 3.2 s). A character voice "
               "adds about 1 GB of graphics memory.")
ENGINE_WIDTHS = (150, 120, 95, 115, 230)

# session 41: the AMD Experimental edition's introduction (its tour's first step)
AMD_TABLE = (
    ("Voice engine", "On an AMD card", "For this test"),
    ("Kokoro Best / Faster", "Graphics card (DirectML), any Radeon", "Start here: the quickest check that your card works"),
    ("Chatterbox Turbo / standard / Nano", "Graphics card (ROCm), Radeon RX 9000 / 7000", "Recommended: Turbo, also with a "
     "character voice"),
    ("Qwen3-TTS 1.7B / 0.6B", "Graphics card (ROCm), Radeon RX 9000 / 7000", "Recommended: 1.7B; 0.6B on a tight 8 GB card"),
    ("Qwen3-TTS 1.7B int8", "Graphics card (ROCm), slower than real time for now",
     "Not yet: it pauses mid-sentence (its fast int8 code is NVIDIA-only). Try it once to compare"),
    ("Character voices (RVC)", "Graphics card (ROCm), Radeon RX 9000 / 7000", "Try them on top of Kokoro or Turbo"),
    ("Orpheus; Pocket TTS, Piper, eSpeak", "Vulkan; the processor", "As on any PC"),
)
AMD_WIDTHS = (170, 215, 285)
AMD_NOTE = ("None of this has run on AMD hardware before: expect failed loads, crashes, pauses and slow or odd-sounding "
            "speech, and please report them. Untick Settings > General > Experimental > Use my AMD graphics card to "
            "go back to the processor voices at any time.")
AMD_INTRO = (
    "Thank you for volunteering to help us bring RPTTS to AMD Radeon graphics cards! This is RPTTS AMD Experimental, "
    "a test build: everything the public RPTTS has, plus AMD parts that you are the first to try on real hardware.\n\n"
    "It is installed beside your RPTTS, with its own folder, settings and shortcuts, and it never updates itself. "
    "Run one RPTTS at a time, or both will speak your chat.\n\n"
    "To report: download the models you want to test, then run Start menu > RPTTS AMD Experimental > Check the AMD "
    "graphics card. Send its amd-check file, and a diagnostics report from real play (the Diagnostics step below), "
    "in the official RPTTS Discord (Info & guides > Help & Support).")


def build_steps(edition=None):
    """[{topic, title, text (or text(t)), win, go(t), target(t), table, widths, note}]: the whole tutorial, in order.
    edition = a test build's edition id ("amd-experimental": its introduction comes first, topic -1); None = public."""
    S = []

    def step(topic, title, text, where, target, table=None, widths=ENGINE_WIDTHS, note=ENGINE_NOTE):
        win, go = where
        S.append(dict(topic=topic, title=title, text=text, win=win, go=go, target=target, table=table,
                      widths=widths, note=note))

    audio, voice, character, filters = _main(3), _main(0), _main(1), _main(2)
    if edition == "amd-experimental":
        step(-1, "Welcome, AMD tester!", AMD_INTRO, voice,
             lambda t: find_text(t.app.root, getattr(t.h, "version", None)) or t.app.cb_model,
             table=AMD_TABLE, widths=AMD_WIDTHS, note=AMD_NOTE)
    # 1 Audio setup
    step(0, "Choose where the voice plays",
         "Welcome! This tour points at each part of RPTTS right where it is.\n\nRPTTS plays your voice into a "
         "virtual cable, so Roblox hears it as your microphone. Install VB-CABLE (free, from VB-Audio) with Get "
         "VB-Cable, restart your PC, press Refresh devices, then pick CABLE Input here.",
         audio, _attr("cb_out", up=1))
    step(0, "Pick the cable in Roblox",
         "In Roblox, open Settings and set the microphone (input device) to CABLE Output, with voice chat on. "
         "What RPTTS plays into CABLE Input comes out of CABLE Output, so Roblox hears it as your microphone.",
         audio, _in(None, "For voice chat, choose CABLE Input here and CABLE Output as your Roblox microphone."))
    step(0, "Hear your own voice",
         lambda t: t.T("Roblox doesn't play your own microphone back to you, so you won't hear yourself through the "
                       "cable. Tick \"%s\" to hear the voice on your speakers or headphones too.\n\nJust practising? "
                       "Pick your headphones above instead of CABLE Input.") % t.tr(t.h.monitor_label),
         audio, lambda t: find_text(t.app.root, t.tr(t.h.monitor_label)))
    step(0, "If nobody hears it",
         "Check that RPTTS plays to CABLE Input, Roblox's microphone is CABLE Output and Roblox isn't muted.\n\n"
         "Just installed VB-CABLE? Restart your PC: Windows often needs a restart before the cable carries sound. "
         "Setup guide repeats these steps.",
         audio, _in(None, "Setup guide"))
    # 2 Start, Stop and chat capture
    step(1, "How RPTTS catches your chat",
         "While RPTTS is started, press your chat key in Roblox (/ unless you changed it) and type: RPTTS follows the "
         "keys you type until Enter, then speaks the message. It never reads the game, your screen or other "
         "players' chat.\n\nSet the chat key here to the one you use in Roblox. With \"Only work while Roblox is the "
         "active window\" ticked, typing in other programs is ignored.",
         audio, _in(None, "Chat Options"))
    step(1, "Test a voice without Roblox",
         "Type anything here and press Speak (or Enter) to hear the current voice. It's the quickest way to try a "
         "voice, a setting or your audio routing.",
         voice, _in(None, "Speak", up=1))
    step(1, "Start and Stop",
         lambda t: t.T("Start turns chat capture on: while RPTTS is listening, Start is filled with your theme's "
                       "colour. Stop turns it off: while RPTTS isn't listening, Stop is filled muted red.\n\nThe keys on "
                       "the buttons (%s and %s) work even while you play; change them in Settings > Keybinds. Save "
                       "Settings keeps your voice choices for next time.")
         % (t.h.key_name("start"), t.h.key_name("stop")),
         voice, _attr("btn_start", up=1))
    # 3 Speaking language
    step(2, "Speaking language",
         "The language the voice tries to pronounce. The lists below then show the engines and speakers made for it. "
         "Not every engine speaks every language: if yours doesn't, a note under the lists says so. If a language "
         "needs a model that isn't on this PC, RPTTS asks before downloading it.\n\nThis only "
         "changes pronunciation. To turn your English into another language, see Translation later in this tour.",
         voice, _attr("cb_lang"))
    # 4 Voice engines
    step(3, "What is a voice engine?",
         "The voice engine is the part that turns your text into speech.\n\nCPU engines run on the processor and "
         "work on almost any PC. GPU engines run on an NVIDIA graphics card: more natural and expressive, but they "
         "share the card's memory with your game. An engine downloads its files the first time you pick it: RPTTS "
         "asks first and shows the size, and you can say no and keep the voice you have. An engine you skipped "
         "during setup can be installed later in Settings > Models and Languages.",
         voice, _attr("cb_model"))
    step(3, "Engines at a glance",
         "From RPTTS's own measurements:",
         voice, _attr("cb_model"), table=ENGINE_TABLE)
    step(3, "Your PC makes a difference",
         "RPTTS was mainly developed and tested on an AMD Ryzen 7 5700, an NVIDIA GeForce RTX 4060 Ti with 8 GB of "
         "video memory, 32 GB of RAM and Windows.\n\nHow fast it feels depends on your hardware, the engine you pick "
         "and whether a character voice (RVC) is on. No NVIDIA card? Pick a CPU engine such as Pocket TTS or Kokoro. "
         "Game stuttering? Try Chatterbox Nano or Turbo, or Qwen3-TTS 1.7B int8. Info & guides > Voice engines on "
         "this PC shows what is ready on yours.",
         voice, _all(_attr("cb_model"), _attr("lbl_pc_status", up=1)))
    step(3, "Speaker",
         "Each engine has its own speakers. Pick one and press Speak to hear it. A speaker made for another language "
         "may read your text with an accent.",
         voice, _attr("cb_voice"))
    # 5 Voice options
    step(4, "Speed, volume and output pitch",
         "Speed: how fast the voice talks (a few engines ignore it). Volume: how loud it plays.\n\nOutput pitch "
         "raises or lowers the finished voice, with any engine and with or without a character voice. 50 is the "
         "original pitch: double-click the slider to go back to it.",
         voice, _in(None, "Voice Options"))
    step(4, "Tone",
         "Tone gives Qwen3-TTS 1.7B (and 1.7B int8) a speaking style, such as Soft-spoken, Serious or Playful. With "
         "other engines it is greyed out. Off speaks normally.",
         voice, _attr("cb_tone", up=1))
    step(4, "Laughs and other expressions",
         "Put tags in your chat message, like [laugh] or <laugh>, [sigh], [cough] or [whispering]. What works "
         "depends on the engine: this list shows, for each one, which tags really work. Chatterbox and Orpheus make "
         "the sounds themselves; Qwen3-TTS plays short recordings.\n\nClick a tag to put it in the test box.",
         _info("tags"), _all(_attr("cb_tags", up=1), _attr("tags_text", up=1)))
    # 6 Translation
    step(5, "Speaking language or Into?",
         "Speaking language is how the voice pronounces words. Translate my speech turns what you type, in English, "
         "into another language before it's spoken, and Into (shown once it's ticked) picks that language: the "
         "voice's own, or another such as 日本語, Polski or Deutsch.\n\nYou keep typing in English, your character "
         "speaks the other language, and your chat message stays as you typed it.",
         voice, _in(None, "Translate my speech", up=1))
    step(5, "Offline translation",
         "Translation runs on your PC: nothing you type is sent anywhere. The first time you use a language, its "
         "translation model is downloaded once; after that it works offline. If a message can't be translated, the "
         "English is spoken instead.\n\nA Translate key (Settings > Keybinds) switches it on and off while you play. "
         "Info & guides > Translation has more.",
         voice, _in(None, "Translate my speech", up=1))
    # 7 Dictionary libraries
    where = ("dict", lambda t: t.app.open_dictionary())
    step(6, "Dictionary libraries",
         "Dictionaries fine-tune translation. Keep several, for example one per character or per game, and switch "
         "between them here. New, Rename, Duplicate and Delete manage them. Only the dictionary picked here is used.",
         where, _attr("cb_dict", up=1))
    step(6, "Protect and Replace",
         "Protect keeps a word exactly as typed: names, callsigns, factions. Replace puts in your own wording: a "
         "preferred translation, regional slang, or a spelling the voice says better.\n\nAdd... creates an entry; "
         "double-click one to edit it. Dictionaries are used while Translate my speech is on.",
         where, _attr("dict_tv"))
    step(6, "Share and assign",
         "Export saves a dictionary to a file, to share or back up. Import adds a file's entries to this dictionary "
         "(or replaces them); Import as new keeps it as a separate dictionary.\n\nA character profile remembers its "
         "dictionary, so switching profiles switches dictionaries too.",
         where, _in("dict_win", "Import...", up=1))
    # 8 RVC and character voices
    step(7, "Character voices (RVC)",
         "The voice engine says your words; RVC then changes how that speech sounds, using a character voice model "
         "you import. Choose Off to hear the engine's own speaker.\n\nRVC works best on an NVIDIA card and adds "
         "about 1 GB of graphics memory.",
         character, _attr("cb_char"))
    step(7, ".pth and .index files",
         "A character voice comes as a .pth file (the voice model, required) and often an .index file (optional "
         "detail that brings it closer to the character).\n\nImport... asks for the .pth and finds a usable .index "
         "beside it by itself. If the only index there is empty or broken, it asks: pick another, import without "
         "one (Index strength is then set to 0%), or cancel.",
         character, _attr("btn_import", up=1))
    step(7, "Pitch and Index strength",
         "Index strength: how much detail comes from the .index file (higher is closer to the character but can "
         "sound harsher; 0% uses none).\n\nPitch (RVC pitch) moves the voice in semitones before RVC converts it, to "
         "suit the character: +12 turns a deep speaker into a high character, -12 the other way. Output pitch, in "
         "Voice Options, shifts the finished sound at the very end. Use RVC pitch to match the character, Output "
         "pitch for a final touch.",
         character, lambda t: t.app.char_sliders[0].master)
    # 9 Filters and character profiles
    step(8, "Audio filters",
         "Filters add effects to the finished voice: Gas Mask, Robotic, Glitch and Double Voice. Tick any to "
         "combine them; Amount sets how strong each one is. They work with every engine and character voice.",
         filters, _in(None, "Filters"))
    step(8, "Character profiles",
         "A profile saves a whole character: engine, speaker, language, character voice and its sliders, speed, "
         "Output pitch, tone, filters, translation and dictionary.\n\nSave... stores the current setup under a name; "
         "picking a profile here switches everything at once.",
         character, _all(_in(None, "Profile:"), _attr("cb_profile"), _in(None, "Save...", up=1)))
    # 10 Speech muting
    where = ("mute", lambda t: t.app.open_mute_rules())
    step(9, "Roleplay actions",
         "With this ticked, text between asterisks isn't spoken: \"*waves* Hello there!\" is spoken as \"Hello "
         "there!\". Your chat message itself stays as you typed it.",
         where, _in("mute_win", "Don't speak roleplay actions (*like this*)"))
    step(9, "Your own markers",
         "Add... makes rules for out-of-character (OOC) text:\n- Start: \"// brb, food\" or \"OOC: lag, sorry\" "
         "mutes the whole message.\n- End: a message ending in \"-ooc\" is muted.\n- Between two markers: in "
         "\"Hello! ((sorry, lag))\" only the part in (( )) is left out.\nSwitch rules on and off at any time.",
         where, _attr("mute_tv"))
    step(9, "Check it with the preview",
         "Type a sample message here to see exactly what would be spoken, before you try it in a game.",
         where, _in("mute_win", "Preview"))
    # 11 Settings
    step(10, "General settings",
         "Language changes RPTTS's own buttons and text; Window can keep RPTTS on top. Experimental holds options "
         "for special cases: skipping emojis, roleplay actions and muting rules, and the \"/\" option (only for a "
         "Roblox that types the \"/\" into chat).\n\nChanges in Settings save themselves.",
         _settings(0), _in("settings_win", "Experimental", up=1))
    step(10, "Keybinds",
         "Set your Start, Stop and Translate keys: click Change..., then press a key such as F1-F12, Insert or "
         "Pause. They work in every program, even while you play, so pick keys Roblox doesn't use.",
         _settings(2), _in("settings_win", "Start / Stop", up=1))
    step(10, "Models and Languages",
         "Every voice model and language RPTTS can download, with its size: what is on this PC and what isn't (voice "
         "engines come next). Show Voice models or Languages, select one (Ctrl+click picks several), then Install or Uninstall. Uninstalling "
         "frees disk space; files another installed model still uses are kept, and the voice you use now can't be "
         "removed.\n\nBelow the list you choose what happens when a language or voice needs a download: ask first "
         "(with the size), download without asking, or don't download.",
         _settings(4), _attr("models_tv", up=1))
    step(10, "Voice engines",
         "Show: Voice engines lists the programs that make speech (Chatterbox, Qwen3-TTS, Pocket TTS, character "
         "voices, translation), apart from the voice models they speak with. Each says what it needs (an NVIDIA "
         "graphics card, or any PC) and its size.\n\nSelect one, then Install: it sets itself up with a progress "
         "window while you keep using RPTTS. Uninstall frees disk space; your voice models, character voices and "
         "profiles stay. Kokoro, Piper, eSpeak and Orpheus are built in.",
         _settings(4), _attr("rb_models_engines", up=1))
    step(10, "Performance presets",
         "The speed preset balances quick replies against your game. Automatic (recommended) suits most people; "
         "Performance starts speaking soonest; Gaming is lightest on the game: try it if your frame rate drops.\n\n"
         "Run them on and Speak while converting are for character voices: leave them as they are unless you have "
         "trouble.",
         _settings(3), _in("settings_win", "Character voices (RVC)"))
    step(10, "Resource Protection and memory",
         "Resource Protection watches for an overloaded graphics card while you use RPTTS and shows a small notice "
         "offering a lighter engine, a pause or to carry on. It never takes the keyboard from your game: keep it "
         "on.\n\nRPTTS also frees memory by itself: unused graphics memory goes back to Windows about 20 seconds after "
         "speaking (idle release), and switching engines closes the old one first.",
         _settings(0), _in("settings_win", "Resource Protection"))
    # 12 Diagnostics and troubleshooting
    step(11, "Diagnostics",
         "Something slow or broken? Tick Record performance diagnostics, use RPTTS as usual until it happens, then "
         "press Make report. Open folder shows the files (in RPTTS's settings folder).\n\nWhen you ask for "
         "help, send the newest report and its diagnostics file. They never contain what you type, so they're safe "
         "to share. Untick it when you're done.",
         _settings(0), _in("settings_win", "Diagnostics"))
    # 13 Help & Support
    step(12, "Help & Support",
         "Here you'll find audio troubleshooting and the official RPTTS Discord. Join it to ask questions, report "
         "bugs or suggest improvements to RPTTS or to this tutorial: you can reach the developer there. Replay this "
         "tour any time from Info & guides > Interactive tutorial.\n\nThank you for installing RPTTS! We hope you "
         "enjoy bringing your characters to life.",
         _info("help-support"), _in("tags_win", "Join the Official Discord"))
    return S


WINDOWS = {"settings": "settings_win", "info": "tags_win", "dict": "dict_win", "mute": "mute_win"}


# ---------------------------------------------------------------- the tutorial
class Tutorial:
    """One run of the tutorial over App `app`. `h` holds RPTTS's helpers: tr, branded, ui_font, titlebar(win, dark),
    key_name(which), monitor_label, scale (pixels per 100 %), focused() (an RPTTS window has the keyboard)."""

    def __init__(self, app, h):
        self.app, self.h = app, h
        self.steps = build_steps(getattr(h, "edition_id", None))
        self.i = 0
        self.ring = []
        self.ring_owner = None
        self.card = None
        self.target = None
        self.shown = False             # placed and raised since RPTTS last had the keyboard
        self.closed = False
        self.after_id = None
        self.tagged = set()
        self.ticks = 0
        self.last_rect = None
        self.opened = set()            # windows this tutorial opened (closed again when no step needs them)
        try:
            self.main_tab = app.pages.select()
        except tk.TclError:
            self.main_tab = None

    def tr(self, s):
        return self.h.tr(s)

    def T(self, s):
        return self.h.branded(self.h.tr(s))

    def px(self, n):
        return max(1, int(round(n * self.h.scale)))

    def _open(self, key):
        w = getattr(self.app, WINDOWS[key], None)
        try:
            return w is not None and bool(w.winfo_exists())
        except tk.TclError:
            return False

    # ---- start / stop
    def start(self):
        root = self.app.root
        root.bind_class(TAG, "<Left>", self._key)
        root.bind_class(TAG, "<Right>", self._key)
        root.bind_class(TAG, "<Escape>", self._key)
        self._build_card()
        self.show(0)
        self.after_id = root.after(TICK_MS, self._tick)

    def exit(self, finished=False):
        if self.closed:
            return
        self.closed = True
        app = self.app
        if self.after_id is not None:
            try:
                app.root.after_cancel(self.after_id)
            except tk.TclError:
                pass
        self._untag()
        for r in self.ring:
            try:
                r.destroy()
            except tk.TclError:
                pass
        self.ring = []
        try:
            self.card.destroy()
        except (tk.TclError, AttributeError):
            pass
        keep = {"info"} if finished else set()
        for key in list(self.opened):
            if key not in keep:
                self._close(key)
        if self.main_tab:
            try:
                app.pages.select(self.main_tab)
            except tk.TclError:
                pass
        app.tutorial_ended(self)

    def _close(self, key):
        self.opened.discard(key)
        if not self._open(key):
            return
        if key == "settings":
            self.app.close_settings()
        else:
            try:
                getattr(self.app, WINDOWS[key]).destroy()
            except tk.TclError:
                pass

    # ---- keys
    def _key(self, event):
        if self.closed or getattr(self.app, "binding", None) is not None:
            return None                  # (Settings > Keybinds is waiting for a key: it's that key)
        ks = event.keysym
        if ks in ("Left", "Right") and self._types_text(event.widget):
            return None                  # a text field keeps its cursor keys
        if ks == "Left":
            self.prev()
        elif ks == "Right":
            self.next()
        elif ks == "Escape":
            self.exit()
        return "break"

    @staticmethod
    def _types_text(w):
        if isinstance(w, tk.Text):
            return True
        if isinstance(w, (tk.Entry, ttk.Entry)):
            try:
                return "readonly" not in str(w.cget("state"))
            except tk.TclError:
                return True
        return False

    def _tag(self):
        """Put TAG first on every RPTTS widget (windows opened meanwhile included)."""
        try:
            for w in _walk(self.app.root, into_toplevels=True):
                if w in self.tagged or isinstance(w, tk.Menu):   # (a menu keeps its own arrows and Esc)
                    continue
                tags = w.bindtags()
                if TAG not in tags:
                    w.bindtags((TAG,) + tuple(tags))
                self.tagged.add(w)
        except tk.TclError:
            pass

    def _untag(self):
        for w in self.tagged:
            try:
                if w.winfo_exists():
                    w.bindtags(tuple(t for t in w.bindtags() if t != TAG))
            except tk.TclError:
                pass
        self.tagged = set()

    # ---- the card
    def _build_card(self):
        c = self.card = tk.Toplevel(self.app.root)
        c.withdraw()
        c.title(self.T("RPTTS tutorial"))
        c.resizable(False, False)
        c.transient(self.app.root)
        c.protocol("WM_DELETE_WINDOW", self.exit)
        try:
            self.app.apply_icon(c)
        except Exception:
            pass
        f = ttk.Frame(c, padding=(16, 12, 16, 12))
        f.grid(row=0, column=0, sticky="nsew")
        f.columnconfigure(0, weight=1)
        top = ttk.Frame(f)
        top.grid(row=0, column=0, sticky="ew")
        top.columnconfigure(0, weight=1)
        self.v_topic, self.v_count = tk.StringVar(), tk.StringVar()
        self.v_title, self.v_text = tk.StringVar(), tk.StringVar()
        ttk.Label(top, textvariable=self.v_topic, style="Hint.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Label(top, textvariable=self.v_count, style="Hint.TLabel").grid(row=0, column=1, sticky="e",
                                                                            padx=(12, 0))
        ttk.Label(f, textvariable=self.v_title, style="Title.TLabel").grid(row=1, column=0, sticky="w", pady=(4, 4))
        self.lbl_text = ttk.Label(f, textvariable=self.v_text, justify="left", wraplength=self.px(420))
        self.lbl_text.grid(row=2, column=0, sticky="w")
        self.table = ttk.Frame(f)
        self.table.grid(row=3, column=0, sticky="w", pady=(6, 0))
        ttk.Label(f, style="Hint.TLabel", wraplength=self.px(420), justify="left",
                  text=self.T("Tip: use the Left and Right arrow keys on your keyboard to go back and forward, "
                              "and Esc to exit.")).grid(row=4, column=0, sticky="w", pady=(10, 8))
        bf = ttk.Frame(f)
        bf.grid(row=5, column=0, sticky="ew")
        bf.columnconfigure(1, weight=1)
        self.btn_exit = ttk.Button(bf, text=self.T("Exit tutorial"), command=self.exit)
        self.btn_exit.grid(row=0, column=0, sticky="w")
        self.btn_prev = ttk.Button(bf, text="◀ " + self.T("Previous"), command=self.prev)
        self.btn_prev.grid(row=0, column=2, padx=(6, 0))
        self.btn_next = ttk.Button(bf, style="Accent.TButton", command=self.next)
        self.btn_next.grid(row=0, column=3, padx=(6, 0))
        self.restyle()

    def restyle(self):
        """Match the current theme (also called when the theme changes mid-tutorial)."""
        t = self.app.theme
        try:
            if self.card is not None:
                self.card.configure(bg=t["face"])
                self.h.titlebar(self.card, t["dark"])
            for r in self.ring:
                r.configure(bg=t["accent"])
        except tk.TclError:
            pass

    def _fill_table(self, rows, widths=ENGINE_WIDTHS, note=ENGINE_NOTE):
        for w in self.table.winfo_children():
            w.destroy()
        if not rows:
            self.table.grid_remove()
            self.lbl_text.configure(wraplength=self.px(420))
            return
        self.table.grid()
        for r, row in enumerate(rows):
            for col, cell in enumerate(row):
                ttk.Label(self.table, text=self.T(cell), style="Bold.TLabel" if r == 0 else "TLabel",
                          wraplength=self.px(widths[col]), justify="left").grid(
                    row=r, column=col, sticky="nw", padx=(0, 10), pady=(0, 4))
        ttk.Label(self.table, text=self.T(note), style="Hint.TLabel", justify="left",
                  wraplength=self.px(sum(widths) + 40)).grid(row=len(rows), column=0, columnspan=len(rows[0]),
                                                             sticky="w", pady=(4, 0))
        self.lbl_text.configure(wraplength=self.px(sum(widths) + 40))

    # ---- moving between steps
    def next(self):
        if self.i >= len(self.steps) - 1:
            self.exit(finished=True)
        else:
            self.show(self.i + 1)

    def prev(self):
        if self.i > 0:
            self.show(self.i - 1)

    def show(self, i):
        if self.closed:
            return
        self.i = i = max(0, min(i, len(self.steps) - 1))
        s = self.steps[i]
        for key in list(self.opened):          # windows this tour opened that this step doesn't need
            if key != s["win"]:
                self._close(key)
        if s["win"] in WINDOWS and not self._open(s["win"]):
            self.opened.add(s["win"])
        try:
            s["go"](self)
        except Exception:
            pass                               # (the text still shows; the ring finds nothing)
        n = len(self.steps)
        if s["topic"] < 0:                     # a test build's introduction
            self.v_topic.set(self.T("%s test build") % (getattr(self.h, "edition", None) or ""))
        else:
            self.v_topic.set("%d · %s" % (s["topic"] + 1, self.T(TOPICS[s["topic"]])))
        self.v_count.set(self.T("Step %d of %d") % (i + 1, n))
        self.v_title.set(self.T(s["title"]))
        self.v_text.set(s["text"](self) if callable(s["text"]) else self.T(s["text"]))
        self._fill_table(s["table"], s.get("widths", ENGINE_WIDTHS), s.get("note", ENGINE_NOTE))
        self.btn_prev.state(["disabled"] if i == 0 else ["!disabled"])
        self.btn_next.configure(text=self.T("Finish") if i == n - 1 else self.T("Next") + " ▶")
        self.app.root.update_idletasks()
        self.target = self._resolve()
        self._tag()
        self.last_rect = None
        self._place(lift=True, force=True)
        try:
            self.card.focus_force()
        except tk.TclError:
            pass

    def _resolve(self):
        try:
            w = self.steps[self.i]["target"](self)
        except Exception:
            return None
        ws = w if isinstance(w, list) else [w] if w is not None else []
        out = []
        for x in ws:
            try:
                if x.winfo_exists():
                    out.append(x)
            except tk.TclError:
                pass
        return out or None

    def target_rect(self):
        """The screen rectangle around the step's control(s), or None when it isn't on screen."""
        ws = self.target
        if not ws:
            return None
        rects = []
        for w in ws:
            try:
                if not w.winfo_exists() or not w.winfo_viewable():
                    continue
                x, y = w.winfo_rootx(), w.winfo_rooty()
                rects.append((x, y, x + w.winfo_width(), y + w.winfo_height()))
            except tk.TclError:
                continue
        if not rects:
            return None
        return (min(r[0] for r in rects), min(r[1] for r in rects),
                max(r[2] for r in rects), max(r[3] for r in rects))

    def _ring_windows(self, owner):
        if len(self.ring) == 4 and all(r.winfo_exists() for r in self.ring) and self.ring_owner == owner:
            return self.ring
        for r in self.ring:
            try:
                r.destroy()
            except tk.TclError:
                pass
        self.ring = []
        for _ in range(4):
            r = tk.Toplevel(self.app.root)
            r.withdraw()
            r.overrideredirect(True)
            r.configure(bg=self.app.theme["accent"], highlightthickness=0, borderwidth=0)
            self.ring.append(r)
        self.ring_owner = owner
        return self.ring

    def _hide(self):
        for r in self.ring:
            try:
                r.withdraw()
            except tk.TclError:
                pass

    def _place(self, lift=False, force=False):
        """Ring around the control, card beside it. Moved only while an RPTTS window has the keyboard (the ring and
        card are owned by RPTTS's windows, so a game covering them covers both); `force`: a step was just shown (a
        click or key in RPTTS)."""
        if self.closed:
            return
        if not force and not self.h.focused():
            self.shown = False                 # (raised again once RPTTS has the keyboard back)
            return
        lift = lift or not self.shown
        rect = self.target_rect()
        if rect != self.last_rect:             # (its window moved or changed size: the card follows)
            lift = lift or (self.last_rect is not None and rect is not None)
            self.last_rect = rect
        owner = self.target[0].winfo_toplevel() if self.target else self.app.root
        pad, th = self.px(4), self.px(3)
        if rect is None:
            self._hide()
        else:
            x1, y1, x2, y2 = rect[0] - pad, rect[1] - pad, rect[2] + pad, rect[3] + pad
            boxes = ((x1 - th, y1 - th, x2 - x1 + 2 * th, th), (x1 - th, y2, x2 - x1 + 2 * th, th),
                     (x1 - th, y1, th, y2 - y1), (x2, y1, th, y2 - y1))
            moved = False
            for r, (x, y, w, h) in zip(self._ring_windows(owner), boxes):
                w, h = max(1, w), max(1, h)
                if r.winfo_ismapped() and (r.winfo_rootx(), r.winfo_rooty(), r.winfo_width(),
                                           r.winfo_height()) == (x, y, w, h):
                    continue
                r.geometry("%dx%d+%d+%d" % (w, h, x, y))
                if not r.winfo_ismapped():
                    r.deiconify()
                    if not getattr(r, "rptts_owned", False):
                        r.update_idletasks()
                        r.rptts_owned = set_owner(r, owner)
                moved = True
            if moved:
                # (applied now: measured, a borderless window's new position could be dropped until the next change)
                self.app.root.update_idletasks()
            if lift:
                for r in self.ring:
                    r.lift()
        c = self.card
        if lift:
            c.update_idletasks()
            # the window's frame counts too: its title bar and borders (measured once it's shown; estimated before)
            if c.winfo_ismapped():
                side = max(0, c.winfo_rootx() - c.winfo_x())
                deco = (2 * side, max(0, c.winfo_rooty() - c.winfo_y()) + side)
            else:
                deco = (self.px(16), self.px(40))
            size = (c.winfo_reqwidth() + deco[0], c.winfo_reqheight() + deco[1])
            if rect is None:
                top = owner
                rect = (top.winfo_rootx(), top.winfo_rooty(),
                        top.winfo_rootx() + top.winfo_width(), top.winfo_rooty() + top.winfo_height())
            area = work_area((rect[0] + rect[2]) // 2, (rect[1] + rect[3]) // 2) or (
                0, 0, c.winfo_screenwidth(), c.winfo_screenheight())
            x, y = place_beside((rect[0] - pad - th, rect[1] - pad - th, rect[2] + pad + th, rect[3] + pad + th),
                                size, area, self.px(14))
            c.geometry("+%d+%d" % (x, y))
            c.deiconify()
            c.lift()
        self.shown = True

    def _tick(self):
        if self.closed:
            return
        try:
            if self.target is None or not all(w.winfo_exists() for w in self.target):
                self.target = self._resolve()
            self._place()
            self.ticks += 1
            if self.ticks % 7 == 0:            # (about once a second: windows opened meanwhile)
                self._tag()
        except tk.TclError:
            pass
        self.after_id = self.app.root.after(TICK_MS, self._tick)


# ---------------------------------------------------------------- the offer
def show_offer(app, h, revised, on_start, on_later, edition=None):
    """A small themed window: Start tutorial / Maybe later (then where to find it). Returns the window.
    edition = a test build's name: the offer of its tour (its introduction first)."""
    t = app.theme
    w = tk.Toplevel(app.root)
    w.withdraw()
    w.title(h.branded(h.tr("RPTTS tutorial")))
    w.resizable(False, False)
    w.transient(app.root)
    try:
        app.apply_icon(w)
    except Exception:
        pass
    w.configure(bg=t["face"])
    f = ttk.Frame(w, padding=(18, 14, 18, 14))
    f.grid(row=0, column=0, sticky="nsew")
    T = lambda s: h.branded(h.tr(s))         # noqa: E731
    wrap = max(1, int(round(380 * h.scale)))
    title = T("The tutorial has new or updated steps") if revised else T("Welcome to RPTTS!")
    body = (T("The interactive tutorial was updated with this release. Want a quick tour of what's new and changed?")
            if revised else
            T("New here? A short interactive tour shows you each part of RPTTS right where it is: audio setup, "
              "voices, translation, character voices and more. It changes none of your settings."))
    if edition:
        title = T("Welcome to RPTTS %s!") % edition
        body = T("Thank you for testing! The tour starts with what this test build is for, which AMD voices to try "
                 "and how to send a report, then shows each part of RPTTS. It changes none of your settings.")
    v_title, v_body = tk.StringVar(value=title), tk.StringVar(value=body)
    ttk.Label(f, textvariable=v_title, style="Title.TLabel").grid(row=0, column=0, sticky="w")
    ttk.Label(f, textvariable=v_body, wraplength=wrap, justify="left").grid(row=1, column=0, sticky="w",
                                                                            pady=(6, 12))
    bf = ttk.Frame(f)
    bf.grid(row=2, column=0, sticky="e")

    def start():
        w.destroy()
        on_start()

    def later():
        for b in bf.winfo_children():
            b.destroy()
        v_title.set(T("Maybe later"))
        v_body.set(T("No problem! You can start the tutorial any time from Info & guides > Interactive tutorial."))
        ok = ttk.Button(bf, text=T("OK"), style="Accent.TButton", command=w.destroy)
        ok.pack(side="right")
        ok.focus_set()
        w.bind("<Return>", lambda e: w.destroy())
        w.bind("<Escape>", lambda e: w.destroy())
        w.protocol("WM_DELETE_WINDOW", w.destroy)
        on_later()

    b_start = ttk.Button(bf, text=T("Start tutorial"), style="Accent.TButton", command=start)
    ttk.Button(bf, text=T("Maybe later"), command=later).pack(side="right")
    b_start.pack(side="right", padx=(0, 6))
    w.protocol("WM_DELETE_WINDOW", later)
    w.bind("<Escape>", lambda e: later())
    w.update_idletasks()
    r = app.root
    x = r.winfo_rootx() + max(0, (r.winfo_width() - w.winfo_reqwidth()) // 2)
    y = r.winfo_rooty() + max(0, (r.winfo_height() - w.winfo_reqheight()) // 3)
    w.geometry("+%d+%d" % (x, y))
    w.deiconify()
    h.titlebar(w, t["dark"])
    w.lift()
    w.focus_force()
    b_start.focus_set()
    return w
