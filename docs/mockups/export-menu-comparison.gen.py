"""Generates export-menu-comparison.html from the theme CSS and the en locale files.

Run: python3 docs/mockups/export-menu-comparison.gen.py (do not hand-edit the HTML).
"""
# ruff: noqa: E701, E702, E741, N802, N806, N816, UP031  (terse mockup generator, not product code)
import json
import pathlib

R = pathlib.Path(__file__).resolve().parents[2]
T = R / 'bristlenose/theme'
OUT = R / 'docs/mockups/export-menu-comparison.html'

en_d = json.load(open(R / 'bristlenose/locales/en/desktop.json'))
en_c = json.load(open(R / 'bristlenose/locales/en/common.json'))
def D(k):
    o = en_d
    for p in k.split('.'): o = o[p]
    return o
def C(k):
    o = en_c
    for p in k.split('.'): o = o[p]
    return o
def n(s, **kw):
    for a, b in kw.items():
        s = s.replace('{{' + a + '}}', str(b))
    return s

def whole(rel):
    p = T / rel
    txt = p.read_text(encoding='utf-8')
    k = txt.count('\n') + 1
    return '/* ════ bristlenose/theme/%s — lines 1–%d ════ */\n%s\n' % (rel, k, txt)

def lines(rel, a, b):
    L = (T / rel).read_text(encoding='utf-8').split('\n')
    return '/* ════ bristlenose/theme/%s — lines %d–%d ════ */\n%s\n' % (rel, a, b, '\n'.join(L[a-1:b]))

gn = (T / 'organisms/global-nav.css').read_text(encoding='utf-8').split('\n')
nav_end = next(i for i, l in enumerate(gn) if l.startswith('.bn-tab-icon svg')) + 3   # through its closing brace
exp_a = next(i for i, l in enumerate(gn) if l.startswith('/* Export dropdown (NavBar)')) + 1
exp_b = next(i for i, l in enumerate(gn) if l.startswith('/* Responsive: collapse dashboard')) - 1
assert gn[nav_end - 1].strip() == '}', gn[nav_end - 1]

real_css = ''.join([
    whole('tokens.css'), whole('tokens-typography.css'),
    whole('colors/palette-default.css'), whole('colors/palette-edo.css'),
    whole('atoms/icon.css'),
    lines('organisms/global-nav.css', 1, nav_end),
    lines('organisms/global-nav.css', exp_a, exp_b),
])

# ── shipped strings ──
S = {
  'tabs': [C('nav.sessions'), C('nav.quotes'), C('nav.screens'), C('nav.codebook')],
  'exportBtn': C('buttons.export'),
  'copyQuotes': C('export.copyQuotes'), 'pasteHint': C('export.pasteHint'),
  'xlsx': C('export.saveAsSpreadsheet'), 'clips': C('export.extractClips'),
  'burnWeb': C('export.clips.burnSubtitles'),
  'scopeAll': C('export.scope.all'), 'scopeSel': C('export.scope.selected'), 'scopeStar': C('export.scope.starred'),
  'scrExport': C('export.screens.exportScreens'), 'scrHint': C('export.screens.exportHint'),
  'report': C('export.exportReport'), 'miro': C('miro.menuLabel'), 'figjam': C('figjam.menuLabel'),
  'modalAnon': C('export.anonymise'), 'modalAnonHint': C('export.anonymiseHint'),
}
# One pair of strings on both surfaces: the Mac popover's own keys (owner, 13 Dec 2026).
PROPOSED_WEB_LABEL = D('menu.quotes.anonymise')
PROPOSED_WEB_HINT = D('menu.quotes.anonymiseHint')

ICON_DL = '<svg class="bn-icon" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" x2="12" y1="15" y2="3"/></svg>'
ICON_CHK = '<svg class="bn-icon bn-icon--menu" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20 6 9 17l-5-5"/></svg>'

def web_menu(proposed=False):
    h = []
    def item(label, cls='', extra=''):
        return '<li role="menuitem" class="export-dropdown-item%s"%s>%s</li>' % (cls, extra, label)
    def group(head, hint=None, option=''):
        o = ['<li role="presentation" class="export-dropdown-group-label">%s</li>' % head, option]
        for lab, cnt, dis in ((S['scopeAll'], 34, False), (S['scopeSel'], 0, True), (S['scopeStar'], 8, False)):
            o.append(item(n(lab, n=cnt), ' export-dropdown-scope' + (' is-disabled' if dis else ''),
                          ' aria-disabled="true"' if dis else ''))
        if hint: o.append('<li role="none" class="export-dropdown-hint">%s</li>' % hint)
        return ''.join(o)
    sep = '<li role="separator" class="export-dropdown-separator"></li>'
    if proposed:
        h.append('<li role="menuitemcheckbox" aria-checked="false" class="export-dropdown-item mk-prop-row">'
                 '<span class="mk-grow">%s</span><span class="sw" aria-hidden="true"></span></li>' % PROPOSED_WEB_LABEL)
        h.append('<li role="none" class="export-dropdown-hint mk-long">%s</li>' % PROPOSED_WEB_HINT)
        h.append(sep)
    h.append('<div class="t-q">')
    h.append(group(S['copyQuotes'], S['pasteHint'])); h.append(sep)
    h.append(group(S['xlsx'])); h.append(sep)
    burn = ('<li role="menuitemcheckbox" aria-checked="false" class="export-dropdown-item export-dropdown-scope">'
            '<span class="export-dropdown-check" aria-hidden="true"></span>%s</li>' % S['burnWeb'])
    h.append(group(S['clips'], None, burn)); h.append(sep)
    h.append('</div><div class="t-s">')
    h.append(item(S['scrExport']))
    h.append('<li role="none" class="export-dropdown-hint">%s</li>' % S['scrHint']); h.append(sep)
    h.append('</div>')
    h.append(item(S['report'])); h.append(sep)
    h.append(item(S['miro'])); h.append(item(S['figjam']))
    return '<ul role="menu" class="export-dropdown-menu">%s</ul>' % ''.join(h)

def web_frame(scheme, title, proposed=False):
    tabs = ''.join('<button class="bn-tab%s" data-tab="%s">%s</button>' % (
        '', k, v) for k, v in (('sessions', S['tabs'][0]), ('quotes', S['tabs'][1]), ('screens', S['tabs'][2]), ('codebook', S['tabs'][3])))
    return ('<figure class="frame">'
            '<figcaption class="frame-bar"><span>%s</span></figcaption>'
            '<div class="web-frame scheme-%s%s"><nav class="bn-global-nav">%s<div class="bn-tab-tools">'
            '<div class="export-dropdown-wrapper"><button class="bn-tab bn-tab-icon" aria-label="%s" aria-haspopup="menu" aria-expanded="true" title="%s">%s</button>%s</div>'
            '</div></nav><div class="web-body"></div></div></figure>') % (
        title, scheme, ' is-proposed' if proposed else '', tabs, S['exportBtn'], S['exportBtn'], ICON_DL, web_menu(proposed))

# ── Mac popover ──
def svg(path, w=18):
    return ('<svg width="%d" height="%d" viewBox="0 0 18 18" fill="none" stroke="currentColor" stroke-width="1.4" '
            'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">%s</svg>') % (w, w, path)
IC = {
 'share': svg('<path d="M9 2v9"/><path d="M5.5 5L9 1.5 12.5 5"/><path d="M3 9.5H2v6.5h14V9.5h-1"/>'),
 'clip': svg('<rect x="3" y="2.5" width="9" height="12" rx="1.5"/><path d="M6 14.5v1A1.5 1.5 0 007.5 17h6A1.5 1.5 0 0015 15.5v-9A1.5 1.5 0 0013.5 5H12"/>'),
 'table': svg('<rect x="2.5" y="3.5" width="13" height="11" rx="1.5"/><path d="M2.5 7.5h13M7 3.5v11"/>'),
 'film': svg('<rect x="2.5" y="4" width="13" height="10" rx="1.5"/><path d="M2.5 7h13M5 4v3M9 4v3M13 4v3"/>'),
 'grid': svg('<rect x="2.5" y="2.5" width="5.5" height="5.5" rx="1"/><rect x="10" y="2.5" width="5.5" height="5.5" rx="1"/><rect x="2.5" y="10" width="5.5" height="5.5" rx="1"/><rect x="10" y="10" width="5.5" height="5.5" rx="1"/>'),
 'down': svg('<path d="M9 1.5v9"/><path d="M5.5 7L9 10.5 12.5 7"/><path d="M3 9.5H2v6.5h14V9.5h-1"/>'),
 'photo': svg('<rect x="2" y="3.5" width="14" height="11" rx="1.5"/><circle cx="6.5" cy="7.5" r="1.2"/><path d="M2.5 13l4-3.5 3 2.5 2.5-2 3.5 3"/>'),
 'folder': svg('<path d="M2 5.5A1.5 1.5 0 013.5 4h3l1.5 1.5h6A1.5 1.5 0 0115.5 7v6.5A1.5 1.5 0 0114 15H3.5A1.5 1.5 0 012 13.5z"/>'),
}
def prow(icon, title, sub, disc=None, open_=False, dim=False):
    chev = '<span class="pop-chevron%s">›</span>' % (' open' if open_ else '') if disc is not None else ''
    h = '<div class="pop-row%s"><span class="pop-ic">%s</span><span class="pop-txt"><span class="pop-title">%s</span><span class="pop-sub">%s</span></span>%s</div>' % (
        ' dim' if dim else '', IC[icon], title, sub, chev)
    if disc is not None and open_:
        h += '<div class="pop-more">%s</div>' % ''.join('<div class="pop-subrow">%s</div>' % d for d in disc)
    return h
def burn_row(checked=False):
    return ('<div class="pop-burn"><span class="mac-cb%s"></span><span>%s</span></div>' % (' on' if checked else '', D('menu.quotes.burnSubtitles')))
def mac_popover(tab, anon=False, selected=0, starred=0, total=34, open_copy=False, open_sheet=False):
    h = ['<div class="pop-toggle"><span class="pt-txt"><span class="pt-title">%s</span><span class="pt-sub">%s</span></span><span class="mac-switch%s"></span></div>' % (
        D('menu.quotes.anonymise'), D('menu.quotes.anonymiseHint'), '' if anon else ' off'), '<div class="mac-sep"></div>']
    h.append(prow('share', D('menu.file.exportReport'), D('menu.quotes.reportHint')))
    if tab == 'quotes':
        if selected or starred:
            subs = [n(D('menu.quotes.copyScopeAll'), count=total)]
            if selected: subs.append(n(D('menu.quotes.copyScopeSelected'), count=selected))
            if starred: subs.append(n(D('menu.quotes.copyScopeStarred'), count=starred))
            h.append(prow('clip', D('menu.quotes.copyQuotes'), D('menu.quotes.copyHint'), subs, open_copy))
        else:
            h.append(prow('clip', D('menu.quotes.copyQuotes'), D('menu.quotes.copyHint')))
        h.append(prow('table', D('menu.quotes.saveSpreadsheet'), D('menu.quotes.spreadsheetHint'),
                      [D('menu.quotes.formatCSV'), D('menu.quotes.formatXLSX')], open_sheet))
        h.append(prow('film', D('menu.quotes.extractClips'), D('menu.quotes.clipsHint')))
        h.append(burn_row())
    if tab == 'screens':
        h.append(prow('clip', D('menu.file.copyScreens'), D('menu.file.copyScreensHint')))
        h.append(prow('photo', D('menu.file.exportScreens'), D('menu.file.exportScreensHint')))
    if tab == 'sessions':
        h.append(prow('folder', D('menu.quotes.revealTranscripts'), D('menu.quotes.revealTranscriptsHint')))
    h.append('<div class="mac-sep"></div>')
    h.append(prow('grid', C('miro.menuLabel'), C('miro.screensPopoverSubtitle') if tab == 'screens' else C('miro.popoverSubtitle')))
    if tab != 'screens':
        h.append(prow('down', C('figjam.menuLabel'), C('figjam.popoverSubtitle')))
    return '<div class="mac-pop">%s</div>' % ''.join(h)

MAC_TB_ICON = '<svg width="15" height="16" viewBox="0 0 16 17" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M8 1.5v9"/><path d="M5 4l3-3 3 3"/><path d="M3 8.5H2v6.5h12V8.5h-1"/></svg>'
def mac_frame(title, tab_on, body, mh=330):
    tabs = ''.join('<span%s>%s</span>' % (' class="on"' if t == tab_on else '', t) for t in S['tabs'])
    return ('<figure class="frame"><figcaption class="frame-bar"><span>%s</span></figcaption>'
            '<div class="mac-window"><div class="mac-titlebar"><span class="traffic r"></span><span class="traffic y"></span><span class="traffic g"></span></div>'
            '<div class="mac-toolbar"><div class="mac-tabs">%s</div><div class="anchor"><div class="mac-tbtn" title="%s">%s</div>%s</div></div>'
            '<div class="win-body" style="min-height:%dpx"></div></div></figure>') % (title, tabs, D('toolbar.exportShortcut'), MAC_TB_ICON, body, mh)

# ── Mac menu bar ──
def mi(label, kbd='', dim=False, check=False, chev=False):
    return '<div class="mac-item%s"><span class="check">%s</span><span class="grow">%s</span><span class="kbd">%s</span>%s</div>' % (
        ' dim' if dim else '', '✓' if check else '', label, kbd, '<span class="chev">›</span>' if chev else '')
def mmenu(items, title):
    return '<figure class="frame mini"><figcaption class="frame-bar"><span>%s</span></figcaption><div class="mac-menu static">%s</div></figure>' % (title, ''.join(items))

file_menu = mmenu([mi(D('menu.file.exportReport'), '⇧⌘E'), mi(D('menu.file.exportScreens'), dim=True), mi(D('menu.file.copyScreens'), dim=True)],
                  'File menu, export items only; Quotes tab frontmost')
quotes_menu = mmenu([
    mi(D('menu.quotes.copyQuotes'), chev=True), mi(D('menu.quotes.saveSpreadsheet'), chev=True),
    mi(D('menu.quotes.extractClips')), mi(D('menu.quotes.burnSubtitles'), check=True),
    mi(C('miro.menuLabel')), mi(C('figjam.menuLabel'))], 'Quotes menu, export section only; Burn Subtitles shown ticked')
copy_sub = mmenu([mi(n(D('menu.quotes.copyScopeAll'), count=34)), mi(n(D('menu.quotes.copyScopeSelected'), count=0), dim=True),
                  mi(n(D('menu.quotes.copyScopeStarred'), count=8))], 'Copy Quotes submenu; nothing selected, 8 starred')
sheet_sub = mmenu([mi(D('menu.quotes.formatCSV')), mi(D('menu.quotes.formatXLSX'))], 'Save as Spreadsheet submenu')
proj_menu = mmenu([mi(D('menu.quotes.revealTranscripts'))], 'Project menu, one item (next to Show in Finder)')

savepanel = ('<figure class="frame"><figcaption class="frame-bar"><span>NSSavePanel accessory (Export Report only)</span></figcaption>'
             '<div class="mac-save"><label class="sv-cb"><span class="mac-cb"></span><span>%s</span></label><div class="sv-hint">%s</div></div></figure>') % (S['modalAnon'], S['modalAnonHint'])

# ── proposed Ⓐ (old sketch), wording corrected to the shipped keys ──
def amenu():
    q = ['<div class="mac-item checked"><span class="check">✓</span><span class="grow">%s</span></div>' % D('menu.quotes.anonymise'), '<div class="mac-sep"></div>',
         '<div class="mac-item"><span class="check"></span><span class="grow">%s</span></div>' % D('menu.file.exportReport'),
         '<div class="mac-grouptitle">%s</div>' % C('nav.quotes'),
         '<div class="mac-item"><span class="check"></span><span class="grow">%s</span></div>' % D('menu.quotes.copyQuotes'),
         '<div class="mac-item"><span class="check"></span><span class="grow">%s</span></div>' % D('menu.quotes.saveSpreadsheet'),
         '<div class="mac-item"><span class="check"></span><span class="grow">%s</span></div>' % D('menu.quotes.extractClips'),
         '<div class="mac-sep"></div>',
         '<div class="mac-item"><span class="check"></span><span class="grow">%s</span></div>' % C('miro.menuLabel'),
         '<div class="mac-item"><span class="check"></span><span class="grow">%s</span></div>' % C('figjam.menuLabel')]
    return '<div class="mac-menu static">%s</div>' % ''.join(q)
flyA = mmenu([mi(n(D('menu.quotes.copyScopeAll'), count=34)), mi(n(D('menu.quotes.copyScopeSelected'), count=16)), mi(n(D('menu.quotes.copyScopeStarred'), count=8))],
             'proposed Ⓐ copy-scope flyout, shipped scope strings')
variantA = '<figure class="frame mini"><figcaption class="frame-bar"><span>Ⓐ basic NSMenu, proposed, not shipped</span></figcaption>%s</figure>' % amenu()

# ── page ──
CHROME = r'''
  /* ═══════ mockup chrome (not the product). Page paper = the real tokens above. ═══════ */
  * { box-sizing: border-box; }
  html { color-scheme: light dark; }
  body { margin: 0; padding: 2rem 2rem 4rem; background: var(--bn-colour-quote-bg); color: var(--bn-colour-text); font-family: var(--bn-font-body); -webkit-font-smoothing: antialiased; }
  h1 { font-size: 1.35rem; margin: 0 0 .35rem; }
  h2.scene { font-size: 1.05rem; margin: 2.6rem 0 .25rem; }
  .scene-sub { color: var(--bn-colour-muted); font-size: .85rem; margin: 0 0 1rem; max-width: 64rem; }
  .lede { color: var(--bn-colour-muted); max-width: 64rem; line-height: 1.5; margin: 0 0 1rem; font-size: .93rem; }
  code { font-family: var(--bn-font-mono); font-size: .85em; background: var(--bn-colour-hover); padding: .05rem .3rem; border-radius: 4px; }
  .ctl { position: sticky; top: 0; z-index: 400; display: flex; flex-wrap: wrap; gap: 1rem; align-items: center; padding: .5rem .8rem; margin: 0 0 1rem; background: var(--bn-colour-bg); border: 1px solid var(--bn-colour-border); border-radius: 8px; }
  .ctl .lbl { font-size: var(--bn-text-caption); text-transform: uppercase; letter-spacing: .05em; color: var(--bn-colour-muted); margin-right: .3rem; }
  .seg { display: inline-flex; border: 1px solid var(--bn-colour-border); border-radius: 8px; overflow: hidden; }
  .seg button { appearance: none; border: 0; background: var(--bn-colour-bg); color: var(--bn-colour-text); cursor: pointer; font: inherit; font-size: var(--bn-text-label); padding: .35rem .85rem; }
  .seg button.active { background: var(--bn-colour-accent); color: #fff; }
  /* commentary: hatched edge band only, never behind text */
  .cm { border: 7px solid transparent; border-left: 3px solid var(--bn-colour-muted); max-width: 66rem; margin: 1rem 0; padding: .6rem .9rem;
        background: linear-gradient(var(--bn-colour-quote-bg), var(--bn-colour-quote-bg)) padding-box, repeating-linear-gradient(135deg, var(--bn-colour-border) 0 5px, transparent 5px 10px) border-box;
        font-size: .86rem; line-height: 1.6; }
  .cm .tag { font-family: var(--bn-font-mono); font-size: .7rem; text-transform: uppercase; letter-spacing: .06em; color: var(--bn-colour-muted); display: block; margin-bottom: .25rem; }
  .cm ul { margin: .3rem 0 0; padding-left: 1.1rem; } .cm li { margin: .15rem 0; }
  .cm table { border-collapse: collapse; font-size: .8rem; width: 100%; margin-top: .4rem; }
  .cm th, .cm td { text-align: left; vertical-align: top; padding: .25rem .5rem; border-bottom: 1px solid var(--bn-colour-border); }
  .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(26rem, 1fr)); gap: 1.6rem 2rem; align-items: start; max-width: 96rem; }
  .row { display: flex; flex-wrap: wrap; gap: 1.2rem; align-items: flex-start; }
  figure.frame { margin: 0; }
  .frame-bar { font-family: var(--bn-font-mono); font-size: .72rem; color: var(--bn-colour-muted); padding: 0 0 .3rem; letter-spacing: .02em; }
  .proposed-bar .frame-bar span, figure.is-proposed-fig .frame-bar span { color: var(--bn-colour-accent); }
  .frame-bar span::before { content: "frame: "; opacity: .6; }
  /* web frames: real component CSS above; these only size the frame */
  .web-frame { background: var(--bn-colour-bg); color: var(--bn-colour-text); border: 1px solid var(--bn-colour-border); border-radius: 10px; padding: 0 .75rem; box-shadow: 0 8px 26px var(--bn-colour-shadow); }
  .web-frame.scheme-light { color-scheme: light; } .web-frame.scheme-dark { color-scheme: dark; }
  .web-frame .bn-global-nav { margin-bottom: 0; }
  .web-frame .bn-tab.active { color: var(--bn-colour-text); border-bottom-color: var(--bn-colour-accent); }
  .web-body { min-height: var(--wh, 660px); }
  .web-frame.is-proposed .web-body { min-height: calc(var(--wh, 660px) + 120px); }
  .export-dropdown-menu { z-index: 5; }
  .mk-prop-row .mk-grow { flex: 1; }
  .export-dropdown-hint.mk-long { white-space: normal; max-width: 19rem; line-height: 1.35; }
  /* bn switch recipe (skill §3), used only in the proposed web frame */
  .sw { width: 38px; height: 22px; border-radius: 11px; background: var(--bn-off-track, #c9c9cd); position: relative; flex: none; }
  .sw::after { content: ""; position: absolute; top: 2px; left: 2px; width: 18px; height: 18px; border-radius: 50%; background: #fff; box-shadow: 0 1px 2px rgba(0,0,0,.3); }
  body[data-web-tab="quotes"] .t-s, body[data-web-tab="screens"] .t-q, body[data-web-tab="other"] .t-q, body[data-web-tab="other"] .t-s { display: none; }
  /* macOS frames: native look, light only, hand-drawn (SwiftUI system colours, not bn tokens) */
  .mac-window { background: linear-gradient(#fcfcfc,#f3f3f3); border: 1px solid #d7d7d7; border-radius: 10px; box-shadow: 0 8px 26px rgba(0,0,0,.13); font-family: -apple-system,"SF Pro Text",system-ui,sans-serif; color: #1d1d1f; color-scheme: light; min-width: 24rem; }
  .mac-titlebar { height: 30px; display: flex; align-items: center; gap: 7px; padding: 0 12px; border-bottom: 1px solid #e2e2e2; background: linear-gradient(#f6f6f6,#ececec); border-radius: 10px 10px 0 0; }
  .traffic { width: 11px; height: 11px; border-radius: 50%; } .traffic.r{background:#ff5f57}.traffic.y{background:#febc2e}.traffic.g{background:#28c840}
  .mac-toolbar { display: flex; align-items: center; gap: .4rem; padding: .5rem .7rem; border-bottom: 1px solid #e6e6e6; }
  .mac-tabs { margin-right: auto; display: flex; gap: 2px; } .mac-tabs span { font-size: 13px; color: #555; padding: 3px 8px; border-radius: 6px; } .mac-tabs span.on { background: #e3e3e3; color: #111; font-weight: 590; }
  .mac-tbtn { width: 30px; height: 26px; border-radius: 6px; border: 1px solid #dcdcdc; background: linear-gradient(#fff,#f4f4f4); display: inline-flex; align-items: center; justify-content: center; color: #3a3a3a; }
  .anchor { position: relative; } .win-body { min-height: var(--mh, 330px); }
  .mac-switch { width: 30px; height: 18px; border-radius: 9px; background: #2c6cf0; position: relative; flex: none; }
  .mac-switch.off { background: #c9c9cd; }
  .mac-switch::after { content:""; position: absolute; top: 2px; left: 14px; width: 14px; height: 14px; border-radius: 50%; background: #fff; box-shadow: 0 1px 2px rgba(0,0,0,.3); }
  .mac-switch.off::after { left: 2px; }
  .mac-sep { height: 0; border-top: .5px solid rgba(0,0,0,.13); margin: 5px 8px; }
  .mac-grouptitle { font-size: 11px; font-weight: 600; color: #8d8d92; padding: 6px 12px 2px; }
  .mac-pop { position: absolute; top: 100%; right: 0; margin-top: 7px; width: 308px; padding: 6px 0; background: rgba(252,252,252,.98); border: .5px solid rgba(0,0,0,.14); border-radius: 11px; box-shadow: 0 14px 38px rgba(0,0,0,.24); z-index: 5; }
  .pop-toggle { display: flex; align-items: center; gap: 10px; padding: 8px 12px; }
  .pt-txt { display: flex; flex-direction: column; flex: 1; line-height: 1.25; }
  .pt-title { font-size: 13px; color: #1d1d1f; } .pt-sub { font-size: 10px; color: #8a8a8a; margin-top: 1px; }
  .pop-row { display: flex; align-items: flex-start; gap: 10px; padding: 6px 12px; margin: 0 6px; border-radius: 6px; }
  .pop-row:hover { background: rgba(0,0,0,.06); } .pop-row.dim { opacity: .4; }
  .pop-ic { flex: 0 0 18px; margin-top: 1px; color: #2c6cf0; }
  .pop-txt { display: flex; flex-direction: column; flex: 1; line-height: 1.25; }
  .pop-title { font-size: 13px; color: #1d1d1f; } .pop-sub { font-size: 10px; color: #8a8a8a; margin-top: 1px; }
  .pop-chevron { margin-left: auto; color: #8a8a8a; align-self: center; font-size: 12px; transition: transform .15s; } .pop-chevron.open { transform: rotate(90deg); }
  .pop-more { margin: 0 6px; } .pop-subrow { padding: 5px 12px 5px 40px; font-size: 13px; border-radius: 6px; } .pop-subrow:hover { background: rgba(0,0,0,.06); }
  .pop-burn { display: flex; align-items: center; gap: 6px; padding: 0 12px 6px 38px; font-size: 11px; color: #1d1d1f; }
  .mac-cb { width: 12px; height: 12px; border-radius: 3px; border: 1px solid #b9b9bd; background: #fff; display: inline-block; flex: none; }
  .mac-cb.on { background: #2c6cf0; border-color: #2c6cf0; }
  .mac-menu { background: rgba(248,248,248,.98); border: .5px solid rgba(0,0,0,.14); border-radius: 9px; box-shadow: 0 12px 34px rgba(0,0,0,.22); padding: 5px 6px; min-width: 15rem; font-family: -apple-system,"SF Pro Text",system-ui,sans-serif; color: #1d1d1f; color-scheme: light; }
  .mac-menu.static { position: static; display: inline-block; }
  .mac-item { display: flex; align-items: center; gap: 8px; padding: 3px 10px 3px 8px; font-size: 13.5px; line-height: 1.5; border-radius: 5px; white-space: nowrap; }
  .mac-item:hover { background: #2c6cf0; color: #fff; } .mac-item.dim { opacity: .4; }
  .mac-item .check { width: 14px; text-align: center; } .mac-item .grow { flex: 1; } .mac-item .kbd { opacity: .55; margin-left: 1.5rem; } .mac-item .chev { opacity: .5; }
  .mini .mac-menu { min-width: 14rem; }
  .mac-save { width: 380px; padding: 12px 20px; background: #f3f3f3; border: 1px solid #d7d7d7; border-radius: 8px; font-family: -apple-system,"SF Pro Text",system-ui,sans-serif; color: #1d1d1f; color-scheme: light; }
  .sv-cb { display: flex; gap: 6px; align-items: center; font-size: 13px; } .sv-hint { font-size: 11px; color: #8a8a8a; margin-top: 4px; }
  .hidden { display: none !important; }
'''

JS = r'''
  (function () {
    var heights = { sessions: 240, quotes: 660, screens: 300, codebook: 240 };
    function setWebTab(t) {
      var key = (t === 'sessions' || t === 'codebook') ? 'other' : t;
      document.body.setAttribute('data-web-tab', key);
      document.querySelectorAll('.web-frame').forEach(function (f) { f.style.setProperty('--wh', heights[t] + 'px'); });
      document.querySelectorAll('.web-frame .bn-global-nav .bn-tab[data-tab]').forEach(function (b) { b.classList.toggle('active', b.getAttribute('data-tab') === t); });
      document.querySelectorAll('#webtabs button').forEach(function (b) { b.classList.toggle('active', b.getAttribute('data-t') === t); });
    }
    document.querySelectorAll('#webtabs button').forEach(function (b) { b.addEventListener('click', function () { setWebTab(b.getAttribute('data-t')); }); });
    function setPal(p) {
      if (p === 'default') document.documentElement.removeAttribute('data-color-theme'); else document.documentElement.setAttribute('data-color-theme', p);
      document.querySelectorAll('#pal button').forEach(function (b) { b.classList.toggle('active', b.getAttribute('data-p') === p); });
    }
    document.querySelectorAll('#pal button').forEach(function (b) { b.addEventListener('click', function () { setPal(b.getAttribute('data-p')); }); });
    setWebTab('quotes');
  })();
'''

web_light = web_frame('light', 'WEB, shipped: ExportDropdown.tsx, light')
web_dark = web_frame('dark', 'WEB, shipped: ExportDropdown.tsx, dark')
web_prop = web_frame('light', 'WEB, PROPOSED, NOT SHIPPED: adds the switch row at the top', proposed=True).replace('<figure class="frame">', '<figure class="frame is-proposed-fig">')

m_q0 = mac_frame('MAC, shipped: Quotes tab, nothing selected or starred (Copy Quotes is a plain row)', S['tabs'][1], mac_popover('quotes'), 440)
m_q1 = mac_frame('MAC, shipped: Quotes tab, 16 selected, 8 starred; Anonymise switched on; Copy and Spreadsheet expanded', S['tabs'][1],
                 mac_popover('quotes', anon=True, selected=16, starred=8, open_copy=True, open_sheet=True), 640)
m_sc = mac_frame('MAC, shipped: Screens tab (no Quotes rows, no FigJam row)', S['tabs'][2], mac_popover('screens'))
m_se = mac_frame('MAC, shipped: Sessions tab', S['tabs'][0], mac_popover('sessions'))
m_ot = mac_frame('MAC, shipped: any other tab (Codebooks)', S['tabs'][3], mac_popover('codebook'))

html = '''<!doctype html>
<html lang="en" data-color-theme="default">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>Export menus: web dropdown, Mac popover, Mac menu bar (as shipped, with proposals labelled)</title>
<style>
/* Real design-system CSS, inlined whole or by line range from the tree. Each block is headed with its path. */
__REAL__
__CHROME__
</style>
</head>
<body>
  <h1>Export menus, as shipped</h1>
  <p class="lede">Every word and control inside a frame is the shipped build: the strings are keys from <code>bristlenose/locales/en/desktop.json</code> and <code>common.json</code>, the web menu is drawn with the real <code>.export-dropdown-*</code> CSS lifted from <code>organisms/global-nav.css</code>, and the Mac popover follows <code>ExportPopoverContent</code> in <code>ContentView.swift</code>. A frame whose chrome bar says <strong>proposed, not shipped</strong> is a proposal; nothing else in the artefact is.</p>

  <div class="cm"><span class="tag">Commentary, not product</span>
    Hatched bands like this one are commentary. Everything inside a bar-labelled frame is the artefact. Mac frames are hand-drawn approximations of SwiftUI (light mode only, SF Symbols approximated, system colours rather than bn tokens); web frames are real component CSS in both light and dark.
    <br /><strong>Master policy:</strong> <code>docs/design-anonymise-global.md</code> (proposed: one global sticky Anonymise preference; toggle in the pulldown, read-only line &lsquo;Participant names removed/included&rsquo; on each save panel/toast; nothing built).
  </div>

  <div class="ctl">
    <span><span class="lbl">Web tab</span><span class="seg" id="webtabs"><button data-t="quotes">__QUOTES__</button><button data-t="screens">__SCREENS__</button><button data-t="sessions">__SESSIONS__</button><button data-t="codebook">__CODEBOOK__</button></span></span>
    <span><span class="lbl">Palette</span><span class="seg" id="pal"><button data-p="default" class="active">default</button><button data-p="edo">edo</button></span></span>
  </div>

  <h2 class="scene">1 &middot; WEB export dropdown, as shipped</h2>
  <p class="scene-sub">Source: <code>frontend/src/components/ExportDropdown.tsx</code>. The Sessions and Codebooks tabs get the same short menu (Export Report&hellip;, Send to Miro&hellip;, Send to FigJam&hellip;).</p>
  <div class="grid">__WL____WD____WP__</div>
  <div class="cm"><span class="tag">Commentary, not product</span>
    <ul>
      <li><strong>Today the web dropdown has no Anonymise control at all.</strong> Copy, Save as Spreadsheet and Extract Video Clips always pass <code>anonymise=false</code> (<code>runScoped</code> in <code>ExportDropdown.tsx</code>; the comment there says it rides the Export Report modal checkbox, labelled &ldquo;__MODALANON__&rdquo;). Export Report&hellip;, Send to Miro&hellip; and Send to FigJam&hellip; open their own panels.</li>
      <li>Selected (0) is dimmed because nothing is selected; each scope row dims when its set is empty. Export Report&hellip; also dims while the first analysis is still delivering (not drawn).</li>
      <li>Third frame, <strong>proposed, not shipped</strong>: the web switch uses the Mac popover's own strings, &ldquo;__PL__&rdquo; with the hint &ldquo;__PH__&rdquo; under it, so the two surfaces say the same thing. The switch itself is a new element in this menu (the bn <code>.sw</code> recipe); nothing like it exists in the dropdown today, and the Mac switch stays &ldquo;__MACANON__&rdquo; / &ldquo;__MACHINT__&rdquo;.</li>
      <li>Web and Mac differ on purpose or by accident: web spreadsheet has no CSV/XLSX choice, shows its scope rows always, has no Reveal Transcripts, and spells Export Report with three dots; Mac says &ldquo;__MACREPORT__&rdquo;.</li>
    </ul>
  </div>

  <h2 class="scene">2 &middot; MAC export popover, as shipped</h2>
  <p class="scene-sub">Source: <code>ExportPopoverContent</code> (<code>ContentView.swift</code>), 308 pt wide. The toolbar button&rsquo;s tooltip is &ldquo;__TIP__&rdquo;. The popover is recreated on each open, so the switch always starts off.</p>
  <div class="row">__M1____M2__</div>
  <div class="row" style="margin-top:1.2rem">__M3____M4____M5__</div>
  <div class="cm"><span class="tag">Commentary, not product</span>
    <ul>
      <li>This is the &ldquo;richer popover&rdquo; the earlier version of this page called Variant B. It is the shipped control; the basic-menu Variant A is not built (scene 5).</li>
      <li>Anonymise is a <strong>switch</strong> (<code>.toggleStyle(.switch)</code>); Burn Subtitles into Clips is a small <strong>checkbox</strong> that does not close the popover; Copy Quotes becomes a disclosure only when something is selected or starred, and zero-count scopes are hidden here (the menu bar keeps them dimmed). The scope and format rows are disclosures with a chevron that turns 90&deg;.</li>
      <li>Export Report&hellip; dims while the report is partial. Send to Miro&hellip; dims without a running report server. Send to FigJam&hellip; is hidden on Screens and when its flag is off (on by default).</li>
      <li>The switch sets the payload&rsquo;s <code>anonymise</code> for whichever Mac export is picked next. Reveal Transcripts in Finder is native and ignores it.</li>
    </ul>
  </div>

  <h2 class="scene">3 &middot; MAC menu bar and save panel, as shipped</h2>
  <p class="scene-sub">Sources: <code>MenuCommands.swift</code> and <code>ExportAccessoryView.swift</code> / <code>WebView.swift</code>. SF Symbol icons on the menu items are not drawn.</p>
  <div class="row">__FM____QM____CS____SS____PM__</div>
  <div class="row" style="margin-top:1.2rem">__SP__</div>
  <div class="cm"><span class="tag">Commentary, not product</span>
    <ul>
      <li><strong>The menu bar has no Anonymise item</strong> (a TODO in <code>MenuCommands.swift</code> says it is waiting for a shared persisted flag). So the Quotes-menu exports send the default, off.</li>
      <li>Export Screens and Copy Screens live in File and dim off the Screens tab; Reveal Transcripts in Finder sits in the Project menu. Export Report&hellip; is <code>&#8679;&#8984;E</code>.</li>
      <li>The Export Report save panel carries its own checkbox, &ldquo;__MODALANON__&rdquo;. That is a second, separate anonymise control from the popover switch; the master policy proposes retiring it.</li>
    </ul>
  </div>

  <h2 class="scene">4 &middot; Anonymise wording, shipped vs proposed</h2>
  <div class="cm"><span class="tag">Commentary, not product</span>
    <table>
      <tr><th>Surface</th><th>Shipped</th><th>Proposed, not shipped</th></tr>
      <tr><td>Web dropdown</td><td>no control</td><td>switch &ldquo;__PL__&rdquo; + hint &ldquo;__PH__&rdquo;</td></tr>
      <tr><td>Web Export Report modal and Mac save panel</td><td>checkbox &ldquo;__MODALANON__&rdquo;; hint &ldquo;__MODALHINT__&rdquo;</td><td>retired in favour of the global preference</td></tr>
      <tr><td>Mac popover</td><td>switch &ldquo;__MACANON__&rdquo; / &ldquo;__MACHINT__&rdquo;</td><td>unchanged</td></tr>
      <tr><td>Save panel / toast</td><td>none</td><td>read-only line &ldquo;Participant names removed/included&rdquo; (owner wording, not in any locale file)</td></tr>
    </table>
  </div>

  <h2 class="scene">5 &middot; Earlier sketch, proposed, not shipped</h2>
  <p class="scene-sub">The first version of this page offered a basic <code>NSMenu</code> as Variant &#9400; against the popover. It was not built. Its labels now use the shipped strings; the group title &ldquo;__QUOTESNAV__&rdquo; (nav label reused) and the idea of a &ldquo;Quotes to include&rdquo; submenu (an earlier sketch; the shipped scope words are in the flyout) are the proposal.</p>
  <div class="row">__VA____FA__</div>
  <div class="cm"><span class="tag">Commentary, not product</span>
    Cost of &#9400;: no descriptive subtitles (one line per row), so the hints &ldquo;__MACHINT__&rdquo;, &ldquo;__PASTE__&rdquo; and the rest would be lost. Gain: pure SwiftUI <code>Menu</code>, VoiceOver and keyboard for free. Parked, per the code comment in <code>ContentView.swift</code>: PowerPoint quote slides.
  </div>

<script>
__JS__
</script>
</body>
</html>
'''
rep = {
 '__REAL__': real_css, '__CHROME__': CHROME, '__JS__': JS,
 '__WL__': web_light, '__WD__': web_dark, '__WP__': web_prop,
 '__M1__': m_q0, '__M2__': m_q1, '__M3__': m_sc, '__M4__': m_se, '__M5__': m_ot,
 '__FM__': file_menu, '__QM__': quotes_menu, '__CS__': copy_sub, '__SS__': sheet_sub, '__PM__': proj_menu, '__SP__': savepanel,
 '__VA__': variantA, '__FA__': flyA,
 '__QUOTES__': S['tabs'][1], '__SCREENS__': S['tabs'][2], '__SESSIONS__': S['tabs'][0], '__CODEBOOK__': S['tabs'][3],
 '__MODALANON__': S['modalAnon'], '__MODALHINT__': S['modalAnonHint'],
 '__PL__': PROPOSED_WEB_LABEL, '__PH__': PROPOSED_WEB_HINT,
 '__MACANON__': D('menu.quotes.anonymise'), '__MACHINT__': D('menu.quotes.anonymiseHint'),
 '__MACREPORT__': D('menu.file.exportReport'), '__TIP__': D('toolbar.exportShortcut'),
 '__QUOTESNAV__': C('nav.quotes'), '__PASTE__': S['pasteHint'],
}
# CHROME/JS contain no placeholders; substitute large blocks last so their text is not rescanned
order = ['__WL__','__WD__','__WP__','__M1__','__M2__','__M3__','__M4__','__M5__','__FM__','__QM__','__CS__','__SS__','__PM__','__SP__','__VA__','__FA__']
for k in [k for k in rep if k not in ('__REAL__','__CHROME__','__JS__')]:
    html = html.replace(k, rep[k])
for k in ('__CHROME__', '__JS__', '__REAL__'):
    html = html.replace(k, rep[k])
OUT.write_text(html, encoding='utf-8')
print(len(html))
