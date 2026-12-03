"""RTTS Custom: what each voice engine does with chat tags ([laugh], <sigh>, [whispering], ...), the data behind the
Tags window (Test box > Tags...). No Tk and no engine code here, so it can be checked on its own:
benchmarks\\checks\\tag_tables_check.py compares it with the engines' real tables (RTTS.py's ORPHEUS_TAGS /
KNOWN_TAGS, tts_worker\\engines' TURBO_TAGS / TAG_ALIASES / TAG_STYLE), so the window can't drift from what the
engines do.

Status of a tag for an engine (what the window groups by):
  sound         a native sound the model makes (verified by listening / the tag tests)
  delivery      a delivery control that works reliably
  experimental  accepted by the model but weak or inconsistent (measured: often no different from a plain take)
  alias         another spelling RTTS turns into one of the above
  dropped       not supported by this engine: removed, never read out loud

Both bracket styles work everywhere: [laugh] and <laugh> are the same tag.
"""

# Chatterbox Turbo and Nano: their tokenizer's 19 added tokens (models\chatterbox-common\added_tokens.json, ids
# 50257-50275). Tag tests (benchmarks\checks\tag_ab.py, fixed seeds against untagged takes) decide sound / delivery
# / experimental; see docs\pytorch-voices-report.md "Tags".
TURBO_SOUND = ["laugh", "chuckle", "sigh", "gasp", "cough", "groan", "sniff", "shush", "clear throat"]
TURBO_STYLE = ["whispering", "narration", "angry", "happy", "sarcastic", "surprised", "fear", "crying", "dramatic",
               "advertisement"]
TURBO_ALIASES = {"whisper": "whispering", "cry": "crying", "sniffle": "sniff", "clearthroat": "clear throat",
                 "giggle": "chuckle", "laughing": "laugh", "scared": "fear", "surprise": "surprised",
                 "sad": "crying"}
# measured effect of each style tag. Tag tests 2026-11-30 (Turbo: 4 lines x 6 seeds per tag against 12 untagged
# takes per line; Cohen's d of acoustic measures, p < 0.005): [whispering] quieter (-1.65 SD loudness, voicing
# mostly kept: softer, not a true whisper); [dramatic] slower and longer (+1.37 SD length, -1.19 SD pace); the
# other eight: no measurable change beyond take-to-take variation (at most a slightly later first sound)
TURBO_STYLE_STATUS = {t: "experimental" for t in TURBO_STYLE}
TURBO_STYLE_STATUS.update(whispering="delivery", dramatic="delivery")
TURBO_STYLE_NOTE = {"whispering": "softer, quieter delivery (not a true whisper)",
                    "dramatic": "slower, more drawn-out delivery"}
# Nano, same tokens, same test: every style tag changed the delivery measurably (p < 0.005); most mainly slow it
# down. What was measured (whether it sounds like the emotion is for the ears: benchmarks/results/tag-ab-nano)
NANO_STYLE_NOTE = {"whispering": "a real whisper: quiet and breathy",
                   "dramatic": "much slower, drawn out", "angry": "slower, more forceful", "happy": "brighter tone",
                   "narration": "slower, more measured", "sarcastic": "slower, drawn out",
                   "surprised": "slower, breathier", "fear": "brighter, breathier, less even",
                   "crying": "slower, brighter", "advertisement": "slower, more deliberate"}

# Orpheus: its own 8 sound tags, and RTTS's spellings for them
ORPHEUS_SOUND = ["laugh", "chuckle", "sigh", "cough", "sniffle", "groan", "yawn", "gasp"]
ORPHEUS_ALIASES = {"laughing": "laugh", "giggle": "chuckle", "sniff": "sniffle", "sighing": "sigh"}

# Qwen3-TTS 1.7B: no sound tags; a tag becomes a style instruction for the whole message (tts_worker\engines\
# qwen3_engine.py TAG_STYLE)
QWEN_STYLE = {"laugh": "Laughing, amused.", "chuckle": "Amused, with a light chuckle.", "sigh": "Sighing, weary.",
              "gasp": "Surprised, gasping.", "groan": "Annoyed, groaning.", "cry": "Sad, close to tears.",
              "whisper": "Whispering quietly.", "yell": "Shouting loudly.", "angry": "Angry.", "sad": "Sad.",
              "happy": "Happy and excited.", "excited": "Very excited.", "crying": "Sad, close to tears.",
              "whispering": "Whispering quietly.", "surprised": "Surprised and curious.",
              "sarcastic": "Sarcastic, dry and unimpressed.", "fear": "Scared and nervous.", "dramatic": "Dramatic."}
# style instructions work for the whole message (the user rated Qwen 1.7B Vivian's emotion 5/5; [whispering] / [sad]
# measurably slower and softer); sound tags are no longer instructions when a recording exists (QWEN_FX below)
QWEN_STYLE_STATUS = {t: "delivery" for t in QWEN_STYLE}
# Qwen3-TTS can't make vocal sounds (measured: a [laugh] instruction gave amused speech, no laugh); these are played
# from recordings Chatterbox Turbo made in a voice like the speaker's (tts_worker/make_vocal_fx.py ->
# models/vocal-fx), between the spoken parts (tts_worker/engines/qwen3_engine.py FX_SOUNDS / FX_ALIASES)
QWEN_FX = ["laugh", "chuckle", "sigh", "cough", "gasp", "groan", "sniff", "clear throat", "shush"]
QWEN_FX_ALIASES = {"laughing": "laugh", "giggle": "chuckle", "sniffle": "sniff", "clearthroat": "clear throat",
                   "sighing": "sigh"}

# Lengths: a sound tag can carry a length after a colon, [laugh:long] (tts_worker\engines\base.py VARIANTS: these
# words, in these groups; an unknown word after the colon is ignored)
LENGTH_WORDS = {"short": ["short", "quick", "brief"], "long": ["long", "longer", "prolonged"],
                "fit": ["fit", "uncontrolled", "hysterical"], "native": ["native"]}
# Recorded takes per length, in every voice folder (tts_worker\make_vocal_fx.py LENGTHS: Chatterbox Turbo's own takes,
# each one performance; QWEN_FIT: the laughing fit, Qwen3-TTS 1.7B laughing in that speaker). Lengths of the takes
# made 2026-12-01 (benchmarks\results\vocal-fx-page). Qwen3-TTS plays them for any length; Chatterbox Turbo / Nano play
# them for a length and keep making plain [laugh] themselves (a repeated tag only carried Turbo's laugh to ~2.6 s,
# and inside a sentence barely longer than one tag). A length a voice has no takes of: Qwen plays the normal takes,
# Turbo makes the plain sound.
FX_LENGTH_NOTES = {
    ("laugh", "short"): "a quick laugh (about 0.5 s)",
    ("laugh", "long"): "a longer laugh (about 2.5-3.5 s)",
    ("laugh", "fit"): "laughing uncontrollably for several seconds (about 4-7 s)",
    ("chuckle", "short"): "a quick chuckle (about 0.3 s)",
    ("chuckle", "long"): "a longer chuckle (about 1-2 s)",
    ("sigh", "short"): "a short sigh (about 0.4 s)",
    ("sigh", "long"): "a long sigh (about 1-2.5 s)",
    ("cough", "short"): "a single short cough (about 0.4 s)",
    ("cough", "long"): "a few coughs (about 1-1.8 s)",
    ("cough", "fit"): "a coughing fit (about 2.5-4.5 s)",
    ("groan", "long"): "a longer groan (about 1-1.7 s)",
}
FIT_NAME = {"laugh": "uncontrolled", "cough": "fit"}       # the spelling the window shows for the longest one
# [laugh:native]: Qwen makes it itself (experimental, tts_worker\engines\qwen3_engine.py NATIVE)
QWEN_NATIVE = ["laugh"]
# Experimental improvisation (session 5, tts_worker\engines\qwen3_engine.py IMPROV / base.IMPROV_S): the model makes
# something new every time, so these are deliberately unpredictable
QWEN_IMPROV = [         # (lengths measured with benchmarks\checks\improv_probe.py, 4 voices, int8)
    ("random", "one of the ones below at random, a new draw every time (about 2-6 s)"),
    ("random:long", "two different ones in a row (about 5-10 s)"),
    ("sing", "a short la-la melody in the voice's language (about 2-4 s)"),
    ("jsing", "a melody in Japanese syllables (about 4-10 s, often the full 10 s)"),
    ("csing", "a melody in Chinese syllables (about 3-10 s)"),
    ("jchatter", "playful Japanese chatter, not a real conversation (about 3-5 s)"),
    ("cchatter", "playful Chinese chatter, not a real conversation (about 3-6 s)"),
    ("hum", "humming (about 2-7 s); [hum:native] is the same"),
]

GROUPS = [  # (key, name in the window, model ids it covers)
    ("turbo", "Chatterbox Turbo", ["chatterbox-turbo"]),
    ("nano", "Chatterbox Nano", ["chatterbox-nano"]),
    ("chatterbox", "Chatterbox", ["chatterbox"]),
    ("qwen17", "Qwen3-TTS 1.7B (and int8)", ["qwen3-1.7b", "qwen3-1.7b-int8"]),
    ("qwen06", "Qwen3-TTS 0.6B", ["qwen3-0.6b"]),
    ("orpheus", "Orpheus", ["orpheus"]),
    ("pocket", "Pocket TTS", ["pocket-tts"]),
    ("classic", "Kokoro, Piper, eSpeak", ["kokoro-best", "kokoro-fast", "piper-low", "piper-medium", "piper-high",
                                          "espeak"]),
]
STATUS_ORDER = ["sound", "length", "delivery", "experimental", "improv", "alias", "dropped"]
STATUS_NAMES = {"sound": "Sounds it makes", "length": "Longer or shorter sounds (a length after a colon)",
                "delivery": "Delivery (works reliably)",
                "experimental": "Delivery (weak or inconsistent: may seem to work only by chance)",
                "improv": "Experimental: improvised by the model (different every time, may be odd)",
                "alias": "Other spellings", "dropped": "Not supported (left out)"}


def all_tag_names():
    """Every tag name RTTS knows (any engine, any alias)."""
    names = set(TURBO_SOUND) | set(TURBO_STYLE) | set(TURBO_ALIASES) | set(ORPHEUS_SOUND) | set(ORPHEUS_ALIASES)
    return names | set(QWEN_STYLE) | {t.split(":")[0] for t, _w in QWEN_IMPROV}


def length_rows(how):
    """("length", "laugh:long", what it does) for every recorded length; `how` says how the engine plays it."""
    rows = []
    for (sound, length), what in sorted(FX_LENGTH_NOTES.items()):
        word = FIT_NAME.get(sound, "fit") if length == "fit" else length
        rows.append(("length", "%s:%s" % (sound, word), "%s, %s" % (what, how)))
    return rows


def group_for(model_id):
    return next((g for g in GROUPS if model_id in g[2]), GROUPS[0])[0]


def guide(group):
    """[(status, tag, what it does)] for one engine group, in window order."""
    rows = []
    known = all_tag_names()
    if group in ("turbo", "nano"):
        rows += [("sound", t, "makes the sound, where you put it") for t in TURBO_SOUND]
        for t in TURBO_STYLE:
            if group == "nano":
                rows.append(("delivery", t, NANO_STYLE_NOTE[t]))
                continue
            st = TURBO_STYLE_STATUS.get(t, "experimental")
            rows.append((st, t, TURBO_STYLE_NOTE.get(t) or "no measurable change in tests"))
        rows += [("alias", a, "= [%s]" % t) for a, t in sorted(TURBO_ALIASES.items())]
        rows += length_rows("a recorded take where you put it")
        used = set(TURBO_SOUND) | set(TURBO_STYLE) | set(TURBO_ALIASES)
    elif group == "chatterbox":
        rows.append(("delivery", "any tag", "no tags of its own: any tag makes the whole message more expressive "
                                            "(exaggeration 0.7)"))
        used = set()
    elif group in ("qwen17", "qwen06"):
        rows += [("sound", t, "a recorded sound, played where you put it (made by Chatterbox Turbo in a voice like "
                              "the speaker's)") for t in QWEN_FX]
        rows += [("alias", a, "= [%s]" % t) for a, t in sorted(QWEN_FX_ALIASES.items())]
        rows += length_rows("a recorded take where you put it")
        rows += [("experimental", "%s:native" % t, "Qwen makes the %s itself instead of playing a recording: a different "
                  "take every time, sometimes laughing speech or an unexpected sound" % t) for t in QWEN_NATIVE]
        caveat = "" if group == "qwen17" else " (0.6B takes no style instruction: more often spoken than sung)"
        rows += [("improv", t, w + caveat) for t, w in QWEN_IMPROV]
        used = set(QWEN_FX) | set(QWEN_FX_ALIASES) | {t.split(":")[0] for t, _w in QWEN_IMPROV}
        if group == "qwen17":
            for t, style in sorted(QWEN_STYLE.items()):
                if t not in used:
                    rows.append((QWEN_STYLE_STATUS.get(t, "experimental"), t,
                                 'sets the style of the whole message: "%s"' % style))
            used |= set(QWEN_STYLE)
    elif group == "orpheus":
        rows += [("sound", t, "makes the sound, where you put it") for t in ORPHEUS_SOUND]
        rows += [("alias", a, "= <%s>" % t) for a, t in sorted(ORPHEUS_ALIASES.items())]
        used = set(ORPHEUS_SOUND) | set(ORPHEUS_ALIASES)
    else:                                   # Pocket TTS, Kokoro / Piper / eSpeak: no tags
        used = set()
    rows += [("dropped", t, "left out (never read out loud)") for t in sorted(known - used)]
    return sorted(rows, key=lambda r: (STATUS_ORDER.index(r[0]), r[1] != "any tag", r[1]))


def unknown_words_note(group):
    """What happens to bracketed words RTTS doesn't know, like [AFK] (and to lengths the model can't do)."""
    if group in ("turbo", "nano"):
        return ("Other words in brackets, like [AFK], are left out too. A length after a colon ([laugh:long]) plays "
                "a recorded take of that length; the plain tags stay the model's own sounds.")
    lengths = "" if group in ("qwen17", "qwen06") else \
        " A length after a colon, like [laugh:long], is the plain tag here."
    if group in ("classic", "orpheus"):
        return "Other words in brackets, like [AFK], are spoken as typed." + lengths
    return "Other words in brackets, like [AFK], are left out too." + lengths
