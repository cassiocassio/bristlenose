#!/usr/bin/env python3
"""Generate snap-icon-fish-placement.html: where the fish sits in the Snap icon.

Measures the Mac app icon (the AppIcon.icon layers, and the shipped 1024 PNG as a
check) and renders placement options for snapcraft.io/bristlenose, each tied to one
Mac measure, at 512, 256 and 64 px on light and dark grounds. Composition code is
copied from snap-store-page.gen.py (importing it would re-run that generator and
rewrite its PNGs). All rasters are made by the e2e suite's Playwright (WebKit) and
embedded in the page, so this writes one file only.

Writes: docs/mockups/snap-icon-fish-placement.html   (nothing uploaded)
Run:    .venv/bin/python docs/mockups/snap-icon-fish-placement.gen.py
"""

from __future__ import annotations

import base64
import json
import re
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ASSETS = ROOT / "desktop/Bristlenose/Bristlenose/AppIcon.icon/Assets"
ICON_JSON = ROOT / "desktop/Bristlenose/Bristlenose/AppIcon.icon/icon.json"
APPICONSET = ROOT / "desktop/Bristlenose/Bristlenose/Assets.xcassets/AppIcon.appiconset"
OUT = Path(__file__).with_suffix("").with_suffix(".html")
E2E = ROOT / "e2e"

# Apple's macOS icon grid: 824 px body on a 1024 canvas, corner radius 185.4.
CANVAS = 1024.0
BODY = 824.0
MARGIN = (CANVAS - BODY) / 2
RADIUS = 185.4
SIZES = [512, 256, 64]


def srgb(s: str) -> str:
    parts = [float(x) for x in s.split(":")[1].split(",")[:3]]
    return "#" + "".join(f"{round(p * 255):02x}" for p in parts)


spec = json.loads(ICON_JSON.read_text(encoding="utf-8"))
grad = spec["fill-specializations"][0]["value"]["linear-gradient"]
GRAD_TOP, GRAD_BOTTOM = srgb(grad[0]), srgb(grad[1])
LAYER_ORDER = [g["layers"][0]["image-name"] for g in reversed(spec["groups"])]
LAYER_TRANSFORMS = [
    k for g in spec["groups"] for layer in g["layers"] for k in layer if "transform" in k
]


def inner(name: str) -> str:
    text = (ASSETS / name).read_text(encoding="utf-8")
    return re.sub(r"^<svg[^>]*>|</svg>\s*$", "", text.strip())


LAYERS = "".join(inner(n) for n in LAYER_ORDER)
SVG_INNER_TRANSFORM = re.search(r'<g transform="([^"]+)"', inner(LAYER_ORDER[0])).group(1)


def node(js: str, arg: object) -> str:
    done = subprocess.run(
        ["node", "-e", js, json.dumps(arg)],
        cwd=E2E,
        check=True,
        encoding="utf-8",
        capture_output=True,
    )
    return done.stdout


# --------------------------------------------------------------------------
# Measure: the mark in the raw layers, and in the shipped PNG (the Mac truth)
# --------------------------------------------------------------------------

MEASURE_JS = r"""
const {webkit}=require("playwright");
(async()=>{const a=JSON.parse(process.argv[1]);const b=await webkit.launch();
const p=await b.newPage({viewport:{width:1024,height:1024}});
const r=await p.evaluate(async(a)=>{
 const load=async(src)=>{const i=new Image();i.src=src;await i.decode();
  const c=document.createElement("canvas");c.width=1024;c.height=1024;
  const g=c.getContext("2d");g.drawImage(i,0,0,1024,1024);
  return g.getImageData(0,0,1024,1024).data;};
 const box=()=>({x0:1e9,y0:1e9,x1:-1,y1:-1,n:0,sx:0,sy:0});
 const add=(o,x,y,w)=>{o.x0=Math.min(o.x0,x);o.y0=Math.min(o.y0,y);
  o.x1=Math.max(o.x1,x+1);o.y1=Math.max(o.y1,y+1);o.n+=w;o.sx+=w*(x+.5);o.sy+=w*(y+.5);};
 const fin=o=>({x0:o.x0,y0:o.y0,x1:o.x1,y1:o.y1,cx:o.sx/o.n,cy:o.sy/o.n});
 const out={};
 // 1. layers alone on transparent: every painted pixel is the mark
 let d=await load(a.layers);let m=box();
 for(let y=0;y<1024;y++)for(let x=0;x<1024;x++){const al=d[(y*1024+x)*4+3];
  if(al>127)add(m,x,y,al/255);}
 out.layers=fin(m);
 // 2. shipped PNG: body = opaque; mark = cream or brick red (red > 140 and blue not
 //    above red: the ground and the glass's bluish top highlight both fail it),
 //    inside the body with the 12 px glass rim left out
 d=await load(a.png);const body=box();const mk=box();
 for(let y=0;y<1024;y++)for(let x=0;x<1024;x++){if(d[(y*1024+x)*4+3]>127)add(body,x,y,1);}
 const I=12;
 for(let y=body.y0+I;y<body.y1-I;y++)for(let x=body.x0+I;x<body.x1-I;x++){
  const k=(y*1024+x)*4;if(d[k]>140&&d[k+2]<d[k]+15)add(mk,x,y,1);}
 out.png_body=fin(body);out.png_mark=fin(mk);return out;},a);
console.log(JSON.stringify(r));await b.close();})();
"""

LAYERS_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" width="1024" height="1024" '
    'viewBox="0 0 1024 1024">' + LAYERS + "</svg>"
)


def data_uri(mime: str, raw: bytes) -> str:
    return f"data:{mime};base64," + base64.b64encode(raw).decode("ascii")


SHIPPED_1024 = APPICONSET / "icon_512x512@2x.png"
M = json.loads(
    node(
        MEASURE_JS,
        {
            "layers": data_uri("image/svg+xml", LAYERS_SVG.encode("utf-8")),
            "png": data_uri("image/png", SHIPPED_1024.read_bytes()),
        },
    )
)
L = M["layers"]
FW, FH = L["x1"] - L["x0"], L["y1"] - L["y0"]
BCX, BCY = (L["x0"] + L["x1"]) / 2, (L["y0"] + L["y1"]) / 2  # bbox centre
CCX, CCY = L["cx"], L["cy"]  # ink centroid (visual mass)

PB, PM = M["png_body"], M["png_mark"]
PBW = PB["x1"] - PB["x0"]  # the shipped body, as drawn (opaque)
PMW, PMH = PM["x1"] - PM["x0"], PM["y1"] - PM["y0"]

# Icon Composer does not draw the layers as authored: it shrinks the group. The fit
# from raw layers to the shipped PNG is one scale (mean of the two axes) about the
# measured centres. MAC_S < 1 is how much smaller the Mac fish is than the layers.
MAC_S = (PMW / FW + PMH / FH) / 2
MAC_TX = (PM["x0"] + PM["x1"]) / 2 - MAC_S * BCX
MAC_TY = (PM["y0"] + PM["y1"]) / 2 - MAC_S * BCY


# --------------------------------------------------------------------------
# Options. Each is (key, title, full_bleed, scale, tx, ty); the fish maps p -> s*p + t.
# --------------------------------------------------------------------------


def about_centre(s: float, cy: float = BCY) -> tuple[float, float, float]:
    """Scale the raw layers by s, bbox centre on x = 512 and `cy` on y = 512."""
    return s, 512 - s * BCX, 512 - s * cy


# (b): the Mac's fish/body share, on Apple's 824 grid. (d): the same share, the body
# filling the tile. (c): the Mac's fish/canvas share, the body filling the tile.
S_BODY = MAC_S * BODY / PBW
S_BLEED = MAC_S * CANVAS / PBW
OPTIONS = [
    ("a", "Current candidate: raw layers on the Apple grid", False, 1.0, 0.0, 0.0),
    ("b", "Apple grid, fish ÷ body as on the Mac", False, *about_centre(S_BODY)),
    ("c", "Full bleed, fish ÷ canvas as on the Mac", True, *about_centre(MAC_S)),
    ("d", "Full bleed, fish ÷ body as on the Mac", True, *about_centre(S_BLEED)),
    (
        "e",
        "Full bleed, between (c) and (d), optically centred",
        True,
        *about_centre((MAC_S + S_BLEED) / 2, CCY),
    ),
]


def option_svg(full_bleed: bool, s: float, tx: float, ty: float) -> str:
    if full_bleed:
        r = RADIUS * CANVAS / BODY
        bg = f'<rect width="1024" height="1024" rx="{r:.1f}" fill="url(#g)"/>'
    else:
        bg = f'<rect x="{MARGIN:g}" y="{MARGIN:g}" width="{BODY:g}" height="{BODY:g}" ' + (
            f'rx="{RADIUS}" fill="url(#g)"/>'
        )
    fish = f'<g transform="translate({tx:.2f} {ty:.2f}) scale({s:.4f})">' + LAYERS + "</g>"
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="1024" height="1024" '
        'viewBox="0 0 1024 1024"><defs><linearGradient id="g" x1="0" y1="0" '
        f'x2="0" y2="1"><stop offset="0" stop-color="{GRAD_TOP}"/>'
        f'<stop offset="1" stop-color="{GRAD_BOTTOM}"/></linearGradient></defs>'
        + bg
        + fish
        + "</svg>"
    )


def fractions(
    full_bleed: bool, s: float, tx: float, ty: float, body: tuple[float, float] | None = None
) -> dict[str, float]:
    """The fish's bbox and centroid as tile and body fractions. body = (origin, size)."""
    x0, y0 = s * L["x0"] + tx, s * L["y0"] + ty
    x1, y1 = s * L["x1"] + tx, s * L["y1"] + ty
    b0, bs = body or ((0.0, CANVAS) if full_bleed else (MARGIN, BODY))
    cx, cy = s * CCX + tx, s * CCY + ty
    return {
        "w_canvas": (x1 - x0) / CANVAS,
        "h_canvas": (y1 - y0) / CANVAS,
        "w_body": (x1 - x0) / bs,
        "h_body": (y1 - y0) / bs,
        "top_body": (y0 - b0) / bs,
        "bottom_body": (b0 + bs - y1) / bs,
        "side_body": (x0 - b0) / bs,
        "dy_centroid": (cy - 512) / bs,
        "dx_centroid": (cx - 512) / bs,
    }


# --------------------------------------------------------------------------
# Render every option at every size (transparent PNGs), embed them
# --------------------------------------------------------------------------

RENDER_JS = r"""
const {webkit}=require("playwright");
(async()=>{const jobs=JSON.parse(process.argv[1]);const b=await webkit.launch();
for(const j of jobs){const p=await b.newPage({viewport:{width:j.w,height:j.w},deviceScaleFactor:1});
await p.goto('file://'+j.src);await p.screenshot({path:j.out,omitBackground:true});await p.close();}
await b.close();})();
"""


def svg_page(svg: str, px: int) -> str:
    return (
        "<!DOCTYPE html><html><head><style>html,body{margin:0;background:transparent}"
        f"svg{{display:block;width:{px}px;height:{px}px}}</style></head><body>"
        + svg
        + "</body></html>"
    )


PNG: dict[tuple[str, int], str] = {}
with tempfile.TemporaryDirectory() as tmp:
    jobs = []
    for key, _t, fb, s, tx, ty in OPTIONS:
        svg = option_svg(fb, s, tx, ty)
        for px in SIZES:
            src = Path(tmp) / f"{key}-{px}.html"
            src.write_text(svg_page(svg, px), encoding="utf-8")
            jobs.append({"src": str(src), "w": px, "out": str(Path(tmp) / f"{key}-{px}.png")})
    node(RENDER_JS, jobs)
    for key, *_rest in OPTIONS:
        for px in SIZES:
            raw = (Path(tmp) / f"{key}-{px}.png").read_bytes()
            PNG[(key, px)] = data_uri("image/png", raw)

MAC_PNG = {
    512: APPICONSET / "icon_256x256@2x.png",
    256: APPICONSET / "icon_128x128@2x.png",
    64: APPICONSET / "icon_32x32@2x.png",
}
MAC_URI = {px: data_uri("image/png", p.read_bytes()) for px, p in MAC_PNG.items()}


# --------------------------------------------------------------------------
# Page
# --------------------------------------------------------------------------


def pct(v: float) -> str:
    return f"{v * 100:.1f}%"


def px_box(b: dict[str, float]) -> str:
    return f"x {b['x0']:.0f}–{b['x1']:.0f}, y {b['y0']:.0f}–{b['y1']:.0f}"


MAC_BODY = (float(PB["x0"]), float(PBW))
mac = fractions(False, MAC_S, MAC_TX, MAC_TY, MAC_BODY)
raw = fractions(False, 1.0, 0.0, 0.0)

measure_rows = [
    (
        "Body, shipped 1024 PNG",
        px_box(PB) + f" ({PBW:.0f} px opaque)",
        f"Apple's grid says {BODY:g}, radius {RADIUS}; the glass edge fades the outer px",
    ),
    (
        "Mark (fins, body, bristles), raw layers",
        px_box(L) + f" ({FW:.0f} × {FH:.0f})",
        f"each layer SVG carries <code>{SVG_INNER_TRANSFORM}</code>; icon.json has "
        + ("layer transforms: " + ", ".join(LAYER_TRANSFORMS) if LAYER_TRANSFORMS else "none"),
    ),
    (
        "Mark, shipped 1024 PNG",
        px_box(PM) + f" ({PMW:.0f} × {PMH:.0f})",
        f"<b>Icon Composer draws the group at ×{MAC_S:.3f}</b> of the raw layers "
        f"(x ×{PMW / FW:.3f}, y ×{PMH / FH:.3f}), about the centre",
    ),
    (
        "Mac: mark width / body",
        pct(mac["w_body"]),
        f"of canvas {pct(mac['w_canvas'])}; raw layers {pct(raw['w_body'])}",
    ),
    (
        "Mac: mark height / body",
        pct(mac["h_body"]),
        f"of canvas {pct(mac['h_canvas'])}; raw layers {pct(raw['h_body'])}",
    ),
    (
        "Mac: gap above bristles / below tail",
        f"{pct(mac['top_body'])} / {pct(mac['bottom_body'])} of body",
        f"raw layers {pct(raw['top_body'])} / {pct(raw['bottom_body'])}",
    ),
    ("Mac: gap at each fin tip", f"{pct(mac['side_body'])} of body", ""),
    (
        "Mac: bbox centre offset",
        f"x {((PM['x0'] + PM['x1']) / 2 - 512) / PBW * 100:+.2f}%, "
        f"y {((PM['y0'] + PM['y1']) / 2 - 512) / PBW * 100:+.2f}% of body",
        "geometrically centred",
    ),
    (
        "Mac: ink centroid offset",
        f"x {mac['dx_centroid'] * 100:+.2f}%, y {mac['dy_centroid'] * 100:+.2f}% of body",
        "the visual weight (fins) sits above centre; negative = up",
    ),
]

f_e = fractions(True, *OPTIONS[4][3:])
MATCHES = {
    "a": "Matches <b>no</b> Mac measure: it composes the raw layers without Icon "
    f"Composer's ×{MAC_S:.3f}, so its fish is ×{1 / MAC_S:.2f} the Mac's, crowding the "
    "body's top and bottom edges.",
    "b": "<b>Fish ÷ body = Mac.</b> The current file with the fish shrunk to the Mac "
    "share: the same file shape as (a), Apple's margin kept.",
    "c": "<b>Fish ÷ canvas = Mac.</b> Same fish pixels as the Mac file, the body grown "
    "to the tile edge. Beside a Dock icon of the same size the two fish match exactly; "
    "there is more blue round the fish than on the Mac.",
    "d": "<b>Fish ÷ body = Mac, full bleed.</b> (b) scaled up to fill the tile: looks "
    "like the Mac icon zoomed past its margin.",
    "e": f"Not a Mac measure: a judgement. Fish height {pct(f_e['h_canvas'])} of the "
    "tile, midway between (c) and (d), centred vertically on its ink centroid instead of "
    "its box, so the heavy fins sit on the centre line and the thin bristles get room.",
}


def fmt_row(label: str, f: dict[str, float]) -> str:
    return (
        f"<tr><th>{label}</th><td>{pct(f['w_body'])} × {pct(f['h_body'])}</td>"
        f"<td>{pct(f['w_canvas'])} × {pct(f['h_canvas'])}</td>"
        f"<td>{pct(f['top_body'])} / {pct(f['bottom_body'])}</td>"
        f"<td>{f['dy_centroid'] * 100:+.2f}%</td></tr>"
    )


opt_rows = fmt_row("Mac icon (shipped)", mac) + "".join(
    fmt_row(f"({k}) {t}", fractions(fb, s, tx, ty)) for k, t, fb, s, tx, ty in OPTIONS
)


def ground(theme: str) -> str:
    cells = []
    mac_imgs = "".join(
        f'<img src="{MAC_URI[px]}" width="{px}" height="{px}" alt="Mac icon {px}">' for px in SIZES
    )
    cells.append(
        f'<figure class="opt ref"><figcaption>Mac icon (shipped PNG)</figcaption>'
        f'<div class="sizes">{mac_imgs}</div></figure>'
    )
    for key, title, *_rest in OPTIONS:
        imgs = "".join(
            f'<img src="{PNG[(key, px)]}" width="{px}" height="{px}" alt="option {key} {px}">'
            for px in SIZES
        )
        cells.append(
            f'<figure class="opt"><figcaption>({key}) {title}</figcaption>'
            f'<div class="sizes">{imgs}</div></figure>'
        )
    return (
        f'<section class="ground {theme}"><h3>{theme} ground</h3>' + "".join(cells) + "</section>"
    )


def strip(theme: str) -> str:
    """64 px row, as the store's search results and cards show it."""
    items = [f'<span><img src="{MAC_URI[64]}" width="64" height="64" alt=""><i>Mac</i></span>']
    items += [
        f'<span><img src="{PNG[(k, 64)]}" width="64" height="64" alt=""><i>({k})</i></span>'
        for k, *_r in OPTIONS
    ]
    return f'<div class="strip {theme}">' + "".join(items) + "</div>"


match_list = "".join(f"<li><b>({k}) {t}.</b> {MATCHES[k]}</li>" for k, t, *_r in OPTIONS)

PAGE = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<title>Snap icon: fish placement options</title>
<style>
:root{{color-scheme:light}}
body{{margin:0;font:15px/1.45 -apple-system,"Helvetica Neue",Arial,sans-serif;color:#1d1d1f;background:#ecebe7}}
main{{max-width:2560px;margin:0 auto;padding:32px}}
h1{{font-size:24px;margin:0 0 4px}}
.notes{{background:#fffbe6;border:2px dashed #c9a400;border-radius:8px;padding:16px 20px;margin:20px 0;max-width:1100px}}
.notes h2{{font-size:16px;margin:0 0 8px}}
.notes::before{{content:"COMMENTARY — not part of the artefact";display:block;font:600 11px/1 ui-monospace,Menlo,monospace;letter-spacing:.06em;color:#8a6d00;margin-bottom:10px}}
table{{border-collapse:collapse;font-size:13px;margin:8px 0}}
th,td{{text-align:left;padding:4px 10px;border-bottom:1px solid #e3d9a8;vertical-align:top}}
thead th{{font-weight:600;border-bottom:2px solid #c9a400}}
code{{font:12px ui-monospace,Menlo,monospace}}
.artefact{{border:1px solid #bbb;border-radius:8px;overflow:hidden;margin:24px 0}}
.artefact::before{{content:"ARTEFACT — real rasters, WebKit, transparent PNGs on each ground";display:block;font:600 11px/1 ui-monospace,Menlo,monospace;letter-spacing:.06em;color:#555;background:#ddd;padding:8px 12px}}
.ground{{display:flex;flex-wrap:wrap;gap:28px;padding:28px}}
.ground h3{{flex-basis:100%;margin:0;font-size:13px;text-transform:uppercase;letter-spacing:.08em;opacity:.6}}
.light{{background:#fff;color:#111}}
.dark{{background:#262626;color:#eee}}
.opt{{margin:0}}
.opt figcaption{{font-size:13px;font-weight:600;margin-bottom:10px;max-width:512px}}
.opt.ref figcaption{{opacity:.7}}
.sizes{{display:flex;align-items:flex-end;gap:16px}}
.sizes img{{display:block;outline:1px dashed rgba(127,127,127,.35)}}
.strip{{display:flex;gap:28px;padding:20px 28px}}
.strip span{{display:flex;flex-direction:column;align-items:center;gap:6px}}
.strip i{{font-style:normal;font-size:12px;opacity:.7}}
</style></head><body><main>
<h1>Snap icon: where the fish sits</h1>
<div class="notes">
<h2>What the Mac icon measures</h2>
<p>Measured at generation time from the rendered layers and from the shipped
1024 PNG (<code>icon_512x512@2x.png</code>). The PNG is the Mac truth: Icon Composer does
not draw the layers at their authored size.</p>
<table><tbody>{"".join(f"<tr><th>{a}</th><td>{b}</td><td>{c}</td></tr>" for a, b, c in measure_rows)}</tbody></table>
<h2>Options against those numbers</h2>
<table><thead><tr><th></th><th>Fish w × h / body</th><th>Fish w × h / tile</th>
<th>Gap top / bottom (of body)</th><th>Centroid y (of body)</th></tr></thead>
<tbody>{opt_rows}</tbody></table>
<h2>Which option matches which Mac measure</h2>
<ul>{match_list}</ul>
<p><b>The finding:</b> today’s candidate (a) has a bigger fish than the Mac icon,
because the snap generator paints the raw layers and Icon Composer shrinks them. (b)
fixes that and changes nothing else. (c)–(e) also drop Apple’s margin, since the store
shows the file edge to edge. Dashed outlines mark the edge of each file. The
Mac reference is the shipped PNG, with its glass and shadow; the options are flat.</p>
</div>
<div class="artefact">
{ground("light")}
{ground("dark")}
{strip("light")}
{strip("dark")}
</div>
</main></body></html>
"""

OUT.write_text(PAGE, encoding="utf-8")
print(f"wrote {OUT.relative_to(ROOT)} ({OUT.stat().st_size / 1024:.0f} KB)")
print(json.dumps(M, indent=1))
