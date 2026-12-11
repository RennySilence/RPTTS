r"""Writes THIRD_PARTY_LICENSES.txt: the software packed into RPTTS.exe, with each licence in full.

    .venv\Scripts\python.exe -I installer\third_party_licenses.py <exe folder> <output file>

make_installer.ps1 runs it on the exe it has just built (build\installer\RPTTS) and the installer puts the file next
to RPTTS.exe. The Python packages are read from the exe's own archive (PyInstaller's reader), their licence files
from .venv (the environment the exe is built from), and the Python runtime's licences from the Python installation
.venv was made from. It stops with an error when a packed library has no licence text here, so a new dependency
can't reach a release without its notice.
"""
import hashlib
import html.parser
import importlib.metadata as md
import json
import pathlib
import re
import ssl
import sys
import textwrap
import zlib

from PyInstaller.archive.readers import CArchiveReader

ROOT = pathlib.Path(__file__).resolve().parent.parent
REPO = "https://github.com/RennySilence/RPTTS"
RULE = "=" * 100
BIG = 100_000            # licence files larger than this are referred to (they ship in the exe folder), not copied

# Packed packages whose wheel has no licence file: the licence their metadata names, whose text is taken from another
# packed package (the same standard text).
NO_FILE = {"flatbuffers": ("Apache-2.0", "packaging", "LICENSE.APACHE")}
# Packed packages whose wheel has no licence file and whose licence names its own copyright holder: the text from the
# project's repository (copied below)
FROM_REPO = {"espeakng-loader": "github.com/thewh1teagle/espeakng-loader"}
# Licence names where the package's metadata gives none, or the whole text instead of a name
LABEL = {"phonemizer": "GPL-3.0-or-later", "kokoro-onnx": "MIT", "pynput": "LGPL-3.0", "onnxruntime": "MIT",
         "flatbuffers": "Apache-2.0", "espeakng-loader": "MIT"}
# GPL / LGPL packages: where their source code is
SOURCE = {"phonemizer": "https://github.com/bootphon/phonemizer (this version: https://pypi.org/project/phonemizer/{v}/)",
          "pynput": "https://github.com/moses-palmer/pynput (this version: https://pypi.org/project/pynput/{v}/)"}
LICENCE_FILE = re.compile(r"(^|/)(LICEN[CS]E|COPYING|NOTICE|ThirdPartyNotices)[^/]*$", re.I)


def fail(text):
    sys.exit("[third_party_licenses] " + text)


def read(path):
    text = pathlib.Path(path).read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")
    return "\n".join(line.rstrip() for line in text.split("\n")).strip("\n")


def packed_distributions(exe_dir):
    """{distribution name: top-level modules} for the packages in RPTTS.exe's archive and its _internal folder."""
    names = set(CArchiveReader(str(exe_dir / "RPTTS.exe")).open_embedded_archive("PYZ.pyz").toc)
    names |= {p.name.split(".")[0] for p in (exe_dir / "_internal").iterdir()}   # data folders, extension modules
    owners = md.packages_distributions()
    found = {}
    for top in sorted({n.split(".")[0] for n in names}):
        if top in sys.stdlib_module_names:
            continue
        for dist in owners.get(top, []):
            found.setdefault(dist, set()).add(top)
    return found


def licence_files(dist):
    files = [f for f in dist.files or [] if LICENCE_FILE.search(str(f).replace("\\", "/"))
             and not str(f).endswith(".py")]
    in_dist_info = [f for f in files if ".dist-info" in str(f)]
    return in_dist_info or files                 # numpy keeps copies in both places: the dist-info set is complete


def known(text):
    """The name of a standard licence text, for "the same text as" notes."""
    if "GNU LESSER GENERAL PUBLIC LICENSE" in text and "Version 3" in text:
        return "the GNU Lesser General Public License version 3"
    if "GNU GENERAL PUBLIC LICENSE" in text and "Version 3, 29 June 2007" in text:
        return "the GNU General Public License version 3"
    if "Apache License" in text and "Version 2.0, January 2004" in text:
        return "the Apache License 2.0"
    return ""


def project_url(dist):
    if dist.metadata.get("Home-page"):
        return dist.metadata["Home-page"]
    urls = dict(u.split(",", 1) for u in dist.metadata.get_all("Project-URL") or [] if "," in u)
    urls = {k.strip().lower(): v.strip() for k, v in urls.items()}
    return next((urls[k] for k in ("homepage", "repository", "source", "documentation") if k in urls), "")


def label(dist):
    name = dist.metadata["Name"]
    if name in LABEL:
        return LABEL[name]
    text = dist.metadata.get("License-Expression") or dist.metadata.get("License") or ""
    if text and "\n" not in text.strip() and len(text) < 60:
        return text.strip()
    classifiers = [c.split("::")[-1].strip() for c in dist.metadata.get_all("Classifier") or []
                   if c.startswith("License ::")]
    return "; ".join(classifiers) or "not stated in the package"


class Incorporated(html.parser.HTMLParser):
    """The "Licenses and Acknowledgements for Incorporated Software" part of Python's license.html, as text."""
    START = "licenses-and-acknowledgements-for-incorporated-software"

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.depth = 0                   # <section> nesting inside that part; 0 = outside it
        self.anchor = 0                  # inside a heading's "¶" link
        self.pre = False
        self.buf, self.out = [], []

    def flush(self):
        text = " ".join("".join(self.buf).split())
        self.buf = []
        if text:
            self.out.append(textwrap.fill(text, 100, break_long_words=False, break_on_hyphens=False))

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "section":
            if self.depth or attrs.get("id") == self.START:
                self.depth += 1
        elif not self.depth:
            return
        elif tag == "a" and "headerlink" in (attrs.get("class") or ""):
            self.anchor += 1
        elif tag in ("p", "li", "h2", "h3", "h4", "pre"):
            self.flush()
            self.pre = tag == "pre"

    def handle_endtag(self, tag):
        if not self.depth:
            return
        if tag == "section":
            self.flush()
            self.depth -= 1
        elif tag == "a" and self.anchor:
            self.anchor -= 1
        elif tag == "pre":
            self.out.append("".join(self.buf).strip("\n"))
            self.buf, self.pre = [], False
        elif tag in ("h2", "h3", "h4"):
            title = " ".join("".join(self.buf).split())
            self.buf = []
            self.out.append(title + "\n" + "-" * len(title))
        elif tag in ("p", "li"):
            self.flush()

    def handle_data(self, data):
        if self.depth and not self.anchor:
            self.buf.append(data)


def python_texts():
    base = pathlib.Path(sys.base_prefix)
    lic, page = base / "LICENSE.txt", base / "Doc" / "html" / "license.html"
    for p in (lic, page):
        if not p.is_file():
            fail("%s is missing: build with a python.org Python 3 (it has both files)." % p)
    parser = Incorporated()
    parser.feed(page.read_text(encoding="utf-8", errors="replace"))
    if not parser.out:
        fail("Python's license.html has no incorporated-software part (its layout changed?).")
    return read(lic), "\n\n".join(parser.out)


def tcl_tk_version():
    try:
        import tkinter
        return tkinter.Tcl().eval("info patchlevel")
    except Exception:
        return "8.6"


def espeak_version(dll):
    found = sorted(set(re.findall(rb"(?<![0-9.])1\.[0-9]{2}\.[0-9]+(?![0-9.])", dll.read_bytes())))
    return found[0].decode() if len(found) == 1 else "(version not found)"


def main():
    if len(sys.argv) != 3:
        fail("usage: third_party_licenses.py <exe folder> <output file>")
    exe_dir, out = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
    internal = exe_dir / "_internal"
    if not (exe_dir / "RPTTS.exe").is_file():
        fail("no RPTTS.exe in %s" % exe_dir)
    version = re.search(r'(?m)^RPTTS_VERSION\s*=\s*"([^"]+)"', (ROOT / "RTTS.py").read_text(encoding="utf-8"))[1]
    release = re.search(r'(?m)^RPTTS_RELEASE\s*=\s*"([^"]+)"', (ROOT / "RTTS.py").read_text(encoding="utf-8"))[1]
    source = "tag v%s" % release
    # a test build's edition (build_exe.ps1 -Edition bakes it into the exe): its own version and its own source tag,
    # v<release>-<edition id> on the public repository's branch of that name (never a release, so never an update)
    edition = internal / "rptts-edition.json"
    if edition.is_file():
        ed = json.loads(edition.read_text(encoding="utf-8"))
        if not (re.fullmatch(r"[a-z0-9][a-z0-9-]{0,39}", ed.get("id", ""))
                and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 ]{0,29}", ed.get("name", ""))):
            fail("%s isn't a valid edition" % edition)
        version = "%s %s" % (version, ed["name"])
        source = "tag v%s-%s, branch %s" % (release, ed["id"], ed["id"])

    # sounddevice ships PortAudio for every platform; make_installer.ps1 keeps the one the exe loads
    pa = internal / "_sounddevice_data" / "portaudio-binaries"
    pa_dlls = sorted(p.name for p in pa.glob("*.dll")) if pa.is_dir() else []
    if [n for n in pa_dlls if n != "libportaudio64bit.dll"] or list(pa.glob("*.dylib")):
        fail("%s holds PortAudio builds RPTTS doesn't use (ASIO ones include Steinberg's SDK, which this file doesn't "
             "cover): make_installer.ps1 removes them; run it rather than this script on its own." % pa)

    dists = packed_distributions(exe_dir)
    entries, texts, seen = [], {}, {}
    for name in sorted(dists, key=str.lower):
        dist = md.distribution(name)
        meta_name = dist.metadata["Name"]
        files, refs = [], []
        for f in licence_files(dist):
            path = pathlib.Path(dist.locate_file(f))
            if path.stat().st_size > BIG:
                shipped = internal / pathlib.Path(str(f))
                if not shipped.is_file():
                    fail("%s's %s is too long to copy here and isn't in the exe folder." % (meta_name, f))
                refs.append("_internal\\" + str(f).replace("/", "\\"))
            else:
                files.append((str(f).replace("\\", "/"), read(path)))
        if not files and meta_name in NO_FILE:
            lic_name, donor, donor_file = NO_FILE[meta_name]
            donor_dist = md.distribution(donor)
            match = [f for f in donor_dist.files or [] if str(f).replace("\\", "/").endswith("/" + donor_file)]
            if not match:
                fail("no %s text for %s (looked in %s's %s)." % (lic_name, meta_name, donor, donor_file))
            files.append(("%s licence text (from %s's %s)" % (lic_name, donor, donor_file),
                          read(donor_dist.locate_file(match[0]))))
        if not files and meta_name in FROM_REPO:
            files.append(("LICENSE from %s (the package has no licence file)" % FROM_REPO[meta_name],
                          REPO_TEXTS[meta_name]))
        if not files:
            fail("%s %s is packed in RPTTS.exe but has no licence file: add it to NO_FILE or FROM_REPO in %s."
                 % (meta_name, dist.version, pathlib.Path(__file__).name))
        entries.append({"name": meta_name, "version": dist.version, "label": label(dist), "files": files,
                        "refs": refs, "url": project_url(dist)})

    by_name = {e["name"]: e for e in entries}
    gpl_name = "the GNU General Public License version 3"       # phonemizer's copy first: eSpeak NG refers to it
    gpl = next((t for e in sorted(entries, key=lambda e: e["name"] != "phonemizer")
                for _, t in e["files"] if known(t) == gpl_name), None)
    espeak_dll = internal / "espeakng_loader" / "espeak-ng.dll"
    if espeak_dll.is_file() and not gpl:
        fail("eSpeak NG is packed but no GPL-3.0 text was found among the packed packages.")
    py_licence, py_incorporated = python_texts()
    tk = tcl_tk_version()
    pyver = sys.version.split()[0]

    w = []
    title = "RPTTS %s: third-party software in RPTTS.exe" % version
    w += [title, "=" * len(title), "",
          "Written by installer/third_party_licenses.py when the installer is built.", ""]
    w += textwrap.wrap(
        "RPTTS's own code is under the MIT licence (LICENSE.txt, from RTTS). RPTTS.exe and its _internal folder also "
        "contain the software listed below; each part keeps its own licence, and the full texts follow the list.", 116)
    w += [""] + textwrap.wrap(
        "Not in RPTTS.exe: the voice engines, character voices and translator are set up by the installer from their "
        "original sources (PyPI, the PyTorch index, GitHub) into their own environments (the .venv-* folders), where "
        "each package keeps its licence files. Voice and translation models download from their original sources "
        "the first time they are used. README.html (\"Links and licences\") lists them.", 116)
    w += ["", "Source code (GPL and LGPL parts)", "--------------------------------"]
    w += textwrap.wrap(
        "phonemizer and eSpeak NG are under the GNU General Public License version 3 or later, and pynput under the "
        "GNU Lesser General Public License version 3. Because RPTTS.exe includes them, RPTTS.exe as a whole is "
        "distributed under the terms of the GPL version 3; RPTTS's own source code is MIT and can be used under the "
        "MIT licence on its own. The source code:", 116)
    w.append("- RPTTS %s: %s (%s)" % (version, REPO, source))
    for name in ("phonemizer", "pynput"):
        if name in by_name:
            w.append("- %s %s: %s" % (name, by_name[name]["version"], SOURCE[name].format(v=by_name[name]["version"])))
    if espeak_dll.is_file():
        ev = espeak_version(espeak_dll)
        loader = by_name.get("espeakng-loader", {}).get("version", "?")
        w.append("- eSpeak NG %s (espeak-ng.dll and espeak-ng-data): https://github.com/espeak-ng/espeak-ng (tag %s),"
                 % (ev, ev))
        w.append("  built by espeakng-loader %s: https://github.com/thewh1teagle/espeakng-loader" % loader)
    w += textwrap.wrap(
        "To use a changed version of one of them, run RPTTS from its source code with that version installed (README, "
        "\"Build it yourself\"), or build RPTTS.exe with it (build.bat).", 116)

    def item(text):
        w.extend(textwrap.wrap(text, 116, initial_indent="- ", subsequent_indent="  ", break_on_hyphens=False))

    w += ["", "What RPTTS.exe contains", "-----------------------"]
    item("Python %s (python313.dll, base_library.zip and the .pyd and .dll files in _internal), with OpenSSL %s, "
         "zlib %s, libffi, bzip2, XZ, expat, mpdecimal and the Microsoft C/C++ runtime: PSF-2.0 and the licences of "
         "the software Python includes" % (pyver, ssl.OPENSSL_VERSION.split()[1], zlib.ZLIB_RUNTIME_VERSION))
    item("Tcl/Tk %s (tkinter, _tcl_data, _tk_data): the Tcl/Tk licence (BSD-style; its text is in Python's below)" % tk)
    for e in entries:
        if e["name"] == "espeakng-loader":
            item("espeakng-loader %s: MIT (its loader code); the eSpeak NG files it carries are listed below"
                 % e["version"])
        else:
            item("%s %s: %s" % (e["name"], e["version"], e["label"]))
    if pa_dlls:
        item("PortAudio (libportaudio64bit.dll, from sounddevice): MIT")
    if espeak_dll.is_file():
        item("eSpeak NG %s (espeak-ng.dll and espeak-ng-data, from espeakng-loader): GPL-3.0-or-later"
             % espeak_version(espeak_dll))
    item("PyInstaller's bootloader (the start of RPTTS.exe): GPL-2.0-or-later with the bootloader exception, which "
         "allows distributing it with programs under any licence: https://pyinstaller.org")
    item("The Space Mono font (assets\\fonts): SIL Open Font License 1.1, in FONT-LICENSE.txt")

    def section(heading, url, lic, body_parts):
        w.extend(["", "", RULE, heading])
        if url:
            w.append(url)
        w.append("Licence: " + lic)
        w.append("-" * 100)
        for part_title, text in body_parts:
            digest = hashlib.sha256(text.encode()).hexdigest()
            if part_title:
                w.extend(["", "[%s]" % part_title])
            if digest in seen:
                name = known(text)
                w.extend(["", "(The same text as in the %s section above%s.)"
                          % (seen[digest], ": " + name if name else "")])
            else:
                seen[digest] = heading
                w.extend(["", text])

    section("Python %s" % pyver, "https://www.python.org", "PSF-2.0 and the licences below",
            [("Python's LICENSE.txt (Windows)", py_licence),
             ("Software incorporated in Python (from Python's documentation, license.html)", py_incorporated)])
    for e in entries:
        parts = list(e["files"])
        for ref in e["refs"]:
            parts.append(("", "Also: %s (shipped with RPTTS; too long to copy here)." % ref))
        if e["name"] == "espeakng-loader":
            parts.append(("", textwrap.fill(
                "This MIT licence covers the package's loader code. The eSpeak NG files it carries are under the GPL "
                "version 3 or later (see eSpeak NG below).", 116)))
        url = e["url"] or ("https://" + FROM_REPO[e["name"]] if e["name"] in FROM_REPO else "")
        section("%s %s" % (e["name"], e["version"]), url, e["label"], parts)
    if pa_dlls:
        section("PortAudio", "http://www.portaudio.com", "MIT", [("", PORTAUDIO)])
    if espeak_dll.is_file():
        note = textwrap.fill(
            "eSpeak NG's source also carries COPYING.UCD (Unicode data and software), COPYING.BSD2 (named in its README "
            "for getopt.c, the getopt support on Windows, from NetBSD) and COPYING.APACHE (the Apache License 2.0, "
            "whose text is above). The first two follow, in case the library includes those parts.", 116)
        section("eSpeak NG %s" % espeak_version(espeak_dll), "https://github.com/espeak-ng/espeak-ng",
                "GPL-3.0-or-later", [("GNU General Public License version 3", gpl), ("", note),
                                     ("eSpeak NG's COPYING.UCD", ESPEAK_UCD), ("eSpeak NG's COPYING.BSD2", ESPEAK_BSD2)])

    out.write_text("\n".join(w).rstrip() + "\n", encoding="utf-8", newline="\n")
    print("Wrote %s (%d packages, %d KB)" % (out, len(entries), out.stat().st_size // 1024))


PORTAUDIO = """PortAudio Portable Real-Time Audio Library
Copyright (c) 1999-2006 Ross Bencina and Phil Burk

Permission is hereby granted, free of charge, to any person obtaining
a copy of this software and associated documentation files
(the "Software"), to deal in the Software without restriction,
including without limitation the rights to use, copy, modify, merge,
publish, distribute, sublicense, and/or sell copies of the Software,
and to permit persons to whom the Software is furnished to do so,
subject to the following conditions:

The above copyright notice and this permission notice shall be
included in all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND,
EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF
MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT.
IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR
ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF
CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION
WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.

The text above constitutes the entire PortAudio license; however,
the PortAudio community also makes the following non-binding requests:

Any person wishing to distribute modifications to the Software is
requested to send the modifications to the original developer so that
they can be incorporated into the canonical version. It is also
requested that these non-binding requests be included along with the
license above."""

# github.com/thewh1teagle/espeakng-loader, LICENSE (its wheels on PyPI don't include it)
REPO_TEXTS = {"espeakng-loader": """MIT License

Copyright (c) 2025 thewh1teagle

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE."""}

# github.com/espeak-ng/espeak-ng at tag 1.52.0 (the eSpeak NG that espeakng-loader 0.2.4 builds): COPYING.UCD
ESPEAK_UCD = """Unicode Data Files include all data files under the directories
http://www.unicode.org/Public/, http://www.unicode.org/reports/,
http://www.unicode.org/cldr/data/, http://source.icu-project.org/repos/icu/, and
http://www.unicode.org/utility/trac/browser/.

Unicode Data Files do not include PDF online code charts under the
directory http://www.unicode.org/Public/.

Software includes any source code published in the Unicode Standard
or under the directories
http://www.unicode.org/Public/, http://www.unicode.org/reports/,
http://www.unicode.org/cldr/data/, http://source.icu-project.org/repos/icu/, and
http://www.unicode.org/utility/trac/browser/.

NOTICE TO USER: Carefully read the following legal agreement.
BY DOWNLOADING, INSTALLING, COPYING OR OTHERWISE USING UNICODE INC.'S
DATA FILES ("DATA FILES"), AND/OR SOFTWARE ("SOFTWARE"),
YOU UNEQUIVOCALLY ACCEPT, AND AGREE TO BE BOUND BY, ALL OF THE
TERMS AND CONDITIONS OF THIS AGREEMENT.
IF YOU DO NOT AGREE, DO NOT DOWNLOAD, INSTALL, COPY, DISTRIBUTE OR USE
THE DATA FILES OR SOFTWARE.

COPYRIGHT AND PERMISSION NOTICE

Copyright © 1991-2018 Unicode, Inc. All rights reserved.
Distributed under the Terms of Use in http://www.unicode.org/copyright.html.

Permission is hereby granted, free of charge, to any person obtaining
a copy of the Unicode data files and any associated documentation
(the "Data Files") or Unicode software and any associated documentation
(the "Software") to deal in the Data Files or Software
without restriction, including without limitation the rights to use,
copy, modify, merge, publish, distribute, and/or sell copies of
the Data Files or Software, and to permit persons to whom the Data Files
or Software are furnished to do so, provided that either
(a) this copyright and permission notice appear with all copies
of the Data Files or Software, or
(b) this copyright and permission notice appear in associated
Documentation.

THE DATA FILES AND SOFTWARE ARE PROVIDED "AS IS", WITHOUT WARRANTY OF
ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE
WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND
NONINFRINGEMENT OF THIRD PARTY RIGHTS.
IN NO EVENT SHALL THE COPYRIGHT HOLDER OR HOLDERS INCLUDED IN THIS
NOTICE BE LIABLE FOR ANY CLAIM, OR ANY SPECIAL INDIRECT OR CONSEQUENTIAL
DAMAGES, OR ANY DAMAGES WHATSOEVER RESULTING FROM LOSS OF USE,
DATA OR PROFITS, WHETHER IN AN ACTION OF CONTRACT, NEGLIGENCE OR OTHER
TORTIOUS ACTION, ARISING OUT OF OR IN CONNECTION WITH THE USE OR
PERFORMANCE OF THE DATA FILES OR SOFTWARE.

Except as contained in this notice, the name of a copyright holder
shall not be used in advertising or otherwise to promote the sale,
use or other dealings in these Data Files or Software without prior
written authorization of the copyright holder."""

# the same tag: COPYING.BSD2
ESPEAK_BSD2 = """Redistribution and use in source and binary forms, with or without
modification, are permitted provided that the following conditions
are met:
1. Redistributions of source code must retain the above copyright
   notice, this list of conditions and the following disclaimer.
2. Redistributions in binary form must reproduce the above copyright
   notice, this list of conditions and the following disclaimer in the
   documentation and/or other materials provided with the distribution.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS
``AS IS'' AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED
TO, THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR
PURPOSE ARE DISCLAIMED.  IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS
BE LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR
CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF
SUBSTITUTE GOODS OR SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS
INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN
CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE)
ARISING IN ANY WAY OUT OF THE USE OF THIS SOFTWARE, EVEN IF ADVISED OF THE
POSSIBILITY OF SUCH DAMAGE."""

if __name__ == "__main__":
    main()
