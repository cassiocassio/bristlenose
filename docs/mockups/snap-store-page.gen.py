#!/usr/bin/env python3
"""Generate snap-store-page.html: a proposal for snapcraft.io/bristlenose.

The icon is composed from the Mac app icon's own layers
(desktop/Bristlenose/Bristlenose/AppIcon.icon/Assets/) on the light gradient in
icon.json, flat (no glass), the same recipe as
figjam-plugin/publishing/cover-src/fish.png. The PNGs the page shows are real
rasters, rendered by the e2e suite's Playwright (WebKit), so their byte sizes are
the sizes an upload would have.

Writes:
  docs/mockups/snap-store-page.html
  docs/mockups/snap-store-page/icon-512-rounded.png, icon-512-square.png,
  icon-256-rounded.png, banner-1920x640.png   (candidates, nothing uploaded)

Run: python3 docs/mockups/snap-store-page.gen.py
"""

from __future__ import annotations

import base64
import html
import json
import re
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ASSETS = ROOT / "desktop/Bristlenose/Bristlenose/AppIcon.icon/Assets"
ICON_JSON = ROOT / "desktop/Bristlenose/Bristlenose/AppIcon.icon/icon.json"
SNAPCRAFT = ROOT / "snap/snapcraft.yaml"
OUT = Path(__file__).with_suffix("").with_suffix(".html")
OUTDIR = Path(__file__).with_suffix("").with_suffix("")
E2E = ROOT / "e2e"


def srgb(s: str) -> str:
    parts = [float(x) for x in s.split(":")[1].split(",")[:3]]
    return "#" + "".join(f"{round(p * 255):02x}" for p in parts)


spec = json.loads(ICON_JSON.read_text(encoding="utf-8"))
grad = spec["fill-specializations"][0]["value"]["linear-gradient"]
GRAD_TOP, GRAD_BOTTOM = srgb(grad[0]), srgb(grad[1])

# icon.json lists groups top-most first; paint bottom-up.
LAYER_ORDER = [g["layers"][0]["image-name"] for g in reversed(spec["groups"])]


def inner(name: str) -> str:
    text = (ASSETS / name).read_text(encoding="utf-8")
    return re.sub(r"^<svg[^>]*>|</svg>\s*$", "", text.strip())


LAYERS = "".join(inner(n) for n in LAYER_ORDER)
# Apple's macOS icon grid: 824 px body on a 1024 canvas, corner radius 185.4.
# Icon Composer draws the layers about 0.80x their authored size, so the fish is
# scaled to the Mac's fish/body share (option (b), owner 23 Dec 2026; measured in
# docs/mockups/snap-icon-fish-placement.gen.py).
FISH_ON_GRID = (
    '<g transform="translate(100.06 100.46) scale(0.8046)">' + LAYERS + "</g>"
)
# The store shows the image as uploaded, so the corners are part of the file.


def icon_svg(rounded: bool) -> str:
    bg = (
        '<rect x="100" y="100" width="824" height="824" rx="185.4" fill="url(#g)"/>'
        if rounded
        else '<rect width="1024" height="1024" fill="url(#g)"/>'
    )
    # The square variant drops the 100 px margin so the fish fills the tile.
    body = (
        FISH_ON_GRID
        if rounded
        else '<g transform="translate(-124.4 -124.4) scale(1.243)">' + LAYERS + "</g>"
    )
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="1024" height="1024" '
        'viewBox="0 0 1024 1024"><defs><linearGradient id="g" x1="0" y1="0" '
        f'x2="0" y2="1"><stop offset="0" stop-color="{GRAD_TOP}"/>'
        f'<stop offset="1" stop-color="{GRAD_BOTTOM}"/></linearGradient></defs>'
        + bg
        + body
        + "</svg>"
    )


# The owner's proposed summary (22 Dec 2026).
PROPOSED_SUMMARY = (
    "User-research interview analysis: import video, detect signals, share findings"
)


def banner_html(icon_uri: str) -> str:
    # Owner-written words only: the title and the owner's proposed summary.
    return f"""<!DOCTYPE html><html><head><meta charset="utf-8"><style>
html,body{{margin:0;width:1920px;height:640px;overflow:hidden}}
body{{background:linear-gradient(180deg,{GRAD_TOP},{GRAD_BOTTOM});
font-family:Inter,-apple-system,"Helvetica Neue",Arial,sans-serif;color:#fdfbf7;
display:flex;align-items:center;gap:72px;padding:0 160px;box-sizing:border-box}}
img{{width:470px;height:516px;flex:none}}
h1{{font-size:120px;font-weight:600;letter-spacing:-2px;margin:0 0 20px}}
p{{font-size:46px;font-weight:420;line-height:1.25;margin:0;max-width:1100px;opacity:.92}}
</style></head><body><img src="{icon_uri}"><div><h1>Bristlenose</h1>
<p>{html.escape(PROPOSED_SUMMARY)}</p>
</div></body></html>"""


def render(jobs: list[tuple[str, int, int, Path, bool]]) -> None:
    """jobs: (html, width, height, out, transparent)."""
    with tempfile.TemporaryDirectory() as tmp:
        spec_list = []
        for i, (doc, w, h, out, transp) in enumerate(jobs):
            p = Path(tmp) / f"j{i}.html"
            p.write_text(doc, encoding="utf-8")
            spec_list.append({"src": str(p), "w": w, "h": h, "out": str(out), "t": transp})
        js = (
            'const {webkit}=require("playwright");(async()=>{'
            "const jobs=JSON.parse(process.argv[1]);const b=await webkit.launch();"
            "for(const j of jobs){const p=await b.newPage({viewport:{width:j.w,height:j.h},"
            "deviceScaleFactor:1});await p.goto('file://'+j.src);"
            "await p.screenshot({path:j.out,omitBackground:j.t});await p.close();}"
            "await b.close();})()"
        )
        subprocess.run(
            ["node", "-e", js, json.dumps(spec_list)], cwd=E2E, check=True, encoding="utf-8"
        )


def svg_page(svg: str, px: int) -> str:
    return (
        '<!DOCTYPE html><html><head><style>html,body{margin:0;background:transparent}'
        f"svg{{display:block;width:{px}px;height:{px}px}}</style></head><body>"
        + svg
        + "</body></html>"
    )


def uri(path: Path) -> str:
    return "data:image/png;base64," + base64.b64encode(path.read_bytes()).decode("ascii")


def kb(path: Path) -> str:
    return f"{path.stat().st_size / 1024:.0f} KB"


OUTDIR.mkdir(exist_ok=True)
ICON_R512 = OUTDIR / "icon-512-rounded.png"
ICON_S512 = OUTDIR / "icon-512-square.png"
ICON_R256 = OUTDIR / "icon-256-rounded.png"
BANNER = OUTDIR / "banner-1920x640.png"
render(
    [
        (svg_page(icon_svg(True), 512), 512, 512, ICON_R512, True),
        (svg_page(icon_svg(False), 512), 512, 512, ICON_S512, True),
        (svg_page(icon_svg(True), 256), 256, 256, ICON_R256, True),
    ]
)
FISH_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="100 60 824 904">' + LAYERS + "</svg>"
)
FISH_URI = "data:image/svg+xml;base64," + base64.b64encode(FISH_SVG.encode("utf-8")).decode(
    "ascii"
)
render([(banner_html(FISH_URI), 1920, 640, BANNER, False)])

# --------------------------------------------------------------------------
# Copy: today (store API, 22 Dec 2026), snapcraft.yaml (HEAD), proposal
# --------------------------------------------------------------------------

STORE_SUMMARY = "User-research transcription and quote extraction engine"
STORE_DESC = (
    "Bristlenose takes a folder of interview recordings and produces a\n"
    "browsable HTML report with extracted quotes, themes, sentiment,\n"
    "friction points, and user journeys. Everything runs locally.\n"
    "LLM calls go to Anthropic or OpenAI APIs."
)

yaml_text = SNAPCRAFT.read_text(encoding="utf-8")
YAML_SUMMARY = re.search(r"^summary: (.*)$", yaml_text, re.M).group(1)
m = re.search(r"^description: \|\n((?:  .*\n|\n)+)", yaml_text, re.M)
YAML_DESC = "\n".join(line[2:] for line in m.group(1).rstrip().split("\n"))

PROPOSED_DESC = """Point Bristlenose at a folder of interview recordings (video, audio, or
transcripts from Zoom, Teams, or Google Meet). It transcribes them,
identifies moderators and participants, extracts verbatim quotes, and groups
them by journey, theme, and sentiment. Filler words are stripped; emotion and
strong language are kept.

The result is a report you open in your browser. Click a timecode to watch
that moment of the video. Star, hide, and tag quotes, edit transcription
errors, filter, and export to CSV for Miro or a spreadsheet. Tag with your own
codebook, or have AI apply an expert one, from Nielsen's heuristics to a
Command-Line UX codebook for developer tools; you review the borderline cases.
Signal cards show where tags cluster and the data runs hot.
Export the whole report as one HTML file to share with people who don't have
Bristlenose.

Transcription runs on your machine. The thematic analysis is sent to a
language model you choose, using your own key: Claude, ChatGPT, Gemini, or
Azure OpenAI. A local model through Ollama is supported too, but it is slower
and wants a capable machine.

Recordings in your home directory work straight away. For a USB stick or
external drive, run: sudo snap connect bristlenose:removable-media

Free and open source (AGPL-3.0), built by a practising user researcher.
All feedback welcome."""


def pre(s: str) -> str:
    return '<pre class="copy">' + html.escape(s) + "</pre>"


COPY_ROWS = [
    (
        "Summary",
        pre(STORE_SUMMARY),
        pre(YAML_SUMMARY),
        pre(PROPOSED_SUMMARY),
        f"Owner's wording, 22 Dec, trimmed to fit: 'video' for 'videos', no full stop. "
        f"{len(PROPOSED_SUMMARY)} characters; the limit is 78.",
    ),
    (
        "Description",
        pre(STORE_DESC),
        pre(YAML_DESC),
        pre(PROPOSED_DESC),
        "The yaml text of 3 Nov, tightened from the home page (22 Dec): grouped by "
        "journey, theme, and sentiment; star, hide, and tag; codebooks and AI "
        "auto-coding, naming the Command-Line UX codebook; signal cards; Export HTML; "
        "your own key; the beta-and-warranty line dropped (owner, 22 Dec). Only features the Linux CLI has: no meeting import, no Mac "
        "app. The separate sentiment and unused-quotes sentence is cut for length. "
        "Today's store text says \u201cEverything runs locally\u201d and names "
        "companies, not products.",
    ),
    (
        "Website",
        pre("(none)"),
        pre("https://github.com/cassiocassio/bristlenose"),
        pre("https://bristlenose.app"),
        "<mark>Owner decision.</mark> The site is where a researcher learns what it "
        "does; the code stays one click away under Source code.",
    ),
    (
        "Contact",
        pre("(none)"),
        pre("(the yaml's contact: line, an email address)"),
        pre("(unchanged)"),
        "The store shows nothing today because the yaml's value never reached it.",
    ),
    (
        "Source code / Issues",
        pre("(none: links: {})"),
        pre("github.com/cassiocassio/bristlenose\n…/issues"),
        pre("(unchanged)"),
        "",
    ),
    (
        "Category",
        pre("(none)"),
        pre("(not settable in the yaml)"),
        pre("Productivity (primary)\nDevelopment (secondary)"),
        "Owner, 22 Dec. The store has no UX or research category. Dashboard only.",
    ),
]

copy_table = "".join(
    f"<tr><th>{f}</th><td>{a}</td><td>{b}</td><td>{c}</td><td class='note'>{n}</td></tr>"
    for f, a, b, c, n in COPY_ROWS
)

# --------------------------------------------------------------------------
# Listing stand-in
# --------------------------------------------------------------------------

DESC_HTML = "".join(f"<p>{html.escape(p)}</p>" for p in PROPOSED_DESC.split("\n\n"))
REL = OUTDIR.name + "/"
I512 = REL + ICON_R512.name
BAN = REL + BANNER.name

# Ubuntu 26.04 captures, 23 Dec 2026, 1728x1080, dark (docs/mockups/snap-store-page/shots/).
SHOT_DIR = REL + "shots/"
CHOSEN = [  # the owner's five, in listing order (23 Dec)
    ("7-video-player-over-quotes.png", "Video player over the Checkout quotes"),
    ("1-desktop-terminal-and-firefox.png", "bristlenose status and serve beside the report"),
    ("6b-claude-code-answer.png", "Claude Code asks the study through MCP"),
    ("2-firefox-quotes-tags.png", "Quotes with UXR tags and the tag sidebar"),
    ("4-uxr-codebook.png", "The UXR codebook applied"),
]
CANDIDATES = [
    "1-desktop-terminal-and-firefox.png", "2-firefox-quotes-tags.png", "3-signals.png",
    "4-uxr-codebook.png", "5-transcript.png", "6a-claude-code-working.png",
    "6b-claude-code-answer.png", "7-video-player-over-quotes.png",
]
CHOSEN_NAMES = [n for n, _ in CHOSEN]


def shots_html() -> str:
    first = CHOSEN[0][0]
    thumbs = "".join(
        f'<img class="{"on" if i == 0 else ""}" src="{SHOT_DIR}{n}" alt="{html.escape(a)}">'
        for i, (n, a) in enumerate(CHOSEN)
    )
    return (
        f'<div class="st-main"><img src="{SHOT_DIR}{first}" alt=""></div>'
        f'<div class="st-thumbs">{thumbs}</div>'
    )


def contact_sheet() -> str:
    cells = []
    for n in CANDIDATES:
        mark = ""
        if n in CHOSEN_NAMES:
            mark = f'<b class="pick">#{CHOSEN_NAMES.index(n) + 1}</b> '
        cells.append(
            f'<figure class="cs"><img src="{SHOT_DIR}{n}" alt="">'
            f"<figcaption>{mark}{html.escape(n)}</figcaption></figure>"
        )
    return '<div class="sheet">' + "".join(cells) + "</div>"


def listing(scheme: str, label: str) -> str:
    return f"""
<figure class="frame" style="color-scheme:{scheme}">
  <div class="chrome">{label}</div>
  <div class="store">
    <div class="st-banner"><img src="{BAN}" alt=""></div>
    <div class="st-head">
      <img class="st-icon" src="{I512}" alt="">
      <div class="st-id">
        <h2>Bristlenose</h2>
        <div class="st-pub">Martin Storey</div>
        <div class="st-sum">{html.escape(PROPOSED_SUMMARY)}</div>
      </div>
      <div class="st-install"><span>Install</span>
        <code>sudo snap install bristlenose</code></div>
    </div>
    <div class="st-shots">{shots_html()}</div>
    <div class="st-body">
      <h3>Details for Bristlenose</h3>
      {DESC_HTML}
    </div>
  </div>
</figure>"""


def size_row(src: str, sizes: list[int], dark: bool) -> str:
    cells = "".join(
        f'<div class="sz"><img src="{src}" style="width:{s}px;height:{s}px" alt="">'
        f"<span>{s}</span></div>"
        for s in sizes
    )
    return f'<div class="sizes {"dk" if dark else "lt"}">{cells}</div>'


SIZES = [256, 128, 96, 64, 48, 32]
S512 = REL + ICON_S512.name

PAGE = f"""<!DOCTYPE html>
<html lang="en-GB"><head><meta charset="utf-8">
<title>Snap Store page — proposal</title>
<meta name="color-scheme" content="light dark">
<style>
:root{{color-scheme:light dark;--ink:light-dark(#1d1d1f,#ececec);--muted:light-dark(#6b6b70,#a0a0a6);
--bg:light-dark(#fafaf8,#1b1b1d);--card:light-dark(#fff,#262628);--rule:light-dark(#dcdcd8,#3a3a3d);
--hatch:light-dark(#e3ddc9,#4a4433);--accent:#2a72b0}}
*{{box-sizing:border-box}}
body{{margin:0;padding:32px 40px 80px;background:var(--bg);color:var(--ink);
font:15px/1.5 Inter,-apple-system,"Segoe UI",sans-serif;max-width:1400px}}
h1{{font-size:26px;margin:0 0 4px}} h2.sec{{font-size:19px;margin:44px 0 12px}}
.key{{font:12px ui-monospace,Menlo,monospace;color:var(--muted);margin:0 0 24px}}
.comm{{border:7px solid transparent;border-left:3px solid #b8a46a;padding:14px 20px;margin:16px 0;
background:linear-gradient(var(--bg),var(--bg)) padding-box,
repeating-linear-gradient(135deg,var(--hatch) 0 5px,transparent 5px 10px) border-box}}
.comm::before{{content:"Commentary";display:block;font:11px ui-monospace,Menlo,monospace;
text-transform:uppercase;letter-spacing:.08em;color:var(--muted);margin-bottom:6px}}
.comm ol,.comm ul{{margin:6px 0;padding-left:22px}} .comm li{{margin:4px 0}}
table{{border-collapse:collapse;width:100%;font-size:13.5px}}
th,td{{border:1px solid var(--rule);padding:8px 10px;vertical-align:top;text-align:left}}
thead th{{background:var(--card)}} td.note{{color:var(--muted);max-width:260px}}
pre.copy{{white-space:pre-wrap;margin:0;font:12.5px/1.45 ui-monospace,Menlo,monospace}}
mark{{background:#f3d27a;color:#1d1d1f;padding:0 3px;border-radius:3px}}
.frame{{margin:0 0 28px;border:1px solid var(--rule);border-radius:10px;overflow:hidden;
background:light-dark(#fff,#1e1e1e);color:light-dark(#111,#eee)}}
.chrome{{font:12px ui-monospace,Menlo,monospace;padding:7px 12px;color:light-dark(#555,#aaa);
background:light-dark(#efefef,#2d2d2d);border-bottom:1px solid light-dark(#ddd,#3a3a3a)}}
.sizes{{display:flex;align-items:flex-end;gap:28px;padding:24px;border-radius:10px;flex-wrap:wrap}}
.sizes.lt{{background:#fff;color:#555}} .sizes.dk{{background:#202020;color:#aaa}}
.sz{{display:flex;flex-direction:column;align-items:center;gap:6px;font:11px ui-monospace,Menlo,monospace}}
.pair{{display:grid;grid-template-columns:1fr 1fr;gap:20px}}
.ban img{{width:100%;display:block;border-radius:8px}}
.store{{font-family:Ubuntu,"Ubuntu Sans",-apple-system,sans-serif;color:light-dark(#111,#eee)}}
.st-banner img{{width:100%;display:block}}
.st-head{{display:flex;gap:20px;align-items:center;padding:24px 32px;border-bottom:1px solid light-dark(#e5e5e5,#333)}}
.st-icon{{width:96px;height:96px}} .st-id{{flex:1}} .st-id h2{{margin:0;font-size:30px;font-weight:300}}
.st-pub{{font-size:14px;color:light-dark(#666,#aaa)}} .st-sum{{margin-top:6px;font-size:16px}}
.st-install{{display:flex;flex-direction:column;gap:6px;align-items:flex-end}}
.st-install span{{background:#0e8420;color:#fff;padding:8px 22px;border-radius:3px}}
.st-install code{{font-size:12px;color:light-dark(#666,#aaa)}}
.st-shots{{padding:24px 32px}}
.st-main img{{width:100%;display:block;border-radius:4px}}
.st-thumbs{{display:flex;gap:10px;margin-top:10px}}
.st-thumbs img{{width:calc((100% - 40px)/5);border-radius:3px;opacity:.55;border:2px solid transparent}}
.st-thumbs img.on{{opacity:1;border-color:#e95420}}
.sheet{{display:grid;grid-template-columns:repeat(4,1fr);gap:14px;margin:0 0 20px}}
.cs{{margin:0;font:11px ui-monospace,Menlo,monospace;color:var(--muted)}}
.cs img{{width:100%;display:block;border:1px solid var(--rule);border-radius:4px}}
.pick{{color:#e95420}}
.st-body{{padding:8px 32px 28px;max-width:860px}} .st-body h3{{font-weight:300;font-size:22px}}
.st-body p{{white-space:pre-line;font-size:15px}}
.cmp{{display:flex;gap:28px;align-items:center;flex-wrap:wrap}}
.cmp figure{{margin:0;text-align:center;font:11px ui-monospace,Menlo,monospace;color:var(--muted)}}
</style></head><body>

<h1>Snap Store page: proposal</h1>
<p class="key">snapcraft.io/bristlenose · 22 Dec 2026 · artefact frames are drawn on white or dark with a grey
chrome bar; hatched blocks are commentary · generated by snap-store-page.gen.py</p>

<div class="comm">
<strong>Plan, in order</strong> (nothing below has been done; nothing is uploaded, committed or pushed)
<ol>
<li><b>Owner:</b> sign off the icon (rounded or square), the banner, and the copy in the table below.
Strike or approve the one new sentence about Export HTML.</li>
<li><b>Owner:</b> the screenshots are chosen (23 Dec): five real Ubuntu 26.04 captures, shown in the
stand-in below, from eight candidates in the contact sheet. Settle the two flags under the stand-in
(the token in #2, the participant's face in #1) before uploading.</li>
<li><b>Agent, commit:</b> add <code>snap/gui/bristlenose.png</code> (the approved 512 px icon) and
<code>icon: snap/gui/bristlenose.png</code> to <code>snap/snapcraft.yaml</code>; apply the approved
description and <code>website:</code>. Keep the PNG master beside the generator so it can be rebuilt.
That changes the snap's own metadata and nothing on the store page yet.</li>
<li><b>Owner, at the next release (decided 22 Dec):</b> publish that release's snap to stable,
not only edge: <code>gh workflow run snap.yml --ref vX.Y.Z</code> (the ref picks the channel; a push to
<code>main</code> builds but publishes nothing). Steps 1 and 3 must land before that tag, or stable
ships the old wording and no icon. A stable release is the moment the store re-reads the yaml (see the
finding below), so with "update metadata on release" still on, this alone should update summary,
description and icon. <i>Unverified for Dec 2026:</i> the rule is from Canonical's 2021 post.</li>
<li><b>Owner, only if the page has not changed after the stable release:</b>
<ul><li><i>Push the metadata:</i> <code>snapcraft upload-metadata bristlenose_&lt;ver&gt;_amd64.snap</code>
on the released file, logged in as the publisher. It pushes summary, description and icon.
It refuses on a conflict with the dashboard; <code>--force</code> overrides.</li>
<li><i>Or edit by hand:</i> snapcraft.io → Publisher → bristlenose → Listing: upload the icon, paste the
summary and description, set website and category. Note that a manual edit in the dashboard turns off
"update metadata on release", so later yaml changes will not flow through by themselves.</li></ul></li>
<li><b>Owner, dashboard only:</b> upload the banner (<code>banner-1920x640.png</code>) and the screenshots.
Neither can come from snapcraft.yaml. No new revision is needed for either.</li>
<li><b>Owner:</b> check the live page and the store API
(<code>…/v2/snaps/info/bristlenose?fields=media,summary,description,website</code>):
<code>media</code> should list an icon, a banner and the screenshots.</li>
</ol>
<strong>Does a new revision have to be built for the icon to show?</strong> Through the yaml route, yes:
<code>upload-metadata</code> reads the icon out of a built <code>.snap</code>, so the revision that carries
it must exist (step 4). Through the dashboard route, no: the upload is immediate and needs no revision.
</div>

<h2 class="sec">1 · What the page shows today</h2>
<div class="comm">
<ul>
<li><b>Icon:</b> none. The page serves snapcraft's placeholder
(<code>og:image</code> is <code>snapcraft-missing-icon.svg</code>); the store API returns
<code>"media": []</code>. The yaml sets no <code>icon:</code> and there is no <code>snap/gui/</code>.</li>
<li><b>Banner, screenshots, video:</b> none (<code>media</code> is empty). These come only from the dashboard.</li>
<li><b>Summary and description:</b> still the February text from the first upload
(<code>05ac5476f</code>, 1 Feb 2026): "Everything runs locally", "Anthropic or OpenAI". The yaml was
rewritten on 3 Nov (<code>810a21066</code>, <code>03918b373</code>) and never reached the page.</li>
<li><b>Why it never reached the page:</b> the store's documented rule is that it extracts listing
metadata from the first revision, then again only on a release to <i>stable</i> on the default track.
Bristlenose has only ever been released to edge (channel map today: <code>edge amd64 0.50.1 rev 41</code>,
21 Dec). So every yaml edit since February has been invisible. This is the main finding.</li>
<li><b>Website, contact, source, issues:</b> all empty (<code>website: null</code>, <code>contact: null</code>,
<code>links: {{}}</code>), although the yaml sets all four. Same cause.</li>
<li><b>Category:</b> none. Publisher shown as Martin Storey, validation "unproven".</li>
</ul></div>

<h2 class="sec">2 · Icon at the store's sizes</h2>
<div class="pair">
<figure class="frame"><div class="chrome">candidate A · rounded, transparent corners · {kb(ICON_R512)} at 512 px</div>
{size_row(I512, SIZES, False)}{size_row(I512, SIZES, True)}</figure>
<figure class="frame"><div class="chrome">candidate B · full square · {kb(ICON_S512)} at 512 px</div>
{size_row(S512, SIZES, False)}{size_row(S512, SIZES, True)}</figure>
</div>
<div class="comm">
<ul>
<li>Both are the Mac app icon's three layer SVGs (bristles, body, fins) on the light gradient from
<code>icon.json</code> ({GRAD_TOP} → {GRAD_BOTTOM}), flat, with no glass or shadow, as the FigJam listing icon
is made. The store has one icon for both schemes, so the dark gradient is not used.</li>
<li>A keeps Apple's icon grid (824 px body, 100 px margin) and reads as the same object as the Mac icon.
The store does not round or mask what you upload, so the corners are in the file. B fills the tile; on
the store's white page it reads as a blue square.</li>
<li>Recommendation: <b>A</b>. Most desktop Linux icons carry their own shape, and A is the Mac icon.</li>
<li>Store rules (sources at the bottom): 1:1, between 40×40 and 512×512, PNG, JPEG or SVG, 256 KB at most.
Both candidates are 512 px PNGs under that limit. The 256 px rendering of A is {kb(ICON_R256)}.
The store ignores, without any error, an icon that breaks these rules.</li>
</ul></div>

<h2 class="sec">3 · Banner</h2>
<figure class="frame ban"><div class="chrome">banner-1920x640.png · 3:1 · {kb(BANNER)}</div>
<img src="{BAN}" alt=""></figure>
<div class="comm">
<ul><li>3:1, at the recommended 1920×640 (minimum 720×240, maximum 4320×1440, JPEG or PNG, 2 MB).</li>
<li>The bare fish, not the icon tile: a tile on the same gradient reads as a box in a box.</li>
<li>The words are the title and the owner's proposed summary (22 Dec), which runs to three lines here. Inter here is
whatever this Mac resolves; the final PNG would be rendered with the font the website's wordmark uses.</li>
<li>The banner appears on the listing and is what Canonical uses if they feature the snap.</li></ul></div>

<h2 class="sec">4 · Listing stand-in, light and dark</h2>
{listing("light", "snapcraft.io/bristlenose · approximate, not snapcraft's real markup · light")}
{listing("dark", "the same listing, dark (App Center and other storefronts that follow the system) · approximate")}
<div class="comm"><ul>
<li>The screenshots are the <b>owner's five picks (23 Dec)</b>, real Ubuntu 26.04 captures at
1728×1080 in dark mode, in listing order: the video player over the Checkout quotes, the terminal
beside the report, Claude Code over MCP, tagged Quotes, the UXR codebook. All eight candidates are in
the contact sheet below. The listing is drawn with the first shot large and the rest as thumbnails,
the way snapcraft shows them.</li>
<li>The install line shows <code>sudo snap install bristlenose</code>, without <code>--edge</code>: the plan
publishes the next release to stable.</li>
<li><b>Before uploading:</b> shot #2 shows serve's bearer token (dead once replaced, but it reads as
careless; crop the last lines or accept). Shot #1 shows a participant's face and name (Simon, p1), and
the set uses the IKEA study: accepted by the owner for this set; future sets move to the fake study.</li>
<li>Store rules for screenshots: up to 5 (the banner is separate), GIF, JPEG or PNG, between 480×480
and 3840×2160, aspect ratio between 1:2 and 2:1, 2 MB each, an animated GIF up to 40 s. A video link is
also allowed.</li>
<li>Layout is approximate. The parts that matter (icon at 96 px beside the title, summary under it, banner
across the top, screenshots, then description) are in the right order.</li>
</ul></div>

<h2 class="sec">4a · All screenshot candidates</h2>
<p class="key">numbered = chosen, in listing order</p>
{contact_sheet()}

<h2 class="sec">5 · Copy: today beside the proposal</h2>
<table><thead><tr><th>Field</th><th>Store today (API, 22 Dec)</th><th>snapcraft.yaml at HEAD</th>
<th>Proposal</th><th>Why</th></tr></thead><tbody>{copy_table}</tbody></table>
<div class="comm"><ul>
<li>Checked against <code>docs/glossary.md</code>: product names (Claude, ChatGPT, Gemini, Azure OpenAI,
Ollama), moderator and participant, quote, British spelling, Oxford comma, no superlatives or
"simply". No competitor is named; Zoom, Teams, Google Meet and Miro are things Bristlenose imports from
or exports to.</li>
<li>Nothing leads with "local" or "privacy". "Transcription runs on your machine" stays, third paragraph,
as a fact next to where the analysis goes.</li>
</ul></div>

<h2 class="sec">Sources and what is not known</h2>
<div class="comm"><ul>
<li>Media rules: snapcraft's "Store listing and branding" page,
<a href="https://forum.snapcraft.io/t/store-listing-and-branding/16397">forum.snapcraft.io/t/16397</a>
(the docs copy at snapcraft.io/docs/store-listing-branding returned 404 on 22 Dec). The page's own icon
line says JPEG and PNG, 512×512 at most; a 2024 comment on it reports the dashboard says PNG, JPEG and SVG,
40×40 minimum, 256 KB.</li>
<li><code>upload-metadata</code>: <a href="https://ubuntu.com/docs/snapcraft/9/reference/commands/upload-metadata/">Snapcraft 9 reference</a>.</li>
<li>When the store refreshes metadata, and what turns that off:
<a href="https://ubuntu.com/blog/better-snap-metadata-handling-coming-your-way-soon">"Better snap metadata
handling"</a>, Canonical, 23 Apr 2021.</li>
<li>Silent rejection of a bad icon: <a href="https://bugs.launchpad.net/snapstore-server/+bug/1843183">LP #1843183</a>.</li>
<li><b>Not confirmed:</b> that the 2021 stable-only rule is still the store's behaviour in Dec 2026
(the stale listing fits it, and nothing contradicts it). Whether the dashboard shows "update metadata on
release" as on or off for bristlenose: only the publisher can see it. Whether the store shows a yaml icon
for an edge-only snap without <code>upload-metadata</code>: no source answers it, and the stable-only rule
suggests not. The exact <code>icon:</code> wording in the snapcraft.yaml reference page could not be read
(the page was truncated).</li>
</ul></div>
</body></html>
"""

OUT.write_text(PAGE, encoding="utf-8")
print(OUT, f"{OUT.stat().st_size / 1024:.0f} KB")
for p in (ICON_R512, ICON_S512, ICON_R256, BANNER):
    print(p.name, kb(p))
