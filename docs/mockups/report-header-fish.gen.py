"""Generate report-header-fish.html: the report header with the website's fish, four treatments.

Reads the shipped theme files and the website's fish SVGs, inlines them, and draws every
treatment with the same five project names, in light and dark, at desktop and phone width.

    .venv/bin/python docs/mockups/report-header-fish.gen.py
"""

from __future__ import annotations

import base64
import html
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WEBSITE = ROOT.parent / "bristlenose-website" / "assets"
OUT = Path(__file__).with_suffix("").with_suffix(".html")

THEME_FILES = [
    "bristlenose/theme/tokens.css",
    "bristlenose/theme/tokens-typography.css",
    "bristlenose/theme/colors/palette-default.css",
    "bristlenose/theme/atoms/logo.css",
]

NAMES = [
    "IKEA kitchen planner usability",
    "キッチンプランナーのユーザビリティ調査",
    "مقابلات المستخدمين: تطبيق المطبخ",
    "H1 Ünïcødé 日本語 عربي 🫙",
    "Q3 onboarding diary study for first-week activation",
]

# Shipped strings (bristlenose/locales/en/common.json, header.*).
DOC_TITLE = "Research Report"
META = "4 sessions, 4 participants"

TREATMENTS = [
    ("t0", "Today", "the photographic pleco, logotype and name in one run"),
    ("t1", "1 · Eyebrow", "logotype small, tracked, muted, on its own line"),
    ("t2", "2 · Weight and tone", "one line; logotype strong and muted, name regular"),
    ("t3", "3 · Separator", "one line; a hairline rule between them"),
    ("t4", "4 · Fish only", "no logotype in the header; the fish carries it"),
]


def data_uri(path: Path, mime: str) -> str:
    return "data:" + mime + ";base64," + base64.b64encode(path.read_bytes()).decode("ascii")


def theme_css() -> str:
    blocks = []
    for rel in THEME_FILES:
        text = (ROOT / rel).read_text(encoding="utf-8")
        n = text.count("\n") + 1
        blocks.append("/* ════ " + rel + " — lines 1–" + str(n) + " ════ */\n" + text)
    return "\n".join(blocks)


FISH = {
    "light": data_uri(WEBSITE / "brand-fish-light.svg", "image/svg+xml"),
    "dark": data_uri(WEBSITE / "brand-fish-dark.svg", "image/svg+xml"),
}
PHOTO = {
    "light": data_uri(ROOT / "bristlenose/theme/images/bristlenose.png", "image/png"),
    "dark": data_uri(ROOT / "bristlenose/theme/images/bristlenose-dark.png", "image/png"),
}


def header(tid: str, name: str, scheme: str) -> str:
    esc = html.escape(name)
    if tid == "t0":
        logo = '<span class="report-logo photo" role="img" aria-label="Bristlenose logo"></span>'
        title = (
            '<span class="header-title"><span class="header-logotype">Bristlenose</span> '
            '<span class="header-project">' + esc + "</span></span>"
        )
    else:
        logo = '<span class="fish" role="img" aria-label="Bristlenose logo"></span>'
        logotype = "" if tid == "t4" else '<span class="header-logotype">Bristlenose</span>'
        title = (
            '<span class="header-title">' + logotype
            + '<bdi class="header-project">' + esc + "</bdi></span>"
        )
    return (
        '<div class="report-header ' + tid + '"><div class="header-left">'
        '<a class="report-logo-link">' + logo + "</a>" + title + "</div>"
        '<div class="header-right"><span class="header-doc-title">' + DOC_TITLE + "</span>"
        '<span class="header-meta">' + META + "</span></div></div><hr>"
    )


def frame(tid: str, scheme: str, width: int) -> str:
    rows = "".join('<div class="hdr-row">' + header(tid, n, scheme) + "</div>" for n in NAMES)
    label = scheme + " · " + str(width) + " px"
    return (
        '<figure class="frame s-' + scheme + '" style="color-scheme:' + scheme + ";width:" + str(width) + 'px">'
        '<figcaption class="chrome">' + label + "</figcaption>"
        '<div class="page">' + rows + "</div></figure>"
    )


TREATMENT_CSS = """
/* ════ mockup: the four treatments (proposed, not shipped) ════ */
.fish { width: 44px; height: 44px; flex-shrink: 0; display: block;
        background: center/contain no-repeat; }
.report-header:not(.t0) .header-left { align-items: center; }
.t1 .header-title { display: flex; flex-direction: column; gap: 2px; }
.t1 .header-logotype {
    font-size: var(--bn-text-caption); font-weight: var(--bn-weight-emphasis);
    letter-spacing: 0.08em; text-transform: uppercase; color: var(--bn-colour-muted);
}
.t2 .header-logotype { font-weight: var(--bn-weight-strong); color: var(--bn-colour-muted); }
.t2 .header-logotype::after { content: " "; }
.t3 .header-logotype { color: var(--bn-colour-muted); }
.t3 .header-project {
    border-left: 1px solid var(--bn-colour-border);
    margin-left: 0.55em; padding-left: 0.55em;
}
.t4 .fish { width: 56px; height: 56px; }
"""

CHROME_CSS = """
/* ════ mockup chrome (not the product) ════ */
body { margin: 0; padding: 24px; font-family: var(--bn-font-body);
       background: #e9e9ec; color: #222; }
.key { font: 13px var(--bn-font-mono); margin-bottom: 20px; }
.key span { display: inline-block; padding: 2px 8px; margin-right: 8px; }
.key .a { background: #fff; border: 1px solid #bbb; }
.key .c { border-left: 3px solid #a07b2d; background: #f6f1e4; }
section { margin-bottom: 48px; }
section > h2 { font: 600 15px var(--bn-font-mono); margin: 0 0 4px; }
section > p.sub { font: 13px var(--bn-font-mono); color: #666; margin: 0 0 12px; }
.frames { display: flex; flex-wrap: wrap; gap: 16px; align-items: flex-start; }
.frame { flex-shrink: 0; margin: 0; border: 1px solid #b9b9c0; border-radius: 8px; overflow: hidden;
         background: var(--bn-colour-bg); color: var(--bn-colour-text); }
.chrome { font: 11px var(--bn-font-mono); padding: 4px 10px; background: #d9d9de; color: #444;
          border-bottom: 1px solid #b9b9c0; }
.page { padding: 20px 28px 4px; font-family: var(--bn-font-body);
        font-size: var(--bn-text-body); color: var(--bn-colour-text); }
.page hr { border: 0; border-top: 1px solid var(--bn-colour-border); }
.hdr-row { margin-bottom: 18px; }
.commentary { max-width: 1060px; margin: 0 0 48px; padding: 14px 18px; font-size: 14px;
    line-height: 1.5; border: 7px solid transparent; border-left: 3px solid #a07b2d;
    background: linear-gradient(#f6f1e4, #f6f1e4) padding-box,
      repeating-linear-gradient(135deg, #d8c79c 0 5px, transparent 5px 10px) border-box; }
.commentary h3 { font: 600 12px var(--bn-font-mono); margin: 0 0 6px; text-transform: uppercase; }
.commentary li { margin-bottom: 4px; }
"""

COMMENTARY = """
<div class="commentary"><h3>Commentary</h3><ul>
<li><b>Today</b>: "Bristlenose" and the project name are one run of title-size text with a
space between, so a name reads as a continuation of the brand. The Arabic name shows the
bidi problem: without isolation it is laid out in the same paragraph as the logotype.</li>
<li><b>Every proposal</b> wraps the name in <code>&lt;bdi&gt;</code>, so a name in any script is
isolated from "Bristlenose", and swaps the photo for the website's fish (no mirroring, no
dark blend mode, no faded opacity). The fish is drawn at 44 px (56 px with no logotype).</li>
<li><b>1 · Eyebrow</b> (recommended): the study is the title; the tool signs it above. The name
gets the whole line, so the 50-character name wraps on its own, and the phone width holds.
Uppercase tracking is a name treatment, never applied to translated text.</li>
<li><b>2 · Weight and tone</b>: the cheapest change, but the long name still shares a line with
the logotype and wraps under it at phone width.</li>
<li><b>3 · Separator</b>: reads as a breadcrumb (tool › study); the rule needs the name on the
same line, so it breaks awkwardly when the name wraps.</li>
<li><b>4 · Fish only</b>: the cleanest, but a client opening the leave-behind cold sees no word
saying what made it until the footer.</li>
<li>Not shown: the edo palette, print (the logo prints at 60 px today), the tab bar below.
Strings are the shipped <code>header.*</code> keys; "Bristlenose" is a name and stays out of
the locale files.</li>
</ul></div>
"""


def image_css() -> str:
    rules = [".photo { display: block; height: 53px; background: center/contain no-repeat; }"]
    for scheme in ("light", "dark"):
        rules.append(".s-" + scheme + " .fish { background-image: url(" + FISH[scheme] + "); }")
        rules.append(".s-" + scheme + " .photo { background-image: url(" + PHOTO[scheme] + "); }")
    return "\n/* ════ mockup: images, once each ════ */\n" + "\n".join(rules) + "\n"


def build() -> str:
    sections = []
    for tid, title, sub in TREATMENTS:
        frames = "".join(frame(tid, s, 960) for s in ("light", "dark"))
        phones = "".join(frame(tid, s, 390) for s in ("light", "dark"))
        sections.append(
            "<section><h2>" + html.escape(title) + '</h2><p class="sub">' + html.escape(sub)
            + '</p><div class="frames">' + frames + phones + "</div></section>"
        )
    return (
        '<!DOCTYPE html>\n<html lang="en" data-color-theme="default">\n<head>\n'
        '<meta charset="utf-8">\n<title>Report header: the fish, four treatments</title>\n'
        "<style>\n:root { color-scheme: light dark; }\n" + theme_css() + TREATMENT_CSS
        + image_css() + CHROME_CSS + "</style>\n</head>\n<body>\n"
        '<div class="key"><span class="a">artefact: the report header, real tokens</span>'
        '<span class="c">commentary: not the product</span></div>\n'
        + COMMENTARY + "\n".join(sections) + "\n</body>\n</html>\n"
    )


if __name__ == "__main__":
    OUT.write_text(build(), encoding="utf-8")
    print(OUT)
