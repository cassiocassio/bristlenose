"""Generate notebook-save-progress.html: progress and Cancel while Save Notebook As…
makes the open clips (proposal, 9 Dec 2026; owner: yes to a mockup, build nothing yet).

Chrome, window, sheet, alert and popover styles come from notebook-save-panel.html; the
sidebar row, its trailing ring and its type sizes come verbatim from
sidebar-status-vocabulary.html (the shipped ProjectCellSpec, measured). Run from the repo
root:

    python3 docs/mockups/notebook-save-progress.gen.py
"""

from __future__ import annotations

import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "notebook-save-progress.html"
TITLE = "Save Notebook As… with open clips: progress and Cancel (proposal)"


def head() -> str:
    src = (HERE / "notebook-save-panel.html").read_text(encoding="utf-8")
    top = src[: src.index("</head>")]
    return re.sub(r"<title>.*?</title>", f"<title>{TITLE}</title>", top, count=1)


def sidebar_css() -> str:
    """The shipped row, lifted between two markers of the vocabulary page, so it can't drift by hand."""
    src = (HERE / "sidebar-status-vocabulary.html").read_text(encoding="utf-8")
    start = src.index("  .sbwrap {")
    end = src.index("  @media (prefers-reduced-motion:reduce) { .ring.indet { animation:none; } }")
    block = src[start:end]
    return (
        "<style>\n/* ════ docs/mockups/sidebar-status-vocabulary.html — the sidebar row (ProjectCellSpec) ════ */\n"
        ":root { --sb-bg:light-dark(#F6F6F8,#1F2126); --sb-sel:light-dark(rgba(0,0,0,.06),rgba(255,255,255,.09));\n"
        "  --sb-1:light-dark(#000,#FFF); --sb-2:light-dark(rgba(0,0,0,.55),rgba(255,255,255,.6));\n"
        "  --sb-3:light-dark(rgba(0,0,0,.35),rgba(255,255,255,.38)); --sb-accent:light-dark(#3E5C76,#8AAAC6);\n"
        "  --sb-track:light-dark(rgba(0,0,0,.18),rgba(255,255,255,.2)); --faint:#949BA6;\n"
        "  --hairline:light-dark(rgba(25,28,33,.11),rgba(231,234,238,.14));\n"
        "  --shadow:0 1px 2px rgba(25,28,33,.05),0 8px 24px -12px rgba(25,28,33,.14); }\n"
        + block
        + """  @media (prefers-reduced-motion:reduce) { .ring.indet { animation:none; } }
/* ── additions for this page ── */
.sb { width:300px; }
.ico .sq { width:14px; height:14px; border-radius:3px; background:var(--sb-3); }
/* The copy ring's hover ×: the ring gives way to a small stop button (shipped for Copying). */
.ringx { width:12px; height:12px; border-radius:50%; background:var(--sb-2); color:var(--sb-bg);
  font-size:9px; line-height:12px; text-align:center; font-weight:700; }
.ctx { width:180px; margin:-34px 0 0 140px; position:relative; }
.ss2 { width:460px; min-height:220px; padding:20px; border-radius:14px; display:flex; flex-direction:column; gap:12px;
  font-family:-apple-system,"SF Pro Text",sans-serif; font-size:13px;
  background:light-dark(#fff,#2b2b2d); color:light-dark(rgba(0,0,0,.85),rgba(255,255,255,.85));
  box-shadow:0 14px 40px rgba(0,0,0,.2), 0 0 0 .5px light-dark(rgba(0,0,0,.14),rgba(255,255,255,.12)); }
.ss2 .hl { font-weight:700; }
.ss2 .bar { height:6px; border-radius:3px; background:light-dark(#e3e3e5,#3a3a3c); overflow:hidden; }
.ss2 .bar i { display:block; height:100%; width:50%; background:light-dark(#3478f6,#0a84ff); }
.ss2 .grow { flex:1; }
.ss2 .foot { display:flex; justify-content:flex-end; }
.ss2 .pb { height:22px; line-height:22px; padding:0 12px; border-radius:6px; background:light-dark(#e9e9eb,#4a4a4c); }
.pair2 { display:flex; gap:24px; flex-wrap:wrap; justify-content:center; align-items:flex-start; }
.state { display:flex; flex-direction:column; align-items:center; gap:.4rem; }
.state .lab3 { font-family:var(--bn-font-mono); font-size:var(--bn-text-badge); color:var(--bn-colour-muted); }
</style>
"""
    )


def row(name: str, status: str = "", slot: str = "", sel: bool = False) -> str:
    cls = "r sel" if sel else "r"
    if not status:
        return (
            f'<div class="{cls} one"><div class="ico"><span class="sq"></span></div><div class="stack">'
            f'<div class="tl"><span class="nm">{name}</span></div></div></div>'
        )
    return (
        f'<div class="{cls}"><div class="ico"><span class="sq"></span></div><div class="stack">'
        f'<div class="tl"><span class="nm">{name}</span></div>'
        f'<div class="st"><span class="stx">{status}</span><span class="slot">{slot}</span></div></div></div>'
    )


def sidebar(head_label: str, rows: str, extra: str = "") -> str:
    return f'<div class="sb"><div class="sbhead">{head_label}</div>{rows}{extra}</div>'


def state(label: str, body: str) -> str:
    return f'<div class="state">{body}<span class="lab3">{label}</span></div>'


def frame(cap: str, body: str) -> str:
    return (
        '<div class="frame"><div class="frame-bar"><span class="tl"></span><span class="tl"></span>'
        f'<span class="tl"></span><span class="cap">{cap}</span></div><div class="frame-body">{body}</div></div>'
    )


def comm(html: str) -> str:
    return f'<div class="comm"><span class="tag">Commentary</span>{html}</div>'


def sec(heading: str, sub: str) -> str:
    return f'<div class="sec-head"><h2>{heading}</h2><p class="sub">{sub}</p></div>'


OTHER = row("Onboarding diaries")
STUDY = "Checkout study"

SHIPPED = sidebar(
    "Shipped · copying into a project",
    row("New Intake", "Copying · 63%", '<span class="ring" style="--pct:63%"></span>')
    + row("Onboarding Q3", "Stopping…", '<span class="ring indet"></span>'),
)

ROW_STATES = "".join(
    [
        state(
            "1 · starting",
            sidebar("Sidebar", row(STUDY, "Making the clips (0 of 2)…", '<span class="ring indet"></span>', sel=True) + OTHER),
        ),
        state(
            "2 · mid-way, pointer on the ring",
            sidebar("Sidebar", row(STUDY, "Making the clips (1 of 2)…", '<span class="ringx">×</span>', sel=True) + OTHER),
        ),
        state(
            "3 · right-click, the keyboard and VoiceOver way",
            sidebar(
                "Sidebar",
                row(STUDY, "Making the clips (1 of 2)…", '<span class="ring" style="--pct:50%"></span>', sel=True) + OTHER,
            )
            # The row's own menu goes on below this item, as it does today; only the new item is drawn.
            + '<div class="mac lt"><div class="menu ctx"><div class="it hi"><span>Cancel Save</span></div></div></div>',
        ),
        state(
            "4 · cancelled",
            sidebar("Sidebar", row(STUDY, "Cancelling…", '<span class="ring indet"></span>', sel=True) + OTHER),
        ),
        state("5 · done: the row as it was, and nothing else", sidebar("Sidebar", row(STUDY, sel=True) + OTHER)),
    ]
)

ALERT = """<div class="mac lt"><div class="win"><div class="win-tb"><i class="r"></i><i class="y"></i><i class="g"></i>
<span class="t">Checkout study</span></div><div class="win-body"></div><div class="win-dim"></div>
<div class="nsalert"><div class="appicon"></div>
<p class="t">1 clip couldn’t be made (no recording, or the cut failed). Everything else is ready.</p>
<div class="b"><button class="mbtn">OK</button><button class="mbtn">Reveal in Finder</button></div>
</div></div></div>"""

SHEET = """<div class="mac lt"><div class="ss2">
<span class="hl">Making the clips (1 of 2)…</span>
<div class="grow"></div><div class="bar"><i></i></div><div class="grow"></div>
<div class="foot"><span class="pb">Cancel</span></div>
</div></div>"""

MASTHEAD = """<div class="masthead">
  <div class="eyebrow">Proposal · desktop · Notebook · 9 Dec 2026</div>
  <h1>Save Notebook As… with open clips: progress, and a way to stop</h1>
  <p>Built on 9 Dec: a save with open clips makes the clips first, which can take minutes, and until now nothing showed while it did. The owner said yes to drawing this before anything is built. It uses two patterns we ship, with the shipped string <code>notebook.dialog.makingClips</code> (“Making the clips ({{done}} of {{count}})…”):</p>
  <ul>
    <li>the sidebar row’s progress for copying recordings into a project;</li>
    <li>Send to Miro’s creating step.</li>
  </ul>
  <p>Nothing here is built. Every word is shipped unless the frame’s bar names it as new.</p>
</div>
<div class="controls"><span class="lbl">Page palette</span><button class="pbtn on" onclick="setPal('default', this)">Default</button><button class="pbtn" onclick="setPal('edo', this)">Edo</button></div>
<div class="key">
  <span><span class="sw-a"></span><b>Artefact</b>: native macOS pixels; the sidebar row is the shipped one, measured (sidebar-status-vocabulary.html).</span>
  <span><span class="sw-c"></span><b>Commentary</b>: hatched. Why, what it reuses, and what is yours to decide.</span>
</div>
"""

QUESTIONS = """<p><b>1. Where it shows.</b> On the study’s sidebar row, as copying does (<b>recommended</b>): the window stays usable, and you can carry on writing while the clips are made. Or as a sheet in the window, as Send to Miro’s creating step does, which blocks that window until the clips are done.</p>
<p><b>2. The words on the row.</b> The shipped “Making the clips (1 of 2)…” (<b>recommended</b>: no new words, and it fits the row in English at the sidebar’s width), or a shorter new one in the copy’s style, such as “Clips · 1 of 2”. Long translations end in an ellipsis, as every row status does.</p>
<p><b>3. The way to stop.</b> The copy’s hover × on the ring and a right-click item, <b>Cancel Save</b> (new; <b>recommended</b>, as Copy has “Cancel Copy”). Cancelling leaves nothing behind: the folder is built beside the place chosen and only appears when complete (built 9 Dec).</p>
<p><b>4. A second Save Notebook As… while one runs.</b> The row and the File menu item dim for that study until it finishes (<b>recommended</b>; no words). Today the press does nothing, silently.</p>"""


def body() -> str:
    parts = [
        MASTHEAD,
        sec("0. What we ship", "Copying recordings into a project shows on the study’s row: a status line, a ring, a hover × and a right-click Cancel Copy."),
        frame("the shipped sidebar · reference, not a proposal", SHIPPED),
        comm(
            "<p>The row is the shipped <code>ProjectCellSpec</code>, lifted from <code>sidebar-status-vocabulary.html</code> by the generator, not redrawn. "
            "Copying shows “Copying · 63%” with a ring; pointing at the ring turns it into a stop button, and the row’s right-click menu has "
            "<b>Cancel Copy</b> for the keyboard and VoiceOver (<code>ContentView.swift</code>, the copy cancel beside Stop Analysis). "
            "Stopping shows “Cancelling…” with a spinning ring until it ends.</p>"
        ),
        sec("1. On the study’s row (recommended)", "After Save in the panel, the clips are made. The window stays yours."),
        frame("the study’s sidebar row · five states · new words: “Cancel Save”", f'<div class="pair2">{ROW_STATES}</div>'),
        comm(
            "<ol><li><b>Starting:</b> the share job has begun and counted nothing yet. The ring spins until the first count arrives.</li>"
            "<li><b>Mid-way:</b> the count comes from the job (<code>progress</code> of <code>total</code>, which <code>GET …/notebook/share</code> "
            "already reports), and the ring fills. Pointing at the ring turns it into ×, as copying does.</li>"
            "<li><b>Right-click:</b> <b>Cancel Save</b>, the copy’s Cancel Copy for this job, so the keyboard and VoiceOver can stop it too.</li>"
            "<li><b>Cancelled:</b> the shipped “Cancelling…” with a spinning ring, until the job stops between clips "
            "(<code>POST …/notebook/share/cancel</code>, already built). Then the row goes back to how it was: the save wrote nothing, so there is nothing to say.</li>"
            "<li><b>Done:</b> the row goes back to how it was, and nothing else: on the Mac, a save that worked is silent.</li></ol>"
        ),
        sec("1b. A clip that couldn’t be made", "After the folder is written: the alert built on 9 Dec, unchanged."),
        frame("an NSAlert sheet · the shipped strings · no new words", ALERT),
        comm(
            "<p>Already built and tested (<code>NotebookSaveAs.swift</code>): one informational alert, OK as the default, Reveal in Finder beside it, "
            "and the folder holds everything that was made. It says nothing about names or anything else.</p>"
        ),
        sec("2. As a sheet in the window (the alternative)", "Send to Miro’s creating step: a headline, a bar, Cancel."),
        frame("a sheet on the study’s window · the shipped strings", SHEET),
        comm(
            "<p>The shape of <code>MiroSheet.swift</code>’s creating step: a headline, a linear bar, then Cancel bottom right. "
            "It is clearer about what is happening, but it holds the window for the whole time the clips take, minutes for a long notebook, "
            "and the Save panel has only just closed. Send to Miro keeps its sheet because the board opens at the end; a save has nothing to show at the end.</p>"
        ),
        sec("Yours to decide", "Each with a recommendation."),
        comm(QUESTIONS),
    ]
    script = (
        "<script>\nfunction setPal(p, btn) {\n  document.documentElement.setAttribute('data-color-theme', p);\n"
        "  document.querySelectorAll('.controls .pbtn').forEach(b => b.classList.toggle('on', b === btn));\n}\n</script>"
    )
    return '<body>\n<div class="wrap">\n' + "\n".join(parts) + "\n</div>\n" + script + "\n</body>\n</html>\n"


def main() -> None:
    OUT.write_text(head() + sidebar_css() + "</head>\n" + body(), encoding="utf-8")


if __name__ == "__main__":
    main()
