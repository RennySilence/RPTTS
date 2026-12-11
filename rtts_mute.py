"""RPTTS speech muting (session 28): the user's own rules for leaving text out of speech, plus the built-in
roleplay actions (*like this*). No heavy imports: RTTS imports it at start.

A rule is {"mode", "marker", "close", "enabled", "note"}:
  - "start": the whole message is muted when it begins with `marker` ("//", "OOC:", "((")
  - "end":   the whole message is muted when it ends with `marker` ("-ooc", "))")
  - "both":  text from `marker` to `close` is left out, the rest is spoken ("((" ... "))", "[" ... "]", "~" ... "~")
Markers match whatever the letter case. Muting runs before translation and speech generation; the chat message
itself is never changed. Order (`mute`): whole-message rules on the message as typed, then roleplay actions, then
the "both" rules; spaces and the punctuation a removed part leaves behind are tidied only when something was removed,
so a message no rule touches comes back exactly as it went in.
"""

import json
import os
import re
from functools import lru_cache
from pathlib import Path

MODES = ("start", "end", "both")
MAX_MARKER = 24
MAX_RULES = 200

# RPTTS 0.9.2 phase 3: a roleplay action, "*adjusts her mask*": paired asterisks around anything but asterisks
# ("**bold**" included); an unpaired asterisk stays
RP_ACTION = re.compile(r"\*+[^*]*\*+")


class MuteRuleError(ValueError):
    pass


def tidy(text):
    """Spaces and punctuation after a part was taken out: "*nods*, sure." -> "sure.", "Hi *waves* ." -> "Hi."."""
    out = re.sub(r"\s+", " ", text).strip()
    out = re.sub(r"\s+([,.!?;:])", r"\1", out)
    return re.sub(r"^[,;:]+\s*", "", out)


def strip_actions(text):
    """Leave out roleplay actions (text between paired asterisks). Text without an asterisk is returned as it is."""
    if "*" not in text:
        return text
    return tidy(RP_ACTION.sub(" ", text))


def normalise(rule):
    """A clean copy of `rule`, or MuteRuleError (the message is shown to the user, translated)."""
    if not isinstance(rule, dict):
        raise MuteRuleError("not a rule")
    mode = rule.get("mode")
    if mode not in MODES:
        raise MuteRuleError("unknown mode")
    marker = str(rule.get("marker") or "").strip()
    close = str(rule.get("close") or "").strip() if mode == "both" else ""
    if not marker:
        raise MuteRuleError("the marker is empty")
    if mode == "both" and not close:
        raise MuteRuleError("the closing marker is empty")
    if len(marker) > MAX_MARKER or len(close) > MAX_MARKER:
        raise MuteRuleError("a marker can be at most %d characters" % MAX_MARKER)
    if any(c in "\r\n\t" for c in marker + close):
        raise MuteRuleError("a marker can't contain line breaks or tabs")
    return {"mode": mode, "marker": marker, "close": close, "enabled": bool(rule.get("enabled", True)),
            "note": str(rule.get("note") or "").strip()[:200]}


def key(rule):
    return (rule["mode"], rule["marker"].casefold(), rule["close"].casefold())


@lru_cache(maxsize=256)
def _pattern(mode, marker, close):
    m = re.escape(marker)
    if mode == "start":
        return re.compile(r"\A\s*" + m, re.IGNORECASE)
    if mode == "end":
        return re.compile(m + r"\s*\Z", re.IGNORECASE)
    if marker.casefold() == close.casefold():
        # the same marker opens and closes: pair them in order; a run of it counts as one ("**bold**" like actions)
        return re.compile("(?:%s)+.*?(?:%s)+" % (m, m), re.IGNORECASE | re.DOTALL)
    c = re.escape(close)
    first, second = (c, m) if len(close) > len(marker) else (m, c)      # the longer one first ("(" vs "((")
    return re.compile("(?P<a>%s)|(?P<b>%s)" % (first, second), re.IGNORECASE)


def _open_group(marker, close):
    return "b" if len(close) > len(marker) else "a"


def remove_spans(text, marker, close):
    """Text between `marker` and `close` left out, with nesting when they differ ("(a (b) c) d" -> " d"); an
    opening marker that is never closed and a closing marker without an opening one stay. Returns (text, removed)."""
    pat = _pattern("both", marker, close)
    if marker.casefold() == close.casefold():
        out, n = pat.subn(" ", text)
        return out, n > 0
    opener = _open_group(marker, close)
    spans, depth, start = [], 0, 0
    for mt in pat.finditer(text):
        if mt.lastgroup == opener:
            if depth == 0:
                start = mt.start()
            depth += 1
        elif depth:
            depth -= 1
            if depth == 0:
                spans.append((start, mt.end()))
    if not spans:
        return text, False
    parts, last = [], 0
    for a, b in spans:
        parts.append(text[last:a])
        parts.append(" ")
        last = b
    parts.append(text[last:])
    return "".join(parts), True


def whole_match(text, rule):
    """True when a "start" / "end" rule mutes the whole of `text`."""
    return bool(_pattern(rule["mode"], rule["marker"], "").search(text))


def mute(text, rules=(), actions=False):
    """(what is spoken, the rule that muted the whole message or None). Rules that are off are skipped."""
    rules = [r for r in rules if r.get("enabled", True)]
    for r in rules:
        if r["mode"] in ("start", "end") and whole_match(text, r):
            return "", r
    out = strip_actions(text) if actions else text
    changed = False
    for r in rules:
        if r["mode"] == "both":
            out, removed = remove_spans(out, r["marker"], r["close"])
            changed = changed or removed
    return (tidy(out) if changed else out), None


def describe(rule):
    """The markers as the list shows them."""
    if rule["mode"] == "both":
        return "%s ... %s" % (rule["marker"], rule["close"])
    return rule["marker"]


class MuteRules:
    """The user's rules, saved as JSON ({"version": 1, "rules": [...]}) in RPTTS's data folder."""

    def __init__(self, path):
        self.path = Path(path)
        self.rules = []
        self.load()

    def load(self):
        self.rules = []
        try:
            with open(self.path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            return
        seen = set()
        for r in (data.get("rules") if isinstance(data, dict) else None) or []:
            try:
                r = normalise(r)
            except MuteRuleError:
                continue
            if key(r) not in seen and len(self.rules) < MAX_RULES:
                seen.add(key(r))
                self.rules.append(r)

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        part = self.path.with_name(self.path.name + ".part")
        with open(part, "w", encoding="utf-8") as f:
            json.dump({"version": 1, "rules": self.rules}, f, ensure_ascii=False, indent=1)
        os.replace(part, self.path)

    def active(self):
        return [r for r in self.rules if r["enabled"]]

    def put(self, new, old=None):
        """Add `new`, or replace `old` with it. MuteRuleError when unusable or a duplicate."""
        new = normalise(new)
        for r in self.rules:
            if r is not old and key(r) == key(new):
                raise MuteRuleError("the same rule is already in the list")
        if old is not None and old in self.rules:
            self.rules[self.rules.index(old)] = new
        elif len(self.rules) >= MAX_RULES:
            raise MuteRuleError("the list is full (%d rules)" % MAX_RULES)
        else:
            self.rules.append(new)
        return new

    def remove(self, rule):
        if rule in self.rules:
            self.rules.remove(rule)

    def set_enabled(self, rule, on):
        if rule in self.rules:
            rule["enabled"] = bool(on)
