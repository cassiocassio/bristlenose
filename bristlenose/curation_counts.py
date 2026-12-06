"""What a Re-analyse would discard: the researcher's work on a study, counted.

The CLI's `run --clean` asks before it discards a report's stars, tags and
edits, as the Mac's **Re-analyse…** sheet does (R113, decision #135, 24 Oct
2026). The five counts are the Mac's own (`CurationCountsReader.swift`), so the
two surfaces name the same losses: edited quotes, human tags, starred quotes,
renamed speakers and named themes, scoped to project row 1, the one the report
shows (`SourceFilesReader.reportProjectID`).

**Unreadable is None, never zero.** A zero means "nothing to lose, go ahead",
so a count that could not be taken must not read as one; the caller asks
anyway. No database at all is a real zero, and so is a curation table an older
schema lacks. A table that is there but can't be counted (a renamed column, a
missing join table) is None, as on the Mac.

A plain read-only open, not the Mac's `immutable=1`: the CLI is not sandboxed,
so it reads the WAL like any SQLite reader and sees a commit the serve has not
checkpointed yet (the blind spot `walVouch` exists for on the Mac, #115).
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path

from bristlenose.utils.text import count_noun

#: The one project row the report reads.
_PROJECT_ID = 1

#: A name is the researcher's work only once a person has said yes to it (a slot
#: in state 'confirmed': typed, picked or accepted). A name the pipeline filled
#: in from a Zoom or Teams label, or heard in the audio, is only ever 'proposed',
#: and a re-run reads it again, so it is not something the researcher would lose
#: (N130, decision #314). **Either name field counts**: the report's rename box
#: sends `short_name` alone for a participant, so a typed "Priya" leaves
#: `full_name` empty (found by review, 12 Nov 2026). Scoped to the report's
#: project through the slot's session, like every other kind. The Mac's query is
#: this one, word for word (`CurationCountsReader.swift`, held by
#: `tests/test_curation_counts_kinds.py::test_the_two_queries_are_the_same`).
RENAMED_SPEAKERS_SQL = (
    "SELECT COUNT(*) FROM persons p "
    "WHERE (COALESCE(p.full_name, '') != '' OR COALESCE(p.short_name, '') != '') "
    "AND EXISTS (SELECT 1 FROM session_speakers ss JOIN sessions x ON x.id = ss.session_id "
    "WHERE ss.person_id = p.id AND ss.state = 'confirmed' AND x.project_id = {pid})"
)


#: The quotes in the report's notebook (not its signal cards, which are rows
#: too: review, 6 Dec, "5 quotes" for 2 quotes and 3 cards).
NOTEBOOK_QUOTES_SQL = (
    "SELECT COUNT(*) FROM notebook_blocks WHERE attached = 1 AND kind = 'quote' AND project_id = {pid}"
)

#: 1 when the report's notebook holds any of the researcher's writing, else 0:
#: a text node, a person or tag chip (the document is stored compact,
#: ``notebook._dump``, so a node reads ``"type":"text"``), a signal card the
#: researcher put in it (Re-analyse discards it too), or a title or note on a
#: quote in it. The Mac's two queries are these, word for word (held by
#: test_the_two_notebook_queries_are_the_mac_ones).
NOTEBOOK_WRITING_SQL = (
    "SELECT COUNT(*) FROM notebooks n WHERE n.project_id = {pid} AND ("
    "instr(n.doc, '\"type\":\"text\"') > 0 "
    "OR instr(n.doc, '\"type\":\"mention\"') > 0 "
    "OR instr(n.doc, '\"type\":\"tag\"') > 0 "
    "OR EXISTS (SELECT 1 FROM notebook_blocks b WHERE b.notebook_id = n.id AND b.attached = 1 "
    "AND (b.kind = 'signal' OR COALESCE(b.title, '') != '' OR COALESCE(b.note, '') != '')))"
)


@dataclass(frozen=True)
class CurationCounts:
    edited_quotes: int = 0
    tags: int = 0
    starred_quotes: int = 0
    renamed_speakers: int = 0
    named_themes: int = 0
    #: Quotes the researcher hid, transcript paragraphs they split, joined or
    #: re-attributed, voices they chose a person for, sentiment badges they
    #: removed: discarded by a Re-analyse like the five above (N131).
    hidden_quotes: int = 0
    transcript_edits: int = 0
    speaker_picks: int = 0
    removed_badges: int = 0
    #: The notebook (docs/design-notebook.md §4.7): the quotes in it, and whether
    #: it holds any writing (1 or 0). A study whose only work is a notebook
    #: still confirms.
    notebook_quotes: int = 0
    notebook_writing: int = 0
    #: Interviews in the report, for "all 10 interviews again"; None if unread.
    sessions: int | None = None

    @property
    def total(self) -> int:
        return (self.edited_quotes + self.tags + self.starred_quotes
                + self.renamed_speakers + self.named_themes
                + self.hidden_quotes + self.transcript_edits
                + self.speaker_picks + self.removed_badges
                + self.notebook_quotes + self.notebook_writing)

    def lines(self) -> list[str]:
        """The non-zero losses, in the Mac sheet's order."""
        pairs = (
            (self.edited_quotes, "edited quote"),
            (self.tags, "tag"),
            (self.starred_quotes, "starred quote"),
            (self.renamed_speakers, "renamed speaker"),
            (self.named_themes, "named theme"),
            (self.hidden_quotes, "hidden quote"),
            (self.transcript_edits, "edited transcript line"),
            (self.speaker_picks, "speaker choice"),
            (self.removed_badges, "removed badge"),
            (self.notebook_quotes, "quote in the notebook"),
        )
        lines = [count_noun(n, noun) for n, noun in pairs if n]
        if self.notebook_writing:
            lines.append("the notebook's writing")
        return lines


def db_path(output_dir: Path) -> Path:
    return output_dir / ".bristlenose" / "bristlenose.db"


def read(output_dir: Path) -> CurationCounts | None:
    """The study's curation, or None when it could not be counted."""
    path = db_path(output_dir)
    try:
        path.stat()
    except FileNotFoundError:
        return CurationCounts(sessions=0)
    except OSError:
        return None
    try:
        # `as_uri()` percent-encodes the path. Interpolated raw, a `#` or `?` in
        # a folder name ("Round #2") cut the path short, dropped `mode=ro`, and
        # sqlite created an empty database there that counted zero: --clean
        # then discarded the curation unasked. `absolute()` because `as_uri()`
        # refuses a relative path, and `run interviews` gives one.
        conn = sqlite3.connect(path.absolute().as_uri() + "?mode=ro", uri=True)
    except sqlite3.Error:
        return None
    try:
        return _counts(conn)
    except sqlite3.Error:
        return None
    finally:
        conn.close()


def _counts(conn: sqlite3.Connection) -> CurationCounts:
    tables = {row[0] for row in conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table'"
    )}
    pid = _PROJECT_ID

    def count(table: str, sql: str) -> int:
        # A table the schema lacks is an older schema: nothing of that kind to
        # lose. Anything else that fails raises, and the whole read is None.
        if table not in tables:
            return 0
        return int(conn.execute(sql).fetchone()[0])

    return CurationCounts(
        edited_quotes=count("quote_edits", (
            "SELECT COUNT(*) FROM quote_edits e JOIN quotes q ON q.id = e.quote_id "
            f"WHERE q.project_id = {pid}"
        )),
        tags=count("quote_tags", (
            "SELECT COUNT(*) FROM quote_tags t JOIN quotes q ON q.id = t.quote_id "
            f"WHERE t.source = 'human' AND q.project_id = {pid}"
        )),
        starred_quotes=count("quote_states", (
            "SELECT COUNT(*) FROM quote_states s JOIN quotes q ON q.id = s.quote_id "
            f"WHERE s.is_starred = 1 AND q.project_id = {pid}"
        )),
        renamed_speakers=count(
            "session_speakers", RENAMED_SPEAKERS_SQL.format(pid=pid)),
        named_themes=count("heading_edits", (
            f"SELECT COUNT(*) FROM heading_edits WHERE project_id = {pid}"
        )),
        hidden_quotes=count("quote_states", (
            "SELECT COUNT(*) FROM quote_states s JOIN quotes q ON q.id = s.quote_id "
            f"WHERE s.is_hidden = 1 AND q.project_id = {pid}"
        )),
        transcript_edits=count("transcript_layout_edits", (
            "SELECT COUNT(*) FROM transcript_layout_edits e JOIN sessions x ON x.id = e.session_id "
            f"WHERE x.project_id = {pid}"
        )),
        # A voice the researcher chose a person for (evidence 'pick'): the
        # pipeline's own matches carry other evidence.
        speaker_picks=count("session_speakers", (
            "SELECT COUNT(*) FROM session_speakers ss JOIN sessions x ON x.id = ss.session_id "
            f"WHERE ss.evidence = 'pick' AND x.project_id = {pid}"
        )),
        removed_badges=count("deleted_badges", (
            "SELECT COUNT(*) FROM deleted_badges d JOIN quotes q ON q.id = d.quote_id "
            f"WHERE q.project_id = {pid}"
        )),
        notebook_quotes=count("notebook_blocks", NOTEBOOK_QUOTES_SQL.format(pid=pid)),
        # Any text node: a title or a sentence. A notebook of evidence alone has none.
        notebook_writing=count("notebooks", NOTEBOOK_WRITING_SQL.format(pid=pid)),
        sessions=count("sessions", f"SELECT COUNT(*) FROM sessions WHERE project_id = {pid}"),
    )
