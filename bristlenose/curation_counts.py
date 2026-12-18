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
    #: Interviews in the report, for "all 10 interviews again"; None if unread.
    sessions: int | None = None

    @property
    def total(self) -> int:
        return (self.edited_quotes + self.tags + self.starred_quotes
                + self.renamed_speakers + self.named_themes
                + self.hidden_quotes + self.transcript_edits
                + self.speaker_picks + self.removed_badges)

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
        )
        return [count_noun(n, noun) for n, noun in pairs if n]


def db_path(output_dir: Path) -> Path:
    return output_dir / ".bristlenose" / "bristlenose.db"


def read(output_dir: Path, session_id: str | None = None) -> CurationCounts | None:
    """The study's curation, or None when it could not be counted.

    With ``session_id``, only the work Delete Session would discard: that
    session's quotes and transcript, and the names typed for people no other
    session has. A theme name is the study's, so it counts zero there.
    """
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
        return _counts(conn, session_id)
    except sqlite3.Error:
        return None
    finally:
        conn.close()


def _counts(conn: sqlite3.Connection, session_id: str | None = None) -> CurationCounts:
    tables = {row[0] for row in conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table'"
    )}
    pid = _PROJECT_ID

    def columns(table: str) -> set[str]:
        if table not in tables:
            return set()
        return {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}

    # A study no build has opened since an upgrade still has an older schema (a
    # `run --clean` reads it before anything migrates it). Each kind is read the way
    # the upgrade will convert it, so the count is the one the upgraded study gives:
    # before 0.13 every tag was the researcher's (the upgrade sets source 'human');
    # before 0.35 a confirmed name was `name_confirmed` (013 makes it 'confirmed'),
    # and before 0.33 there was none; picks began with `evidence`. Held, study
    # format by study format, by tests/test_curation_counts_kinds.py.
    speaker_cols = columns("session_speakers")
    if "state" in speaker_cols:
        renamed_sql = RENAMED_SPEAKERS_SQL.format(pid=pid)
    elif "name_confirmed" in speaker_cols:
        renamed_sql = RENAMED_SPEAKERS_SQL.format(pid=pid).replace(
            "ss.state = 'confirmed'", "ss.name_confirmed = 1")
    else:
        renamed_sql = "SELECT 0"
    human_tag = "t.source = 'human' AND " if "source" in columns("quote_tags") else ""
    picks_sql = (
        "SELECT COUNT(*) FROM session_speakers ss JOIN sessions x ON x.id = ss.session_id "
        f"WHERE ss.evidence = 'pick' AND x.project_id = {pid}"
    ) if "evidence" in speaker_cols else "SELECT 0"
    # One session's (Delete Session): a quote or a transcript row of it, a pick in
    # it, and a typed name only for a person who appears in no other session. The
    # id is bound, never formatted in: it came over HTTP.
    params: tuple[str, ...] = ()
    q_in = x_in = ""
    if session_id is not None:
        params = (session_id,)
        q_in = " AND q.session_id = ?"
        x_in = " AND x.session_id = ?"
        picks_sql = picks_sql if picks_sql == "SELECT 0" else picks_sql + x_in
        if renamed_sql != "SELECT 0":
            renamed_sql = renamed_sql.replace(
                f"AND x.project_id = {pid})",
                f"AND x.project_id = {pid} AND x.session_id = ?) AND NOT EXISTS "
                "(SELECT 1 FROM session_speakers s2 JOIN sessions y ON y.id = s2.session_id "
                f"WHERE s2.person_id = p.id AND y.project_id = {pid} AND y.session_id != ?)",
            )

    def count(table: str, sql: str, *, scoped: str = "") -> int:
        # A table the schema lacks is an older schema: nothing of that kind to
        # lose. Anything else that fails raises, and the whole read is None.
        # ``scoped`` is the session condition, added when one session is counted.
        if table not in tables:
            return 0
        if session_id is not None and scoped:
            sql += scoped
        bound = params * sql.count("?")
        return int(conn.execute(sql, bound).fetchone()[0])

    return CurationCounts(
        edited_quotes=count("quote_edits", (
            "SELECT COUNT(*) FROM quote_edits e JOIN quotes q ON q.id = e.quote_id "
            f"WHERE q.project_id = {pid}"
        ), scoped=q_in),
        tags=count("quote_tags", (
            "SELECT COUNT(*) FROM quote_tags t JOIN quotes q ON q.id = t.quote_id "
            f"WHERE {human_tag}q.project_id = {pid}"
        ), scoped=q_in),
        starred_quotes=count("quote_states", (
            "SELECT COUNT(*) FROM quote_states s JOIN quotes q ON q.id = s.quote_id "
            f"WHERE s.is_starred = 1 AND q.project_id = {pid}"
        ), scoped=q_in),
        renamed_speakers=count("session_speakers", renamed_sql),
        named_themes=0 if session_id is not None else count("heading_edits", (
            f"SELECT COUNT(*) FROM heading_edits WHERE project_id = {pid}"
        )),
        hidden_quotes=count("quote_states", (
            "SELECT COUNT(*) FROM quote_states s JOIN quotes q ON q.id = s.quote_id "
            f"WHERE s.is_hidden = 1 AND q.project_id = {pid}"
        ), scoped=q_in),
        transcript_edits=count("transcript_layout_edits", (
            "SELECT COUNT(*) FROM transcript_layout_edits e JOIN sessions x ON x.id = e.session_id "
            f"WHERE x.project_id = {pid}"
        ), scoped=x_in),
        # A voice the researcher chose a person for (evidence 'pick'): the
        # pipeline's own matches carry other evidence.
        speaker_picks=count("session_speakers", picks_sql),
        removed_badges=count("deleted_badges", (
            "SELECT COUNT(*) FROM deleted_badges d JOIN quotes q ON q.id = d.quote_id "
            f"WHERE q.project_id = {pid}"
        ), scoped=q_in),
        sessions=count("sessions", f"SELECT COUNT(*) FROM sessions WHERE project_id = {pid}"),
    )
