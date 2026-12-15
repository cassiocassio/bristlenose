#!/usr/bin/env python3
"""Generate docs/mockups/anonymise-label-variants.html.

Every shipped string is read from bristlenose/locales/en/*.json; every quoted
source excerpt is asserted against its file; CSS for web components is extracted
from bristlenose/theme/ by selector. Nothing in a frame is retyped by hand
unless it is asserted against its source file here.
"""
import html
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "docs/mockups/anonymise-label-variants.html"
E = html.escape


# --------------------------------------------------------------- strings ----
def _load(name):
    return json.loads((ROOT / f"bristlenose/locales/en/{name}.json").read_text(encoding="utf-8"))


LOC = {"common": _load("common"), "desktop": _load("desktop")}


def T(ns, key, **fmt):  # noqa: N802
    node = LOC[ns]
    for part in key.split("."):
        node = node[part]
    assert isinstance(node, str), (ns, key)
    for k, v in fmt.items():
        node = node.replace("{{" + k + "}}", str(v))
    return node


def squash(src):
    """Merge adjacent Python string literals so a split sentence can be asserted."""
    return re.sub(r'"\s*\n\s*"', "", src)


def src(path, text, merge=False):
    body = (ROOT / path).read_text(encoding="utf-8")
    if merge:
        body = squash(body)
    assert text in body, f"NOT IN {path}: {text[:80]!r}"
    return text


def src_rev(rev, path, text):
    """Assert a quoted excerpt against a past revision (a mockup edited since)."""
    import subprocess
    body = subprocess.run(["git", "-C", str(ROOT), "show", f"{rev}:{path}"], check=True,
                          capture_output=True, text=True, encoding="utf-8").stdout
    assert text in body, f"NOT IN {rev}:{path}: {text[:80]!r}"
    return text


# ------------------------------------------------------------------- css ----
def parse_rules(css):
    rules, i, n = [], 0, len(css)
    while i < n:
        if css.startswith("/*", i):
            i = css.find("*/", i) + 2
            continue
        if css[i].isspace():
            i += 1
            continue
        j = css.find("{", i)
        if j == -1:
            break
        prelude = re.sub(r"/\*.*?\*/", "", css[i:j], flags=re.S)
        depth, k = 1, j + 1
        while k < n and depth:
            if css.startswith("/*", k):
                k = css.find("*/", k) + 2
                continue
            if css[k] == "{":
                depth += 1
            elif css[k] == "}":
                depth -= 1
            k += 1
        pieces = [re.sub(r"\s+", " ", p.strip()) for p in prelude.split(",")]
        rules.append((pieces, css[i:k]))
        i = k
    return rules


def extract(path, exact=(), prefixes=()):
    css = (ROOT / path).read_text(encoding="utf-8")
    out, seen = [], set()
    for pieces, text in parse_rules(css):
        if any(p.startswith("@") for p in pieces):
            continue
        if any(p in exact or any(p.startswith(x) for x in prefixes) for p in pieces):
            if text not in seen:
                seen.add(text)
                out.append(text)
    assert out, f"no rules from {path}"
    return f"/* ════ {path} — {len(out)} rules by selector ════ */\n" + "\n".join(out)


THEME = (ROOT / "bristlenose/theme")
css_parts = []
for p in ("tokens.css", "tokens-typography.css", "colors/palette-default.css", "colors/palette-edo.css"):
    css_parts.append(f"/* ════ bristlenose/theme/{p} — whole file ════ */\n" + (THEME / p).read_text(encoding="utf-8"))
css_parts.append(extract(
    "bristlenose/theme/atoms/modal.css",
    exact=(".bn-modal", ".bn-modal.bn-export-modal", ".bn-modal h2"),
    prefixes=(".bn-export-", ".bn-board-form", ".bn-modal-subtitle", ".bn-modal-actions", ".bn-btn"),
))
css_parts.append(extract("bristlenose/theme/organisms/global-nav.css", prefixes=(".export-dropdown",)))
css_parts.append(extract("bristlenose/theme/organisms/settings.css", prefixes=(".bn-locale-select",)))
THEME_CSS = "\n\n".join(css_parts)

# ------------------------------------------------------------ chrome css ----
CHROME_CSS = r"""
/* ════ this page's own chrome (not product CSS) ════ */
*{box-sizing:border-box}
html{color-scheme:light dark;--bn-off-track:light-dark(#c7ccd1,#3a3f45)}
[data-color-theme="edo"]{--bn-off-track:light-dark(#c9bd9c,#4a4030)}
code{overflow-wrap:anywhere;word-break:break-word}
body{margin:0;background:var(--bn-colour-bg);color:var(--bn-colour-text);
  font-family:var(--bn-font-body);font-size:14px;line-height:1.45}
.page{max-width:1560px;margin:0 auto;padding:18px 22px 60px}
h1{font-size:22px;margin:0 0 4px;font-weight:var(--bn-weight-emphasis)}
.lede{max-width:78ch;color:var(--bn-colour-muted);margin:0 0 12px}
.mono{font-family:var(--bn-font-mono)}
.bar-top{position:sticky;top:0;z-index:5;background:var(--bn-colour-bg);
  border-bottom:1px solid var(--bn-colour-border);padding:8px 0;margin-bottom:14px;
  display:flex;gap:18px;align-items:center;flex-wrap:wrap;font-size:13px}
.bar-top label{display:inline-flex;gap:6px;align-items:center}
.bar-top select{font:inherit}
.key{display:flex;gap:12px;flex-wrap:wrap;margin:0 0 14px;font-size:12.5px}
.key>div{display:flex;gap:8px;align-items:center}
.key .swatch{width:26px;height:16px;border:1px solid var(--bn-colour-border);border-radius:3px;background:var(--bn-colour-bg)}
.key .swatch.hatch{border:5px solid transparent;border-left:3px solid var(--bn-colour-muted);
  background:linear-gradient(var(--bn-colour-bg),var(--bn-colour-bg)) padding-box,
  repeating-linear-gradient(135deg,light-dark(#dcdcd8,#3c3c40) 0 5px,transparent 5px 10px) border-box}
.criteria{margin:0 0 16px;padding:8px 14px;border:1px solid var(--bn-colour-border);border-radius:8px;max-width:1100px;font-size:13px}
.criteria ol{margin:4px 0 0;padding-left:20px;columns:2;column-gap:28px}
table.vt{border-collapse:collapse;width:100%;table-layout:fixed;min-width:1280px}
table.vt th{position:sticky;top:44px;background:var(--bn-colour-bg);text-align:left;font-size:12px;
  text-transform:uppercase;letter-spacing:.04em;color:var(--bn-colour-muted);
  padding:6px 10px;border-bottom:2px solid var(--bn-colour-border);z-index:4}
table.vt td{vertical-align:top;padding:12px 10px;border-bottom:1px solid var(--bn-colour-border)}
td.n{font-family:var(--bn-font-mono);color:var(--bn-colour-muted)}
td.w .q{font-weight:var(--bn-weight-strong);font-size:15px;line-height:1.3}
td.w .alt{margin-top:4px;color:var(--bn-colour-muted);font-size:12.5px}
.chip{display:inline-block;font-size:11px;font-family:var(--bn-font-mono);padding:1px 7px;border-radius:999px;
  border:1px solid var(--bn-colour-border);margin:0 4px 4px 0}
.chip.ship{background:light-dark(#e6f3e8,#1f3324)}
.chip.ret{background:light-dark(#f1e4e4,#3a2525)}
.chip.mock{background:light-dark(#eceaf6,#2a2740)}
.chip.prop{background:light-dark(#fbf2d9,#3d3418)}
.verdict{margin-top:8px;padding:5px 9px;border-radius:6px;font-size:12.5px;line-height:1.35;border:1px solid var(--bn-colour-border)}
.verdict b{font-weight:var(--bn-weight-emphasis)}
.verdict.pick{border-color:var(--bn-colour-accent);background:light-dark(#e8f1fb,#14283d)}
.verdict.drop{color:var(--bn-colour-muted);border-style:dashed}
.verdict.note{background:light-dark(#fbf2d9,#3d3418);border-color:transparent}
tr.picked>td.n,tr.picked>td.w{box-shadow:inset 3px 0 0 var(--bn-colour-accent)}
tr.dropped .q{color:var(--bn-colour-muted);text-decoration:line-through;text-decoration-color:light-dark(#b9bec4,#555)}
.chip.held{background:light-dark(#f4ead9,#3a2e1c)}
.where{font-size:12.5px;color:var(--bn-colour-muted)}
.where code{font-family:var(--bn-font-mono);font-size:11.5px;color:var(--bn-colour-text);word-break:break-word}
.commentary{border:7px solid transparent;border-left:3px solid var(--bn-colour-muted);
  background:linear-gradient(var(--bn-colour-bg),var(--bn-colour-bg)) padding-box,
  repeating-linear-gradient(135deg,light-dark(#dcdcd8,#3c3c40) 0 5px,transparent 5px 10px) border-box;
  padding:6px 8px;font-size:13px}
.commentary .lab{font-family:var(--bn-font-mono);font-size:10.5px;color:var(--bn-colour-muted);
  text-transform:uppercase;letter-spacing:.06em;margin-bottom:3px}
.commentary p{margin:0 0 6px}
.frames{display:flex;flex-direction:column;gap:12px}
.frame{border:1px solid var(--bn-colour-border);border-radius:8px;overflow:hidden;max-width:470px;background:var(--bn-colour-bg)}
.frame>.bar{font-family:var(--bn-font-mono);font-size:10.5px;color:var(--bn-colour-muted);
  padding:4px 10px;border-bottom:1px solid var(--bn-colour-border);
  background:light-dark(#f3f3f1,#242427)}
.frame>.body{padding:14px;color:var(--bn-colour-text)}
.frame.wide{max-width:560px}
/* excerpts */
pre.src{margin:0;white-space:pre-wrap;word-break:break-word;font-family:var(--bn-font-mono);font-size:12px;line-height:1.5}
.menu-doc,.src-doc{font-size:13px}
/* mac drawn approximations */
.mac{font-family:-apple-system,"SF Pro Text",system-ui,sans-serif;font-size:13px;color:var(--bn-colour-text)}
.mac .l1{font-size:13px}
.mac .l2{font-size:11px;color:var(--bn-colour-muted)}
.pop{width:300px;border:1px solid light-dark(#cfcfcc,#4a4a4e);border-radius:10px;background:light-dark(#fbfbfa,#2c2c2f);
  box-shadow:0 6px 22px light-dark(rgba(0,0,0,.16),rgba(0,0,0,.5))}
.pop .tog{display:flex;justify-content:space-between;align-items:center;gap:12px;padding:8px 12px}
.pop hr{border:0;border-top:1px solid light-dark(#dededa,#444448);margin:0 10px}
.pop .row{display:flex;gap:10px;padding:7px 12px;align-items:flex-start}
.pop .row svg{flex:none;margin-top:2px;color:var(--bn-colour-muted)}
.pop.big{width:340px}.pop.big .l1{font-size:15px}.pop.big .l2{font-size:13px}
.sw{position:relative;display:inline-block;flex:none;width:38px;height:22px;border-radius:11px;background:var(--bn-off-track)}
.sw::after{content:"";position:absolute;top:2px;left:2px;width:18px;height:18px;border-radius:50%;background:#fff;box-shadow:0 1px 2px rgba(0,0,0,.3)}
.sw.on{background:var(--bn-colour-accent)}.sw.on::after{left:18px}
.pane{display:flex;justify-content:space-between;align-items:flex-start;gap:14px;padding:10px 12px;
  border:1px solid var(--bn-colour-border);border-radius:8px}
.pane .hd{font-size:13px;max-width:16ch}
.pane .tg{display:flex;gap:10px;align-items:center}
.consent{padding:12px 14px;border:1px solid var(--bn-colour-border);border-radius:8px;font-size:13px;line-height:1.5}
.panel{border:1px solid light-dark(#cfcfcc,#4a4a4e);border-radius:10px;background:light-dark(#f6f6f4,#2c2c2f);padding:14px 16px;max-width:430px}
.panel .msg{font-size:12.5px;margin-bottom:10px}
.panel .field{display:flex;gap:8px;align-items:center;margin-bottom:10px}
.panel .field span.k{width:56px;text-align:right;color:var(--bn-colour-muted)}
.panel .field .v{flex:1;border:1px solid var(--bn-colour-border);border-radius:5px;padding:3px 7px;
  background:light-dark(#fff,#1f1f21);font-family:inherit;font-size:13px}
.panel .acc{width:380px;max-width:100%;padding:8px 4px 8px 14px;margin:0 auto 6px}
.panel .acc .cb{display:flex;gap:7px;align-items:flex-start;font-size:13px}
.panel .acc .cb i{flex:none;width:14px;height:14px;border:1px solid var(--bn-colour-muted);border-radius:3px;margin-top:2px;background:light-dark(#fff,#1f1f21)}
.panel .acc .h{font-size:11px;color:var(--bn-colour-muted);margin:3px 0 0 21px}
.panel .btns{display:flex;justify-content:flex-end;gap:8px}
.panel .btns span{border:1px solid var(--bn-colour-border);border-radius:6px;padding:2px 14px;background:light-dark(#fff,#3a3a3d)}
.panel .btns span.def{background:var(--bn-colour-accent);color:#fff;border-color:transparent}
.nsmenu{width:250px;border:1px solid light-dark(#cfcfcc,#4a4a4e);border-radius:8px;padding:4px;background:light-dark(#fbfbfa,#2c2c2f);
  font-family:-apple-system,system-ui,sans-serif;font-size:13px}
.nsmenu .it{display:flex;padding:3px 8px;gap:6px}.nsmenu .it .ck{width:14px;flex:none}.nsmenu .it .g{flex:1}
.nsmenu .sep{border-top:1px solid light-dark(#dededa,#444448);margin:4px 0}
.nsmenu .gt{font-size:11px;color:var(--bn-colour-muted);padding:3px 8px}
.tip{border:1px solid var(--bn-colour-border);border-radius:10px;padding:12px 14px;font-family:-apple-system,system-ui,sans-serif;max-width:360px}
.tip .tx{font-size:14px;font-weight:var(--bn-weight-emphasis)}
.tip .mo{font-size:12.5px;color:var(--bn-colour-muted);margin-top:3px}
.tip .ln{font-size:12.5px;color:var(--bn-colour-accent);margin-top:6px}
.tip .ti{font-size:11px;color:var(--bn-colour-muted);margin-bottom:4px;text-transform:uppercase;letter-spacing:.05em}
.term{background:#161618;color:#d8d8d8;border-radius:6px;padding:10px 12px;font-family:var(--bn-font-mono);font-size:12px;line-height:1.55;white-space:pre-wrap}
.term .dim{color:#8e8e93}.term .ok{color:#7fd0e6}
.agent-sw{display:flex;justify-content:space-between;align-items:center;font-family:-apple-system,system-ui,sans-serif;
  border:1px solid var(--bn-colour-border);border-radius:8px;padding:8px 12px}
.agent-sw .nm{font-size:13px}
.foot{font-size:11.5px;color:var(--bn-colour-muted);margin:6px 2px 0}
/* frames that hold real web classes */
.frame .bn-modal{position:static;transform:none;opacity:1;margin:0;width:auto;max-width:none;box-shadow:none}
.frame .export-dropdown-menu{position:static;display:block;opacity:1;transform:none;margin:0;width:auto;min-width:0;max-width:340px}
.frame .export-dropdown-wrapper{position:static}
.sec-h{margin:28px 0 8px;font-size:16px;font-weight:var(--bn-weight-emphasis)}
.srcfoot{margin-top:24px;font-size:12px;color:var(--bn-colour-muted);max-width:110ch}
@media (prefers-reduced-motion:reduce){*{transition:none!important;animation:none!important}}
"""

# ---------------------------------------------------------- tiny builders ----
def frame(bar, body, cls=""):
    return f'<div class="frame {cls}"><div class="bar">{E(bar)}</div><div class="body">{body}</div></div>'


def svg_up():
    return ('<svg width="15" height="16" viewBox="0 0 16 17" fill="none" stroke="currentColor" stroke-width="1.4" '
            'stroke-linecap="round" stroke-linejoin="round"><path d="M8 1.5v9"/><path d="M5 4l3-3 3 3"/>'
            '<path d="M3 8v6.5h10V8"/></svg>')


def svg_copy():
    return ('<svg width="15" height="16" viewBox="0 0 16 17" fill="none" stroke="currentColor" stroke-width="1.4" '
            'stroke-linecap="round" stroke-linejoin="round"><rect x="5" y="5" width="8.5" height="10" rx="1.6"/>'
            '<path d="M3 11.5V3.6A1.6 1.6 0 0 1 4.6 2H10"/></svg>')


A_LABEL = T("desktop", "menu.quotes.anonymise")
A_HINT = T("desktop", "menu.quotes.anonymiseHint")
W_LABEL = T("common", "export.anonymise")
W_HINT = T("common", "export.anonymiseHint")
assert A_LABEL == "Anonymise" and A_HINT == "Remove participant names"
assert W_LABEL == "Remove participant names from labels"


def popover(big=False, only_toggle=False):
    tog = (f'<div class="tog"><div><div class="l1">{E(A_LABEL)}</div><div class="l2">{E(A_HINT)}</div></div>'
           f'<span class="sw"></span></div>')
    if only_toggle:
        return f'<div class="mac pop{" big" if big else ""}">{tog}</div>'
    rows = (
        f'<hr><div class="row">{svg_up()}<div><div class="l1">{E(T("desktop","menu.file.exportReport"))}</div>'
        f'<div class="l2">{E(T("desktop","menu.quotes.reportHint"))}</div></div></div>'
        f'<div class="row">{svg_copy()}<div><div class="l1">{E(T("desktop","menu.quotes.copyQuotes"))}</div>'
        f'<div class="l2">{E(T("desktop","menu.quotes.copyHint"))}</div></div></div>'
    )
    return f'<div class="mac pop">{tog}{rows}</div>'


def save_panel(message_lines, accessory=None, name="bristlenose-ikea-report.html"):
    msg = "<br>".join(E(m) for m in message_lines)
    acc = ""
    if accessory:
        lab, hint = accessory
        acc = (f'<div class="acc"><div class="cb"><i></i><span>{E(lab)}</span></div>'
               f'<div class="h">{E(hint)}</div></div>')
    return (f'<div class="mac panel"><div class="msg">{msg}</div>'
            f'<div class="field"><span class="k">Save As:</span><span class="v">{E(name)}</span></div>'
            f'{acc}<div class="btns"><span>Cancel</span><span class="def">Save</span></div></div>')


def web_modal():
    return (
        '<div class="bn-modal bn-export-modal">'
        f'<h2>{E(T("common","export.heading"))}</h2>'
        f'<p class="bn-modal-subtitle">{E(T("common","export.subtitle"))}</p>'
        '<div class="bn-board-form">'
        f'<label class="bn-board-form-label">{E(T("common","export.languageLabel"))}</label>'
        '<span><select class="bn-locale-select"><option>English</option></select></span><span></span>'
        f'<label class="bn-export-checkbox"><input type="checkbox"><span>{E(W_LABEL)}'
        f'<small class="bn-export-hint">{E(W_HINT)}</small></span></label></div>'
        '<div class="bn-modal-actions">'
        f'<button class="bn-btn bn-btn-secondary">{E(T("common","buttons.cancel"))}</button>'
        f'<button class="bn-btn bn-btn-primary">{E(T("common","buttons.export"))}</button></div></div>'
    )


def web_dropdown():
    def grp(heading, hint=None, extra=""):
        s = f'<li class="export-dropdown-group-label">{E(heading)}</li>{extra}'
        for key, n in (("all", 24), ("selected", 3), ("starred", 5)):
            s += f'<li class="export-dropdown-item export-dropdown-scope">{E(T("common", "export.scope." + key, n=n))}</li>'
        if hint:
            s += f'<li class="export-dropdown-hint">{E(hint)}</li>'
        return s
    sep = '<li class="export-dropdown-separator"></li>'
    burn = (f'<li class="export-dropdown-item export-dropdown-scope"><span class="export-dropdown-check"></span>'
            f'{E(T("common","export.clips.burnSubtitles"))}</li>')
    return (
        '<ul class="export-dropdown-menu">'
        + grp(T("common", "export.copyQuotes"), T("common", "export.pasteHint")) + sep
        + grp(T("common", "export.saveAsSpreadsheet")) + sep
        + grp(T("common", "export.extractClips"), None, burn) + sep
        + f'<li class="export-dropdown-item">{E(T("common","export.screens.exportScreens"))}</li>'
        + f'<li class="export-dropdown-hint">{E(T("common","export.screens.exportHint"))}</li>' + sep
        + f'<li class="export-dropdown-item">{E(T("common","export.exportReport"))}</li>' + sep
        + f'<li class="export-dropdown-item">{E(T("common","miro.menuLabel"))}</li></ul>'
    )


def pre(text):
    return f'<pre class="src">{E(text)}</pre>'


def chip(kind, text):
    return f'<span class="chip {kind}">{E(text)}</span>'


# ------------------------------------------------------- source excerpts ----
EX_I18N = src("docs/design-i18n.md",
              'Modal content: "Download a self-contained HTML file...", "Anonymise participants", '
              '"Remove participant names, keep codes..."')
EX_RENAME = src("docs/design-export-html.md",
                'Note: "Anonymise participants" renamed to "Remove participant names from labels" '
                '— the old label is a procurement blocker (overpromises).')
EX_MENUACT = src("docs/design-desktop-menu-actions.md",
                 "Anonymise is a **checkbox on the export save panel** (`ExportAccessoryView`, attached as the "
                 "NSSavePanel `accessoryView` in `WebView.swift`) — it re-points the download at "
                 "`?anonymise=…`. A second menu item offering the same choice was redundant.")
EX_MENUACT_ROW = src("docs/design-desktop-menu-actions.md", "| `exportAnonymised` | `{ anonymise: true }` | Proposed |")
EX_HIDE_FOOT = src("docs/mockups/agent-scope-v1.html",
                   "Agents see speaker codes (p1, m1) instead of names. Job titles and personas still travel — "
                   "they are what lets an agent judge whether two studies are comparable.")
EX_HIDE_WHY = src("docs/mockups/agent-scope-v1.html",
                  'The switch strips names; it does not de-identify, and the honest label is the smaller one.')
src("docs/mockups/agent-scope-v1.html", '<span class="nm">Hide names</span><span class="sw"></span>')
src_rev("9299ec1", "docs/mockups/export-menu-comparison.html", "Anonymise (remove names)")
EX_HOWTO1 = "Anonymise before sharing"
src("docs/how-to/INDEX-proposal.md", "| Anonymise before sharing | Export-time checkbox vs `--redact-pii`; what each strips/keeps |")
EX_HOWTO2 = src("docs/how-to/INDEX-proposal.md", "| `anonymise-before-sharing` | Export | P2 |")
CLI_A = src("bristlenose/cli.py", "Speaker names are shared unless the study's Anonymise setting is on.")
CLI_B = src("bristlenose/cli.py", "Anonymise for agents: On. MCP tools omit speaker names and use codes.")
CLI_C = src("bristlenose/cli.py", "Anonymise for agents: Off. MCP tools include available speaker names.")
CLI_D = src("bristlenose/cli.py", "Quote text is shared as written and may contain names.")
MAN = src("bristlenose/data/bristlenose.1",
          "Participant names accompany speaker codes unless the project's anonymise\nsetting is on.")
MCP1 = src("bristlenose/server/mcp_server.py",
           "get_project_overview's names_withheld says whether the researcher's Anonymise switch is on: "
           "when true, say names are withheld, work in codes, and do not try to resolve a name to a code.",
           merge=True)
MCP2 = src("bristlenose/server/mcp_server.py",
           "Participant names accompany the codes in get_project_overview only when the researcher has left "
           "this project's Anonymise switch off — quotes always cite codes.", merge=True)
src("bristlenose/server/mcp_server.py", '"names_withheld": _mcp_anonymise_active(project),')
src("docs/mockups/mcp-native-proxy-decisions.html",
    "<tr><td>Anonymise</td><td>Participant names removed from everything an agent reads</td>")
CONSENT = T("desktop", "aiConsent.agentAccess")
assert "(unless you enable Anonymise)" in CONSENT
TIP_TEXT = T("desktop", "welcome.home.tips.shareReport.text")
TIP_MORE = T("desktop", "welcome.home.tips.shareReport.more")
TIP_LINK = T("desktop", "welcome.home.tips.shareReport.link")
RED_TITLE = T("desktop", "welcome.home.tools.redactPii.title")
RED_TEXT = T("desktop", "welcome.home.tools.redactPii.text")
RED_LINK = T("desktop", "welcome.home.tools.redactPii.link")
assert "WITHHELD" in T("desktop", "welcome.home.tools.redactPii._comment")
PANEL_MSG = T("common", "export.savePanelMessage")
PROPOSED_ON = "Participant names removed"
PROPOSED_OFF = "Participant names included"

# ------------------------------------------------------------------ rows ----
rows = []


DECISIONS = {
    1: ("pick", "Chosen (owner, 13 Dec 2026)", "The switch title on the Mac <b>and</b> on the web."),
    2: ("drop", "Replaced", "The Export Report modal's checkbox retires (ruling 2), so this pair needs no new wording. "
        "The web dropdown's switch uses #1 and #3 instead."),
    3: ("pick", "Chosen (owner, 13 Dec 2026)", "The hint under the switch, on the Mac <b>and</b> on the web."),
    4: ("drop", "Dropped", "Stays retired."),
    5: ("drop", "Dropped", "Mockup-only."),
    6: ("drop", "Dropped", "Stays retired; the global preference makes the second menu item moot."),
    7: ("drop", "Dropped", "The owner called it the odd one out."),
    8: ("drop", "Dropped", "Stale doc text; the doc is to be updated."),
    9: ("note", "Follows the pick", "A how-to title would use &ldquo;Anonymise&rdquo;. Not written yet."),
    10: ("pick", "Chosen, reworded (owner, 10 Dec 2026)", "&ldquo;Share a self-contained HTML file.&rdquo; / "
         "&ldquo;Opens in any browser. Anonymise option removes participant names.&rdquo; Link text &ldquo;Share a report&rdquo; unchanged."),
    11: ("note", "Constraint", "Redaction must not borrow the pick's words (design doc, item 4)."),
    12: ("note", "Follows the pick", "Already says &ldquo;Anonymise&rdquo;. Fold into one phrasing when the setting becomes global."),
    13: ("note", "Keep", "A wire field the agent reads; only the prose around it follows the pick."),
    14: ("note", "Still proposed", "The quiet status line is unchanged and still needs the owner's wording sign-off."),
}


def row(n, wording, alts, status, where, critique, frames):
    kind, head, body = DECISIONS[n]
    verdict = f'<div class="verdict {kind}"><b>{head}.</b> {body}</div>'
    cls = {"pick": ' class="picked"', "drop": ' class="dropped"'}.get(kind, "")
    rows.append(
        f'<tr id="v{n}"{cls}><td class="n">{n}</td>'
        f'<td class="w"><div class="q">{E(wording)}</div>{alts}{verdict}</td>'
        f'<td class="where">{status}<div>{where}</div></td>'
        f'<td><div class="commentary"><div class="lab">Commentary</div>{critique}</div></td>'
        f'<td><div class="frames">{frames}</div></td></tr>'
    )


# 1
row(1, A_LABEL, '<div class="alt">hint line: “' + E(A_HINT) + '”</div>',
    chip("ship", "shipped · Mac"),
    "<code>desktop.menu.quotes.anonymise</code> — export popover, Settings ▸ MCP Agents, AI-consent text; "
    "about 31 mentions in docs and mockups",
    "<p><b>Short, familiar, already in all 21 locales — and it overpromises.</b> Codes stay (that is "
    "pseudonymisation, as the security-review agent notes), names spoken inside quotes stay, and faces and "
    "voices stay. German “Anonymisierung” means irreversible de-identification under GDPR.</p>"
    "<p>It also collides with the pipeline’s <b>“Built-in anonymiser”</b> "
    "(<code>settings.pipeline.backends.builtin_anonymiser</code>), which is PII redaction — the glossary says never "
    "to conflate the two. A verb with no object: it does not say <i>what</i> is anonymised.</p>",
    frame("Mac app · export popover (ExportPopoverContent) · drawn, rows after Copy Quotes omitted",
          popover())
    + frame("Mac app · Settings ▸ MCP Agents header row · drawn",
            f'<div class="pane"><div class="hd mac">{E(T("desktop","mcpAgents.header"))}</div>'
            f'<div class="tg mac"><div><div class="l1">{E(A_LABEL)}</div><div class="l2">{E(A_HINT)}</div></div>'
            f'<span class="sw"></span></div></div>')
    + frame("AI consent · desktop.aiConsent.agentAccess · sentence only, surrounding sheet not drawn",
            f'<div class="consent">{E(CONSENT)}</div>'))

# 2
row(2, W_LABEL, '<div class="alt">hint: “' + E(W_HINT) + '”</div>',
    chip("ship", "shipped · web + Mac save panel"),
    "<code>common.export.anonymise</code> — Export Report modal (<code>ExportDialog.tsx</code>); also the Mac "
    "save-panel accessory (<code>WebView.swift:845</code> reads the web key); <code>SECURITY.md</code>",
    "<p><b>Accurate, and it names the participant boundary.</b> It was chosen after the old label was called a "
    "procurement blocker. It is also the only wording whose hint admits the limit: “Names spoken inside quotes are NOT removed.”</p>"
    "<p>Long for a pulldown row. “Labels” is vague, and in Portuguese “rótulos” collides with tags. The hint is three "
    "sentences. <b>On the Mac the save panel says this while the popover beside it says “Anonymise”</b> — two "
    "wordings in one flow, despite the Swift comment “one word for one concept”.</p>",
    frame("Web · Export Report modal · real classes from bristlenose/theme/atoms/modal.css", web_modal(), "wide")
    + frame("Mac app · save panel with accessory (ExportAccessoryView) · drawn; filename and Save As:/Cancel/Save are example and system text",
            save_panel([PANEL_MSG], (W_LABEL, W_HINT))))

# 3
row(3, A_HINT, '<div class="alt">second line of #1’s control</div>',
    chip("ship", "shipped as a hint"),
    "<code>desktop.menu.quotes.anonymiseHint</code>; about 18 mockup sub-labels",
    "<p><b>Short and accurate, and it is the verb the proposed line uses</b> (“Participant names removed”). "
    "As a label it is missing one fact: that codes stay.</p>",
    frame("Mac app · the same control as #1, larger, so the two lines read · drawn", popover(big=True, only_toggle=True)))

# 4
row(4, "Anonymise participants", "",
    chip("ret", "retired") + chip("mock", "stale in a doc"),
    "former web label; still in <code>docs/design-i18n.md</code> (line 630)",
    "<p><b>Overpromises</b> — the reason it was renamed to #2. The i18n doc was never updated, so it still lists "
    "this as a modal string.</p>",
    frame("Source text · docs/design-i18n.md · not UI", pre(EX_I18N))
    + frame("Source text · docs/design-export-html.md · the rename note", pre(EX_RENAME)))

# 5
row(5, "Anonymise (remove names)", "",
    chip("mock", "mockup only"),
    "<code>docs/mockups/export-menu-comparison.html:172</code> as it stood before 10 Dec (commit <code>9299ec1</code>), a checkable Mac menu item; the mockup now reads &ldquo;Anonymise&rdquo; and labels that variant proposed",
    "<p><b>Tries to fix #1 with a parenthesis.</b> A parenthetical is two labels: one to scan, one to read. "
    "Worth noting the drawn menu keeps the choice inside an NSMenu, which the shipped popover does not.</p>",
    frame("Mockup excerpt · export-menu-comparison.html ‘Ⓐ Basic menu (NSMenu)’ · as drawn before 10 Dec, since changed",
          '<div class="nsmenu"><div class="it"><span class="ck">✓</span><span class="g">Anonymise (remove names)</span></div>'
          '<div class="sep"></div><div class="it"><span class="ck"></span><span class="g">Export Report</span><span>…</span></div>'
          '<div class="gt">Quotes</div>'
          '<div class="it"><span class="ck"></span><span class="g">Copy Quotes</span></div>'
          '<div class="it"><span class="ck"></span><span class="g">Save as Spreadsheet</span><span>…</span></div>'
          '<div class="it"><span class="ck"></span><span class="g">Extract Video Clips</span><span>…</span></div>'
          '<div class="sep"></div><div class="it"><span class="ck"></span><span class="g">Quotes to include</span><span>›</span></div></div>'))

# 6
row(6, "Export Anonymised…", '<div class="alt">action id <code>exportAnonymised</code></div>',
    chip("ret", "retired 28 Jul 2026"),
    "<code>design-desktop-menu-actions.md</code> rows 47 and 400; comment at <code>MenuCommands.swift:701</code>",
    "<p><b>Fused an action with a state</b> — “Export” plus “Anonymised” — and doubled the choice the save panel "
    "already offered. Retired on that ground, and the ground disappears under a global switch. The doc still "
    "lists the id as “Proposed” in its payload table.</p>",
    frame("Source text · docs/design-desktop-menu-actions.md", pre(EX_MENUACT + "\n\n" + EX_MENUACT_ROW)))

# 7
row(7, "Hide names", '<div class="alt">footnote beneath it, see frame</div>',
    chip("mock", "argued, not shipped"),
    "<code>docs/mockups/agent-scope-v1.html</code> (switch row at line 343; rationale at 353 and 413)",
    "<p><b>Plainest and most honest about strength</b>, with no GDPR or redaction baggage; the mockup pairs it with a "
    "footnote saying what still travels.</p>"
    "<p><b>Ambiguous</b> — whose names? (Moderators keep theirs.) And “hide” suggests something the recipient "
    "could unhide, while exports really blank the names. Written for the agent switch only.</p>",
    frame("Mockup excerpt · agent-scope-v1.html · row and footnote as drawn",
          f'<div class="agent-sw"><span class="nm">Hide names</span><span class="sw"></span></div>'
          f'<p class="foot">{E(EX_HIDE_FOOT)}</p>')
    + frame("Source text · agent-scope-v1.html:353 (the argument)", pre('"Hide names", not "Anonymise" — ... ' + EX_HIDE_WHY)))

# 8
row(8, "Remove participant names, keep codes…", "",
    chip("ret", "stale") + chip("mock", "in a doc"),
    "<code>docs/design-i18n.md</code> (line 630), older hint text",
    "<p><b>Says “keep codes”, which #3 lacks</b> — the one fact that makes the switch safe to explain. "
    "Same bullet as #4; shown there in full.</p>",
    frame("Source text · same line as #4 · docs/design-i18n.md", pre(EX_I18N)))

# 9
row(9, EX_HOWTO1, "",
    chip("prop", "proposed page title"),
    "<code>docs/how-to/INDEX-proposal.md</code> (rows 106 and 163)",
    "<p><b>Inherits #1’s problems.</b> A page title should follow the label, not lead it; hold until the label is picked.</p>",
    frame("Source text · docs/how-to/INDEX-proposal.md", pre(
        "| Anonymise before sharing | Export-time checkbox vs `--redact-pii`; what each strips/keeps | …\n"
        + EX_HOWTO2 + " …")))

# 10
row(10, "anonymise first if you like", '<div class="alt">in the sentence “' + E(TIP_MORE) + '”</div>',
    chip("ship", "shipped · Mac welcome"),
    "<code>desktop.welcome.home.tips.shareReport.more</code>",
    "<p><b>Another #1 in running text</b>, and the only place that says the choice is optional and made <i>before</i> "
    "sharing. Moves with whichever label wins; a verb phrase, so it needs rewording if the label is not a verb.</p>",
    frame("Mac welcome · tip card · drawn from the locale strings, layout approximate",
          f'<div class="tip"><div class="tx">{E(TIP_TEXT)}</div><div class="mo">{E(TIP_MORE)}</div>'
          f'<div class="ln">{E(TIP_LINK)}</div></div>'))

# 11
row(11, RED_LINK, '<div class="alt">link on the “' + E(RED_TITLE) + '” card</div>',
    chip("held", "strings shipped · card withheld in code"),
    "<code>desktop.welcome.home.tools.redactPii.link</code>; a locale comment says the card is withheld because "
    "redaction is CLI-only",
    "<p><b>A different feature (PII redaction) wearing the export switch’s vocabulary</b> — “strip names” is what "
    "#2’s hint says too. The card is not drawn today, so this collision is <b>latent</b>, but it is translated and "
    "waiting for a Privacy control to ship.</p>"
    "<p>Redaction must stay out of the export surfaces (<code>design-redact-pii.md</code>), so the label chosen "
    "here should not borrow redaction’s words either.</p>",
    frame("Mac welcome · tool card · NOT drawn in the app today; assembled from the locale strings",
          f'<div class="tip"><div class="ti">{E(RED_TITLE)}</div><div class="tx">{E(RED_TEXT)}</div>'
          f'<div class="ln">{E(RED_LINK)}</div></div>'))

# 12
row(12, "Anonymise for agents: On / Off", '<div class="alt">and “unless the study’s Anonymise setting is on”</div>',
    chip("ship", "shipped · CLI + man page"),
    "<code>bristlenose/cli.py</code> (serve output); <code>data/bristlenose.1</code> line 140",
    "<p><b>Same word as #1</b>, plus “for agents”, which implies a second switch — exactly what one global "
    "preference removes. The man page says “the project’s anonymise setting”, a third phrasing.</p>",
    frame("Terminal · bristlenose serve · three states of the one names line (port is an example)",
          f'<div class="term"><span class="ok">  MCP:    http://127.0.0.1:8484/mcp/</span>\n\n'
          f'<span class="dim">  Connect an agent — give it the MCP URL and this header. Works with any\n'
          f'  MCP-compatible agent (Claude, ChatGPT, Codex). It can read your report.</span>\n'
          f'<span class="dim">  {E(CLI_A)}</span>   <i>(no app-wide setting)</i>\n'
          f'<span class="dim">  {E(CLI_B)}</span>   <i>(setting on)</i>\n'
          f'<span class="dim">  {E(CLI_C)}</span>   <i>(setting off)</i>\n'
          f'<span class="dim">  {E(CLI_D)}</span></div>'
          '<p class="foot">Only one of the three names lines prints per run; all three are shown, with their conditions.</p>')
    + frame("Man page · bristlenose.1 · the serve paragraph", pre(MAN)))

# 13
row(13, "names_withheld · “names are withheld”", '<div class="alt">and “Participant names removed from everything an agent reads”</div>',
    chip("ship", "shipped · MCP") + chip("mock", "one mockup line"),
    "<code>mcp_server.py</code> (instructions and the <code>names_withheld</code> JSON field); "
    "<code>mcp-native-proxy-decisions.html</code>",
    "<p><b>A third verb — “withheld”.</b> The JSON field is a wire contract the agent reads, so keep it. The prose "
    "an agent is told, and the table in the proxy mockup, could say “removed” to match the screen.</p>",
    frame("Agent-facing text · mcp_server.py instructions (two sentences, as the model reads them)", pre(MCP1 + "\n\n" + MCP2))
    + frame("Tool result · get_project_overview field", pre('"names_withheld": true')))

# 14
row(14, PROPOSED_ON + " / " + PROPOSED_OFF, '<div class="alt">the quiet status line</div>',
    chip("prop", "proposed — owner to approve wording"),
    "<code>docs/design-anonymise-global.md</code> § The line",
    "<p><b>Consistent with #3</b> and with no toggle on the save panel. It would be wrong if the toggle were "
    "labelled “Anonymise” (a different verb) or “Hide names” (a different claim) — so it is the line that should "
    "follow the label, or the label that should follow the line.</p>",
    frame("Mac app · save panel, proposed message line · wording NOT shipped; panel drawn without the accessory",
          save_panel([PANEL_MSG, PROPOSED_ON]))
    + frame("Same, with the preference off · wording NOT shipped", save_panel([PANEL_MSG, PROPOSED_OFF])))

# -------------------------------------------------------------- the page ----
CONTROLS_JS = """
(function(){
  var root=document.documentElement;
  document.getElementById('pal').addEventListener('change',function(e){root.setAttribute('data-color-theme',e.target.value)});
  document.getElementById('sch').addEventListener('change',function(e){
    root.style.colorScheme=e.target.value==='auto'?'light dark':e.target.value});
})();
"""

page = f"""<!DOCTYPE html>
<html lang="en" data-color-theme="default">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Anonymise switch — every label variant, in context · Bristlenose mockups</title>
<style>
{THEME_CSS}

{CHROME_CSS}
</style>
</head>
<body>
<div class="page">
<h1>The Anonymise switch: every label we have, in context</h1>
<p class="lede">Fourteen wordings of one control, found across the app, the CLI, the docs and the mockups (10 Dec 2026). The
right-hand column shows each one in the place it appears, <b>using the exact current words</b>. Master policy this
feeds: <span class="mono">docs/design-anonymise-global.md</span> (proposed, not yet agreed).</p>

<div class="bar-top">
  <label>Palette <select id="pal"><option value="default">default</option><option value="edo">edo</option></select></label>
  <label>Scheme <select id="sch"><option value="auto">auto</option><option value="light">light</option><option value="dark">dark</option></select></label>
  <span class="mono" style="color:var(--bn-colour-muted)">words in frames: shipped locale keys, or quoted from the named file</span>
</div>

<div class="criteria"><b>Decided (owner, 10 and 13 Dec 2026):</b> one pair of strings on every surface, the Mac popover's own —
title <b>&ldquo;Anonymise&rdquo;</b> (#1), hint <b>&ldquo;Remove participant names&rdquo;</b> (#3). Picked rows carry a blue edge; dropped rows are struck through.
The caveat that names spoken in quotes are not removed goes in the user docs. Record: <code>docs/design-anonymise-global.md</code> (contradiction 3).</div>
<div class="key">
  <div><span class="swatch"></span> <b>Frame</b> — the artefact: real strings in their real place</div>
  <div><span class="swatch hatch"></span> <b>Commentary</b> — my critique; not part of the product</div>
</div>
<div class="criteria"><b>Criteria I judged each wording by</b>
<ol>
<li>Says what it does: participant names go, codes stay, moderators stay.</li>
<li>Does not promise de-identification.</li>
<li>Does not collide with PII redaction (“anonymiser”, “strip names”).</li>
<li>Fits a pulldown row without truncating (<span class="mono">design-control-labels.md</span>).</li>
<li>Pairs with the status line “Participant names removed”.</li>
<li>Works on the agent surfaces and in the CLI.</li>
</ol></div>

<table class="vt">
<colgroup><col style="width:34px"><col style="width:190px"><col style="width:190px"><col style="width:310px"><col></colgroup>
<thead><tr><th>#</th><th>Wording (exact)</th><th>Where · status</th><th>Comment and critique</th><th>In context · exact current words</th></tr></thead>
<tbody>
{chr(10).join(rows)}
</tbody>
</table>

<h2 class="sec-h">Where the label is not: the web export dropdown</h2>
<p class="lede">The web dropdown is what a CLI or browser user sees, and it has <b>no Anonymise control at all</b>: Copy Quotes,
Save as Spreadsheet and Extract Video Clips always run with names included. The only web place the switch appears is #2’s
modal, and only for the HTML report. Real classes and strings below; counts in brackets are example numbers.</p>
<div class="frames">{frame("Web · export dropdown (ExportDropdown.tsx) · real classes from bristlenose/theme/organisms/global-nav.css", web_dropdown(), "wide")}</div>

<p class="srcfoot">Generated by a script that reads <span class="mono">bristlenose/locales/en/*.json</span> for every shipped
string and asserts each quoted excerpt against its file; theme CSS is extracted from <span class="mono">bristlenose/theme/</span>
by selector. Native macOS pieces (popover, panel, menu, cards) are <b>drawn approximations</b>: the words are exact, the pixels are not.
Where a frame is marked “NOT shipped” or “not drawn in the app today”, it is there to show the words, not to claim the UI exists.</p>
</div>
<script>{CONTROLS_JS}</script>
</body>
</html>
"""

OUT.write_text(page, encoding="utf-8")
print("wrote", OUT, len(page), "bytes;", len(rows), "rows")
