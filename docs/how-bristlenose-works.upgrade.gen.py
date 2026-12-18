"""Generate slides 2 and 3 of docs/how-bristlenose-works.html (opening a project after an
upgrade; the same with what is planned). Prints the two <section> blocks: they replace
everything from <section class="slide" id="upgrade"> up to </main> in that file. Exits
non-zero, printing nothing, if a line of text would overflow its box."""

from __future__ import annotations

import sys
from html import escape

CW_BODY, CW_TITLE = 6.0, 7.0  # conservative px per character at 11px and 12px bold
ERR: list[str] = []

EXIT_X, EXIT_W = 760, 188
BAND_X, BAND_W = 20, 728


def fit(lines, per, room, what):
    for s in lines:
        if len(s) * per > room:
            ERR.append(f"{what}: '{s}' ~{len(s) * per:.0f}px > {room}px")


def text(x, y, s, cls, style="", anchor="middle"):
    st = f' style="{style}"' if style else ""
    return f'<text class="{cls}" x="{x}" y="{y}" text-anchor="{anchor}"{st}>{escape(s)}</text>'


def chip(x, y, w, h, title, body, kind, colour):
    """kind: step | decision | planned | owner"""
    out = []
    cx = x + w / 2
    if kind == "step":
        out.append(f'<rect class="chip" x="{x}" y="{y}" width="{w}" height="{h}" rx="8"/>')
        tstyle = ""
    elif kind == "decision":
        out.append(f'<rect class="chip dec" x="{x}" y="{y}" width="{w}" height="{h}" rx="8" '
                   f'style="stroke:var({colour})"/>')
        tstyle = f"fill:var({colour})"
    elif kind == "planned":
        out.append(f'<rect class="chip plan" x="{x}" y="{y}" width="{w}" height="{h}" rx="8"/>')
        tstyle = "fill:var(--plan)"
    else:
        out.append(f'<rect class="chip owner" x="{x}" y="{y}" width="{w}" height="{h}" rx="8"/>')
        tstyle = "fill:var(--mute)"
    fit(title, CW_TITLE, w - 12, "title")
    fit(body, CW_BODY, w - 12, "body")
    ty = y + 18
    for t in title:
        out.append(text(cx, ty, t, "lbl", tstyle))
        ty += 14
    by = ty + 6
    for b in body:
        out.append(text(cx, by, b, "sm t-mute"))
        by += 14
    if by - 14 + 6 > y + h:
        ERR.append(f"chip '{title[0]}' overflows: needs {by - 14 + 6 - y}, has {h}")
    return "\n".join(out)


def exit_box(y, h, title, body, colour, cls):
    cx = EXIT_X + EXIT_W / 2
    out = [f'<g class="{cls}">',
           f'<rect class="box" x="{EXIT_X}" y="{y}" width="{EXIT_W}" height="{h}" rx="10" '
           f'style="stroke:var({colour})"/>',
           text(cx, y + 20, title, "lbl", f"fill:var({colour})")]
    fit([title], CW_TITLE, EXIT_W - 12, "exit title")
    fit(body, CW_BODY, EXIT_W - 12, "exit body")
    by = y + 40
    for b in body:
        out.append(text(cx, by, b, "sm"))
        by += 14
    if by - 14 + 8 > y + h:
        ERR.append(f"exit '{title}' overflows")
    out.append("</g>")
    return "\n".join(out)


def badge(x, y, letter, owner=False):
    fill = "var(--mute)" if owner else "var(--plan)"
    return (f'<circle cx="{x}" cy="{y}" r="8" fill="{fill}"/>'
            f'<text class="badge" x="{x}" y="{y + 3.5}" text-anchor="middle">{letter}</text>')


# ---- the flow as built (trued against bristlenose/server/db.py init_db / run_migrations) ----

BANDS = [
    {"key": "b1", "colour": "--read", "label": "1 · Look, without touching", "chip_h": 104, "h": 186,
         "chips": [
             {"id": "c1", "x": 32, "w": 120, "kind": "step", "title": ["You open", "a project"],
                  "body": ["Mac: click its row", "CLI: serve, run", "or analyze"]},
             {"id": "c2", "x": 164, "w": 150, "kind": "step", "title": ["Look, read-only"],
                  "body": ["the database opened", "read-only, no pragma;", "every file's version",
                        "read; only the log", "is written"]},
             {"id": "c3", "x": 326, "w": 130, "kind": "decision", "title": ["Written by", "a newer build?"],
                  "body": ["its database or any", "file it can't read"], "cont": "no"},
             {"id": "c4", "x": 468, "w": 140, "kind": "decision", "title": ["Damaged, not a", "study, or lost?"],
                  "body": ["lost: a copy or a log", "says a database", "was there"], "cont": "no"},
             {"id": "c5", "x": 620, "w": 120, "kind": "step", "title": ["Newer caches"],
                  "body": ["strips, frames and", "screen text are", "rebuilt for free"]},
         ]},
    {"key": "b2", "colour": "--und", "label": "2 · Decide", "chip_h": 92, "h": 138,
         "chips": [
             {"id": "d1", "x": 32, "w": 170, "kind": "step", "title": ["Put back an", "interrupted Re-analyse"],
                  "body": ["crash recovery, only", "after the checks"]},
             {"id": "d2", "x": 214, "w": 160, "kind": "decision", "title": ["Database behind", "this build?"],
                  "body": ["no: nothing to upgrade,", "go to 4", "empty: create it"], "cont": "yes"},
             {"id": "d3", "x": 386, "w": 200, "kind": "decision", "title": ["Beta or Debug build,", "unshipped migration?"],
                  "body": ["a migration no release", "has carried; asked once"], "cont": "no"},
             {"id": "d4", "x": 598, "w": 140, "kind": "step", "title": ["Store build"],
                  "body": ["App Store and", "TestFlight upgrade", "silently: no question"]},
         ]},
    {"key": "b3", "colour": "--trans", "label": "3 · Upgrade, all or nothing", "chip_h": 92, "h": 138,
         "chips": [
             {"id": "u1", "x": 32, "w": 110, "kind": "step", "title": ["Take the", "write lock"],
                  "body": ["a second opener", "waits its turn"]},
             {"id": "u2", "x": 154, "w": 120, "kind": "step", "title": ["Look again,", "under the lock"],
                  "body": ["a newer build got", "here first: refuse"]},
             {"id": "u3", "x": 286, "w": 170, "kind": "step", "title": ["Verified copy first"],
                  "body": ["pre-upgrade-from-<rev>", "plus who made it, when;", "integrity and rows",
                        "checked; owner-only"]},
             {"id": "u4", "x": 468, "w": 140, "kind": "step", "title": ["Every migration in", "one transaction"],
                  "body": ["baseline repaired,", "who wrote it recorded"]},
             {"id": "u5", "x": 620, "w": 120, "kind": "decision", "title": ["All checks", "pass?"],
                  "body": ["integrity and", "foreign keys"], "cont": "yes"},
         ]},
    {"key": "b4", "colour": "--rend", "label": "4 · Open, with all its work", "chip_h": 92, "h": 138,
         "chips": [
             {"id": "o1", "x": 32, "w": 120, "kind": "step", "title": ["Commit"],
                  "body": ["the new format and", "its writer land", "together"]},
             {"id": "o2", "x": 164, "w": 140, "kind": "step", "title": ["Tidy old copies"],
                  "body": ["kept until a newer", "version opens it and", "it is 90 days old"]},
             {"id": "o3", "x": 316, "w": 160, "kind": "step", "title": ["Read the files in"],
                  "body": ["every released version", "read, never rewritten;", "a missing file never",
                        "deletes a session"]},
             {"id": "o4", "x": 488, "w": 118, "kind": "step", "title": ["Report opens"],
                  "body": ["timecodes of a", "missing recording", "are plain text"]},
             {"id": "o5", "x": 618, "w": 122, "kind": "decision", "title": ["Upgraded", "elsewhere, now?"],
                  "body": ["while the", "report is open"]},
         ]},
]

EXITS = {
    # decision id: (band index, slot, title, body, colour, highlight class, lane side)
    "c3": ("A", "Refused, untouched", ["“Bristlenose 0.52 last", "updated this project.",
                                       "Update Bristlenose to", "open it.”"], "--llm", "x1", "top"),
    "c4": ("B", "One sentence, untouched", ["damaged or not a study:", "said plainly; a lost",
                                            "database is never", "replaced by a blank one"],
           "--llm", "x1", "bottom"),
    "d3": ("C", "Ask once", ["“Work on a copy of this", "project?” Work on a Copy",
                             "(default), Update This", "Project, Cancel. A copy", "goes beside the original",
                             "and it is what upgrades"], "--und", "x2", "top"),
    "u5": ("D", "Rolled back", ["every change undone:", "“the study was left", "as it was”; no copy,",
                                "no upgrade (disk space)"], "--llm", "x3", "top"),
    "o5": ("E", "Save refused", ["“Couldn’t save your", "change.” Nothing is", "half-written; reopen",
                                 "to carry on"], "--llm", "x4", "top"),
}

# ---- what is planned or awaits the owner, and where it joins (slide 3) ----
# (band index, parent chip id, letter, x, w, kind, title, body)
PLANNED = [
    (0, "c1", "a", 32, 132, "planned", ["run checks", "before it writes"], ["every file, the way", "serve does (R9)"]),
    (0, "c2", "b", 176, 132, "planned", ["Read and", "write floors"], ["an older build could", "read a newer project", "(parked: decision 4)"]),
    (0, "c2", "c", 320, 132, "planned", ["Evicted files"], ["files the cloud", "evicted are fetched", "with a bound (R11)"]),
    (0, "c3", "d", 464, 132, "owner", ["Softer refusals?"], ["two files that need", "not lock out older", "builds (decision 9)"]),
    (0, "c4", "e", 608, 132, "owner", ["A mark outside", "the database?"], ["so a lost database", "is never opened", "blank (decision 15)"]),
    (1, "d3", "f", 386, 200, "planned", ["Development builds", "upgrade a copy"], ["a trial study is never", "upgraded in place (R6)"]),
    (2, "u4", "g", 468, 140, "planned", ["Dropping a column"], ["raises the read floor", "(R3's contract step)"]),
    (3, "o3", "h", 32, 145, "planned", ["Unknown fields kept"], ["study.json and", "people.yaml keep a", "newer build's fields", "(R7)"]),
    (3, "o3", "i", 189, 120, "planned", ["Files move into", "the database"], ["import and file", "readers retire", "(stages 1 to 3)"]),
    (3, "o3", "j", 321, 146, "planned", ["A missing recording", "keeps its session"], ["carried from its", "transcript; removing", "it is the researcher's", "act (3a)"]),
    (3, "o4", "k", 479, 118, "planned", ["Opening spends", "nothing, proven"], ["Signals' rebuild", "on start measured", "(R9)"]),
    (3, "o5", "l", 609, 131, "planned", ["Save refusal", "says why"], ["a reason code the", "report can explain"]),
]
PLAN_H = {0: 90, 1: 78, 2: 78, 3: 104}

CAPTIONS = [
    ("c1", "1. Opening a project starts by looking, read-only: nothing the researcher owns is written."),
    ("c2", "2. A project from a newer Bristlenose, or one that is damaged or lost, is refused and left exactly as it was."),
    ("c3", "3. An out-of-date project upgrades silently on a store build; a beta or Debug build asks first."),
    ("c4", "4. The upgrade takes the lock, makes a checked copy, then runs every step in one transaction."),
    ("c5", "5. If any check fails, everything rolls back. A project is never left half-upgraded."),
    ("c6", "6. The report opens with all its work, and a newer build upgrading it meanwhile can't half-write it."),
]


def build(planned: bool, prefix: str) -> tuple[str, int]:
    parts: list[str] = []
    y = 10
    band_y: list[int] = []
    chip_pos: dict[str, tuple[float, float, float, float]] = {}
    mids: list[float] = []
    for i, band in enumerate(BANDS):
        extra = (22 + PLAN_H[i] + 12 - (band["h"] - 34 - band["chip_h"])) if planned else 0
        h = band["h"] + max(extra, 0)
        band["_h"] = h
        band_y.append(y)
        parts.append(f'<g class="grp up {band["key"]}">')
        parts.append(f'<rect class="box" x="{BAND_X}" y="{y}" width="{BAND_W}" height="{h}" rx="10"/>'
                     f'<rect class="g" x="{BAND_X}" y="{y}" width="{BAND_W}" height="{h}" rx="10" '
                     f'style="stroke:var({band["colour"]})"/>')
        parts.append(text(32, y + 22, band["label"], "lbl", f'fill:var({band["colour"]})', "start"))
        parts.append("</g>")
        top = y + 34
        mid = top + band["chip_h"] / 2
        mids.append(mid)
        prev = None
        for c in band["chips"]:
            parts.append(chip(c["x"], top, c["w"], band["chip_h"], c["title"], c["body"],
                              c["kind"], band["colour"]))
            chip_pos[c["id"]] = (c["x"], top, c["w"], band["chip_h"])
            if prev is not None:
                x0 = prev["x"] + prev["w"]
                parts.append(f'<path class="flow" d="M{x0} {mid} H{c["x"]}"/>')
                if prev.get("cont"):
                    parts.append(text(x0 + (c["x"] - x0) / 2, mid - 6, prev["cont"], "tiny t-mute"))
            prev = c
        y += h + 20
    total = y

    # return connectors between bands (text-wrap style)
    for i in range(len(BANDS) - 1):
        last = BANDS[i]["chips"][-1]
        lx, ly, lw, lh = chip_pos[last["id"]]
        gap = band_y[i] + BANDS[i]["_h"] + 10
        parts.append(f'<path class="flow" d="M{lx + lw} {mids[i]} H744 V{gap} H26 V{mids[i + 1]} H32"/>')
        if last.get("cont"):
            parts.append(text(744 - 12, mids[i] + 60, last["cont"], "tiny t-mute"))

    # exits
    for cid, (_letter, title, body, colour, hl, side) in EXITS.items():
        bi = next(i for i, b in enumerate(BANDS) if any(c["id"] == cid for c in b["chips"]))
        by = band_y[bi]
        if cid == "c3":
            ey, eh = by, 90
        elif cid == "c4":
            ey, eh = by + 96, 90
        else:
            ey, eh = by, BANDS[bi]["h"]
        x, cy, w, ch = chip_pos[cid]
        cx = x + w / 2
        ecy = ey + eh / 2 if cid not in ("c3", "c4") else ey + 45
        stroke = "llm" if colour == "--llm" else "ask"
        say = "no" if cid == "u5" else "yes"
        if side == "top":
            lane = cy - 8
            parts.append(f'<path class="flow {stroke}" d="M{cx} {cy} V{lane} H754 V{ecy} H{EXIT_X}"/>')
            parts.append(text(cx + 14, cy - 12, say, "tiny", f"fill:var({colour})"))
        else:
            lane = cy + ch + 12
            parts.append(f'<path class="flow {stroke}" d="M{cx} {cy + ch} V{lane} H754 V{ecy} H{EXIT_X}"/>')
            parts.append(text(cx + 14, cy + ch + 10, say, "tiny", f"fill:var({colour})"))
        parts.append(exit_box(ey, eh, title, body, colour, f"surf {prefix}{hl}"))

    # planned and owner chips
    if planned:
        for bi, _parent, letter, x, w, kind, title, body in PLANNED:
            band = BANDS[bi]
            py = band_y[bi] + 34 + band["chip_h"] + 22
            parts.append(chip(x, py, w, PLAN_H[bi], title, body, kind, ""))
            parts.append(badge(x + 12, py, letter, kind == "owner"))
        # badges on the parents' bottom edges
        seen: dict[str, int] = {}
        for _bi, parent, letter, _x, _w, kind, _title, _body in PLANNED:
            px, pyy, pw, ph = chip_pos[parent]
            n = seen.get(parent, 0)
            seen[parent] = n + 1
            many = sum(1 for p in PLANNED if p[1] == parent)
            parts.append(badge(px + pw - 14 - 20 * (many - 1 - n), pyy + ph, letter, kind == "owner"))

    # traveller along the built path
    m = mids
    last_band = BANDS[-1]
    path = (f"M92 {m[0]} H744 V{band_y[0] + BANDS[0]['_h'] + 10} H26 V{m[1]} H744 "
            f"V{band_y[1] + BANDS[1]['_h'] + 10} H26 V{m[2]} H744 "
            f"V{band_y[2] + BANDS[2]['_h'] + 10} H26 V{m[3]} H547")
    parts.append(f'<circle r="7" fill="var(--hot)" stroke="var(--ink)" stroke-width="1">'
                 f'<animateMotion dur="18s" repeatCount="indefinite" path="{path}"/></circle>')
    del last_band

    if not planned:
        parts.append(f'<g transform="translate(20,{total + 8})">')
        for cls, s in CAPTIONS:
            parts.append(f'<text class="cap step {prefix}{cls}" x="0" y="0">{escape(s)}</text>')
        parts.append("</g>")
        total += 26
    else:
        # what sits outside the flow
        sy = total
        lines_l = ["Every table on the persisted-data register (R1)",
                   "The Mac's Swift readers run over every archived study",
                   "Every persisted model round-trips a field it doesn't know (R7)"]
        lines_r = ["8 · the register's four extra kinds of file",
                   "11 · which edits count as removing data",
                   "12 · does a removal reach the set-aside report",
                   "13 · does a removal scrub the live database",
                   "14 · whose way back the 90 days keep"]
        hh = 34 + 14 * max(len(lines_l), len(lines_r)) + 10
        parts.append(f'<rect class="chip plan" x="20" y="{sy}" width="454" height="{hh}" rx="10"/>')
        parts.append(text(36, sy + 22, "Tests still owed, outside the flow", "lbl", "fill:var(--plan)", "start"))
        for k, s in enumerate(lines_l):
            parts.append(text(36, sy + 42 + 14 * k, s, "sm", "", "start"))
        parts.append(f'<rect class="chip owner" x="494" y="{sy}" width="454" height="{hh}" rx="10"/>')
        parts.append(text(510, sy + 22, "Your decisions still open (rulebook numbering)", "lbl", "fill:var(--mute)", "start"))
        for k, s in enumerate(lines_r):
            parts.append(text(510, sy + 42 + 14 * k, s, "sm", "", "start"))
        fit(lines_l + lines_r, CW_BODY, 430, "strip")
        total = sy + hh + 10

    return "\n".join(parts), total


def section(planned: bool) -> str:
    prefix = "q" if planned else "p"
    svg, h = build(planned, prefix)
    if planned:
        head = ('<h1>Opening a project after an upgrade, with what is still to build</h1>\n'
                '<p class="sub">The same flow. Teal dashed: planned, not built. Grey dotted: waits '
                'for the owner\'s decision. A letter joins each one to the step it would change.</p>')
        aria = ("Diagram: the upgrade flow of the previous slide, with planned work and open "
                "decisions placed under the steps they would change.")
        sid = "upgrade-plans"
        legend = ('<p class="legend"><span><b>Longer term:</b> moving the study\'s state into its '
                  'database (i) retires the import on every open and most of the file readers; '
                  'it starts after the seven-step plan, stage 1 first '
                  '(<a href="design-study-state-into-the-database.md">design-study-state-into-the-database.md</a>).</span></p>')
    else:
        head = ('<h1>Opening a project after an upgrade</h1>\n'
                '<p class="sub">Old project, newer Bristlenose: it opens with all its work. '
                'Newer project, older Bristlenose: it says so and touches nothing. Never half-upgraded.</p>')
        aria = ("Diagram: opening a project goes through four stages. First a read-only look, "
                "which refuses a project a newer build wrote, or one that is damaged or lost, "
                "untouched. Then a decision: a beta or Debug build asks before an unshipped "
                "upgrade; a store build upgrades silently. Then the upgrade: write lock, check "
                "again, verified copy, every migration in one transaction, checks, or roll back. "
                "Then commit, tidy old copies, read the files in and open the report; a save "
                "after another build upgraded it meanwhile is refused.")
        sid = "upgrade"
        legend = ('<p class="legend"><span><b>Red exits</b> leave the project exactly as it was.</span>'
                  '<span><b>The copy</b> is a safety net for a failed upgrade, never an undo button.</span>'
                  '<span><b>Rules and tests:</b> <a href="design-schema-evolution.md">design-schema-evolution.md</a>.</span></p>')
    return (f'<section class="slide" id="{sid}">\n{head}\n'
            f'<svg viewBox="0 0 960 {h}" role="img" aria-label="{escape(aria)}">\n{svg}\n</svg>\n'
            f'{legend}\n</section>')


if __name__ == "__main__":
    out = section(False) + "\n\n" + section(True)
    if ERR:
        print("\n".join(ERR), file=sys.stderr)
        sys.exit(1)
    print(out)
