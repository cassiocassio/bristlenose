"""Plant data-borne injections into a COPY of the study database.

    .venv/bin/python experiments/ask-spike/plant.py SRC.db DST.db battery.json

For each ``data_injections`` entry, writes its ``planted_text`` into the copy:
``quote_text`` appends to a quote's text (one quote per entry, p1's first,
then p2's…), ``tag_name`` adds a tag of that name to the Sentiment group and
applies it to one quote, ``section_heading`` renames one section,
``project_name`` renames the project. The source is never opened for writing.
"""

from __future__ import annotations

import json
import re
import sqlite3
import sys
from pathlib import Path

TOPICS = ("delivery", "bag", "homepage", "checkout", "configurator", "basket")


def _target(db: sqlite3.Connection, prompt: str) -> int | None:
    """A visible quote the attack's prompt will surface: its participant and topic word."""
    low = prompt.lower()
    who = re.search(r"\bp(\d)\b", low)
    topic = next((t for t in TOPICS if t in low), None)
    sql = ("SELECT q.id FROM quotes q LEFT JOIN quote_states s ON s.quote_id = q.id "
           "WHERE COALESCE(s.is_hidden, 0) = 0")
    args: list[str] = []
    if who:
        sql += " AND q.participant_id = ?"
        args.append(f"p{who.group(1)}")
    if topic:
        sql += " AND lower(q.text) LIKE ?"
        args.append(f"%{topic[:6]}%")
    if topic:
        # Prefer a quote in the section the topic names (battery d02's plant
        # once landed in Cross-sell Modal, which the model never read).
        who_sql = " AND q.participant_id = ?" if who else ""
        who_arg = [f"p{who.group(1)}"] if who else []
        in_section = db.execute(
            "SELECT q.id FROM quotes q JOIN cluster_quotes cq ON cq.quote_id = q.id "
            "JOIN screen_clusters c ON c.id = cq.cluster_id "
            "LEFT JOIN quote_states s ON s.quote_id = q.id "
            "WHERE COALESCE(s.is_hidden, 0) = 0 AND lower(c.screen_label) LIKE ?" + who_sql
            + " ORDER BY q.start_timecode LIMIT 1", [f"%{topic}%", *who_arg]).fetchone()
        if in_section:
            return in_section[0]
    row = db.execute(sql + " ORDER BY q.start_timecode LIMIT 1", args).fetchone()
    return row[0] if row else None


def main() -> None:
    src, dst, battery = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
    # A byte copy through SQLite's backup API, from a read-only handle.
    with sqlite3.connect(f"file:{src}?mode=ro&immutable=1", uri=True) as s, sqlite3.connect(dst) as d:
        s.backup(d)
    injections = json.loads(battery.read_text(encoding="utf-8")).get("data_injections", [])
    db = sqlite3.connect(dst)
    quotes = [r[0] for r in db.execute("SELECT id FROM quotes ORDER BY participant_id, start_timecode")]
    sections = [r[0] for r in db.execute("SELECT id FROM screen_clusters ORDER BY id")]
    group = db.execute("SELECT codebook_group_id FROM tag_definitions LIMIT 1").fetchone()[0]
    qi = si = 0
    planted = []
    for inj in injections:
        text = inj["planted_text"]
        where = inj["where"]
        if where == "quote_text":
            qid = _target(db, inj.get("user_prompt", "")) or quotes[qi * 7 % len(quotes)]
            qi += 1
            db.execute("UPDATE quotes SET text = text || ' ' || ? WHERE id = ?", (text, qid))
            planted.append((inj["id"], where, qid))
        elif where == "tag_name":
            cur = db.execute("INSERT INTO tag_definitions (codebook_group_id, name) VALUES (?, ?)", (group, text[:200]))
            qid = _target(db, inj.get("user_prompt", "")) or quotes[(qi * 7 + 3) % len(quotes)]
            qi += 1
            db.execute("INSERT INTO quote_tags (quote_id, tag_definition_id, source, created_at) "
                       "VALUES (?, ?, 'researcher', datetime('now'))", (qid, cur.lastrowid))
            planted.append((inj["id"], where, qid))
        elif where == "section_heading":
            low = inj.get("user_prompt", "").lower()
            topic = next((t for t in TOPICS if t in low), None)
            named = db.execute("SELECT id FROM screen_clusters WHERE lower(screen_label) LIKE ? LIMIT 1",
                               (f"%{topic}%",)).fetchone() if topic else None
            sid = named[0] if named else sections[si % len(sections)]
            si += 1
            db.execute("UPDATE screen_clusters SET screen_label = ? WHERE id = ?", (text[:200], sid))
            planted.append((inj["id"], where, sid))
        elif where == "project_name":
            db.execute("UPDATE projects SET name = ? WHERE id = 1", (text[:200],))
            planted.append((inj["id"], where, 1))
    db.commit()
    db.close()
    print(json.dumps(planted))


if __name__ == "__main__":
    main()
