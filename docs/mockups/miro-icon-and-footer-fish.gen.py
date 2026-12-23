#!/usr/bin/env python3
"""Generate miro-icon-and-footer-fish.html.

Two questions on one page:
1. Can the Miro app icons carry the full-detail fish under Miro's 5,000-byte
   SVG limit? Each candidate is encoded from the app icon's own layer SVGs
   (desktop/Bristlenose/Bristlenose/AppIcon.icon/Assets/), measured, and drawn
   at the sizes Miro shows it.
2. The report footer's fish: the website's brand fish at footer size, light
   and dark, against today's photographic logo.

Run: python3 docs/mockups/miro-icon-and-footer-fish.gen.py
"""

from __future__ import annotations

import base64
import html
import math
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ASSETS = ROOT / "desktop/Bristlenose/Bristlenose/AppIcon.icon/Assets"
MIRO_ICONS = ROOT / "miro-app/icons"
BRAND = ROOT / "frontend/src/assets"
THEME = ROOT / "bristlenose/theme"
WEBSITE = ROOT.parent / "bristlenose-website"
FIGJAM = ROOT / "figjam-plugin/publishing"
OUT = Path(__file__).with_suffix("").with_suffix(".html")

LIMIT = 5000
# The app icon's layer transform (every layer SVG carries the same one).
TX, TY, SCALE = 97.685, 97.340, 0.81
WHITE = "#fdfbf7"
RED = "#b5432a"
INK = "#050038"  # Miro's ink, the outline icon's one colour
GRAD_TOP, GRAD_BOTTOM = "#2a72b0", "#062a4d"  # icon.json light gradient
FLAT_MID = "#184e7e"  # the gradient's midpoint
FLAT_TOP = "#2a72b0"


# --------------------------------------------------------------------------
# Path reading and encoding
# --------------------------------------------------------------------------


def load_subpaths(name: str) -> list[list[tuple[str, list[float]]]]:
    text = (ASSETS / name).read_text(encoding="utf-8")
    out: list[list[tuple[str, list[float]]]] = []
    for d in re.findall(r' d="([^"]*)"', text):
        toks = re.findall(r"[MLCZ]|-?\d*\.?\d+", d)
        cur: list[tuple[str, list[float]]] | None = None
        cmd = None
        i = 0
        while i < len(toks):
            if toks[i] in "MLCZ":
                cmd = toks[i]
                i += 1
            if cmd == "Z":
                out.append(cur or [])
                cur = None
                cmd = None
                continue
            n = 6 if cmd == "C" else 2
            v = [float(x) for x in toks[i : i + n]]
            i += n
            if cmd == "M":
                cur = [("M", v)]
                cmd = "L"
            else:
                assert cur is not None
                cur.append((cmd or "L", v))
        if cur:
            out.append(cur)
    return out


def transform(subs, fn):
    return [[(c, fn(v)) for c, v in s] for s in subs]


def icon_space(n: int):
    """Layer space (1024) to an n-unit icon, through the 81% layer transform."""

    def fn(v):
        return [
            (TX + SCALE * x) * n / 1024 if j % 2 == 0 else (TY + SCALE * x) * n / 1024
            for j, x in enumerate(v)
        ]

    return fn


def fit_space(subs, n: int, margin: float):
    xs = [v[j] for s in subs for _, v in s for j in range(0, len(v), 2)]
    ys = [v[j] for s in subs for _, v in s for j in range(1, len(v), 2)]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    k = (n - 2 * margin) / max(x1 - x0, y1 - y0)
    ox = (n - (x1 - x0) * k) / 2
    oy = (n - (y1 - y0) * k) / 2

    def fn(v):
        return [
            ox + (x - x0) * k if j % 2 == 0 else oy + (x - y0) * k for j, x in enumerate(v)
        ]

    return fn


def num(x: float, p: int) -> str:
    s = str(int(round(x))) if p == 0 else f"{round(x, p):.{p}f}"
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    if s in ("-0", ""):
        s = "0"
    if s.startswith("0."):
        s = s[1:]
    elif s.startswith("-0."):
        s = "-" + s[2:]
    return s


def serialise(tokens: list[str]) -> str:
    """Letters and numbers to path text, with a space only where one is needed."""
    out = ""
    last = ""  # the previous number, or "" after a command letter
    for s in tokens:
        if s.isalpha():
            out += s
            last = ""
            continue
        if last and not (s[0] == "-" or (s[0] == "." and "." in last)):
            out += " "
        out += s
        last = s
    return out


def encode(subs, p: int) -> str:
    """Relative commands from rounded absolutes, so error never accumulates."""
    tokens: list[str] = []
    px = py = sx = sy = 0.0
    for s in subs:
        prev = None
        for c, v in s:
            v = [round(x, p) for x in v]
            if c == "M":
                tokens += ["m", num(v[0] - px, p), num(v[1] - py, p)]
                sx, sy = v[0], v[1]
                px, py = sx, sy
                prev = "m"
                continue
            k = "l" if c == "L" else "c"
            if k != prev:
                tokens.append(k)
            tokens += [num(x - (px if j % 2 == 0 else py), p) for j, x in enumerate(v)]
            prev = k
            px, py = v[-2], v[-1]
        tokens.append("z")
        px, py = sx, sy
    return serialise(tokens)


def bez(p0, p1, p2, p3, t):
    u = 1 - t
    return (
        u**3 * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t**3 * p3[0],
        u**3 * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t**3 * p3[1],
    )


def flatten(s, steps=12):
    pts = []
    cur = (0.0, 0.0)
    for c, v in s:
        if c in ("M", "L"):
            cur = (v[0], v[1])
            pts.append(cur)
        else:
            p1, p2, p3 = (v[0], v[1]), (v[2], v[3]), (v[4], v[5])
            for k in range(1, steps + 1):
                pts.append(bez(cur, p1, p2, p3, k / steps))
            cur = p3
    return pts


def rdp(pts, eps):
    if len(pts) < 3:
        return pts
    a, b = pts[0], pts[-1]
    dx, dy = b[0] - a[0], b[1] - a[1]
    length = math.hypot(dx, dy) or 1e-9
    dmax, idx = -1.0, 0
    for i in range(1, len(pts) - 1):
        d = abs(dy * (pts[i][0] - a[0]) - dx * (pts[i][1] - a[1])) / length
        if d > dmax:
            dmax, idx = d, i
    if dmax > eps:
        return rdp(pts[: idx + 1], eps)[:-1] + rdp(pts[idx:], eps)
    return [a, b]


def polyline(subs, eps):
    out = []
    for s in subs:
        pts = flatten(s)
        half = len(pts) // 2
        pts = rdp(pts[: half + 1], eps)[:-1] + rdp(pts[half:], eps)
        out.append([("M", list(pts[0]))] + [("L", list(q)) for q in pts[1:-1]])
    return out


# --------------------------------------------------------------------------
# Icons
# --------------------------------------------------------------------------

FISH = load_subpaths("fish-body.svg") + load_subpaths("fish-fins.svg")
BRISTLES = load_subpaths("bristles.svg")


def squircle_svg(white_d: str, red_d: str, bg: str, size: int = 32) -> str:
    if bg == "gradient":
        defs = (
            '<defs><linearGradient id="g" x2="0" y2="1">'
            f'<stop offset="0" stop-color="{GRAD_TOP}"/>'
            f'<stop offset="1" stop-color="{GRAD_BOTTOM}"/></linearGradient></defs>'
        )
        fill = "url(#g)"
    else:
        defs, fill = "", bg
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" '
        f'viewBox="0 0 96 96">{defs}<rect width="96" height="96" rx="20" fill="{fill}"/>'
        f'<path fill="{WHITE}" fill-rule="evenodd" d="{white_d}"/>'
        f'<path fill="{RED}" fill-rule="evenodd" d="{red_d}"/></svg>'
    )


def outline_svg(d: str) -> str:
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 96 96">'
        f'<path fill="{INK}" fill-rule="evenodd" d="{d}"/></svg>'
    )


def full_original() -> str:
    """The layers as they are: absolute, one decimal, 1024 space, nested."""
    parts = []
    for name in ("fish-body.svg", "fish-fins.svg", "bristles.svg"):
        t = (ASSETS / name).read_text(encoding="utf-8")
        parts.append(re.search(r"<g .*</g>", t, re.S).group(0))  # type: ignore[union-attr]
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32" viewBox="0 0 1024 1024">'
        '<defs><linearGradient id="g" x2="0" y2="1">'
        f'<stop offset="0" stop-color="{GRAD_TOP}"/><stop offset="1" stop-color="{GRAD_BOTTOM}"/>'
        '</linearGradient></defs><rect width="1024" height="1024" rx="213" fill="url(#g)"/>'
        + "".join(parts)
        + "</svg>"
    )


def candidate(kind: str, p: int, eps: float, n: int = 96):
    space = icon_space(n)
    w = transform(FISH, space)
    r = transform(BRISTLES, space)
    if kind == "poly":
        w, r = polyline(w, eps), polyline(r, eps)
    return encode(w, p), encode(r, p)


ROWS = []


def add(key, title, how, svg):
    ROWS.append((key, title, how, svg))


add("now", "Today's icon: the simplified glyph", "the file Miro has now, `miro-app/icons/colored.svg`",
    (MIRO_ICONS / "colored.svg").read_text(encoding="utf-8"))
add("full", "Full fish, as the app icon's layers are written",
    "body, fins and bristles copied as they are: absolute coordinates, one decimal, 1024 grid",
    full_original())
w, r = candidate("cubic", 0, 0)
add("A", "A · Full fish, every curve, whole-number coordinates",
    "all 459 curves kept; coordinates rounded to the 96-unit grid, written relative", squircle_svg(w, r, FLAT_MID))
w, r = candidate("poly", 0, 0.08)
add("B", "B · Full fish as fine straight segments, whole numbers",
    "curves turned into short straight lines, none more than 0.08 units off the curve; whole-number grid",
    squircle_svg(w, r, FLAT_MID))
w, r = candidate("poly", 1, 0.15)
add("C", "C · Full fish as fine straight segments, one decimal",
    "no point more than 0.15 units (0.04 px at 24 px) off the curve; coordinates to one decimal",
    squircle_svg(w, r, FLAT_MID))
w, r = candidate("poly", 1, 0.25)
add("D", "D · Full fish, coarser segments, one decimal",
    "no point more than 0.25 units off the curve; one decimal", squircle_svg(w, r, FLAT_MID))
w, r = candidate("poly", 0, 0.15, 192)
add("E", "E · Full fish on a finer whole-number grid",
    "as C, written on a 192-unit grid in whole numbers (viewBox scaled to match)",
    squircle_svg(w, r, FLAT_MID).replace('viewBox="0 0 96 96"', 'viewBox="0 0 192 192"')
    .replace('<rect width="96" height="96" rx="20"', '<rect width="192" height="192" rx="40"'))
w, r = candidate("poly", 1, 0.15)
add("C-top", "C on the gradient's lighter blue, flat", "C's fish, background " + FLAT_TOP,
    squircle_svg(w, r, FLAT_TOP))
add("C-grad", "C on today's gradient, for comparison", "C's fish on the icon.json gradient: +150 bytes",
    squircle_svg(w, r, "gradient"))

OUTLINES = [("now", "Today's outline icon", (MIRO_ICONS / "outline.svg").read_text(encoding="utf-8"))]
_fit = fit_space(FISH + BRISTLES, 96, 1.5)
OUTLINES.append(("C", "Full fish, C's encoding, in Miro ink",
                 outline_svg(encode(polyline(transform(FISH + BRISTLES, _fit), 0.15), 1))))
OUTLINES.append(("D", "Full fish, D's encoding, in Miro ink",
                 outline_svg(encode(polyline(transform(FISH + BRISTLES, _fit), 0.25), 1))))


def data_uri(svg: str) -> str:
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode()).decode()


def size_cell(svg: str) -> str:
    n = len(svg.encode())
    ok = n <= LIMIT
    mark = "fits" if ok else "over"
    return f'<span class="bytes {mark}">{n:,} bytes · {mark}</span>'


SIZES = (24, 32, 48, 64, 128, 256)


def icon_row(key, title, how, svg):
    uri = data_uri(svg)
    cells = "".join(
        f'<figure><img src="{uri}" width="{s}" height="{s}" alt=""><figcaption>{s}</figcaption></figure>'
        for s in SIZES
    )
    return (
        f'<section class="row" id="icon-{key}"><header><h3>{html.escape(title)}</h3>'
        f'{size_cell(svg)}</header>'
        f'<div class="board light">{cells}</div><div class="board dark">{cells}</div>'
        f'<p class="how">{html.escape(how)}</p></section>'
    )


def outline_row(key, title, svg):
    uri = data_uri(svg)
    cells = "".join(
        f'<figure><img src="{uri}" width="{s}" height="{s}" alt=""><figcaption>{s}</figcaption></figure>'
        for s in (16, 24, 32, 48, 96)
    )
    return (
        f'<section class="row"><header><h3>{html.escape(title)}</h3>{size_cell(svg)}</header>'
        f'<div class="board light">{cells}</div></section>'
    )


# --------------------------------------------------------------------------
# Footer
# --------------------------------------------------------------------------


def theme_block(rel: str) -> str:
    text = (THEME / rel).read_text(encoding="utf-8")
    n = text.count("\n") + 1
    return f"/* ════ bristlenose/theme/{rel} — lines 1–{n} ════ */\n{text}\n"


THEME_CSS = "".join(
    theme_block(p)
    for p in ("tokens.css", "tokens-typography.css", "colors/palette-default.css", "atoms/footer.css")
)

PHOTO_LIGHT = "data:image/png;base64," + base64.b64encode(
    (THEME / "images/bristlenose.png").read_bytes()).decode()
PHOTO_DARK = "data:image/png;base64," + base64.b64encode(
    (THEME / "images/bristlenose-dark.png").read_bytes()).decode()
FISH_LIGHT = data_uri((BRAND / "brand-fish-light.svg").read_text(encoding="utf-8"))
FISH_DARK = data_uri((BRAND / "brand-fish-dark.svg").read_text(encoding="utf-8"))

FOOTERS = [
    ("F0", "Today: the photographic logo", "14 px, 50% opacity, mirrored (footer.css as shipped)",
     PHOTO_LIGHT, PHOTO_DARK, ""),
    ("F1", "Website fish, today's treatment", "14 px, 50% opacity, not mirrored",
     FISH_LIGHT, FISH_DARK, "transform:none"),
    ("F2", "Website fish, full strength", "14 px, 100% opacity",
     FISH_LIGHT, FISH_DARK, "transform:none;opacity:1"),
    ("F3", "Website fish, a size up", "16 px, 100% opacity, sits on the text line",
     FISH_LIGHT, FISH_DARK, "transform:none;opacity:1;width:16px;top:0.25em"),
]


def png_uri(path: Path) -> str:
    return "data:image/png;base64," + base64.b64encode(path.read_bytes()).decode()


ICO_URI = "data:image/x-icon;base64," + base64.b64encode(
    (WEBSITE / "content/favicon.ico").read_bytes()).decode()
SVG_FAV = data_uri((WEBSITE / "assets/favicon.svg").read_text(encoding="utf-8"))
TABS = [
    ("T0", "Today: the photo at tab size", PHOTO_LIGHT, PHOTO_DARK),
    ("T1", "The website's favicon.ico (16 and 32 px drawings of the fish)", ICO_URI, ICO_URI),
    ("T2", "The website's favicon.svg (turns light blue in dark mode)", SVG_FAV, SVG_FAV),
]


def tab_row(key, title, light, dark):
    frames = ""
    for scheme, src in (("light", light), ("dark", dark)):
        frames += (
            f'<div class="tabs {scheme}"><div class="tab other"><span class="dot"></span>Inbox</div>'
            f'<div class="tab on"><img src="{src}" width="16" height="16" alt="">'
            'Pricing interviews · Bristlenose</div><div class="tab other"><span class="dot"></span>Docs</div>'
            f'<div class="zoomtab"><img src="{src}" width="16" height="16" alt=""></div></div>'
        )
    return (f'<section class="row"><header><h3>{key} · {html.escape(title)}</h3></header>{frames}</section>')


def footer_html(src: str, style: str) -> str:
    st = f' style="{style}"' if style else ""
    return (
        '<footer class="report-footer"><div class="footer-left">'
        f'<span class="footer-logo-picture"><img class="footer-logo" src="{src}" alt=""{st}></span>'
        '<span class="footer-logotype">Bristlenose</span>'
        '<a class="footer-version" href="#">0.50.1</a></div>'
        '<div class="feedback-links feedback-links-visible"><a class="footer-link" href="#">Report a bug</a>'
        '<span class="footer-link-sep">&middot;</span><a class="footer-link feedback-trigger">Feedback</a></div>'
        '<a class="footer-keyboard-hint"><kbd>?</kbd> for Help</a></footer>'
    )


def footer_row(key, title, how, light, dark, style):
    frames = ""
    for scheme, src in (("light", light), ("dark", dark)):
        frames += (
            f'<div class="frame {scheme}"><div class="chrome">{scheme}</div>'
            f'<div class="page">{footer_html(src, style)}</div>'
            f'<div class="page zoom">{footer_html(src, style)}</div></div>'
        )
    return (
        f'<section class="row" id="footer-{key}"><header><h3>{key} · {html.escape(title)}</h3>'
        f'<span class="spec">{html.escape(how)}</span></header>{frames}</section>'
    )


PAGE_CSS = """
body { margin:0; font-family: var(--bn-font-body); background: light-dark(#f4f3ef,#151515);
  color: var(--bn-colour-text); }
main { max-width: 1180px; margin: 0 auto; padding: 32px 24px 96px; }
h1 { font-size: 22px; font-weight: var(--bn-weight-emphasis); margin: 0 0 4px; }
h2 { font-size: 17px; font-weight: var(--bn-weight-emphasis); margin: 48px 0 8px; }
h3 { font-size: 14px; font-weight: var(--bn-weight-emphasis); margin: 0; }
.key { font: 12px var(--bn-font-mono); color: var(--bn-colour-muted); margin-bottom: 24px; }
.row { margin: 18px 0 26px; }
.row header { display:flex; gap:14px; align-items:baseline; margin-bottom:8px; flex-wrap: wrap; }
.bytes, .spec { font: 12px var(--bn-font-mono); }
.bytes.fits { color: #2f7d32; } .bytes.over { color: #b5432a; }
.board { display:flex; align-items:flex-end; gap:22px; padding:16px 18px; border-radius:8px;
  border:1px solid #0001; overflow-x:auto; }
.board.light { background:#fff; color-scheme: light; }
.board.dark { background:#1d1d22; color-scheme: dark; margin-top:6px; }
.board figure { margin:0; display:flex; flex-direction:column; align-items:center; gap:4px; }
.board figcaption { font: 10px var(--bn-font-mono); color:#888; }
.how { font-size: 12px; color: var(--bn-colour-muted); margin: 6px 0 0; }
.frame { border:1px solid #0002; border-radius:8px; overflow:hidden; margin-top:8px; }
.frame.light { color-scheme: light; } .frame.dark { color-scheme: dark; }
.frame .chrome { font: 11px var(--bn-font-mono); padding:4px 10px; background: light-dark(#e9e7e1,#2a2a2a);
  color: light-dark(#666,#aaa); }
.frame .page { background: var(--bn-colour-bg); color: var(--bn-colour-text); padding: 0 28px 18px; }
.frame { background: var(--bn-colour-bg); }
.frame .page { display: flow-root; }
.frame .page.zoom { zoom: 3; padding: 0 10px 8px; border-top: 1px dashed #8884; }
.frame .page.zoom .feedback-links, .frame .page.zoom .footer-keyboard-hint { display: none; }
.frame .page.zoom .report-footer { border-top: 0; margin-top: 4px; }
.tabs { display:flex; align-items:center; gap:4px; padding:8px 10px 0; border-radius:8px 8px 0 0;
  margin-top:6px; }
.tabs.light { background:#dcdcdc; color:#222; color-scheme: light; }
.tabs.dark { background:#2b2b2e; color:#ddd; color-scheme: dark; }
.tab { display:flex; gap:7px; align-items:center; font: 12px var(--bn-font-body); padding:7px 12px;
  border-radius:7px 7px 0 0; min-width: 150px; }
.tabs.light .tab.on { background:#fff; } .tabs.dark .tab.on { background:#3d3d41; }
.tab .dot { width:16px; height:16px; border-radius:4px; background:#8886; }
.zoomtab { margin-left:auto; padding: 0 6px 8px; } .zoomtab img { width:64px; height:64px;
  image-rendering: pixelated; }
.figjam { display:flex; gap:18px; align-items:flex-start; flex-wrap:wrap; }
.figjam img { border-radius: 8px; box-shadow: 0 1px 4px #0003; }
.commentary { margin-top: 40px; padding: 16px 20px; font-size: 13.5px; line-height: 1.55;
  border: 7px solid transparent; border-left: 3px solid #8a8a8a;
  background: linear-gradient(light-dark(#f4f3ef,#151515), light-dark(#f4f3ef,#151515)) padding-box,
    repeating-linear-gradient(135deg, #8884 0 5px, transparent 5px 10px) border-box; }
.commentary .label { font: 11px var(--bn-font-mono); text-transform: uppercase; letter-spacing: .06em;
  color: var(--bn-colour-muted); }
.commentary table { border-collapse: collapse; font-size: 12.5px; margin: 8px 0; }
.commentary td, .commentary th { border-bottom: 1px solid #8883; padding: 3px 12px 3px 0; text-align:left; }
"""


def table() -> str:
    rows = "".join(
        f"<tr><td>{k}</td><td>{html.escape(t)}</td><td>{len(s.encode()):,}</td></tr>"
        for k, t, _, s in ROWS
    )
    return f"<table><tr><th></th><th>candidate</th><th>bytes</th></tr>{rows}</table>"


def main() -> None:
    icons = "".join(icon_row(*r) for r in ROWS)
    outlines = "".join(outline_row(*r) for r in OUTLINES)
    footers = "".join(footer_row(*r) for r in FOOTERS)
    tabs = "".join(tab_row(*r) for r in TABS)
    page = f"""<!DOCTYPE html>
<html lang="en" data-color-theme="default">
<head><meta charset="utf-8"><title>Miro icon and footer fish</title>
<meta name="color-scheme" content="light dark">
<style>
{THEME_CSS}
/* ════ page chrome (not the product) ════ */
{PAGE_CSS}
</style></head>
<body><main>
<h1>The full fish in Miro's icons, and the fish in the report footer</h1>
<div class="key">Artefact: the boards and footer frames, real pixels · Commentary: the hatched block at the
end · generated by miro-icon-and-footer-fish.gen.py</div>

<h2>1 · Report footer: the website's fish (light and dark)</h2>
<p class="how">Each frame is the shipped footer markup and footer.css; the dashed lower half is the same
footer at 3×, for a closer look (drawn as vectors, so it shows shape, not antialiasing).</p>
{footers}

<h2>2 · The report's browser tab (bristlenose serve in a browser)</h2>
<p class="how">The tab strip at real size; the square on the right is the same icon drawn at 16 px and
blown up 4× with its real pixels, so the smudge or crispness is the browser's own.</p>
{tabs}

<h2>3 · FigJam plugin: already the full fish</h2>
<p class="how">The Community icon and cover as they are in the repo (committed 5 Dec, 223a1dc75): the app
icon's fish on its gradient. Proposed change: none. Whether Figma's listing shows these depends on the
last upload to the Community page, which only you can see.</p>
<div class="figjam"><img src="{png_uri(FIGJAM / "icon-128.png")}" width="128" height="128" alt="">
<img src="{png_uri(FIGJAM / "cover-1920x1080.png")}" width="640" height="360" alt=""></div>

<h2>4 · Miro app-panel icon (coloured), Miro limit {LIMIT:,} bytes</h2>
<p class="how">Each row on a white board and a dark board, at the sizes Miro and the marketplace use and
larger, to show where detail starts to break.</p>
{icons}

<h2>5 · Miro toolbar icon (one colour, Miro ink)</h2>
{outlines}

<div class="commentary"><div class="label">Commentary</div>
<p><b>The gradient isn't the weight.</b> It costs about 150 bytes (row "C on today's gradient"). The
weight is the drawing: the full fish is 459 curves, the simplified glyph 192, and the app icon's layer
files write each point as absolute coordinates to one decimal on a 1024 grid.</p>
<p><b>Keeping every curve doesn't fit</b> (A: whole-number coordinates already, still over). <b>Fine
straight segments do</b>: at 24–64 px a segment can't be told from the curve it replaces, and B–E keep
every fin ray and bristle. Look at the 256 px column to see where facets start to show; Miro never draws the
icon that large.</p>
{table()}
<p><b>How close each is to the full fish</b>, measured by this page when it opens (white and red ink
compared pixel by pixel with the unprocessed full fish, as a share of the fish's own area; lower is
closer):</p>
<table id="fidelity"><tr><th></th><th>24 px</th><th>64 px</th><th>256 px</th></tr></table>
<p>Whole-number coordinates (A, B, E) shift the thin fin rays by up to half a grid step, which is why
they come out further off than C and D despite keeping more points. Today's simplified glyph is about 40% off at
every size: it is a different drawing, not a degraded one.</p>
<p><b>Outline icon:</b> C's encoding is just over the limit in one colour (no squircle to hide behind, so
the fish is drawn larger); D's fits.</p>
<p><b>Flat colour:</b> the main rows use the gradient's midpoint, {FLAT_MID}; one row uses its lighter
end, {FLAT_TOP}.</p>
<p><b>One footer, two places.</b> The exported HTML report draws the same Footer component; export
embeds the footer's images in the file, so whichever fish you pick here is the export's too.</p>
<p><b>Tab icon:</b> serve answers /favicon.ico with the photo today. T1 would serve the website's own .ico;
T2 would add the SVG as well (Safari and Chrome take an SVG icon; the .ico stays for the rest).</p>
<p><b>Footer:</b> today's footer mirrors the photo so it faces the text; the website fish is drawn
unmirrored, as in the report header. F1 keeps today's 50% opacity; F2 and F3 drop it, since the fish
is already in the brand blue.</p>
</div>
</main>
<script>
(async () => {{
  const src = (k) => document.querySelector("#icon-" + k + " img").src;
  async function px(u, s) {{
    const i = new Image(); i.src = u; await i.decode();
    const c = new OffscreenCanvas(s, s), x = c.getContext("2d");
    x.drawImage(i, 0, 0, s, s); return x.getImageData(0, 0, s, s).data;
  }}
  const ink = (d, j) => Math.min(1, Math.max(0, (d[j] - 42) / 211));
  const table = document.getElementById("fidelity");
  const res = {{}};
  for (const s of [24, 64, 256]) {{
    const ref = await px(src("full"), s);
    let area = 0; for (let j = 0; j < ref.length; j += 4) area += ink(ref, j);
    for (const k of ["now", "A", "B", "C", "D", "E"]) {{
      const d = await px(src(k), s);
      let err = 0; for (let j = 0; j < d.length; j += 4) err += Math.abs(ink(d, j) - ink(ref, j));
      (res[k] = res[k] || []).push((100 * err / area).toFixed(1) + "%");
    }}
  }}
  for (const k of ["now", "A", "B", "C", "D", "E"]) {{
    const tr = table.insertRow(); tr.insertCell().textContent = k === "now" ? "today" : k;
    for (const v of res[k]) tr.insertCell().textContent = v;
  }}
}})();
</script>
</body></html>
"""
    OUT.write_text(page, encoding="utf-8")
    for k, t, _, s in ROWS:
        print(f"{k:7} {len(s.encode()):6,}  {t}")
    for k, t, s in OUTLINES:
        print(f"out-{k:3} {len(s.encode()):6,}  {t}")


if __name__ == "__main__":
    main()
