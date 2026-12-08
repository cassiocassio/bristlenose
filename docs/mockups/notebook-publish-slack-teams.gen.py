"""Generate notebook-publish-slack-teams.html: Send to Slack and Send to Teams, drawn on
Send to Miro's and Send to FigJam's shipped sheets (proposal, 8 Dec 2026).

The page chrome and the native popover styles are read from notebook-save-panel.html,
its sibling, so the two pages stay one family. Run from the repo root:

    python3 docs/mockups/notebook-publish-slack-teams.gen.py
"""

from __future__ import annotations

import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "notebook-publish-slack-teams.html"
TITLE = "Notebook: Send to Slack and Teams, on Send to Miro’s and Send to FigJam’s sheets (proposal)"

CSS = """<style>
/* The send sheets: MiroSheet.swift / FigJamSheet.swift, matched to their AppKit renders
   (docs/mockups/form-layout-v2/*.png, macOS 27, 460 x 400 pt): white card, padding 20,
   centred .headline title, Mac form grid (labels trailing, controls leading), secondary
   notice text, round ? help bottom-left, Cancel + default verb bottom-right. */
.ss { width:460px; min-height:400px; padding:20px; border-radius:14px; display:flex; flex-direction:column; gap:12px;
  font-family:-apple-system,"SF Pro Text",sans-serif; font-size:13px; line-height:17px;
  background:light-dark(#fff,#2b2b2d); color:light-dark(rgba(0,0,0,.85),rgba(255,255,255,.85));
  box-shadow:0 14px 40px rgba(0,0,0,.2), 0 0 0 .5px light-dark(rgba(0,0,0,.14),rgba(255,255,255,.12)); }
.ss .ttl { text-align:center; font-weight:700; font-size:13px; margin:2px 0 0; }
.ss .seg { align-self:center; display:flex; border-radius:7px; background:light-dark(#e9e9eb,#3a3a3c); padding:1px; }
.ss .seg span { padding:3px 16px; border-radius:6px; font-size:13px; }
.ss .seg span.on { background:light-dark(#3478f6,#0a84ff); color:#fff; }
.ss .intro { color:light-dark(rgba(0,0,0,.5),rgba(255,255,255,.55)); margin:0; }
.ss .grid { display:grid; grid-template-columns:auto 1fr; gap:10px 8px; align-items:baseline; }
.ss .grid .l { text-align:right; white-space:nowrap; }
.ss .pb { display:inline-block; height:22px; line-height:22px; padding:0 12px; border-radius:6px; background:light-dark(#e9e9eb,#4a4a4c); }
.ss .pb.def { background:light-dark(#3478f6,#0a84ff); color:#fff; }
.ss .pb.sm { height:20px; line-height:20px; font-size:11.5px; padding:0 9px; }
.ss .link { color:light-dark(#3478f6,#4aa0ff); }
.ss .note { color:light-dark(rgba(0,0,0,.5),rgba(255,255,255,.55)); font-size:12px; line-height:15px; margin:0; }
.ss .pop2 { display:inline-flex; justify-content:space-between; align-items:center; gap:16px; min-width:200px; height:22px; padding:0 4px 0 8px; border-radius:6px;
  background:light-dark(#fff,#3a3a3c); border:.5px solid light-dark(rgba(0,0,0,.2),rgba(255,255,255,.15)); box-shadow:0 .5px 1px rgba(0,0,0,.1); }
.ss .pop2 .ch { width:16px; height:16px; border-radius:4px; background:light-dark(#3478f6,#0a84ff); color:#fff; font-size:9px; display:flex; align-items:center; justify-content:center; }
.ss .ok { color:#34c759; }
.ss .files { display:flex; flex-direction:column; gap:1px; padding:3px; border-radius:7px; background:light-dark(rgba(0,0,0,.035),rgba(255,255,255,.05)); }
.ss .files div { display:flex; gap:8px; align-items:center; padding:3px 6px; border-radius:5px; }
.ss .files .fi { width:12px; height:15px; border-radius:2px; background:light-dark(#d4d4d6,#5a5a5c); flex:none; }
.ss .files .mb { margin-left:auto; color:light-dark(rgba(0,0,0,.45),rgba(255,255,255,.5)); font-variant-numeric:tabular-nums; }
.ss .grow { flex:1; }
.ss .foot { display:flex; align-items:center; gap:10px; }
.ss .help { width:22px; height:22px; border-radius:50%; background:light-dark(#e9e9eb,#4a4a4c); display:flex; align-items:center; justify-content:center; font-size:12px; }
.ss .bar { height:6px; border-radius:3px; background:light-dark(#e3e3e5,#3a3a3c); overflow:hidden; }
.ss .bar i { display:block; height:100%; width:34%; background:light-dark(#3478f6,#0a84ff); }
.ss .done { display:flex; flex-direction:column; align-items:center; gap:14px; margin:auto 0; }
.ss .tick { width:34px; height:34px; border-radius:50%; border:3px solid #34c759; color:#34c759; display:flex; align-items:center; justify-content:center; font-size:18px; font-weight:700; }
.pair { display:flex; gap:28px; flex-wrap:wrap; justify-content:center; align-items:flex-start; }
.pair img { width:460px; border-radius:10px; box-shadow:0 8px 24px rgba(0,0,0,.14); }
.pair .cap3 { font-family:var(--bn-font-mono); font-size:var(--bn-text-badge); color:var(--bn-colour-muted); text-align:center; margin-top:.4rem; }
</style>
"""

FILES = (
    '<div class="files"><div><span class="fi"></span>01 p3 12-34.mp4<span class="mb">4.6 MB</span></div>'
    '<div><span class="fi"></span>02 p5 03-10.mp4<span class="mb">4.5 MB</span></div></div>'
)


def sheet(inner: str, dark: bool = False) -> str:
    scheme = "dk" if dark else "lt"
    return f'<div class="mac {scheme}"><div class="ss">{inner}</div></div>'


def foot(right: str, help_button: bool = True) -> str:
    help_html = '<span class="help">?</span>' if help_button else ""
    return f'<div class="grow"></div><div class="foot">{help_html}<span class="grow"></span>{right}</div>'


def frame(cap: str, body: str) -> str:
    return (
        '<div class="frame"><div class="frame-bar"><span class="tl"></span><span class="tl"></span>'
        f'<span class="tl"></span><span class="cap">{cap}</span></div><div class="frame-body">{body}</div></div>'
    )


def comm(html: str) -> str:
    return f'<div class="comm"><span class="tag">Commentary</span>{html}</div>'


def sec(heading: str, sub: str) -> str:
    return f'<div class="sec-head"><h2>{heading}</h2><p class="sub">{sub}</p></div>'


def handoff_ladder(app: str, where: str) -> str:
    return (
        '<div class="grid">'
        '<span class="l">first:</span><span><span class="pb def">Copy Text</span></span>'
        f'<span class="l">then:</span><span>In {app}, paste the text into {where} and drag in the clips:</span>'
        f"<span></span><span>{FILES}</span>"
        '<span></span><span class="note">Drag a clip from here, or <span class="link">Show in Finder</span>.</span>'
        "</div>"
    )


SLACK_TITLE = '<p class="ttl">Send to Slack</p>'
SEG_PASTE = '<div class="seg"><span class="on">Copy and Paste</span><span>Post as You</span></div>'
SEG_POST = '<div class="seg"><span>Copy and Paste</span><span class="on">Post as You</span></div>'

F_PASTE = sheet(SLACK_TITLE + SEG_PASTE + handoff_ladder("Slack", "a message") + foot('<span class="pb">Done</span>'))
F_SIGNIN = sheet(
    SLACK_TITLE
    + SEG_POST
    + '<p class="intro">Post the notebook’s text and its open clips to a Slack channel, as you. '
    "Sign in once; you stay signed in while you post at least once a month.</p>"
    + foot('<span class="pb">Cancel</span><span class="pb def">Sign In to Slack…</span>')
)
F_CONFIGURE = sheet(
    SLACK_TITLE
    + SEG_POST
    + '<div class="grid">'
    '<span class="l">Slack status:</span><span><span class="ok">✓</span> Signed in &nbsp;&nbsp;&nbsp;'
    '<span class="pb sm">Sign Out</span></span>'
    '<span class="l">Account:</span><span>Martin · Acme Research</span>'
    '<span class="l">Channel:</span><span><span class="pop2"><span>#research-weeknotes</span>'
    '<span class="ch">⌃⌄</span></span></span>'
    '<span class="l">Text:</span><span>4 headings, 5 quotes, about 120 words · <span class="link">Show Text</span></span>'
    f'<span class="l">Clips:</span><span>{FILES}</span>'
    '</div><p class="note">Posts to #research-weeknotes as you. Hidden quotes are left out.</p>'
    + foot('<span class="pb">Cancel</span><span class="pb def">Post</span>')
)
F_POSTING = sheet(
    SLACK_TITLE
    + '<div class="grow"></div><div style="display:flex;flex-direction:column;gap:8px">'
    '<b>Posting to #research-weeknotes</b><div class="bar"><i></i></div>'
    '<span class="note">Uploading clip 1 of 2 · 3.1 of 9.1 MB</span></div>'
    + foot('<span class="pb">Cancel</span>', help_button=False)
)
F_DONE = sheet(
    '<div class="done"><span class="tick">✓</span><span>Posted to #research-weeknotes, with 2 clips.</span></div>'
    '<div class="foot"><span class="grow"></span><span class="pb">Done</span>'
    '<span class="pb def">Open in Slack…</span></div>'
)
TEAMS_INNER = (
    '<p class="ttl">Send to Teams</p><p class="intro">Teams posts are made in Teams, so Bristlenose copies '
    "the text and gets the clips ready to drag in.</p>"
    + handoff_ladder("Teams", "a post")
    + foot('<span class="pb">Done</span>')
)
F_TEAMS = sheet(TEAMS_INNER)
F_TEAMS_DARK = sheet(TEAMS_INNER, dark=True)

POPOVER = """<div class="mac lt"><div class="popov">
<div class="tog"><div><div>Anonymise</div><div class="cap2">Remove participant names</div></div><span class="sw2 on"></span></div>
<div class="dv"></div>
<div class="row"><span class="ic3">⇪</span><div class="tx"><div>Save Notebook As…</div><div class="cap2">Web page, Markdown or Word</div></div></div>
<div class="dv"></div>
<div class="row"><span class="ic3">#</span><div class="tx"><div>Send to Slack…</div><div class="cap2">Text and clips to a channel</div></div></div>
<div class="row"><span class="ic3">T</span><div class="tx"><div>Send to Teams…</div><div class="cap2">Text and clips, ready to paste</div></div></div>
<div class="row"><span class="ic3">▦</span><div class="tx"><div>Send to Miro…</div><div class="cap2">Quotes as stickies on a new board</div></div></div>
<div class="row"><span class="ic3">⤓</span><div class="tx"><div>Send to FigJam…</div><div class="cap2">A board file for the FigJam plugin</div></div></div>
</div></div>"""

REF = "form-layout-v2/"
SHIPPED = f"""<div class="pair">
<div><img src="{REF}miro-app-after-en-light.png" alt="Send to Miro, the Miro App route"><div class="cap3">Send to Miro · the Miro App route</div></div>
<div><img src="{REF}figjam-after-en-light.png" alt="Send to FigJam"><div class="cap3">Send to FigJam</div></div>
<div><img src="{REF}miro-configure-after-en-light.png" alt="Send to Miro, the direct route, signed in"><div class="cap3">Send to Miro · the direct route, signed in</div></div>
<div><img src="{REF}miro-done-after-en-light.png" alt="Send to Miro, done"><div class="cap3">Send to Miro · done</div></div>
</div>"""

PATTERNS = """<h3>The patterns, and where each one goes</h3>
<table class="m">
<tr><th>Pattern in the shipped sheets</th><th>Where</th><th>Used for Slack and Teams</th></tr>
<tr><td>One size, 460 × 400 pt; steps change the content, never the window</td><td>both</td><td>both sheets, every step</td></tr>
<tr><td>Centred bold title, no icon</td><td>both</td><td>“Send to Slack”, “Send to Teams”</td></tr>
<tr><td>Two routes to one destination behind a segmented control: through the app (no sign-in), or direct (signed in)</td><td>Miro</td><td><b>Slack:</b> Copy and Paste (works today, no sign-in) or Post as You (the direct post, after the probe)</td></tr>
<tr><td>A secondary intro line when the route isn’t obvious</td><td>FigJam, Miro’s direct route</td><td>Teams (“posts are made in Teams”), Slack’s sign-in step</td></tr>
<tr><td>The Mac form: colon labels aligned on the right, controls on the left</td><td>both</td><td>status, account, channel, text and clips</td></tr>
<tr><td>A ladder of steps for a hand-off: Once:, either:, or:, then:</td><td>Miro App route</td><td>first: Copy Text, then: paste and drag in the clips</td></tr>
<tr><td>Status row with ✓ Connected and a small Disconnect, then Account:</td><td>Miro direct</td><td>Slack status: Signed in, Sign Out; Account:</td></tr>
<tr><td>One secondary line under the form saying what it does</td><td>both</td><td>“Posts to #… as you. Hidden quotes are left out.”</td></tr>
<tr><td>Round ? help at the bottom left; Cancel and a default verb at the bottom right; Done alone on a hand-off</td><td>both</td><td>both</td></tr>
<tr><td>Done step: centred green check, one line, Done and Open in Miro…</td><td>Miro</td><td>Posted to #…, Done and Open in Slack…</td></tr>
</table>"""

MASTHEAD = """<div class="masthead">
  <div class="eyebrow">Proposal · desktop · Notebook · 8 Dec 2026</div>
  <h1>Send to Slack and Send to Teams, drawn on Send to Miro’s and Send to FigJam’s sheets</h1>
  <p>The 3 Dec design (<code>docs/design-notebook-slack.md</code>, the Publish and Slack sheets in <code>notebook-lens.html</code>), brought up to the owner’s rulings of 8 Dec:</p>
  <ul>
    <li>No new pattern.</li>
    <li>The names choice is the Export popover’s switch, kept per study.</li>
    <li>No name check, no warnings, no small print.</li>
    <li>Save As is the plain system panel, and “the clever stuff is all the for Slack, for Teams, things that might involve logins, the images”.</li>
  </ul>
  <p>The sheets copy the two we ship. Their layouts are the classic Mac ones the owner pointed to. Nothing is built; the questions are at the end.</p>
</div>
<div class="controls"><span class="lbl">Page palette</span><button class="pbtn on" onclick="setPal('default', this)">Default</button><button class="pbtn" onclick="setPal('edo', this)">Edo</button></div>
<div class="key">
  <span><span class="sw-a"></span><b>Artefact</b>: native macOS pixels, drawn by eye to match the shipped sheets’ AppKit renders. No labels that aren’t in the product.</span>
  <span><span class="sw-c"></span><b>Commentary</b>: hatched. Why, what it reuses, and what is yours to decide.</span>
</div>
"""

QUESTIONS = """<p><b>1. The rows.</b> Send to Slack… and Send to Teams… beside Send to Miro and Send to FigJam (<b>recommended</b>: the shipped pattern), or 3 Dec’s Publish › group. With either, drop Email, Google Docs or Word, and Notion as rows, since copy and Save As now cover them (<b>recommended</b>).</p>
<p><b>2. Order of building.</b> Copy and Paste first: it needs no sign-in, no Slack app and no probe, and it is most of the value (<b>recommended</b>). Post as You only after the probe below.</p>
<p><b>3. Names in a direct Slack post.</b> The 3 Dec plan said “codes, never names” whatever the switch said: Bristlenose never sends a participant’s name to another service itself, as Send to Miro and Send to FigJam do today (SECURITY.md: “carry codes only”). Under your 8 Dec ruling the researcher decides. The switch decides here too (<b>recommended</b>). If yes, say whether Miro and FigJam follow it as well; that also changes the SECURITY.md line.</p>
<p><b>4. Posting in the background.</b> Cancel only, as Send to Miro (<b>recommended</b> for v1), or 3 Dec’s Continue in Background with a notification when it lands.</p>
<p><b>5. Images.</b> Screens travel with the clips, as files and in a Slack post (<b>recommended</b> once decision 3 says screens reach outputs), or stay in the app.</p>
<p><b>6. DMs.</b> Channels only for v1 (<b>recommended</b>: fewer scopes), or direct messages too.</p>"""

SPIKES = """<table class="m">
<tr><th>Test</th><th>Time</th><th>What it decides</th></tr>
<tr><td><b>Step 0, by hand, the owner’s own accounts:</b> drag three versions of one clip (stream copy, share encode, burned subtitles) into a Slack DM to yourself and a Teams chat; paste the copied text both ways; look on a phone too</td><td>about 30 min</td><td>whether clips play inline and which encode; which clipboard format each takes. Decides the Copy and Paste route, which can then be built</td></tr>
<tr><td><b>The Slack probe</b> (<code>experiments/slack-post-probe/</code>, after <code>miro-pkce-probe</code>): a throwaway development app the owner creates, with PKCE on and user scopes only</td><td>about a day</td><td>sign-in with no secret for each redirect form; whether public distribution accepts those redirects; several clips in one message; inline playback; whether polling for the share needs <code>files:read</code>; what a workspace that requires approval shows</td></tr>
<tr><td><b>The Teams probe</b>, only if a direct Teams post is wanted: one clip to a test channel in our own tenant, as an attachment and as an Adaptive Card</td><td>about half a day</td><td>whether a direct Teams post can play video at all. If not, Teams stays a hand-off for good</td></tr>
</table>"""

SCRIPT = """<script>
function setPal(p, btn) {
  document.documentElement.setAttribute('data-color-theme', p);
  document.querySelectorAll('.controls .pbtn').forEach(b => b.classList.toggle('on', b === btn));
}
</script>"""


def head() -> str:
    """The sibling page's head (tokens, frame chrome, native popover), retitled."""
    src = (HERE / "notebook-save-panel.html").read_text(encoding="utf-8")
    top = src[: src.index("</head>")]
    return re.sub(r"<title>.*?</title>", f"<title>{TITLE}</title>", top, count=1)


def body() -> str:
    parts = [
        MASTHEAD,
        sec(
            "0. What we already ship: Send to Miro and Send to FigJam",
            "AppKit renders of the two shipped sheets, macOS 27, 460 pt wide (docs/mockups/form-layout-v2/). "
            "The patterns below are taken from these, not invented.",
        ),
        frame("the shipped sheets · reference, not a proposal", SHIPPED),
        comm(PATTERNS),
        sec(
            "1. The way in: two more Send to rows",
            "The Notebook lens’s Export popover, beside Send to Miro and Send to FigJam. "
            "Anonymise is on for this study and stays on.",
        ),
        frame("Toolbar ▸ Export · Notebook lens · new words: the two rows and their subtitles", POPOVER),
        comm(
            "<p><b>“Send to …”, not a Publish group.</b> On 3 Dec the hand-offs sat under <b>Publish ›</b> "
            "(Slack, Teams, Email, Google Docs or Word, Notion), “Publish” being a name “for the moment” "
            "(§17, decision 8). The shipped pattern for handing work to another service is already a "
            "<b>Send to …</b> row that opens its own sheet, so Slack and Teams join Miro and FigJam there. "
            "Email, Google Docs, Word and Notion need no row now: copy puts rich text and Markdown on the "
            "clipboard (built this week), Save Notebook As… writes Word and Markdown, and Mail can take a "
            "file from the system’s Share menu. Question 1.</p>"
        ),
        sec(
            "2. Send to Slack · Copy and Paste",
            "The route that works today with no sign-in, laid out like Send to Miro’s Miro App route.",
        ),
        frame(
            "Send to Slack · Copy and Paste · light · new words: the tab names, “first:”, the step line",
            F_PASTE,
        ),
        comm(
            "<p>Copy Text puts the notebook on the clipboard in the form Slack takes best, from the shared copy "
            "writers. The clips are rows you drag straight into Slack’s message, as the 3 Dec sheet had them, "
            "with no Finder window over the sheet. The clips are the share encode, already built "
            "(<code>notebook_share.py</code>): H.264, at most 1920 px and 30 fps, named by their place in the "
            "notebook and the participant code. Open clips always travel (3 Dec, decision 2), so there is no "
            "clips checkbox.</p>"
        ),
        sec(
            "3. Send to Slack · Post as You",
            "The direct post: the same sheet’s second tab, laid out like Send to Miro’s direct route.",
        ),
        frame("Post as You · not signed in · new words: the intro, “Sign In to Slack…”", F_SIGNIN),
        frame(
            "Post as You · signed in · new words: “Slack status:”, “Signed in”, “Sign Out”, “Channel:”, "
            "“Text:”, “Clips:”, the summary, the notice, “Post”",
            F_CONFIGURE,
        ),
        frame("Posting · new words: the heading and the progress line", F_POSTING),
        frame("Done · new words: the line, “Open in Slack…”", F_DONE),
        comm(
            "<h3>What changed from 3 Dec</h3><ul>"
            "<li><b>Out:</b> the name check before posting and its Show / Post Anyway; the names checkbox; the "
            "Include the open clips checkbox; the reach notice (“…including guests”, “Clips show their faces and "
            "voices”); the advice to shorten a long notebook. All are interventions the owner ruled out on 8 Dec, "
            "or choices already made elsewhere.</li>"
            "<li><b>Kept:</b> sign-in in a browser sheet with no server (PKCE); posting as the researcher; the "
            "channel picker of their own channels, with Slack’s own lock and shared marks; the text as a summary "
            "with Show Text; progress over the clips’ bytes; and the three honest endings: Posted, Sent but not "
            "yet confirmed, and Partly posted, which names the missing clips.</li>"
            "<li><b>The button says Post</b>, and the channel sits in the form above it. A long channel name never "
            "squeezes a button.</li>"
            "<li><b>Posting</b> follows Send to Miro’s creating step: a bar and Cancel. Cancel stops between files, "
            "so nothing is posted. The 3 Dec design also had Continue in Background (question 4).</li></ul>"
        ),
        sec("4. Send to Teams", "One route, laid out like Send to FigJam: an intro line, then the steps."),
        frame("Send to Teams · light · new words: the intro, the step line", F_TEAMS),
        frame("Send to Teams · dark", F_TEAMS_DARK),
        comm(
            "<p>Teams stays a hand-off (3 Dec research). Posting files to a channel needs admin consent in almost "
            "every tenant (<code>Files.ReadWrite.All</code> is on Microsoft’s default exception list), our app "
            "registration isn’t yet a verified publisher, and nothing documents that a posted MP4 plays inline. "
            "Copy Text writes rich text, which a Teams post keeps. The share encode keeps clips under Teams’ "
            "100 MB chat limit: one raw screen recording was 140.6 MB.</p>"
        ),
        sec("5. Images", "Screens stills: the owner named images among the things that need design here."),
        comm(
            "<p>A notebook can hold screens: stills of what was on a participant’s screen. They could travel as "
            "files in the same rows as the clips, and in a Slack post as images in the same upload. Whether "
            "screens reach outputs at all is open decision 3 in §17 (“app only, none, or in outputs”), so nothing "
            "is drawn yet. Question 5.</p>"
        ),
        sec("Yours to decide", "Each with a recommendation."),
        comm(QUESTIONS),
        sec(
            "What needs testing before building",
            "None of these needs us to sign in to anything or create an app. Each is the owner’s to run or approve.",
        ),
        comm(SPIKES),
    ]
    return '<body>\n<div class="wrap">\n' + "\n".join(parts) + "\n</div>\n" + SCRIPT + "\n</body>\n</html>\n"


def main() -> None:
    OUT.write_text(head() + CSS + "</head>\n" + body(), encoding="utf-8")


if __name__ == "__main__":
    main()
