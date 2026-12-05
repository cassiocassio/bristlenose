"""Generate docs/mockups/about-window-directions.html from its template.

Usage:
    python docs/mockups/about-window-directions.gen.py \
        docs/mockups/about-window-directions.tmpl \
        <app-icon-render.png> docs/mockups/about-window-directions.html <egg.jpg>

The icon is the real app icon as macOS renders it (compiled with actool,
drawn by NSWorkspace); the egg is the L7 photograph cut to the icon's tile.
Both sources sit in the gitignored private notes (icon-research/egg-video/).
Each image is embedded once, by CSS, so the page stays one self-contained file.
"""
import base64
import json
import sys
from pathlib import Path

tpl_path, icon_path, out_path, egg_path = (Path(p) for p in sys.argv[1:5])
icon = "data:image/png;base64," + base64.b64encode(icon_path.read_bytes()).decode()
LIGHTS = '<div class="lights"><i></i><i></i><i></i></div>'
IMG = '<div class="icon" role="img" aria-label="Bristlenose icon"></div>'
EGG = "data:image/jpeg;base64," + base64.b64encode(egg_path.read_bytes()).decode()
ICON_CSS = (".icon { background: url(" + icon + ") center / contain no-repeat; }\n"
            ":root { --egg: url(" + EGG + "); }")

COPY = "Copyright © 2026 Martin Storey. All rights reserved."
HELP = '<a class="lk" href="#">Bristlenose Help</a>'
NOTES = '<a class="lk" href="#">Release Notes</a>'
ACK = '<a class="lk" href="#">Acknowledgements</a>'
SRC = '<a class="lk" href="#">Source code</a>'


def desk(scheme, cap, win):
    return ('<div class="desk ' + scheme + '"><div class="cap">' + cap + "</div>" + win + "</div>")


def a_win():
    return ('<div class="win std">' + LIGHTS + IMG + '<div class="name">Bristlenose</div>'
            '<div>Version 0.49.0 (7349)</div>'
            '<div class="credits"><p>User Research Analysis</p>'
            "<p>" + HELP + " · " + NOTES + " · " + ACK + "</p></div>"
            '<div class="w-2">' + COPY + "</div></div>")


def b_win(opt):
    extra = ""
    if opt:
        extra = ('<dt class="opt">Commit</dt><dd class="mono opt">22f586f</dd>'
                 '<dt class="opt">Sidecar</dt><dd class="opt">bundled</dd>')
    return ('<div class="win cus">' + LIGHTS + IMG + '<div class="name">Bristlenose</div>'
            '<div class="tag w-2">User Research Analysis</div>'
            '<dl class="rows"><dt>Version</dt><dd>0.49.0</dd><dt>Build</dt><dd>7349</dd>'
            "<dt>Released</dt><dd>29 Nov 2026</dd>" + extra + "</dl>"
            '<div class="btns"><span class="btn">Bristlenose Help</span>'
            '<span class="btn">Release Notes</span></div>'
            '<div class="foot w-3"><div class="links">' + ACK + " · " + SRC + "</div>"
            + COPY + "</div></div>")


def c_win():
    return ('<div class="win stk">' + LIGHTS + IMG + '<div class="name">Bristlenose</div>'
            '<div class="ver w-2">Version 0.49.0 (7349)<br>29 Nov 2026</div>'
            '<div class="btns"><span class="btn">Bristlenose Help</span>'
            '<span class="btn">Send Feedback…</span></div>'
            '<div class="foot w-3">' + COPY + "</div></div>")


D_STATES = [
    "Version 0.49.0",
    "Build 7349 · App Store",
    '<span class="mono">22f586f</span> · built 29 Nov 2026',
]


def d_win(state, live, egg=False, size=None):
    attr = ""
    icon = IMG
    if live:
        icon = IMG.replace('class="icon"', 'class="icon" data-egg')
    if egg:
        icon = IMG.replace('class="icon"', 'class="icon egg-on"')
    if live:
        attr = " data-cycle='" + json.dumps(D_STATES).replace("'", "&#39;") + "' title=''"
    cls, style = "win min", ""
    if size:
        cls += " sized"
        style = ' style="width:' + str(size[0]) + "px;height:" + str(size[1]) + 'px"'
    return ('<div class="' + cls + '"' + style + ">" + LIGHTS + icon + '<div class="name">Bristlenose</div>'
            '<div class="ver w-2"' + attr + ">" + D_STATES[state] + "</div>"
            '<div class="foot w-3"><span>© 2026 Martin Storey</span> · '
            '<a class="lk" href="#" title="github.com/cassiocassio/bristlenose">AGPL-3.0</a></div></div>')


fills = {
    "__D_LIVE__": desk("light", "light · as opened (live: click the version, ⌥-click the icon)", d_win(0, True)),
    "__D_BUILD__": desk("light", "after one click on the version", d_win(1, False)),
    "__D_COMMIT__": desk("light", "after a second click", d_win(2, False)),
    "__D_EGG__": desk("light", "after an Option-click on the icon", d_win(0, False, egg=True)),
    "__D_DARK__": desk("dark", "dark", d_win(0, False)),
    "__P_NAT__": desk("light ratio-desk", "content-fitted · 300 × ≈ 240 · ≈ 5:4", d_win(0, False)),
    "__P_32__": desk("light ratio-desk", "3:2 · 360 × 240", d_win(0, False, size=(360, 240))),
    "__P_GOLDL__": desk("light ratio-desk", "golden, landscape · 388 × 240", d_win(0, False, size=(388, 240))),
    "__P_SQ__": desk("light ratio-desk", "square · 280 × 280", d_win(0, False, size=(280, 280))),
    "__P_GOLDP__": desk("light ratio-desk", "golden, portrait · 260 × 420", d_win(0, False, size=(260, 420))),
    "__A_LIGHT__": desk("light", "light", a_win()),
    "__A_DARK__": desk("dark", "dark", a_win()),
    "__B_LIGHT__": desk("light", "light", b_win(False)),
    "__B_DARK__": desk("dark", "dark", b_win(False)),
    "__B_OPT__": desk("light", "light · ⌥ held", b_win(True)),
    "__C_LIGHT__": desk("light", "light", c_win()),
    "__C_DARK__": desk("dark", "dark", c_win()),
}
html = tpl_path.read_text(encoding="utf-8").replace("</style>", ICON_CSS + "\n</style>", 1)
for key, val in fills.items():
    assert html.count(key) == 1, key
    html = html.replace(key, val)
out_path.write_text(html, encoding="utf-8")
print(out_path, len(html))
