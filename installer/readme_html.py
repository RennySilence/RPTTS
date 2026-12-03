"""README.md -> README.html for the installed copy of RPTTS (make_installer.ps1 runs it; RPTTS.iss installs the result).

    <python with markdown-it-py> -I installer\\readme_html.py README.md <output folder>

Writes <output folder>\\README.html and copies the pictures it shows into <output folder>\\docs\\images, so the README
works offline from the Start menu. Headings get GitHub's anchor ids (the README's own links use them), GitHub's
"> [!NOTE]" boxes are kept, LICENSE and THIRD_PARTY_LICENSES.txt point at the installed files, and other links into
the repository go to GitHub. Light and dark follow Windows. No scripts.

markdown-it-py is in the voice engines' environments (.venv-pocket / -chatterbox / -qwen3tts); RTTS's own .venv
doesn't need it, so it isn't added there.
"""
import html
import re
import shutil
import sys
from pathlib import Path

from markdown_it import MarkdownIt

REPO = "https://github.com/RennySilence/RPTTS/blob/main/"
INSTALLED = {"LICENSE": "LICENSE.txt",           # repository file -> its name in the installed folder
             "THIRD_PARTY_LICENSES.txt": "THIRD_PARTY_LICENSES.txt"}
IMAGE = re.compile(r"""docs/images/[\w.\-]+\.(?:png|gif|jpg|jpeg|svg)""")
ALERT = re.compile(r"<blockquote>\s*<p>\[!(NOTE|TIP|IMPORTANT|WARNING|CAUTION)\]\s*")

CSS = """
:root { color-scheme: light dark; --bg: #f6f8fb; --fg: #1d2738; --muted: #56657a; --line: #d5dce6;
        --card: #ffffff; --accent: #0f8f74; --code: #eef2f7; }
@media (prefers-color-scheme: dark) {
  :root { --bg: #151c29; --fg: #f2f6fc; --muted: #aabbd0; --line: #2d3a50; --card: #1d2738; --accent: #61e4c4;
          --code: #243149; }
}
body { margin: 0; background: var(--bg); color: var(--fg); font: 15px/1.6 "Segoe UI", system-ui, sans-serif; }
main { max-width: 920px; margin: 0 auto; padding: 28px 28px 60px; }
h1 { font-size: 30px; margin: 8px 0 12px; }
h2 { font-size: 22px; margin: 36px 0 10px; padding-bottom: 6px; border-bottom: 1px solid var(--line); }
h3 { font-size: 17px; margin: 26px 0 8px; }
a { color: var(--accent); }
p, li { max-width: 860px; }
code { background: var(--code); padding: 1px 5px; border-radius: 4px; font: 13px Consolas, monospace; }
pre code { display: block; padding: 10px 12px; overflow-x: auto; }
table { border-collapse: collapse; margin: 12px 0 18px; background: var(--card); font-size: 14px; }
th, td { border: 1px solid var(--line); padding: 6px 10px; text-align: left; vertical-align: top; }
th { background: var(--code); }
img { max-width: 100%; height: auto; border-radius: 6px; }
blockquote { margin: 14px 0; padding: 8px 14px; border-left: 4px solid var(--line); color: var(--muted); }
blockquote.alert { border-left-color: var(--accent); background: var(--card); color: var(--fg); }
blockquote.alert .label { display: block; font-weight: 600; color: var(--accent); }
.foot { margin-top: 40px; color: var(--muted); font-size: 13px; }
"""


def slug(text, seen):
    """GitHub's heading anchors: lower case, punctuation dropped (letters, digits, spaces, - and _ kept),
    spaces -> '-', then -1, -2 ... for repeats."""
    s = re.sub(r"[^\w\- ]", "", text.strip().lower()).replace(" ", "-")
    n = seen.get(s, 0)
    seen[s] = n + 1
    return s if n == 0 else "%s-%d" % (s, n)


def link(url):
    if not url or url.startswith(("#", "http://", "https://", "mailto:")) or IMAGE.fullmatch(url):
        return url
    if url in INSTALLED:
        return INSTALLED[url]
    return REPO + url.lstrip("./")


def main():
    src, out = Path(sys.argv[1]), Path(sys.argv[2])
    text = src.read_text(encoding="utf-8")
    md = MarkdownIt("commonmark", {"html": True}).enable("table").enable("strikethrough")
    tokens = md.parse(text)
    seen = {}
    title = "RPTTS"
    for i, tok in enumerate(tokens):
        if tok.type == "heading_open":
            inline = tokens[i + 1]
            words = "".join(c.content for c in (inline.children or []) if c.type in ("text", "code_inline"))
            tok.attrSet("id", slug(words, seen))
            if tok.tag == "h1" and title == "RPTTS":
                title = words
    body = md.renderer.render(tokens, md.options, {})
    # every link, from Markdown or from the README's raw HTML
    body = re.sub(r'href="([^"]*)"', lambda m: 'href="%s"' % html.escape(link(html.unescape(m.group(1)))), body)
    body = ALERT.sub(lambda m: '<blockquote class="alert"><p><span class="label">%s</span>' % m.group(1).title(), body)
    page = ("<!DOCTYPE html>\n<html lang=\"en\">\n<head>\n<meta charset=\"utf-8\">\n"
            "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">\n"
            "<title>%s</title>\n<style>%s</style>\n</head>\n<body>\n<main>\n%s"
            "<p class=\"foot\">This is the README that came with RPTTS. The latest one is on "
            "<a href=\"https://github.com/RennySilence/RPTTS#readme\">GitHub</a>.</p>\n</main>\n</body>\n</html>\n"
            % (html.escape(title), CSS, body))
    out.mkdir(parents=True, exist_ok=True)
    (out / "README.html").write_text(page, encoding="utf-8")
    images = sorted(set(IMAGE.findall(text)))
    for rel in images:
        dest = out / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src.parent / rel, dest)
    print("README.html written to %s (%d pictures)" % (out, len(images)))


if __name__ == "__main__":
    main()
