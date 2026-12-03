"""Step 1: the study's distinct screens, as the Screens lens derives them, read-only.

Reads the local Talismanic study (public test data) only: the project database opened
immutable (no -wal/-shm writes) and the screen-text indexes as JSON. Writes screens.json here.
The indexes on disk are INDEX_VERSION 3 (current is 5), so ``read_index`` would refuse them and a
live serve would re-read; the shape derive_screens needs is unchanged, so they are loaded directly.
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from bristlenose.screen_text.screens import SessionInput, derive_screens
from bristlenose.server import speaker_slots
from bristlenose.server.grounding import quote_dom_id
from bristlenose.server.models import Project
from bristlenose.server.routes.screens import _named_screens, shown_text
from bristlenose.server.scene_strips import video_sessions

ROOT = Path(__file__).resolve().parents[2] / "trial-runs" / "talismanic-fresh"
assert ROOT.name == "talismanic-fresh"  # public test data only
OUT = ROOT / "bristlenose-output"
DB = OUT / ".bristlenose" / "bristlenose.db"
IDX = OUT / ".bristlenose" / "intermediate" / "screen-text"
HERE = Path(__file__).resolve().parent

engine = create_engine(f"sqlite:///file:{DB}?mode=ro&immutable=1&uri=true")
db = sessionmaker(bind=engine)()
projects = db.query(Project).all()
assert len(projects) == 1, projects
pid = projects[0].id
videos = video_sessions(db)
print("videos:", {k: v.name for k, v in videos.items()}, file=sys.stderr)

quotes = speaker_slots.evidence_quotes(db, pid)
shown = shown_text(db, quotes)
by_session: dict[str, list[dict]] = {}
codes: dict[str, Counter] = {}
dom_of: dict[int, str] = {}
qtext: dict[str, dict] = {}
for q in quotes:
    d = quote_dom_id(q.participant_id, q.start_timecode, q.ordinal)
    dom_of[q.id] = d
    rec = {"dom_id": d, "start": float(q.start_timecode), "end": float(q.end_timecode),
           "text": shown[q.id]}
    by_session.setdefault(q.session_id, []).append(rec)
    qtext[d] = {**rec, "session_id": q.session_id, "participant": q.participant_id}
    codes.setdefault(q.session_id, Counter())[q.participant_id] += 1
named = _named_screens(db, pid, dom_of)

sessions = []
indexes = {}
for sid in sorted(videos):
    p = IDX / f"{sid}.json"
    if not p.exists():
        continue
    rec = json.loads(p.read_text(encoding="utf-8"))
    indexes[sid] = rec
    code = codes[sid].most_common(1)[0][0] if sid in codes else sid
    sessions.append(SessionInput(sid, code, rec, by_session.get(sid, [])))

screens = derive_screens(sessions, named)


def ocr_lines(rec: dict, t: float, crop: list[float]) -> list[str]:
    """The lines on screen at the still's moment, inside the page crop, top to bottom."""
    out = []
    for e in rec["episodes"]:
        if e["sticky"]:
            continue
        if not any(r[0] - 0.05 <= t <= r[1] + 0.05 for r in e["runs"]):
            continue
        x, y, w, h = e["box"]
        cx, cy = x + w / 2, y + h / 2
        if not (crop[0] <= cx <= crop[2] and crop[1] <= cy <= crop[3]):
            continue
        out.append((round(y, 3), x, e["text"]))
    return [t for _, _, t in sorted(out)]


result = []
for i, sc in enumerate(screens):
    tab = sc["tabs"][sc["default_tab"]]
    rec = indexes[tab["session_id"]]
    ids = {p["dom_id"] for t in sc["tabs"] for p in t["pins"]} | {d for t in sc["tabs"] for d in t["loose"]}
    result.append({
        "n": i + 1, "key": sc["key"], "name": sc["name"], "quotes": sc["quotes"],
        "session_id": tab["session_id"], "code": tab["code"], "t": tab["t"], "crop": tab["crop"],
        "heading": tab["heading"], "video": str(videos[tab["session_id"]]),
        "tabs": [{"session_id": t["session_id"], "code": t["code"], "t": t["t"]} for t in sc["tabs"]],
        "ocr": ocr_lines(rec, tab["t"], tab["crop"]),
        "said": [qtext[d]["text"] for d in sorted(ids, key=lambda d: qtext[d]["start"]) if d in qtext],
    })
(HERE / "screens.json").write_text(json.dumps(result, indent=1, ensure_ascii=False), encoding="utf-8")
print(len(result), "screens", file=sys.stderr)
for r in result:
    print(f"{r['n']:>2} {r['code']:>3} t={r['t']:>7} q={r['quotes']:>2} ocr={len(r['ocr']):>3} "
          f"{r['name'][:60]} | {r['heading'][:40]}", file=sys.stderr)
