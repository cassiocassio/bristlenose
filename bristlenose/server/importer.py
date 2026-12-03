"""Import pipeline output into the SQLite database.

Reads intermediate JSON files from the pipeline output directory and
populates all project-scoped tables.  Built as upsert from day one —
matched by stable key, researcher state never overwritten.

Called on ``bristlenose serve`` startup.  Always re-imports to pick up
pipeline re-runs (added/removed sessions).  Stale data from deleted
sessions is cleaned up; researcher state (starred, hidden, tags, edits,
deleted badges) is preserved for quotes that survive the re-import.
"""

from __future__ import annotations

import bisect
import difflib
import json
import logging
import math
import os
import re
import uuid
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import func
from sqlalchemy import text as sa_text  # `text` clashes with a loop var below
from sqlalchemy.orm import Session

from bristlenose.models import INAUDIBLE_TOKEN
from bristlenose.server.grounding import _MAX_DOM_TIMECODE, quote_dom_id
from bristlenose.server.models import (
    AutoCodeSentQuote,
    ClusterQuote,
    CodebookGroup,
    DeletedBadge,
    HeadingEdit,
    Person,
    Project,
    ProjectCodebookGroup,
    ProposedTag,
    Quote,
    QuoteBreak,
    QuoteEdit,
    QuoteState,
    QuoteTag,
    ScreenArrangement,
    ScreenCluster,
    SessionSpeaker,
    SourceFile,
    TagDefinition,
    ThemeGroup,
    ThemeQuote,
    TopicBoundary,
    TranscriptLayoutEdit,
    TranscriptSegment,
)
from bristlenose.server.models import (
    Session as SessionModel,
)
from bristlenose.speaker_labels import (
    session_speaker_labels as _session_speaker_labels,
)
from bristlenose.speaker_labels import (
    without_speaker_label as _without_speaker_label,
)
from bristlenose.utils.fs import is_os_metadata
from bristlenose.utils.markdown import REDACTED_SOURCE
from bristlenose.utils.text import count_noun
from bristlenose.utils.timecodes import parse_header_datetime, parse_timecode

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Transcript header parsing
# ---------------------------------------------------------------------------

_HEADER_DATE_RE = re.compile(r"^#\s*Date:\s*(.+)$", re.MULTILINE)
_HEADER_DURATION_RE = re.compile(r"^#\s*Duration:\s*(.+)$", re.MULTILINE)
_HEADER_SOURCE_RE = re.compile(r"^#\s*Source:\s*(.+)$", re.MULTILINE)
#: Stage 6 writes ``# Language: ja (detected)`` when Whisper detected it.
_HEADER_LANGUAGE_RE = re.compile(
    r"^#\s*Language:\s*([A-Za-z]{2,3}(?:-[A-Za-z0-9]+)*)\b", re.MULTILINE,
)
#: Horizontal space only after the code: with ``\s`` an empty line's match
#: crossed the newline and took the next line as its words, losing a segment.
_SEGMENT_RE = re.compile(
    r"^\[(\d+:\d{2}(?::\d{2})?)\]\s+\[(\w+)\][ \t]+(.+)$", re.MULTILINE
)


def _read_transcript(path: Path) -> str:
    """A transcript file's text, in whichever encoding a tool saved it.

    ``analyze`` reads transcripts through ``decode_text_any_encoding`` (R118): a
    Windows-1252 or UTF-16 file analyses fine. This import read the same file as
    strict UTF-8, so it raised and the report opened empty with only a log line
    to say why (N199). One reader now, for every place the server opens one.
    """
    from bristlenose.stages.s03_parse_subtitles import read_text_any_encoding

    return read_text_any_encoding(path)


def _parse_timecode_to_seconds(tc: str) -> float:
    """Parse ``MM:SS`` or ``HH:MM:SS`` into seconds."""
    parts = tc.split(":")
    if len(parts) == 2:
        return int(parts[0]) * 60 + int(parts[1])
    if len(parts) == 3:
        return int(parts[0]) * 3600 + int(parts[1]) * 60 + int(parts[2])
    return 0.0


def _parse_duration_to_seconds(dur: str) -> float:
    r"""Parse the ``# Duration:`` header via the canonical parser.

    The pipeline resume path reads the same header with ``parse_timecode`` and
    fell back to ``0.0``; this path used ``_parse_timecode_to_seconds``, which
    raised uncaught on a fractional second. One parser for this header now.
    Deliberately NOT applied to the segment loop below: ``_SEGMENT_RE`` admits
    ``\d+`` hours, wider than the canonical parser's two digits, and narrowing
    it there would silently drop a segment to position zero.
    """
    try:
        return parse_timecode(dur)
    except ValueError:
        logger.warning("transcript_duration_unparseable | raw=%r", dur.strip()[:64])
        return 0.0


def _parse_date(date_str: str) -> datetime | None:
    """Parse a transcript-header date. Delegates to the one shared reader
    (``utils.timecodes.parse_header_datetime``) so this path and the pipeline
    resume path cannot derive different instants from the same header again.
    """
    return parse_header_datetime(date_str)


# ---------------------------------------------------------------------------
# Transcript discovery
# ---------------------------------------------------------------------------


def _find_transcripts_dir(project_dir: Path, output_dir: Path) -> Path:
    """Find the best transcript directory from several candidate locations.

    Search order:
        1. ``output_dir/transcripts-cooked`` — PII-redacted (preferred)
        2. ``output_dir/transcripts-raw``     — standard pipeline output
        3. ``project_dir/transcripts-raw``    — input-dir layout
        4. ``project_dir/transcripts``        — manual/non-standard layout

    Returns the first directory that exists **and** contains ``.txt`` files.
    Falls back to ``output_dir/transcripts-raw`` (may not exist — downstream
    code already handles missing dirs gracefully).
    """
    candidates = [
        output_dir / "transcripts-cooked",
        output_dir / "transcripts-raw",
        project_dir / "transcripts-raw",
        project_dir / "transcripts",
    ]
    for candidate in candidates:
        if candidate.is_dir() and any(candidate.glob("*.txt")):
            return candidate
    return output_dir / "transcripts-raw"


# ---------------------------------------------------------------------------
# Import logic
# ---------------------------------------------------------------------------


def _checkpoint_wal(db: Session) -> None:
    """Flush the WAL into the main DB file after an import.

    The serve holds a long-lived WAL connection, so committed rows stay
    WAL-resident until the connection closes (the default auto-checkpoint only
    fires at ~1000 pages, which a small import never reaches). Out-of-process
    readers that open the DB with ``?immutable=1`` — notably the sandboxed
    macOS desktop sidecar's session-count read, which deliberately *ignores*
    the WAL — would otherwise read the stale main file and miss the
    just-imported sessions. A PASSIVE checkpoint copies the committed frames
    into the main file so those readers see them.

    Best-effort: the import is already committed and durable; a failed
    checkpoint is logged (not silently swallowed), never raised.
    """
    try:
        db.execute(sa_text("PRAGMA wal_checkpoint(PASSIVE)"))
        db.commit()
    except Exception:
        logger.warning("post-import WAL checkpoint failed", exc_info=True)
    purged_dir = db.info.pop("consent_purged", None)
    if purged_dir is None:
        # No withdrawal this time: still pay off a truncate an earlier one owed.
        try:
            out = db.query(Project.output_dir).order_by(Project.id).limit(1).scalar()
        except Exception:
            out = None
        owed = _truncate_owed_marker(Path(out)) if out else None
        if owed is None or not owed.exists():
            return
    else:
        owed = _truncate_owed_marker(purged_dir)
    if _truncate_wal_after_purge(db):
        if owed is not None:
            owed.unlink(missing_ok=True)
    elif owed is not None:
        _mark_truncate_owed(owed)


#: Left beside the database when a post-withdrawal truncate stayed busy, so the
#: next import tries again; a PASSIVE auto-checkpoint rewinds the log but never
#: truncates it, so nothing else would (Fable security review, 3 Dec 2026).
_TRUNCATE_OWED = "wal-truncate-owed"


def _truncate_owed_marker(output_dir: Path | None) -> Path | None:
    if output_dir is None:
        return None
    return Path(output_dir) / ".bristlenose" / _TRUNCATE_OWED


def _mark_truncate_owed(marker: Path) -> None:
    try:
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text("1", encoding="utf-8")
    except OSError:
        logger.warning("could not record a WAL truncate as owed", exc_info=True)


def _truncate_wal_after_purge(db: Session) -> bool:
    """After a consent purge, push the WAL into the main file and truncate it.

    ``secure_delete`` zeroes freed pages in the main file, but the deleted
    words can still sit in WAL frames. A TRUNCATE checkpoint copies every frame
    and empties the log, unless a reader holds a snapshot: then it reports busy
    in its result row instead of raising, so the row is read, and the checkpoint
    retried a few times before saying so in the log (docs/design-notebook.md §4.6).
    """
    import time

    for attempt in range(5):
        try:
            row = db.execute(sa_text("PRAGMA wal_checkpoint(TRUNCATE)")).fetchone()
            db.commit()
        except Exception:
            logger.warning("post-purge WAL truncate failed", exc_info=True)
            return False
        if row is not None and row[0] == 0:
            return True
        time.sleep(0.05 * (attempt + 1))
    logger.warning("post-purge WAL truncate stayed busy; marked owed, retried at the next import")
    return False


def _resolve(path: Path) -> Path:
    """Best-effort canonical absolute path.

    ``resolve(strict=False)`` (the default) tolerates a not-yet-existing
    leaf.  On exotic/removed volumes ``resolve`` can raise ``OSError`` — fall
    back to ``absolute()`` so project identity is still CWD-independent.
    """
    try:
        return path.resolve()
    except OSError:
        return path.absolute()


def _same_path(stored: str, target: Path) -> bool:
    """True if a stored path string denotes the same location as ``target``.

    Uses ``os.path.samefile`` (``st_dev``/``st_ino`` identity) as the
    authoritative check when both paths exist: it honours the *volume's own*
    case sensitivity — ``project-ikea`` == ``Project-Ikea`` on a
    case-insensitive APFS/Windows volume, but distinct on case-sensitive
    ext4 — plus symlinks and relative/absolute spelling, none of which a
    resolved-string ``==`` gets right (``resolve()`` preserves case rather than
    folding it).  Falls back to a resolved-path comparison only when a side no
    longer exists (e.g. a project whose folder was deleted); such a path can't
    be re-imported anyway, so the weaker case-sensitive compare is harmless.
    """
    try:
        return os.path.samefile(stored, target)
    except OSError:
        try:
            return _resolve(Path(stored)) == target
        except (OSError, ValueError):
            return stored == str(target)


def _is_the_studys_own_database(db: Session, output_dir: Path) -> bool:
    """Is ``db`` the database inside this study's own output folder?

    That is the production shape (``db_url_for_project``): one file per study,
    carried by the folder. Anything else — an in-memory database, a file
    elsewhere — keeps the multi-project path match.
    """
    database = db.get_bind().engine.url.database
    if not database or database == ":memory:":
        return False
    own = output_dir / ".bristlenose" / "bristlenose.db"
    try:
        return os.path.samefile(database, own)
    except OSError:
        return False


def _the_study_row(
    db: Session, study_id: str | None, *, collapse: bool = True,
) -> Project | None:
    """The one project row of a study's own database, collapsing any forks.

    Prefers the row whose ``study_id`` is the marker's; otherwise the lowest
    id, which is row 1, the row the report reads and so the one every
    researcher edit was written to. Any other row is a fork from before the
    marker (a move, a copy, a serve started while the output was set aside):
    it is deleted with everything that hangs off it, unless something a person
    did is attached to it, in which case it is left in place and said at ERROR
    (docs/design-project-identity.md §10).

    ``collapse=False`` chooses without deleting: the progressive imports a run
    makes while the researcher may be reading leave cleanup to the
    whole-project import.
    """
    rows = db.query(Project).order_by(Project.id).all()
    if not rows:
        return None
    chosen = next((r for r in rows if study_id and r.study_id == study_id), rows[0])
    if not collapse:
        return chosen
    for other in rows:
        if other is chosen:
            continue
        if _row_holds_curation(db, other.id):
            logger.error(
                "study database holds a second project row (id=%d) with curation on it; "
                "left in place for a person to look at. Imports go to row %d.",
                other.id, chosen.id,
            )
            continue
        _delete_project_row(db, other.id)
        logger.warning(
            "study database held a forked project row (id=%d, no curation); removed it. "
            "Imports go to row %d.", other.id, chosen.id,
        )
    return chosen


#: Tables a person writes to. A forked row reaching any of them is not ours to
#: delete. Named rather than derived: "curation" is a product meaning, not a
#: schema property.
_CURATION_TABLES = frozenset({
    "quote_states", "quote_tags", "quote_edits", "heading_edits", "deleted_badges",
    "dismissed_signals", "hidden_tag_groups", "project_framework_states",
    "screen_arrangements", "transcript_layout_edits", "tag_prompt_decisions",
    "notebook_blocks",
})


def _remint_if_a_copy(project: Project, study_id: str, output_dir: Path) -> str | None:
    """Give a copy its own id, as the app does on arrival (design §9).

    The row's stored output folder is where this database last was. If that is
    another folder that still exists and carries the same id, this folder is a
    copy of it: mint a new id here, recording where it came from. If it no
    longer exists, the study moved, and keeps its id. Without this a study
    copied on the CLI shared its id, and its agent key, with the original.
    """
    from bristlenose import study_marker

    stored = Path(project.output_dir) if project.output_dir else None
    if stored is None or _same_path(str(stored), output_dir):
        return None
    if study_marker.read(stored) != study_id:  # gone, or another study: a move
        return None
    fresh = str(uuid.uuid4())
    try:
        study_marker.write(output_dir, fresh, minted_by="serve", copied_from=study_id)
    except OSError as exc:
        logger.warning("could not give a copied study its own id: %s", exc)
        return None
    logger.info("a copy of another study: gave it its own id (copied from %s)", study_id)
    return fresh


def _rows_hanging_off_project(db: Session, project_id: int) -> dict[str, set[Any]]:
    """Every row that references the project, directly or through a chain of
    foreign keys, keyed by table name: the set a delete of the project needs.

    Follows foreign keys from parent to child only, so instance-scoped tables
    (people, codebook groups, tag definitions) a child row merely points at are
    never collected.
    """
    from sqlalchemy import select

    from bristlenose.server.db import Base

    doomed: dict[str, set[Any]] = {"projects": {project_id}}
    tables = {t.name: t for t in Base.metadata.sorted_tables}
    changed = True
    while changed:
        changed = False
        for table in tables.values():
            if table.name == "projects":
                continue
            pk = next(iter(table.primary_key.columns), None)
            if pk is None:
                continue
            for fk in table.foreign_keys:
                parent = fk.column.table.name
                ids = doomed.get(parent)
                if not ids:
                    continue
                found = {
                    row[0] for row in db.execute(
                        select(pk).where(fk.parent.in_(list(ids)))
                    )
                }
                new = found - doomed.get(table.name, set())
                if new:
                    doomed.setdefault(table.name, set()).update(new)
                    changed = True
    return doomed


def _row_holds_curation(db: Session, project_id: int) -> bool:
    """Does a person's work hang off this row? Then an import never deletes it.

    Measured, not assumed (second review, 15 Oct 2026): the importer itself
    writes ``quote_tags`` (sentiment, ``source="pipeline"``) and confirms
    speaker slots it carries from the session registry's pins, so neither the
    table nor a slot's state says "a person". A tag from any other source is a
    person's (or one a person accepted), and an AutoCode proposal is a paid
    queue waiting for one. Speaker picks are not counted: the report writes
    them to row 1 only, and a fork's copies come from the registry, which
    row 1 shares.
    """
    from bristlenose.server.models import ProposedTag, QuoteTag

    doomed = _rows_hanging_off_project(db, project_id)
    if any(doomed.get(name) for name in _CURATION_TABLES - {"quote_tags"}):
        return True
    # A notebook is curation once the researcher has written in it. Opening the
    # editor, taking the lease or dismissing a notice makes a row with an empty
    # document, which is not anyone's work (Fable review, 3 Dec 2026).
    from bristlenose.server.notebook import notebook_has_writing

    if notebook_has_writing(db, project_id):
        return True
    tags = doomed.get("quote_tags")
    if tags and db.query(QuoteTag).filter(
        QuoteTag.id.in_(list(tags)), QuoteTag.source != "pipeline",
    ).first() is not None:
        return True
    return bool(doomed.get(ProposedTag.__tablename__))


def _delete_project_row(db: Session, project_id: int) -> None:
    """Delete a project row and everything that hangs off it, children first."""
    from bristlenose.server.db import Base

    doomed = _rows_hanging_off_project(db, project_id)
    for table in reversed(Base.metadata.sorted_tables):
        ids = doomed.get(table.name)
        if not ids:
            continue
        pk = next(iter(table.primary_key.columns))
        db.execute(table.delete().where(pk.in_(list(ids))))
    db.flush()


def _find_or_create_project(
    db: Session, project_dir: Path, *, whole_import: bool = False,
) -> tuple[Project, Path, Path]:
    """The project row for *project_dir*, created if new: ``(row, input, output)``.

    One function, because two importers need the same match: the whole-project
    import and the per-session import of a run in progress. A second spelling
    of this match is how a project forks a second row.
    """
    # Identify a project by its *resolved* location, not the spelling the
    # caller happened to use.  Without this, ``run trial-runs/foo`` (relative)
    # and ``run /abs/trial-runs/foo`` (absolute) resolve to the same directory
    # but were stored as different strings — forking a second Project row and
    # orphaning the researcher's curation (starred/hidden/renames) on the old
    # row.  The module docstring's "researcher state is preserved" promise only
    # holds when the existing row is matched.
    from bristlenose.output_paths import project_input_dir, project_output_dir

    # One project, whichever folder the serve was handed and whether or not it
    # has been analysed yet: a never-run project's row carries its FUTURE output
    # folder, so the first run's import matches it instead of forking row 2.
    project_dir = _resolve(project_dir)
    output_dir = _resolve(project_output_dir(project_dir))
    project_dir = _resolve(project_input_dir(project_dir))

    intermediate = output_dir / ".bristlenose" / "intermediate"

    # --- Read metadata ---------------------------------------------------
    metadata_path = intermediate / "metadata.json"
    project_name = "Untitled"
    meta = _read_intermediate_json(metadata_path)
    if isinstance(meta, dict):
        project_name = meta.get("project_name", "Untitled")

    # --- Find or create project ------------------------------------------
    if _is_the_studys_own_database(db, output_dir):
        # The database lives inside the study's own output folder, so it IS
        # the study: one row, found by the study marker, never by path. A
        # moved, renamed or copied folder brings the database with it, and its
        # stored paths are hints, healed below (docs/design-project-identity.md
        # §4). Matching by path here is what forked a row on every move.
        from bristlenose import study_marker

        study_id = study_marker.read_or_mint(output_dir, minted_by="serve")
        project = _the_study_row(db, study_id, collapse=whole_import)
        # Before the heal below rewrites the row's stored folder, which is the
        # only evidence this folder is a copy: so on every import, including a
        # run's progressive ones (Fable review, 15 Oct 2026).
        if project is not None and study_id is not None:
            study_id = _remint_if_a_copy(project, study_id, output_dir) or study_id
        if project is not None and study_id is not None:
            project.study_id = study_id
    else:
        # A database that is not the study's own (a test's in-memory one, a
        # future instance database) can hold several projects: match on the
        # resolved path, so a legacy row stored with a different spelling
        # (relative vs absolute, symlinked, trailing slash) still matches.
        study_id = None
        project = next(
            (
                p
                for p in db.query(Project).all()
                if _same_path(p.output_dir, output_dir)
                and (
                    _same_path(p.input_dir, project_dir)
                    # A row written by ``serve <p>/bristlenose-output`` before 12 Oct
                    # 2026 stored the output folder as its input folder too. It is
                    # this project; the heal below rewrites it to the interview folder.
                    or _same_path(p.input_dir, output_dir)
                )
            ),
            None,
        )

    if project is None:
        project = Project(
            name=project_name,
            slug=project_name.lower().replace(" ", "-")[:100],
            input_dir=str(project_dir),
            output_dir=str(output_dir),
            study_id=study_id,
        )
        db.add(project)
        db.flush()  # get project.id
    else:
        # Heal a legacy row's stored paths to canonical form so future lookups
        # (and the `_write_through_people_yaml` consumer) get an absolute,
        # CWD-independent path.
        project.input_dir = str(project_dir)
        project.output_dir = str(output_dir)
        # Heal the name of a row that was created (at serve-startup import)
        # before the pipeline wrote metadata.json — it froze at the "Untitled"
        # default and the match branch above never refreshed it. Scoped to the
        # default sentinel so this can't clobber an intentionally-set name.
        if project.name == "Untitled" and project_name != "Untitled":
            project.name = project_name
            project.slug = project_name.lower().replace(" ", "-")[:100]
    # The analysis this database holds, minted once (docs/design-notebook.md §6.3).
    # A Re-analyse starts a new database and so gets a new one; a stored reference
    # from another analysis then resolves as gone instead of as a different quote.
    if project.analysis_gen is None:
        import uuid

        project.analysis_gen = uuid.uuid4().hex
    return project, project_dir, output_dir


def import_project(db: Session, project_dir: Path) -> Project:
    """Import pipeline output into the database.

    Always re-imports to pick up pipeline re-runs (added/removed sessions).
    Stale data from deleted sessions is cleaned up; researcher state
    (starred, hidden, tags, edits, deleted badges) is preserved for quotes
    that survive the re-import.

    Args:
        db: SQLAlchemy database session.
        project_dir: Path to the project's input directory.
            Expected structure: ``project_dir/bristlenose-output/``
            with ``.bristlenose/intermediate/`` inside it.

    Returns:
        The Project row (created or existing).
    """
    project, project_dir, output_dir = _find_or_create_project(
        db, project_dir, whole_import=True,
    )
    intermediate = output_dir / ".bristlenose" / "intermediate"

    # --- Import timestamp ------------------------------------------------
    # Every entity touched during this import gets this timestamp.
    # After import, anything with an older last_imported_at is stale
    # (from a previous pipeline run with sessions that no longer exist).
    now = datetime.now(timezone.utc)

    # --- Read intermediate JSON ------------------------------------------
    # An unreadable file reads as missing, never as empty: `_missing_output`
    # then keeps the quotes already imported instead of sweeping them, and
    # their stars and tags, as removed by the re-run (R112).
    sc_path = intermediate / "screen_clusters.json"
    tg_path = intermediate / "theme_groups.json"
    sc_raw = _read_intermediate_json(sc_path)
    tg_raw = _read_intermediate_json(tg_path)
    quote_files_readable = sc_raw is not None and tg_raw is not None
    # Both or neither: one file's share of the quotes would read as the whole.
    screen_clusters_data: list[dict[str, Any]] = (sc_raw or []) if quote_files_readable else []
    theme_groups_data: list[dict[str, Any]] = (tg_raw or []) if quote_files_readable else []

    # --- Parse transcripts for session metadata --------------------------
    transcripts_dir = _find_transcripts_dir(project_dir, output_dir)
    session_meta = _parse_transcript_headers(transcripts_dir)
    _resolve_redacted_sources(session_meta, output_dir / "transcripts-raw")

    # Asked before anything below writes, while the DB still describes the
    # previous import.
    missing_output = _missing_output(
        db, project, quote_files_readable, bool(session_meta),
    )

    # --- Build sessions from all data sources ----------------------------
    # Collect all session_ids from quotes, transcripts, etc.
    session_ids: set[str] = set()
    for cluster in screen_clusters_data:
        for q in cluster.get("quotes", []):
            session_ids.add(q.get("session_id", ""))
    for theme in theme_groups_data:
        for q in theme.get("quotes", []):
            session_ids.add(q.get("session_id", ""))
    for meta_sid in session_meta:
        session_ids.add(meta_sid)
    session_ids.discard("")

    # Create sessions
    session_map: dict[str, SessionModel] = {}  # session_id → SessionModel
    for sid in sorted(session_ids):
        meta = session_meta.get(sid, {})
        num = int(sid[1:]) if len(sid) > 1 and sid[1:].isdigit() else 0
        sess = (
            db.query(SessionModel)
            .filter_by(project_id=project.id, session_id=sid)
            .first()
        )
        if sess is None:
            sess = SessionModel(
                project_id=project.id,
                session_id=sid,
                session_number=num,
                session_date=meta.get("date"),
                duration_seconds=meta.get("duration_seconds", 0.0),
                has_media=False,
                has_video=False,
                first_imported_at=now,  # never updated; drives the "New" flag
            )
            db.add(sess)
            db.flush()
        # Refreshed on every import, not only at creation: a re-run can add
        # the header to a session imported before it existed.
        if meta.get("language"):
            sess.language = meta["language"]
        # Likewise the start: it used to be set at creation only, so a re-run
        # that resolves a better start (the recording's own clock instead of
        # its file's save time) never reached a project already imported.
        if meta.get("date") is not None:
            sess.session_date = meta["date"]
        session_map[sid] = sess

    # --- Import source files ---------------------------------------------
    _import_source_files(db, session_map, session_meta, project_dir, output_dir)

    # --- Scan for video thumbnails ---------------------------------------
    _import_thumbnails(session_map, output_dir)

    # --- Import transcript segments --------------------------------------
    _import_transcript_segments(db, session_map, transcripts_dir)
    db.flush()  # ensure segments have IDs before word enrichment
    _enrich_words_from_intermediate(db, session_map, output_dir)

    # --- Import persons + session_speakers from transcript segments ------
    _import_speakers(db, session_map, transcripts_dir, output_dir)
    # The researcher's splits, joins and moved paragraphs, made again on the
    # rebuilt paragraphs — after the speakers, since a move checks its target
    # against this import's slots.
    _replay_layout_edits(db, session_map)

    # --- Import quotes, clusters, themes ---------------------------------
    # Rank every incoming quote first, sections and themes together, so a
    # same-start pair gets its two ordinals whichever lens each half landed in.
    with _reword_tally():
        _assign_ordinals(
            db, project,
            (q for group in (*screen_clusters_data, *theme_groups_data)
             for q in group.get("quotes", [])),
        )
        _import_quotes_from_clusters(db, project, session_map, screen_clusters_data, now)
        _import_quotes_from_themes(db, project, session_map, theme_groups_data, now)

    # --- Auto-import sentiment framework + auto-tag from pipeline ---------
    _auto_import_sentiment_framework(db, project)
    _auto_tag_from_sentiment_field(db, project)

    # --- Import topic boundaries (if available) --------------------------
    tb_path = intermediate / "topic_boundaries.json"
    if tb_path.exists():
        _import_topic_boundaries(db, session_map, tb_path)

    # --- Clean up stale data from previous pipeline runs -----------------
    # Only when the output is whole. Cleanup reads absence as "the re-run
    # removed it", so an output missing files it used to have would delete
    # every quote, its hidden flag and tags, and — with the transcripts gone
    # too — starred and edited quotes and whole sessions. Present-but-empty
    # files are the pipeline's real answer and are honoured.
    if missing_output:
        logger.warning(
            "Pipeline output is missing %s; keeping the existing quotes and "
            "sessions instead of treating them as removed.",
            missing_output,
        )
    else:
        _cleanup_stale_data(db, project, session_ids, now)
    # A removed session can take a moderator's first appearance with it.
    from bristlenose.server.speaker_slots import renumber

    renumber(db, project.id)

    # --- Record whether this output was redacted -------------------------
    # Re-read every import, not written once: the researcher can turn
    # redaction on or off between runs and the row must follow. The signal is
    # `transcripts-cooked/` presence, which is only trustworthy because a run
    # that does NOT redact now clears it (`pipeline._discard_stale_redaction`,
    # 13 Sep 2026) — before that it outlived the setting.
    #
    # Deliberately NOT `_find_transcripts_dir(...)  == cooked`: that helper
    # falls back through four candidates, so it would answer "cooked" for
    # reasons other than redaction having run. Ask the one question directly.
    project.pii_redacted = (output_dir / "transcripts-cooked").is_dir()

    # --- Mark project as imported ----------------------------------------
    project.imported_at = now
    db.commit()
    # Flush the WAL so out-of-process `immutable=1` readers (the desktop
    # sidebar's session-count read) see the just-imported rows immediately.
    _checkpoint_wal(db)

    logger.info(
        "Imported project id=%d: %d sessions, %d quotes, %d clusters, %d themes.",
        project.id,
        len(session_map),
        db.query(Quote).filter_by(project_id=project.id).count(),
        db.query(ScreenCluster).filter_by(project_id=project.id).count(),
        db.query(ThemeGroup).filter_by(project_id=project.id).count(),
    )
    return project


def import_readable_sessions(
    db: Session, project_dir: Path, session_ids: set[str],
    *, run_stamp: datetime | None = None, redacted: bool | None = None,
) -> tuple[Project, set[str]]:
    """Import the sessions a run in progress has made readable. Never deletes.

    Progressive lenses, Phase 1 (docs/design-progressive-lenses.md §4 step 10).
    ``import_project`` rebuilds the session list from what is on disk and
    cleans up whatever it does not find, so called mid-run it would treat every
    session not yet transcribed as removed. This one only adds: a session
    already in the database is left exactly as it is, so whatever the
    researcher has done to session 1 — a rename, a role recode, a paragraph
    split — is untouched while session 2 arrives. The whole-project import
    still runs on ``run_completed`` and settles everything.

    One exception, for redaction: when the redacted copy is what is on disk, a
    session already in the database has its paragraphs re-read from it (and its
    edits re-made). Its rows may have come from the unredacted transcript — an
    earlier run with redaction off, or a serve started before stage 7 — and the
    run is about to call it readable.

    ``redacted`` is the run's own answer, from its manifest: True reads
    ``transcripts-cooked/``, False ``transcripts-raw/`` — a redacted copy left
    by an earlier run is not this run's, and its sessions would be the old text
    while the new ones were missing. None falls back to the whole import's
    choice, redacted copy first.

    Returns the project row and the sessions this call added or re-read.
    """
    project, project_dir, output_dir = _find_or_create_project(db, project_dir)
    # The folder the whole-project import reads, redacted copy first. The
    # pipeline never records a session readable before it is redacted; this is
    # the second lock on the same door.
    if redacted is None:
        transcripts_dir = _find_transcripts_dir(project_dir, output_dir)
    else:
        transcripts_dir = output_dir / ("transcripts-cooked" if redacted else "transcripts-raw")
    meta_all = _parse_transcript_headers(transcripts_dir)
    _resolve_redacted_sources(meta_all, output_dir / "transcripts-raw")
    present = {
        sid for (sid,) in db.query(SessionModel.session_id).filter_by(project_id=project.id)
    }
    # One stamp for every session a run delivers: `first_imported_at` drives
    # the "New" flag (`_new_session_ids`), and sessions of one first analysis
    # imported a minute apart are not new relative to each other.
    now = run_stamp or datetime.now(timezone.utc)
    reread: set[str] = set()
    if transcripts_dir.name == "transcripts-cooked":
        for sess in db.query(SessionModel).filter(
            SessionModel.project_id == project.id,
            SessionModel.session_id.in_(sorted(session_ids & present)),
        ):
            if (transcripts_dir / f"{sess.session_id}.txt").is_file():
                rebuild_session_paragraphs(db, project, sess)
                reread.add(sess.session_id)
        if reread:
            db.commit()
            logger.info(
                "Re-read %d session(s) from the redacted transcripts during the run: %s",
                len(reread), ", ".join(sorted(reread)),
            )
    session_map: dict[str, SessionModel] = {}
    for sid in sorted(session_ids - present):
        meta = meta_all.get(sid)
        if meta is None:
            continue  # recorded readable, file not there (moved aside): next time
        num = int(sid[1:]) if len(sid) > 1 and sid[1:].isdigit() else 0
        sess = SessionModel(
            project_id=project.id,
            session_id=sid,
            session_number=num,
            session_date=meta.get("date"),
            duration_seconds=meta.get("duration_seconds", 0.0),
            has_media=False,
            has_video=False,
            first_imported_at=now,
        )
        if meta.get("language"):
            sess.language = meta["language"]
        db.add(sess)
        session_map[sid] = sess
    if not session_map:
        db.commit()
        return project, reread
    db.flush()
    meta = {sid: meta_all[sid] for sid in session_map}
    _import_source_files(db, session_map, meta, project_dir, output_dir)
    _import_thumbnails(session_map, output_dir)
    _import_transcript_segments(db, session_map, transcripts_dir)
    db.flush()
    _enrich_words_from_intermediate(db, session_map, output_dir)
    _import_speakers(db, session_map, transcripts_dir, output_dir)
    from bristlenose.server.speaker_slots import renumber

    renumber(db, project.id)
    db.commit()
    _checkpoint_wal(db)
    logger.info(
        "Imported %d readable session(s) into project id=%d during the run: %s",
        len(session_map), project.id, ", ".join(sorted(session_map)),
    )
    return project, set(session_map) | reread


def one_generation(db: Session, project_id: int) -> None:
    """Make every session of a project one generation: none is New.

    After a first analysis's whole import. Its sessions arrived during the run
    under the run's stamp (``import_readable_sessions``), but a run resumed
    mid-way stamps again, and a session that would not import during the run
    is created by the whole import under its own ``now``.
    """
    stamp = db.query(func.min(SessionModel.first_imported_at)).filter(
        SessionModel.project_id == project_id,
    ).scalar()
    if stamp is None:
        return
    db.query(SessionModel).filter_by(project_id=project_id).update(
        {"first_imported_at": stamp}, synchronize_session=False,
    )
    db.commit()


def import_session_quotes(
    db: Session, project_dir: Path, session_ids: set[str],
) -> tuple[Project, dict[str, int]]:
    """Import the quotes a run in progress has extracted for these sessions.

    Progressive lenses, Phase 2. Reads the sessions' quotes from
    ``extracted_quotes.json`` (the pipeline rewrites it as each session
    finishes) through ``_get_or_create_quote``, so a quote keeps its stable key
    and whatever the researcher does to it before sections and themes exist
    survives the whole-project import at ``run_completed``. Never deletes, and
    imports quotes only for sessions already in the database.

    Returns the project row and, per session, how many quotes it now holds.
    """
    project, _project_dir, output_dir = _find_or_create_project(db, project_dir)
    path = output_dir / ".bristlenose" / "intermediate" / "extracted_quotes.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    present = {
        sid for (sid,) in db.query(SessionModel.session_id).filter_by(project_id=project.id)
    }
    wanted = session_ids & present
    now = datetime.now(timezone.utc)
    counts: dict[str, int] = dict.fromkeys(wanted, 0)
    quotes = [q for q in (data if isinstance(data, list) else [])
              if isinstance(q, dict) and q.get("session_id", "") in wanted]
    with _reword_tally():
        _assign_ordinals(db, project, quotes)
        for quote in quotes:
            _get_or_create_quote(db, project, quote, now)
            counts[quote["session_id"]] += 1
    if any(counts.values()):
        _auto_import_sentiment_framework(db, project)
        _auto_tag_from_sentiment_field(db, project)
    db.commit()
    _checkpoint_wal(db)
    return project, counts


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _parse_transcript_headers(
    transcripts_dir: Path,
) -> dict[str, dict[str, Any]]:
    """Parse transcript file headers for session metadata.

    Returns a dict keyed by session_id with keys:
        date (datetime | None), duration_seconds (float), source (str),
        language (str | None).
    """
    result: dict[str, dict[str, Any]] = {}
    if not transcripts_dir.is_dir():
        return result

    for txt_file in sorted(transcripts_dir.glob("*.txt")):
        if is_os_metadata(txt_file):
            continue
        # Session ID from filename: "s1.txt" → "s1"
        sid = txt_file.stem
        header = _read_transcript(txt_file)[:500]  # only need header

        date_match = _HEADER_DATE_RE.search(header)
        dur_match = _HEADER_DURATION_RE.search(header)
        source_match = _HEADER_SOURCE_RE.search(header)
        lang_match = _HEADER_LANGUAGE_RE.search(header)

        result[sid] = {
            "date": _parse_date(date_match.group(1)) if date_match else None,
            "duration_seconds": (
                _parse_duration_to_seconds(dur_match.group(1)) if dur_match else 0.0
            ),
            "source": source_match.group(1).strip() if source_match else "",
            "language": lang_match.group(1).lower() if lang_match else None,
        }

    return result


def _resolve_redacted_sources(
    session_meta: dict[str, dict[str, Any]],
    raw_dir: Path,
) -> None:
    """Replace a redacted ``Source`` with the raw transcript's real one.

    A cooked transcript's header says ``# Source: [REDACTED]`` — the
    recording's filename is a meeting title, and meeting titles name people
    (``utils.markdown.REDACTED_SOURCE``). The importer still has to find the
    media file for playback, and ``transcripts-raw/`` keeps the real value
    (redaction protects the onward artefact, not the disk — D4). A session
    with no raw sibling keeps the marker cleared to ``""``, which
    ``_import_source_files`` already treats as "no source file".

    Mutates ``session_meta`` in place.
    """
    if not any(meta.get("source") == REDACTED_SOURCE for meta in session_meta.values()):
        return
    raw_meta = _parse_transcript_headers(raw_dir)
    for sid, meta in session_meta.items():
        if meta.get("source") != REDACTED_SOURCE:
            continue
        meta["source"] = raw_meta.get(sid, {}).get("source", "")


def _import_source_files(
    db: Session,
    session_map: dict[str, SessionModel],
    session_meta: dict[str, dict[str, Any]],
    project_dir: Path,
    output_dir: Path | None = None,
) -> None:
    """Import source file records from transcript metadata.

    Re-verified on every import, not written once: ``verified_at`` is the
    last time the file was seen on disk (``None`` when it is not there now),
    the path follows the file when the project has moved (``source_name`` is
    relative to the interview folder), and a session that was transcript-only
    gains a row — and ``has_media`` — when a recording turns up and the next
    run names it as the source. Until 12 Oct 2026 the first row was the only
    row: ``has_media`` stayed false for good, and a moved project's rows kept
    pointing at the old location.

    Every run rewrites the transcript header with the recording's current
    place, so a recording renamed or filed into a folder arrives here under its
    new name, and its old row — whose file is no longer where it was — is that
    row, healed rather than left beside a new one
    (docs/design-project-identity.md §7).

    A recording re-exported in place (new bytes, same name) is a new session
    (§5), and the old session's transcript still names the file: the old
    session must not play the new bytes, or every quote's timecode lands in
    the wrong edit. So a recording whose bytes are known and are not the ones
    the session was made from is not this session's media (Fable review,
    15 Oct 2026).
    """
    recorded = _recorded_fingerprints(output_dir)
    for sid, meta in session_meta.items():
        sess = session_map.get(sid)
        if not sess:
            continue
        source_name = meta.get("source", "")
        if not source_name:
            continue

        # Try to find the actual file.  New transcripts store a relative path
        # including subdirectory (e.g. "interviews/show and tell 40.mov"),
        # so project_dir / source_name resolves directly.  Old transcripts
        # stored only the filename — the subdirectory scan fallback handles
        # those.
        source_path = project_dir / source_name
        if not source_path.exists():
            for subdir in project_dir.iterdir():
                if is_os_metadata(subdir):
                    continue
                if subdir.is_dir() and (subdir / source_name).exists():
                    source_path = subdir / source_name
                    break
        file_type = _guess_file_type(source_name)

        if file_type in ("video", "audio") and _not_this_sessions_recording(
                sid, Path(source_name).as_posix(), source_path, recorded):
            logger.warning(
                "%s: %s holds different bytes from the recording this session was "
                "made from (re-exported?); it is not played as this session's media",
                sid, source_path.name,
            )
            for row in db.query(SourceFile).filter_by(session_id=sess.id).all():
                if Path(row.path).name == source_path.name:
                    db.delete(row)
            sess.has_media = False
            sess.has_video = False
            continue

        # Update session media flags
        if file_type in ("video", "audio"):
            sess.has_media = True
            if file_type == "video":
                sess.has_video = True

        present = source_path.exists()
        rows = db.query(SourceFile).filter_by(session_id=sess.id).all()
        sf = next((f for f in rows if Path(f.path).name == source_path.name), None)
        if sf is None and present:
            # The same recording under a new name or folder: the row whose file
            # is no longer where it was is this one. Its path is a hint, healed.
            sf = next(
                (f for f in rows if f.file_type == file_type and not Path(f.path).exists()),
                None,
            )
        if sf is None:
            sf = SourceFile(session_id=sess.id, file_type=file_type, path=str(source_path))
            db.add(sf)
        sf.path = str(source_path)
        sf.size_bytes = source_path.stat().st_size if present else 0
        sf.verified_at = datetime.now(timezone.utc) if present else None


@dataclass(frozen=True)
class _Recorded:
    """What the session registry knows about recordings' bytes."""

    owner: dict[str, str]  # fingerprint → the session it is
    at_place: dict[str, tuple[str, str]]  # sid → (fingerprint, place it was taken at)


def _recorded_fingerprints(output_dir: Path | None) -> _Recorded:
    """The registry's content keys: which session each fingerprint is, and
    where each session's fingerprint was taken (relative to the interview
    folder)."""
    empty = _Recorded({}, {})
    if output_dir is None:
        return empty
    from bristlenose.session_registry import FP_PREFIX, SessionRegistry

    try:
        registry = SessionRegistry.load(output_dir)
    except (OSError, ValueError):
        return empty
    owner: dict[str, str] = {}
    at_place: dict[str, tuple[str, str]] = {}
    for key, sid in registry.sessions.items():
        if key.startswith(FP_PREFIX):
            owner[key[len(FP_PREFIX):]] = sid
            if key in registry.hints:
                at_place[sid] = (key[len(FP_PREFIX):], registry.hints[key])
    return _Recorded(owner, at_place)


def _not_this_sessions_recording(
    sid: str, place: str, path: Path, recorded: _Recorded,
) -> bool:
    """True when the file's bytes are known and are not this session's: they
    are another session's recording (a re-export the registry has since keyed
    as its own session), or they differ from what this session recorded at
    this same place (a re-export not yet re-run). A session with a video and
    an audio file names one and was fingerprinted by the other: neither rule
    fires for that (Fable reviews, 15 Oct 2026)."""
    if not recorded.owner:
        return False
    current = _current_fingerprint(path)
    if current is None:
        return False
    other = recorded.owner.get(current)
    # Only for a session keyed by its own bytes: an unkeyed duplicate of
    # another session's recording legitimately holds that session's bytes.
    if other is not None and other != sid and sid in recorded.owner.values():
        return True
    mine = recorded.at_place.get(sid)
    return mine is not None and mine[1] == place and mine[0] != current


_FINGERPRINT_CACHE: dict[tuple[str, int, int], str] = {}


def _current_fingerprint(path: Path) -> str | None:
    """The file's fingerprint, or ``None`` for a placeholder or an unreadable
    file (given the benefit of the doubt). Cached by size and modification
    time so a recording is read once, not at every import; a placeholder is
    not cached, so it is asked again once it downloads."""
    from bristlenose.utils.fingerprint import content_fingerprint

    try:
        st = path.stat()
    except OSError:
        return None
    key = (str(path), st.st_size, st.st_mtime_ns)
    current = _FINGERPRINT_CACHE.get(key)
    if current is None:
        current = content_fingerprint(path)
        if current is not None:
            _FINGERPRINT_CACHE[key] = current
    return current


def _import_thumbnails(
    session_map: dict[str, SessionModel],
    output_dir: Path,
) -> None:
    """Set thumbnail_path on sessions that have a generated thumbnail on disk."""
    thumbnails_dir = output_dir / "assets" / "thumbnails"
    if not thumbnails_dir.is_dir():
        return
    for sid, sess in session_map.items():
        thumb_path = thumbnails_dir / f"{sid}.jpg"
        if thumb_path.exists():
            sess.thumbnail_path = f"assets/thumbnails/{sid}.jpg"


def _guess_file_type(filename: str) -> str:
    """Guess file type from filename extension."""
    ext = Path(filename).suffix.lower()
    video_exts = {".mp4", ".mov", ".avi", ".mkv", ".webm"}
    audio_exts = {".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac"}
    if ext in video_exts:
        return "video"
    if ext in audio_exts:
        return "audio"
    if ext == ".srt":
        return "subtitle_srt"
    if ext == ".vtt":
        return "subtitle_vtt"
    if ext == ".docx":
        return "docx"
    return "other"


def _replay_layout_edits(db: Session, session_map: dict[str, SessionModel]) -> None:
    """Re-make each session's paragraph splits and joins (stage 1 of transcript
    editing) on the paragraphs just rebuilt from the pipeline's transcript."""
    from bristlenose.server import transcript_layout

    db.flush()
    for sess in session_map.values():
        transcript_layout.replay(db, sess)


def turn_starts(project: Project, session_id: str, code: str) -> list[float]:
    """When a speaker's paragraphs start, in whole seconds, as the pipeline's
    transcript file writes them — the evidence a role pin carries (§J7 R3).
    From the file, not the DB: the DB also holds the researcher's splits."""
    transcripts_dir = _find_transcripts_dir(Path(project.input_dir), Path(project.output_dir))
    path = transcripts_dir / f"{session_id}.txt"
    if not path.is_file():
        return []
    return [
        _parse_timecode_to_seconds(tc)
        for tc, tag, _ in _SEGMENT_RE.findall(_read_transcript(path))
        if tag == code
    ]


def rebuild_session_paragraphs(db: Session, project: Project, sess: SessionModel) -> None:
    """Rebuild one session's paragraphs from the pipeline's transcript and
    re-make the edits still recorded — how an undone split or join goes away."""
    project_dir, output_dir = Path(project.input_dir), Path(project.output_dir)
    one = {sess.session_id: sess}
    _import_transcript_segments(db, one, _find_transcripts_dir(project_dir, output_dir))
    db.flush()
    _enrich_words_from_intermediate(db, one, output_dir)
    _replay_layout_edits(db, one)


def _import_transcript_segments(
    db: Session,
    session_map: dict[str, SessionModel],
    transcripts_dir: Path,
) -> None:
    """Import transcript segments from raw transcript files."""
    if not transcripts_dir.is_dir():
        return

    for txt_file in sorted(transcripts_dir.glob("*.txt")):
        if is_os_metadata(txt_file):
            continue
        sid = txt_file.stem
        sess = session_map.get(sid)
        if not sess:
            continue

        # The file on disk always wins over the rows in the DB.
        #
        # This used to replace only when the source was `transcripts-cooked/`,
        # and skip otherwise — "a raw re-import over raw is idempotent and the
        # skip is only a shortcut". True of raw-over-raw. False of
        # raw-over-COOKED, which the one-directional test could not tell apart,
        # because nothing on the row records which vintage produced it.
        #
        # So the 12 Sep fix closed one direction and left its mirror open
        # (found 13 Sep 2026, independently, by a second session). Turning
        # redaction OFF and re-analysing: stage 7 clears `transcripts-cooked/`
        # so the importer correctly reads raw — and then hit `continue` and
        # kept the REDACTED rows for ever. The researcher asked for their
        # participants' words back, the quotes came back (they re-import from
        # `extracted_quotes.json`, which stage 9 had regenerated because
        # `pii_enabled` sits in the topic stage's input hashes) and the
        # transcript pages did not. One project, two vintages: quotes carrying
        # real names beside transcript pages reading `[NAME]`.
        #
        # Replacing unconditionally is the honest form. It costs a re-parse and
        # a reinsert per import, which the skip used to save; correctness in
        # both directions is worth more than that, and no cheaper test exists
        # while the row carries no provenance.
        #
        # Delete-and-reinsert rather than update-in-place: nothing holds a
        # segment's id (no FK points at this table; `quotes` join on
        # `(session_id, segment_index)`, which the insert below regenerates
        # identically because cooked is a one-for-one copy of raw), and a
        # reinserted row arrives with `words_json = None` — which is required
        # for a redacted row, and refilled for a raw one by
        # `_enrich_words_from_intermediate`, which runs immediately after this.
        existing_count = (
            db.query(TranscriptSegment).filter_by(session_id=sess.id).count()
        )
        if existing_count > 0:
            db.query(TranscriptSegment).filter_by(session_id=sess.id).delete(
                synchronize_session=False
            )
            logger.info(
                "Replacing %d transcript segment(s) for %s from %s/",
                existing_count, sid, transcripts_dir.name,
            )

        content = _read_transcript(txt_file)
        segments = _SEGMENT_RE.findall(content)
        labels = _session_speaker_labels(transcripts_dir.parent, sid)
        # The last segment has no successor to end at. `# Duration:` is written
        # from that segment's own end (s06: `merged[-1].end_time`), so it is
        # the right end, floored to the second. A flat "+10 s" cut the playback
        # glow 28 s early on an interview whose final answer ran to the end.
        dur_match = _HEADER_DURATION_RE.search(content[:500])
        duration = _parse_duration_to_seconds(dur_match.group(1)) if dur_match else 0.0

        for i, (timecode, speaker_code, text) in enumerate(segments):
            start = _parse_timecode_to_seconds(timecode)
            if i + 1 < len(segments):
                end = _parse_timecode_to_seconds(segments[i + 1][0])
            elif duration > start:
                end = duration
            else:
                end = start + 10.0  # no usable header: a rough estimate

            words = _without_speaker_label(text.strip(), labels)
            # The pipeline's inaudible token is a gap: stored as the flag, never
            # as words. Behind a label we could not name, any one leading
            # parenthetical is taken as that label; with the session's labels
            # known, only the token itself counts, so "(laughs) [inaudible]"
            # stays as written.
            inaudible = words == INAUDIBLE_TOKEN or (
                not labels and _SPEAKER_PREFIX_RE.sub("", words) == INAUDIBLE_TOKEN
            )
            seg = TranscriptSegment(
                session_id=sess.id,
                speaker_code=speaker_code,
                start_time=start,
                end_time=end,
                text="" if inaudible else words,
                source="transcript",
                segment_index=i,
                inaudible=inaudible,
            )
            db.add(seg)


_SPEAKER_PREFIX_RE = re.compile(r"^\([^)]*\)\s*")

#: Scripts written without spaces (kana, Bopomofo, Han, CJK and full-width
#: punctuation) — the same class as ``clip_subtitles._CJK_CHAR``.
_CJK_CHAR = re.compile(
    "[\u2e80-\u2fdf\u3000-\u303f\u3040-\u30ff\u3100-\u312f\u3190-\u31ff"
    "\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\ufe30-\ufe4f\uff01-\uff0f"
    "\uff1a-\uff20\uff3b-\uff40\uff5b-\uff9f\U00020000-\U0003134f]"
)


def _words_read_as(words: list[dict[str, object]], text: str) -> bool:
    """True when ``words`` spell out ``text``, allowing Whisper's own noise.

    Whisper's word-level text and its segment text disagree by a word or two
    on long segments (a repeated "it's", a dropped "you know"), so exact
    equality would throw away good timings. 0.9 on the token sequence keeps
    those and refuses any pairing with a different paragraph. A leading
    bracket is set aside — a label the importer did not know, or a
    "(laughs)" — since the words never carry one.

    Japanese and Chinese have no spaces, so a word boundary in Whisper's
    words is not one in the text: ``ありがとう`` + ``ございます。`` is two
    ``\\w+`` runs against one. When either side holds CJK the comparison is
    on characters instead, with whitespace and punctuation dropped.
    """
    said_text = " ".join(str(w["text"]) for w in words).lower()
    shown_text = _SPEAKER_PREFIX_RE.sub("", text).lower()
    if _CJK_CHAR.search(said_text) or _CJK_CHAR.search(shown_text):
        said = re.findall(r"\w", said_text)
        shown = re.findall(r"\w", shown_text)
    else:
        said = re.findall(r"\w+", said_text)
        shown = re.findall(r"\w+", shown_text)
    if said == shown:
        return True
    if not said or not shown:
        return False
    return difflib.SequenceMatcher(None, said, shown, autojunk=False).ratio() >= 0.9


def _read_session_segments(path: Path) -> dict[str, list[dict[str, Any]]] | None:
    """``session_segments.json`` as ``{session_id: [{start_time, words}, …]}`` with every
    word carrying ``text``, ``start_time`` and ``end_time`` — or None, said once at WARNING,
    when the file is unreadable or not that shape (decision #107).

    The same guard as the pipeline's ``_load_cached_json(..., expect=dict)``: valid JSON of
    another type, or the right type holding the wrong values, is a damaged cache. The
    import goes on without word timings; the transcript itself comes from the ``.txt``.
    """
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError(f"expected an object, found {type(data).__name__}")
        clean: dict[str, list[dict[str, Any]]] = {}
        for sid, segs in data.items():
            if not isinstance(segs, list):
                raise ValueError(f"session {sid!r}: expected a list of segments")
            kept: list[dict[str, Any]] = []
            for seg in segs:
                if not isinstance(seg, dict):
                    raise ValueError(f"session {sid!r}: a segment is not an object")
                words = seg.get("words") or []
                if not isinstance(words, list):
                    raise ValueError(f"session {sid!r}: words are not a list")
                for w in words:
                    if not isinstance(w, dict) or not all(k in w for k in ("text", "start_time", "end_time")):
                        raise ValueError(f"session {sid!r}: a word lacks text or its times")
                kept.append({"start_time": float(seg.get("start_time", 0.0)), "words": words})
            clean[sid] = kept
        return clean
    except (OSError, ValueError, TypeError) as exc:
        logger.warning("session_segments.json is damaged (%s): importing without word timings", exc)
        return None


def _enrich_words_from_intermediate(
    db: Session,
    session_map: dict[str, SessionModel],
    output_dir: Path,
) -> None:
    """Populate ``words_json`` on transcript segments from intermediate JSON.

    The pipeline's ``session_segments.json`` contains Whisper word-level
    timestamps (``Word`` objects with text, start_time, end_time).  The
    ``.txt`` importer doesn't capture these — this function reads the
    intermediate JSON and backfills ``words_json``.

    **Matched by time, then verified by text — never by position.**
    ``session_segments.json`` is written *before* stage 6 merges consecutive
    same-speaker segments, so it holds Whisper's raw segments (263 for an
    18-minute interview) while the ``.txt`` holds the merged ones (37). Every
    raw segment carries ``segment_index = -1``; until 27 Sep 2026 that fell
    back to list position, so merged segment 36 (at 17:32) received raw
    segment 36's words (at 2:30). The transcript page renders word spans *in
    place of* the paragraph text, so the researcher saw the first two and a
    half minutes of speech spread across eighteen minutes of timecodes, and
    most of the interview was simply absent. Each raw segment now goes to the
    DB segment whose start is the latest at or before its own (the ``.txt``
    timecode is the floor of the merged segment's first raw start), and a
    segment keeps its words only if they read as that segment's text — so a
    stale or mismatched intermediate costs karaoke, never the transcript.

    Compact JSON format: ``[{"t":"word","s":0.5,"e":0.8},...]``

    **Refuses to run on a redacted project.**  Stage 7 clears ``words`` on every
    segment it redacts (``s07_pii_removal.py`` — ``model_copy()`` is shallow, so
    that clearing is deliberate and load-bearing).  But
    ``session_segments.json`` is written by stages 3-5, *before* redaction, and
    still holds the original word text.  Backfilling from it put the exact
    participant names redaction had just removed back into the serve DB, from
    where ``/transcripts/{session_id}`` served them into the HTML export — the
    rendered text read ``My name is [NAME].`` while View Source read
    ``"words":[{"t":"Jane",...}]``.  Dropping the timings is the right trade:
    karaoke highlighting is worth less than the anonymisation boundary.
    """
    if (output_dir / "transcripts-cooked").is_dir():
        # Skipping is not enough on its own. `_import_transcript_segments`
        # returns early for any session that already has segments, so a project
        # imported *before* this guard existed keeps its words_json rows for
        # ever — and the live /transcripts route and a non-anonymised export go
        # on serving pre-redaction word text. Clear them here, where we have
        # both the redaction signal and the session ids.
        session_ids = [sess.id for sess in session_map.values()]
        if session_ids:
            cleared = (
                db.query(TranscriptSegment)
                .filter(
                    TranscriptSegment.session_id.in_(session_ids),
                    TranscriptSegment.words_json.isnot(None),
                )
                .update({"words_json": None}, synchronize_session=False)
            )
            if cleared:
                db.commit()
                logger.warning(
                    "Cleared word timings on %d segment(s) of a PII-redacted "
                    "project — they predate the redaction guard and carried "
                    "un-redacted participant text.",
                    cleared,
                )
        logger.info(
            "Skipping word-timing backfill: project is PII-redacted "
            "(transcripts-cooked/ present); pre-redaction word text must not "
            "reach the database."
        )
        return

    ss_path = output_dir / ".bristlenose" / "intermediate" / "session_segments.json"
    if not ss_path.exists():
        return

    raw = _read_session_segments(ss_path)
    if raw is None:
        return

    for sid, pipeline_segs in raw.items():
        sess = session_map.get(sid)
        if not sess:
            continue

        raw_segs = sorted((p for p in pipeline_segs if p["words"]), key=lambda p: p["start_time"])
        if not raw_segs:
            continue

        db_segs = (
            db.query(TranscriptSegment)
            .filter_by(session_id=sess.id)
            .order_by(TranscriptSegment.start_time, TranscriptSegment.segment_index)
            .all()
        )
        if not db_segs:
            continue

        starts = [s.start_time for s in db_segs]
        buckets: list[list[dict[str, object]]] = [[] for _ in db_segs]
        for pseg in raw_segs:
            k = bisect.bisect_right(starts, float(pseg.get("start_time", 0.0))) - 1
            if k < 0:
                continue
            buckets[k].extend(w for w in pseg["words"] if w.get("text"))

        for db_seg, words in zip(db_segs, buckets, strict=True):
            if db_seg.inaudible or not words or not _words_read_as(words, db_seg.text):
                continue
            compact = [
                {"t": w["text"], "s": w["start_time"], "e": w["end_time"]}
                for w in words
            ]
            db_seg.words_json = json.dumps(compact, separators=(",", ":"))

    db.flush()


def _load_people_for_import(output_dir: Path) -> dict[str, dict[str, str]] | None:
    """Load ``people.yaml`` and return a flat mapping for the importer.

    Returns ``{speaker_code: {full_name, short_name, role, persona, notes}}``
    or ``None`` if no file exists.
    """
    people_path = output_dir / "people.yaml"
    if not people_path.exists():
        return None
    try:
        import yaml

        raw = yaml.safe_load(people_path.read_text(encoding="utf-8"))
        if not raw or "participants" not in raw:
            return None
        result: dict[str, dict[str, str]] = {}
        for pid, entry in raw["participants"].items():
            ed = entry.get("editable", {})
            result[pid] = {
                "full_name": ed.get("full_name", ""),
                "short_name": ed.get("short_name", ""),
                "role": ed.get("role", ""),
                "persona": ed.get("persona", ""),
                "notes": ed.get("notes", ""),
            }
        return result
    except Exception:
        logger.warning("Could not load people.yaml for import", exc_info=True)
        return None


def _import_speakers(
    db: Session,
    session_map: dict[str, SessionModel],
    transcripts_dir: Path,
    output_dir: Path,
) -> None:
    """Import each session's speaker slots and the identities they point at.

    Route C, Phase 1 (``docs/design-people.md`` §H H9; ``speaker_slots``). A
    slot is one speaker code in one session's transcript. A participant slot
    points at the participant (one ``Person`` per participant code, named from
    ``people.yaml`` — empty fields only, so browser edits win). A moderator or
    observer slot points at an identity the pipeline's evidence proposes
    (``session-speakers.json``): one identity per distinct name within the
    study, whether a platform labelled it or the model heard it — or at nobody,
    rendered ``m?``, when nothing named it.

    A re-run never touches a confirmed slot, and re-proposes a proposed one
    from this run's evidence (the same evidence finds the same identity). A project
    whose output predates the evidence file keeps whatever its slots hold, and
    its new slots arrive unidentified (owner, 3 Oct 2026: existing projects are
    re-run, not migrated). Each slot takes its session's stats from the same
    file. Identity codes are recomputed at the end.
    """
    if not transcripts_dir.is_dir():
        return

    from bristlenose.people import load_session_speaker_stats, load_session_speakers
    from bristlenose.server import speaker_slots

    people = _load_people_for_import(output_dir) or {}
    evidence = load_session_speakers(output_dir)
    stats = load_session_speaker_stats(output_dir)

    project_id = next(iter(session_map.values())).project_id if session_map else None
    # The identities this project already has, by (role prefix, full name):
    # a proposal joins one of these before it mints.
    known: dict[tuple[str, str], Person] = {}
    if project_id is not None:
        for slot in speaker_slots.project_slots(db, project_id):
            if slot.person is not None and speaker_slots.is_team(slot.row):
                known.setdefault((speaker_slots.kind_prefix(slot.row), slot.person.full_name),
                                 slot.person)
    left: set[int | None] = set()

    for txt_file in sorted(transcripts_dir.glob("*.txt")):
        if is_os_metadata(txt_file):
            continue
        sid = txt_file.stem
        sess = session_map.get(sid)
        if not sess:
            continue

        existing = {
            sp.speaker_code: sp
            for sp in db.query(SessionSpeaker).filter_by(session_id=sess.id).all()
        }
        content = _read_transcript(txt_file)
        codes: list[str] = []
        for _, code, _ in _SEGMENT_RE.findall(content):
            if code not in codes:
                codes.append(code)

        for code in codes:
            sp = existing.get(code)
            if sp is None:
                sp = SessionSpeaker(
                    session_id=sess.id,
                    person_id=None,
                    speaker_code=code,
                    speaker_role=_role_for_code(code),
                )
                db.add(sp)
            _apply_stats(sp, stats.get(sid, {}).get(code))

            if not speaker_slots.is_team_code(code):
                # A participant's tag a person recoded as moderator or observer
                # (§J7 R2) is theirs: people.yaml's participant name must not be
                # written onto whoever they picked.
                if not speaker_slots.is_recoded_out(sp):
                    _import_participant(db, sp, people.get(code))
                continue
            if not speaker_slots.is_team(sp):
                # The mirror: a moderator's or observer's tag that now holds the
                # participant (a swap, or a recode into participant). The run's
                # name for this tag is the moderator's, and must not be written
                # onto the participant.
                continue
            # A person's yes, or their "not this person", outlives every re-run.
            if sp.state in (speaker_slots.CONFIRMED, speaker_slots.CLEARED) or evidence is None:
                continue
            entry = evidence.get(sid, {}).get(code) or {}
            name = (entry.get("full_name") or "").strip()
            kind = entry.get("evidence") or "label"
            if not name:
                left.add(speaker_slots.point(sp, None, state=None, evidence=None))
                continue
            key = (code[:1], name)
            person = known.get(key)
            if person is None:
                person = Person(
                    full_name=name,
                    short_name=entry.get("short_name", ""),
                    role_title=entry.get("role", ""),
                    origin=kind,
                )
                db.add(person)
                db.flush()
                known[key] = person
            elif not person.role_title and entry.get("role"):
                person.role_title = entry["role"]
            left.add(speaker_slots.point(sp, person, state=speaker_slots.PROPOSED, evidence=kind))

        # A moderator or observer this run no longer hears keeps no slot: left
        # in place it is a ghost, still named and still "Moderated by", beside
        # whoever the run did hear (design-people.md §J7). A slot a person
        # confirmed stays — their yes is not the pipeline's to take back.
        # Participants are not reconciled here: their codes are global and
        # their stale-session cleanup owns them.
        for code, sp in existing.items():
            if code in codes or not speaker_slots.is_team_code(code):
                continue
            if sp.state == speaker_slots.CONFIRMED:
                continue
            left.add(sp.person_id)
            db.delete(sp)

    _carry_pinned_picks(db, session_map, output_dir, left)
    speaker_slots.release(db, left)
    if project_id is not None:
        speaker_slots.renumber(db, project_id)


def _carry_pinned_picks(
    db: Session,
    session_map: dict[str, SessionModel],
    output_dir: Path,
    left: set[int | None],
) -> None:
    """Move a researcher's pick to the code a pinned speaker now has (§J7 R3).

    A re-analysis honours the role pins serve wrote, so a recoded speaker comes
    back under a new code (``p3`` was really the moderator: now ``m2``) while the
    researcher's pick — the person, confirmed — sits on the slot of the old one.
    Point the new slot at that person, and let the old slot go once its code is
    no longer heard. A pin the run dropped, or has not yet applied (its label
    still holds a code of the other kind), moves nothing.
    """
    from bristlenose.run_lifecycle import run_in_progress
    from bristlenose.server import speaker_slots
    from bristlenose.session_registry import SessionRegistry

    if run_in_progress(output_dir):
        # The run loaded the registry at its start and saves over it at its
        # end: a carry written now is lost, and a half-carried registry is what
        # the run would read. The import after the run carries them.
        logger.info("A run owns %s; speaker picks are carried on the next import", output_dir)
        return
    try:
        registry = SessionRegistry.load(output_dir)
    except ValueError:
        logger.warning("Could not read the session registry; speaker picks were not carried",
                       exc_info=True)
        return
    prefix = {"researcher": "m", "observer": "o", "participant": "p"}
    carried = False
    for sid, pins in registry.pins.items():
        sess = session_map.get(sid)
        if sess is None:
            continue
        slots = {sp.speaker_code: sp for sp in db.query(SessionSpeaker).filter_by(session_id=sess.id)}
        heard = {
            code for (code,) in db.query(TranscriptSegment.speaker_code)
            .filter_by(session_id=sess.id).distinct()
        }
        for label, pin in pins.items():
            code = registry.speakers.get(sid, {}).get(label)
            if not code or code[:1] != prefix[pin.role] or code == pin.from_code:
                continue
            new = slots.get(code)
            if new is None:
                continue
            person = speaker_slots.by_uuid(db, pin.person) if pin.person else None
            if person is not None and new.person_id != person.id:
                left.add(speaker_slots.point(
                    new, person, state=speaker_slots.CONFIRMED, evidence=speaker_slots.PICK,
                ))
            new.speaker_role = pin.role
            old = slots.get(pin.from_code)
            if old is not None and pin.from_code not in heard:
                left.add(old.person_id)
                db.delete(old)
                del slots[pin.from_code]
                if pin.from_code.startswith("p") and pin.role != "participant":
                    _hide_wrong_speakers_quotes(db, sess, pin.from_code)
            # Carried: the pin now names the code it landed on, so the next
            # import moves nothing and a later pick on that slot stands. The
            # run still reads the pin for the role.
            pin.from_code = code
            carried = True
    if carried:
        try:
            registry.save()
        except OSError:
            logger.warning("Could not record carried speaker picks; the next import "
                           "will carry them again", exc_info=True)


def _hide_wrong_speakers_quotes(db: Session, sess: SessionModel, code: str) -> None:
    """The quotes still credited to a participant code that was really the
    moderator are the moderator's words. While the slot stood, the recode kept
    them out of the evidence (``speaker_slots.evidence_out``); with the slot gone,
    a starred or tagged one the importer keeps would come back as evidence. Hide
    them instead: out of the report, and the researcher's stars and tags kept,
    one click from restoring."""
    now = datetime.now(timezone.utc)
    quotes = db.query(Quote).filter_by(
        project_id=sess.project_id, session_id=sess.session_id, participant_id=code,
    ).all()
    for q in quotes:
        state = db.query(QuoteState).filter_by(quote_id=q.id).first()
        if state is None:
            state = QuoteState(quote_id=q.id)
            db.add(state)
        if not state.is_hidden:
            state.is_hidden = True
            state.hidden_at = now


def _role_for_code(code: str) -> str:
    if code.startswith("m"):
        return "researcher"
    if code.startswith("o"):
        return "observer"
    return "participant"


def _apply_stats(sp: SessionSpeaker, entry: dict[str, object] | None) -> None:
    """Copy one speaker's per-session stats onto its slot (absent: unchanged)."""
    if not entry:
        return
    sp.words_spoken = int(entry.get("words_spoken") or 0)  # type: ignore[call-overload]
    sp.pct_words = float(entry.get("pct_words") or 0.0)  # type: ignore[arg-type]
    sp.pct_time_speaking = float(entry.get("pct_time_speaking") or 0.0)  # type: ignore[arg-type]
    sp.source_file = str(entry.get("source_file") or "")


def _import_participant(
    db: Session, sp: SessionSpeaker, source: dict[str, str] | None,
) -> None:
    """A participant slot points at its participant, minted once and named from
    ``people.yaml`` into empty fields only (browser edits win)."""
    source = source or {}
    person = sp.person
    if person is None:
        person = Person(origin="participant")
        db.add(person)
        db.flush()
        sp.person = person
        sp.person_id = person.id
        sp.state = "proposed"
        sp.evidence = "participant"
    for attr, key in (("full_name", "full_name"), ("short_name", "short_name"),
                      ("role_title", "role"), ("persona", "persona"), ("notes", "notes")):
        if not getattr(person, attr) and source.get(key):
            setattr(person, attr, source[key])


QuoteRankKey = tuple[str, str, float, float, str, int]
"""``(session, participant, start, end, content, tiebreak)`` — what ranks a quote. Content
is the verbatim excerpt, or the text when there is none. The tiebreak is 0 for a quote read
from JSON, where an identical key is the same quote, and the row id for a row (migration
021's backfill), where two identical rows must stay two."""


def rank_quote_ordinals(keys: Iterable[QuoteRankKey]) -> dict[QuoteRankKey, int]:
    """Each quote's rank among one speaker's quotes that start in the same whole second.

    Stage 9 can cut two quotes from one paragraph with one start, and the start alone
    then named only one of them (R86). Within ``(session, participant, int(start))`` the
    distinct keys are ordered by ``(start, end, verbatim_excerpt)`` and numbered from 0,
    so the first of every group keeps the id it always had. An identical key is one
    quote (it may sit in a section and a theme) and gets one ordinal. This is the order
    for quotes that match no existing row (``_assign_ordinals``); a row's ordinal, once
    minted, is never re-ranked — ``end`` and ``verbatim_excerpt`` are model output.

    Migration 021 carries a copy of this function for its backfill — a migration must
    not import code that can change under it — and ``tests/test_migration_021_quote_ordinal.py``
    holds the two to the same answers. Change both.
    """
    groups: dict[tuple[str, str, int], set[QuoteRankKey]] = {}
    for key in keys:
        groups.setdefault((key[0], key[1], int(key[2])), set()).add(key)
    ranks: dict[QuoteRankKey, int] = {}
    for members in groups.values():
        for i, key in enumerate(sorted(members, key=lambda k: (k[2], k[3], k[4], k[5]))):
            ranks[key] = i
    return ranks


def clean_start_timecode(value: Any) -> float:
    """A quote's start second as the id and the stable key can carry it.

    Model output is not trusted to be a sane number: a NaN stops the import at ``int()``, a
    negative builds an id that reads back as another quote, and one past the id bounds builds
    an id the parser refuses. Any of those, or a value that is not a number, is stored as 0.0
    (the same second a missing start already gets), and the log says so without the quote's
    words (owner ruling, 6 Nov 2026: validate at the import boundary).
    """
    try:
        start = float(value or 0.0)
    except (TypeError, ValueError):
        start = float("nan")
    if not math.isfinite(start) or start < 0 or start > _MAX_DOM_TIMECODE:
        logger.warning("quote start timecode %r is outside 0..%d s; stored as 0", value,
                       _MAX_DOM_TIMECODE)
        return 0.0
    return start


def _rank_key(quote_data: dict[str, Any]) -> QuoteRankKey:
    """Mirrored by ``021_quote_ordinal._rank_key_from_row``: nulls and the text fallback
    read alike on both."""
    return (
        str(quote_data.get("session_id", "")),
        str(quote_data.get("participant_id", "")),
        clean_start_timecode(quote_data.get("start_timecode")),
        float(quote_data.get("end_timecode") or 0.0),
        _content(quote_data),
        0,
    )


def _content(quote_data: dict[str, Any]) -> str:
    return str(quote_data.get("verbatim_excerpt") or quote_data.get("text") or "")


def _row_content(row: Quote) -> str:
    return row.verbatim_excerpt or row.text or ""


#: How alike (``difflib`` ratio) the words must be for a quote to claim a row that is not
#: its exact words, when the second holds more than one quote on either side. Below it the
#: quote is new and the row is stale; a lone quote against a lone row always matches.
_CLOSE_ENOUGH = 0.6


def _match_quotes_to_rows(
    incoming: dict[QuoteRankKey, str], rows: list[Quote], where: str,
) -> dict[QuoteRankKey, Quote]:
    """Which existing row each incoming quote *is*, among the quotes at one exact start.

    One each side: they match, whatever the words — the Freeze promise that curation
    survives a re-worded quote (``test_curation_survives_reimport_via_different_spelling``).
    Otherwise by content: the same words first, then the closest words at or above
    ``_CLOSE_ENOUGH``, greedily and in a fixed order, so a row keeps its ordinal (and
    everything hanging off it) across a re-run that re-cuts, re-orders or drops its
    neighbour, while a quote unlike any row is new. A claim that is not exact is said.
    """
    if len(incoming) == 1 and len(rows) == 1:
        return {next(iter(incoming)): rows[0]}
    matched: dict[QuoteRankKey, Quote] = {}
    free_rows = sorted(rows, key=lambda r: (r.ordinal, r.id))
    for key, content in sorted(incoming.items()):
        exact = [r for r in free_rows if _row_content(r) == content]
        if exact:
            matched[key] = exact[0]
            free_rows.remove(exact[0])
            if len(exact) > 1:
                logger.warning(
                    "quote %s: %d rows carry the same words; row %d keeps the earlier ordinal",
                    where, len(exact), exact[0].id)
    if free_rows and len(matched) < len(incoming):
        from difflib import SequenceMatcher

        left = sorted(k for k in incoming if k not in matched)
        scored = sorted(
            ((SequenceMatcher(None, incoming[k], _row_content(r), autojunk=False).ratio(), k, r)
             for k in left for r in free_rows),
            key=lambda t: (-t[0], t[1], t[2].id),
        )
        for ratio, key, row in scored:
            if key in matched or row not in free_rows:
                continue
            if ratio < _CLOSE_ENOUGH:
                break  # sorted by ratio: nothing left is close enough
            matched[key] = row
            free_rows.remove(row)
            logger.info("quote %s: no row with these words; row %d (%.0f%% alike) keeps"
                        " its ordinal", where, row.id, ratio * 100)
        for key in left:
            if key not in matched:
                logger.warning("quote %s: unlike every row in its second; it is new, and %d"
                               " row(s) there are not re-emitted", where, len(free_rows))
    return matched


def _assign_ordinals(db: Session, project: Project, quotes: Iterable[dict[str, Any]]) -> None:
    """Stamp ``ordinal`` on every incoming quote dict.

    The pre-pass runs over everything an import will hand ``_get_or_create_quote`` —
    every section's and theme's quotes together, or a whole ``extracted_quotes.json``.
    The ordinal is a property of a *row*: within each (session, participant, exact start)
    an incoming quote is matched to the row it is (``_match_quotes_to_rows``) and takes
    that row's ordinal; one that matches nothing takes the lowest ordinal no row in that
    whole second holds, so no existing id ever moves. Only where nothing exists yet — a
    first import, or the migration's backfill — are the quotes ranked by
    ``rank_quote_ordinals`` (start, end, verbatim), which is also the order in which new
    quotes take free ordinals, so the progressive and the final path agree.
    """
    quotes = list(quotes)
    key_of = {id(q): _rank_key(q) for q in quotes}
    content_of = {key_of[id(q)]: _content(q) for q in quotes}
    texts_of: dict[QuoteRankKey, set[str]] = {}
    for q in quotes:
        texts_of.setdefault(key_of[id(q)], set()).add(str(q.get("text") or ""))
    for key, texts in texts_of.items():
        if len(texts) > 1:
            # One key is one quote: these two would become one row, the later words winning.
            logger.warning("quote %s/%s@%g: %d quotes share one excerpt but differ in text;"
                           " they import as one", key[0], key[1], key[2], len(texts))
    ranks = rank_quote_ordinals(content_of)
    groups: dict[tuple[str, str, int], list[QuoteRankKey]] = {}
    for key in content_of:
        groups.setdefault((key[0], key[1], int(key[2])), []).append(key)
    sessions = {g[0] for g in groups}
    existing: dict[tuple[str, str, int], list[Quote]] = {}
    if sessions:
        for row in (db.query(Quote).filter(Quote.project_id == project.id,
                                            Quote.session_id.in_(sessions)).all()):
            g = (row.session_id, row.participant_id, int(row.start_timecode))
            if g in groups:
                existing.setdefault(g, []).append(row)
    assigned: dict[QuoteRankKey, int] = {}
    for g, keys in groups.items():
        rows = existing.get(g, [])
        taken = {r.ordinal for r in rows}
        for start in sorted({k[2] for k in keys}):
            at_start = {k: content_of[k] for k in keys if k[2] == start}
            here = [r for r in rows if r.start_timecode == start]
            if here:
                for key, row in _match_quotes_to_rows(
                        at_start, here, f"{g[0]}/{g[1]}@{start:g}").items():
                    assigned[key] = row.ordinal
        free = (n for n in range(len(keys) + len(taken) + 1) if n not in taken)
        for key in sorted((k for k in keys if k not in assigned), key=ranks.__getitem__):
            assigned[key] = next(free)
    for q in quotes:
        q["ordinal"] = assigned[key_of[id(q)]]


_REWORDED: ContextVar[list[int] | None] = ContextVar("reworded_curated_quotes", default=None)


@contextmanager
def _reword_tally() -> Iterator[list[int]]:
    """Count the curated quotes an import rewords, and say the total once at WARNING; each
    quote's own line is at INFO (a full re-analysis rewords most quotes)."""
    rows: list[int] = []
    token = _REWORDED.set(rows)
    try:
        yield rows
    finally:
        _REWORDED.reset(token)
        if rows:
            logger.warning("%s reworded by this run under researcher state (rows %s)",
                           count_noun(len(rows), "curated quote"),
                           ", ".join(str(r) for r in rows[:20]) + (", …" if len(rows) > 20 else ""))


def _say_if_reworded_under_state(db: Session, row: Quote, quote_data: dict[str, Any]) -> None:
    """A re-run that changes a curated quote's words is the one silent step in every way
    curation can land on the wrong words: said per quote at INFO, totalled at WARNING by
    ``_reword_tally``. The words stay out of the log."""
    if (quote_data.get("text", row.text) == row.text
            and quote_data.get("verbatim_excerpt", row.verbatim_excerpt) == row.verbatim_excerpt):
        return
    held = [
        name for name, model in (("state", QuoteState), ("tag", QuoteTag), ("edit", QuoteEdit))
        if db.query(model.id).filter_by(quote_id=row.id).first() is not None
    ]
    if held:
        logger.info(
            "quote %s/%s@%g#%d (row %d) reworded by this run under researcher %s",
            row.session_id, row.participant_id, row.start_timecode, row.ordinal, row.id,
            ", ".join(held))
        tally = _REWORDED.get()
        if tally is not None:
            tally.append(row.id)


def _get_or_create_quote(
    db: Session,
    project: Project,
    quote_data: dict[str, Any],
    now: datetime,
) -> Quote:
    """Get or create a quote by stable key.

    Stable key: (project_id, session_id, participant_id, start_timecode, ordinal),
    the ordinal stamped by ``_assign_ordinals`` before the quote reaches here — a
    quote without one is refused, since a default of 0 would quietly re-create R86.
    """
    session_id = quote_data.get("session_id", "")
    participant_id = quote_data.get("participant_id", "")
    start_timecode = clean_start_timecode(quote_data.get("start_timecode"))
    ordinal = int(quote_data["ordinal"])

    # Try to find existing quote by stable key
    existing = (
        db.query(Quote)
        .filter_by(
            project_id=project.id,
            session_id=session_id,
            participant_id=participant_id,
            start_timecode=start_timecode,
            ordinal=ordinal,
        )
        .first()
    )
    if existing:
        _say_if_reworded_under_state(db, existing, quote_data)
        # Update pipeline fields (upsert)
        existing.text = quote_data.get("text", existing.text)
        existing.end_timecode = float(quote_data.get("end_timecode", existing.end_timecode))
        existing.verbatim_excerpt = quote_data.get("verbatim_excerpt", existing.verbatim_excerpt)
        existing.topic_label = quote_data.get("topic_label", existing.topic_label)
        existing.quote_type = quote_data.get("quote_type", existing.quote_type)
        existing.researcher_context = quote_data.get(
            "researcher_context", existing.researcher_context
        )
        existing.sentiment = quote_data.get("sentiment", existing.sentiment)
        existing.intensity = int(quote_data.get("intensity", existing.intensity))
        existing.segment_index = int(quote_data.get("segment_index", existing.segment_index))
        existing.last_imported_at = now
        return existing

    # Create new quote
    q = Quote(
        project_id=project.id,
        session_id=session_id,
        participant_id=participant_id,
        start_timecode=start_timecode,
        ordinal=ordinal,
        end_timecode=float(quote_data.get("end_timecode", 0.0)),
        text=quote_data.get("text", ""),
        verbatim_excerpt=quote_data.get("verbatim_excerpt", ""),
        topic_label=quote_data.get("topic_label", ""),
        quote_type=quote_data.get("quote_type", ""),
        researcher_context=quote_data.get("researcher_context"),
        sentiment=quote_data.get("sentiment"),
        intensity=int(quote_data.get("intensity", 1)),
        segment_index=int(quote_data.get("segment_index", -1)),
        last_imported_at=now,
    )
    db.add(q)
    db.flush()
    return q


# Jaccard quote-overlap at or above which an incoming cluster/theme is treated
# as the *same* section/theme as an existing one, even if its label drifted.
# Sections converge hard across re-runs (ARI ~1.0), so real matches sit near
# 1.0 and the exact threshold is not sensitive; 0.5 (majority) is the floor.
_MEMBERSHIP_MATCH_THRESHOLD = 0.5


def _match_by_membership(
    existing: list[tuple[int, set[int]]],
    incoming: list[tuple[int, set[int]]],
    threshold: float = _MEMBERSHIP_MATCH_THRESHOLD,
) -> dict[int, int]:
    """Greedily match incoming groups to existing ones by quote-set overlap.

    ``existing`` is ``[(group_id, {quote_id, ...}), ...]`` (current DB
    membership); ``incoming`` is ``[(index, {quote_id, ...}), ...]``.  Returns
    ``{incoming_index: matched_group_id}`` for pairs whose Jaccard overlap meets
    ``threshold``; unmatched incoming indices are absent (→ a new group).  Best
    overlap wins and each existing group is claimed at most once, so a section
    that splits keeps its id on the majority child and the minority child
    becomes a new group.
    """
    # (jaccard, inter, inc_idx, ex_id): on equal overlap the larger shared-quote
    # count wins the claim, so the id follows the bulk of the evidence rather
    # than pipeline output order; inc_idx/ex_id only break exact ties.
    scored: list[tuple[float, int, int, int]] = []
    for inc_idx, inc_set in incoming:
        if not inc_set:
            continue
        for ex_id, ex_set in existing:
            inter = len(inc_set & ex_set)
            if inter == 0:
                continue
            jaccard = inter / len(inc_set | ex_set)
            if jaccard >= threshold:
                scored.append((jaccard, inter, inc_idx, ex_id))

    scored.sort(reverse=True)  # highest overlap first
    matched: dict[int, int] = {}
    claimed: set[int] = set()
    for _jaccard, _inter, inc_idx, ex_id in scored:
        if inc_idx in matched or ex_id in claimed:
            continue
        matched[inc_idx] = ex_id
        claimed.add(ex_id)
    return matched


def _match_by_anchor(
    anchors: list[tuple[int, set[int]]],
    incoming: list[tuple[int, set[int]]],
) -> dict[int, int]:
    """Match renamed themes to incoming themes by star-anchor overlap (Phase 3).

    ``anchors`` is ``[(theme_id, {pinned_quote_id, ...}), ...]`` — a renamed
    theme's *frozen* pinned quotes, which survive re-import (Freeze) and so are
    always present somewhere in ``incoming``; ``incoming`` is
    ``[(index, {quote_id, ...}), ...]``.  The incoming theme holding the most of
    a renamed theme's anchor inherits its ``theme_id`` (and therefore its custom
    name) — "bind-then-stick", stable where fluid membership (ARI ~0.43) is not.
    Each theme and each incoming index is claimed once, most anchor quotes first.
    """
    scored: list[tuple[int, float, int, int]] = []
    for theme_id, anchor in anchors:
        if not anchor:
            continue
        for idx, members in incoming:
            overlap = len(anchor & members)
            if overlap:
                scored.append((overlap, overlap / len(anchor), idx, theme_id))
    scored.sort(reverse=True)  # most anchor quotes first, then fraction
    matched: dict[int, int] = {}
    claimed_idx: set[int] = set()
    claimed_theme: set[int] = set()
    for _overlap, _frac, idx, theme_id in scored:
        if idx in claimed_idx or theme_id in claimed_theme:
            continue
        matched[idx] = theme_id
        claimed_idx.add(idx)
        claimed_theme.add(theme_id)
    return matched


def _renamed_group_ids(db: Session, project_id: int, prefix: str) -> set[int]:
    """Group ids carrying a researcher rename (HeadingEdit ``{prefix}{id}:*``).

    ``prefix`` is ``"theme-group-"`` or ``"section-cluster-"``.  A rename is the
    theme-naming commitment signal — the researcher has claimed the container, so
    it is human-owned (see the ``project_theme_naming_commitment_model`` note).
    """
    ids: set[int] = set()
    rows = (
        db.query(HeadingEdit.heading_key)
        .filter(
            HeadingEdit.project_id == project_id,
            HeadingEdit.heading_key.like(f"{prefix}%"),
        )
        .all()
    )
    for (key,) in rows:
        num = key[len(prefix):].split(":", 1)[0]
        if num.isdigit():
            ids.add(int(num))
    return ids


def _renamed_theme_ids(db: Session, project_id: int) -> set[int]:
    """Theme ids carrying a researcher rename (HeadingEdit ``theme-group-{id}:*``)."""
    return _renamed_group_ids(db, project_id, "theme-group-")


def _renamed_cluster_ids(db: Session, project_id: int) -> set[int]:
    """Cluster ids carrying a researcher rename (``section-cluster-{id}:*``)."""
    return _renamed_group_ids(db, project_id, "section-cluster-")


def _import_quotes_from_clusters(
    db: Session,
    project: Project,
    session_map: dict[str, SessionModel],
    screen_clusters_data: list[dict[str, Any]],
    now: datetime,
) -> None:
    """Import screen clusters and their quotes.

    Upserts each cluster by *membership* (quote overlap), not label, so a
    renamed section keeps its ``cluster_id`` — and therefore any researcher
    HeadingEdit keyed on that id — across pipeline label drift. A quote that
    also sits in a theme is found again by ``_get_or_create_quote``'s lookup.
    """
    # Resolve incoming quotes first so we can match clusters by membership.
    incoming_quotes: list[list[Quote]] = []
    incoming_members: list[tuple[int, set[int]]] = []
    for i, cluster_data in enumerate(screen_clusters_data):
        qs: list[Quote] = []
        member_ids: set[int] = set()
        for q_data in cluster_data.get("quotes", []):
            q = _get_or_create_quote(db, project, q_data, now)
            qs.append(q)
            member_ids.add(q.id)
        incoming_quotes.append(qs)
        incoming_members.append((i, member_ids))

    # Existing pipeline clusters + their current membership.
    existing_clusters = (
        db.query(ScreenCluster)
        .filter_by(project_id=project.id, created_by="pipeline")
        .all()
    )
    cluster_by_id = {c.id: c for c in existing_clusters}
    existing_members = [
        (
            c.id,
            {
                cq.quote_id
                for cq in db.query(ClusterQuote).filter_by(cluster_id=c.id).all()
            },
        )
        for c in existing_clusters
    ]
    matched = _match_by_membership(existing_members, incoming_members)

    # Pinned quotes the pipeline stops emitting anywhere this run must NOT lose
    # their section join in the reuse rebuild below — Freeze keeps the row alive
    # (exemption), but an orphaned quote has no section and vanishes from the
    # /quotes report.  Strand = pinned AND absent from every incoming set; a
    # *moved* pinned quote is in some incoming set, so it is NOT stranded and its
    # stale source join is still deleted (exclusivity holds).
    all_incoming: set[int] = set().union(*(m for _, m in incoming_members)) \
        if incoming_members else set()

    # Researcher-owned placements (Phase 0 manual re-assignment): a quote the
    # researcher filed into a section is *section-owned* — the pipeline must
    # never add a competing pipeline join for it (that would put it in two
    # sections, breaking quote exclusivity) nor resurrect a stale one via the
    # strand path.  The researcher's join already survives the rebuild (it only
    # deletes ``assigned_by="pipeline"``), so their placement holds for free.
    researcher_section_ids = {
        qid
        for (qid,) in db.query(ClusterQuote.quote_id)
        .join(Quote, ClusterQuote.quote_id == Quote.id)
        .filter(
            Quote.project_id == project.id,
            ClusterQuote.assigned_by == "researcher",
        )
        .all()
    }
    strand_ids = _pinned_quote_ids(db, project.id) - all_incoming - researcher_section_ids

    for i, cluster_data in enumerate(screen_clusters_data):
        if not incoming_quotes[i]:
            continue  # a quote-less section is degenerate — don't persist a shell
        label = cluster_data.get("screen_label", f"Cluster {i + 1}")
        matched_id = matched.get(i)
        if matched_id is not None:
            cluster = cluster_by_id[matched_id]
            cluster.screen_label = label
            cluster.description = cluster_data.get("description", cluster.description)
            cluster.display_order = cluster_data.get(
                "display_order", cluster.display_order
            )
            cluster.last_imported_at = now
            # Rebuild the pipeline membership from scratch: the pipeline's
            # assignment for a reused cluster is *exactly* this run's incoming
            # set.  Without this, a quote reassigned to another section keeps its
            # old join and appears in two sections (quote exclusivity).
            # Researcher-assigned joins (assigned_by != "pipeline") are untouched,
            # and a stranded pinned quote keeps its last join so it stays visible.
            rebuild = db.query(ClusterQuote).filter_by(
                cluster_id=cluster.id, assigned_by="pipeline"
            )
            if strand_ids:
                rebuild = rebuild.filter(ClusterQuote.quote_id.notin_(strand_ids))
            rebuild.delete(synchronize_session="fetch")
        else:
            cluster = ScreenCluster(
                project_id=project.id,
                screen_label=label,
                description=cluster_data.get("description", ""),
                display_order=cluster_data.get("display_order", i),
                created_by="pipeline",
                last_imported_at=now,
            )
            db.add(cluster)
            db.flush()

        for q in incoming_quotes[i]:
            if q.id in researcher_section_ids:
                continue  # researcher owns this quote's section placement
            existing_cq = (
                db.query(ClusterQuote)
                .filter_by(cluster_id=cluster.id, quote_id=q.id)
                .first()
            )
            if not existing_cq:
                db.add(
                    ClusterQuote(
                        cluster_id=cluster.id,
                        quote_id=q.id,
                        assigned_by="pipeline",
                    )
                )



def _import_quotes_from_themes(
    db: Session,
    project: Project,
    session_map: dict[str, SessionModel],
    theme_groups_data: list[dict[str, Any]],
    now: datetime,
) -> None:
    """Import theme groups and their quotes.

    Two-tier identity (themes diverge hard across re-runs, ARI ~0.43):
    - A **renamed** theme is matched by its **star-anchors** — its frozen pinned
      quotes, which survive re-import and stay findable even as the theme
      churns — so its custom name persists (Phase 3, ``_match_by_anchor``).
    - Every other theme matches by **membership** overlap (Phase 2), which lets
      an *unchanged* theme keep its id; a diverged one gets a fresh id (fine, its
      label is the machine's and disposable).
    """
    # Resolve incoming quotes first so we can match themes by membership.
    incoming_quotes: list[list[Quote]] = []
    incoming_members: list[tuple[int, set[int]]] = []
    for i, theme_data in enumerate(theme_groups_data):
        qs: list[Quote] = []
        member_ids: set[int] = set()
        for q_data in theme_data.get("quotes", []):
            q = _get_or_create_quote(db, project, q_data, now)
            qs.append(q)
            member_ids.add(q.id)
        incoming_quotes.append(qs)
        incoming_members.append((i, member_ids))

    existing_themes = (
        db.query(ThemeGroup)
        .filter_by(project_id=project.id, created_by="pipeline")
        .all()
    )
    theme_by_id = {t.id: t for t in existing_themes}
    existing_members = [
        (
            t.id,
            {
                tq.quote_id
                for tq in db.query(ThemeQuote).filter_by(theme_id=t.id).all()
            },
        )
        for t in existing_themes
    ]

    # Phase 3 — star-anchored theme name persistence.  A *renamed* theme is
    # matched by its frozen pinned quotes (star-anchors), which survive
    # re-import and so land in some incoming theme, even as the theme's fluid
    # membership churns (ARI ~0.43) below the membership threshold.  Anchor
    # matching takes precedence over membership matching so the custom name
    # follows its anchors (bind-then-stick); the rest match by membership.
    pinned_ids = _pinned_quote_ids(db, project.id)
    existing_by_id = dict(existing_members)
    renamed_ids = _renamed_theme_ids(db, project.id)
    anchors = [
        (tid, existing_by_id.get(tid, set()) & pinned_ids)
        for tid in renamed_ids
        if existing_by_id.get(tid, set()) & pinned_ids
    ]
    anchor_matched = _match_by_anchor(anchors, incoming_members)
    claimed_idx = set(anchor_matched)
    claimed_theme = set(anchor_matched.values())
    membership_matched = _match_by_membership(
        [(tid, m) for tid, m in existing_members if tid not in claimed_theme],
        [(i, m) for i, m in incoming_members if i not in claimed_idx],
    )
    matched = {**anchor_matched, **membership_matched}

    # Don't strand a pinned quote dropped from every theme this run (see the
    # cluster path); themes have their own incoming union.
    all_incoming: set[int] = set().union(*(m for _, m in incoming_members)) \
        if incoming_members else set()

    # Researcher-owned theme placements (see the cluster path for the full
    # rationale) — the pipeline must not add a competing pipeline join.
    researcher_theme_ids = {
        qid
        for (qid,) in db.query(ThemeQuote.quote_id)
        .join(Quote, ThemeQuote.quote_id == Quote.id)
        .filter(
            Quote.project_id == project.id,
            ThemeQuote.assigned_by == "researcher",
        )
        .all()
    }
    strand_ids = pinned_ids - all_incoming - researcher_theme_ids

    for i, theme_data in enumerate(theme_groups_data):
        if not incoming_quotes[i]:
            continue  # a quote-less theme is degenerate — don't persist a shell
        label = theme_data.get("theme_label", f"Theme {i + 1}")
        matched_id = matched.get(i)
        if matched_id is not None:
            theme = theme_by_id[matched_id]
            theme.theme_label = label
            theme.description = theme_data.get("description", theme.description)
            theme.last_imported_at = now
            # Rebuild pipeline membership from scratch (see clusters above).
            rebuild = db.query(ThemeQuote).filter_by(
                theme_id=theme.id, assigned_by="pipeline"
            )
            if strand_ids:
                rebuild = rebuild.filter(ThemeQuote.quote_id.notin_(strand_ids))
            rebuild.delete(synchronize_session="fetch")
        else:
            theme = ThemeGroup(
                project_id=project.id,
                theme_label=label,
                description=theme_data.get("description", ""),
                created_by="pipeline",
                last_imported_at=now,
            )
            db.add(theme)
            db.flush()

        # Import quotes
        for q in incoming_quotes[i]:
            if q.id in researcher_theme_ids:
                continue  # researcher owns this quote's theme placement
            # Create theme_quote join if not exists
            existing_tq = (
                db.query(ThemeQuote)
                .filter_by(theme_id=theme.id, quote_id=q.id)
                .first()
            )
            if not existing_tq:
                tq = ThemeQuote(
                    theme_id=theme.id,
                    quote_id=q.id,
                    assigned_by="pipeline",
                )
                db.add(tq)


def _import_topic_boundaries(
    db: Session,
    session_map: dict[str, SessionModel],
    tb_path: Path,
) -> None:
    """Import topic boundaries from JSON."""
    data = _read_intermediate_json(tb_path) or []
    for item in data:
        sid = item.get("session_id", "")
        sess = session_map.get(sid)
        if not sess:
            continue

        tb = TopicBoundary(
            session_id=sess.id,
            timecode_seconds=float(item.get("timecode_seconds", 0.0)),
            topic_label=item.get("topic_label", ""),
            transition_type=item.get("transition_type", ""),
            confidence=float(item.get("confidence", 0.0)),
        )
        db.add(tb)


def _auto_import_sentiment_framework(db: Session, project: Project) -> None:
    """Auto-import the Sentiment codebook framework if not already linked.

    On first serve, every project gets the Sentiment framework imported
    automatically so quotes arrive with sentiment tags pre-applied in the
    sidebar.  Idempotent — re-imports skip if already linked.

    Uses ``sort_order=0`` so sentiment appears first in the sidebar,
    before user-created groups and other frameworks.
    """
    from bristlenose.server.codebook import get_template

    # Check if sentiment framework is already linked to this project
    existing = (
        db.query(ProjectCodebookGroup)
        .join(CodebookGroup)
        .filter(
            ProjectCodebookGroup.project_id == project.id,
            CodebookGroup.framework_id == "sentiment",
        )
        .first()
    )
    if existing:
        return

    tmpl = get_template("sentiment")
    if tmpl is None:
        logger.warning("Sentiment framework YAML not found — skipping auto-import.")
        return

    # Check if orphaned groups exist (previously imported then removed)
    orphaned = (
        db.query(CodebookGroup)
        .filter(CodebookGroup.framework_id == "sentiment")
        .all()
    )

    if orphaned:
        # Re-link orphaned groups
        for group in orphaned:
            db.add(ProjectCodebookGroup(
                project_id=project.id,
                codebook_group_id=group.id,
                sort_order=0,
            ))
        logger.info(
            "Re-linked %d orphaned sentiment codebook groups for project '%s'.",
            len(orphaned),
            project.name,
        )
    else:
        # Fresh import: create groups + tag definitions
        for tg in tmpl.groups:
            group = CodebookGroup(
                name=tg.name,
                subtitle=tg.subtitle,
                colour_set=tg.colour_set,
                framework_id=tmpl.id,
            )
            db.add(group)
            db.flush()  # get group.id for tag definitions

            for tt in tg.tags:
                db.add(TagDefinition(
                    name=tt.name,
                    codebook_group_id=group.id,
                ))

            db.add(ProjectCodebookGroup(
                project_id=project.id,
                codebook_group_id=group.id,
                sort_order=0,
            ))

        logger.info(
            "Auto-imported sentiment codebook framework for project '%s'.",
            project.name,
        )

    db.flush()


def _auto_tag_from_sentiment_field(db: Session, project: Project) -> None:
    """Create QuoteTag rows from the pipeline's Quote.sentiment field.

    For each quote with a non-null sentiment, looks up the matching
    TagDefinition within the Sentiment framework's CodebookGroup and
    creates a QuoteTag row if one doesn't already exist.

    Idempotent — existing tags are preserved, no duplicates.
    """
    # Find the sentiment group for this project
    sentiment_group = (
        db.query(CodebookGroup)
        .join(ProjectCodebookGroup)
        .filter(
            ProjectCodebookGroup.project_id == project.id,
            CodebookGroup.framework_id == "sentiment",
        )
        .first()
    )
    if sentiment_group is None:
        return

    # Build name → TagDefinition lookup for sentiment tags
    tag_defs = (
        db.query(TagDefinition)
        .filter(TagDefinition.codebook_group_id == sentiment_group.id)
        .all()
    )
    tag_by_name: dict[str, TagDefinition] = {td.name: td for td in tag_defs}

    # Get all quotes with a sentiment for this project
    quotes_with_sentiment = (
        db.query(Quote)
        .filter(
            Quote.project_id == project.id,
            Quote.sentiment.isnot(None),
            Quote.sentiment != "",
        )
        .all()
    )

    if not quotes_with_sentiment:
        return

    # Get existing QuoteTag rows to avoid duplicates
    existing_quote_tag_pairs: set[tuple[int, int]] = set()
    for qt in (
        db.query(QuoteTag)
        .filter(
            QuoteTag.tag_definition_id.in_([td.id for td in tag_defs]),
        )
        .all()
    ):
        existing_quote_tag_pairs.add((qt.quote_id, qt.tag_definition_id))

    created = 0
    for quote in quotes_with_sentiment:
        if not quote.sentiment:
            continue  # the query excludes these; this tells the type checker
        td = tag_by_name.get(quote.sentiment)
        if td is None:
            continue
        if (quote.id, td.id) in existing_quote_tag_pairs:
            continue
        # source="pipeline": sentiment tags are machine-authored from the
        # pipeline's sentiment field, NOT researcher effort.  Labelling them
        # "human" (the column default) would falsely pin every quote with a
        # sentiment under the Freeze pin predicate (source == "human").
        db.add(QuoteTag(quote_id=quote.id, tag_definition_id=td.id, source="pipeline"))
        created += 1

    if created:
        db.flush()
        logger.info(
            "Auto-tagged %d quotes with sentiment tags for project '%s'.",
            created,
            project.name,
        )


def _read_intermediate_json(path: Path) -> Any:
    """A pipeline JSON file's contents, or None when it is absent or will not read.

    One truncated file (a power cut mid-write, a full disk) used to raise out of
    the whole import, so a fresh database got no project and the report opened
    empty (R112). Said once in the log; the caller decides what absence means.
    """
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):  # JSONDecodeError and UnicodeDecodeError are ValueErrors
        logger.warning("import | %s will not read; imported without it", path,
                       exc_info=True)
        return None


def _missing_output(
    db: Session,
    project: Project,
    quote_files_present: bool,
    transcripts_present: bool,
) -> str | None:
    """Name what the output folder has lost since the last import, or None.

    Lost means the DB holds data that came from it and it is no longer on
    disk. A project imported before its first run has nothing to lose, and
    an output that never carried transcripts is not missing them.
    """
    lost: list[str] = []
    if not quote_files_present and (
        db.query(Quote.id).filter_by(project_id=project.id).first() is not None
    ):
        lost.append("screen_clusters.json / theme_groups.json")
    if not transcripts_present and (
        db.query(TranscriptSegment.id)
        .join(SessionModel, TranscriptSegment.session_id == SessionModel.id)
        .filter(SessionModel.project_id == project.id)
        .first()
        is not None
    ):
        lost.append("the transcripts")
    return " and ".join(lost) or None


def _pinned_quote_ids(db: Session, project_id: int) -> set[int]:
    """Quote ids carrying durable human work — the derived Freeze pin set.

    ``is_pinned = starred ∨ edited ∨ human-tagged ∨ researcher-placed ∨ in the
    notebook`` (five arms — the placement and notebook arms are documented below)
    and is NEVER stored: it is
    recomputed from the researcher-state tables on every call, so it falls back
    to false automatically the moment the last star / edit / tag is removed
    (object permanence lasts exactly as long as the human's investment does).

    The tag arm counts only genuinely human tags: ``QuoteTag.source == "human"``
    AND the tag's codebook group is not the machine-authored sentiment
    framework (sentiment tags carry a real ``source`` now, but the group filter
    also protects older databases where they were mislabelled "human").

    The **placement arm** (Phase 0 manual re-assignment) counts a quote the
    researcher deliberately filed into a section or theme (``assigned_by ==
    "researcher"`` on either join).  Moving a quote is human investment, so it
    freezes the quote — otherwise a re-run that stops emitting it would clean it
    up as stale and the committed placement would silently vanish.  This is the
    quote-level analogue of the theme-naming commitment model.

    The **notebook arm** counts a quote the researcher put in the notebook: an
    attached ``NotebookBlock`` of this analysis (docs/design-notebook.md §4.4).
    Adding to the notebook mints the pin (``notebook.set_attached``), and this arm
    keeps it: mint and arm land together, or the next import clears the id the
    block was relying on.
    """
    from sqlalchemy import or_

    from bristlenose.server.models import NotebookBlock

    pinned: set[int] = set()

    # Starred
    pinned.update(
        qid
        for (qid,) in db.query(QuoteState.quote_id)
        .join(Quote, QuoteState.quote_id == Quote.id)
        .filter(Quote.project_id == project_id, QuoteState.is_starred.is_(True))
        .all()
    )
    # Edited
    pinned.update(
        qid
        for (qid,) in db.query(QuoteEdit.quote_id)
        .join(Quote, QuoteEdit.quote_id == Quote.id)
        .filter(Quote.project_id == project_id)
        .all()
    )
    # Human-tagged, excluding machine sentiment tags
    pinned.update(
        qid
        for (qid,) in db.query(QuoteTag.quote_id)
        .join(Quote, QuoteTag.quote_id == Quote.id)
        .join(TagDefinition, QuoteTag.tag_definition_id == TagDefinition.id)
        .join(CodebookGroup, TagDefinition.codebook_group_id == CodebookGroup.id)
        .filter(
            Quote.project_id == project_id,
            QuoteTag.source == "human",
            or_(
                CodebookGroup.framework_id.is_(None),
                CodebookGroup.framework_id != "sentiment",
            ),
        )
        .all()
    )
    # Researcher-placed (manual re-assignment) — section OR theme join.
    pinned.update(
        qid
        for (qid,) in db.query(ClusterQuote.quote_id)
        .join(Quote, ClusterQuote.quote_id == Quote.id)
        .filter(
            Quote.project_id == project_id,
            ClusterQuote.assigned_by == "researcher",
        )
        .all()
    )
    pinned.update(
        qid
        for (qid,) in db.query(ThemeQuote.quote_id)
        .join(Quote, ThemeQuote.quote_id == Quote.id)
        .filter(
            Quote.project_id == project_id,
            ThemeQuote.assigned_by == "researcher",
        )
        .all()
    )
    # In the notebook (attached, this analysis).
    gen = db.query(Project.analysis_gen).filter(Project.id == project_id).scalar()
    pinned.update(
        qid
        for (qid,) in db.query(NotebookBlock.quote_id)
        .join(Quote, NotebookBlock.quote_id == Quote.id)
        .filter(
            Quote.project_id == project_id,
            NotebookBlock.attached.is_(True),
            # A block with no analysis id is this analysis's: one database holds
            # one analysis, the same rule the resolver applies.
            or_(NotebookBlock.analysis_gen == gen, NotebookBlock.analysis_gen.is_(None))
            if gen is not None
            else sa_text("1=1"),
        )
        .all()
        if qid is not None
    )
    return pinned


def _delete_heading_edits(
    db: Session, project_id: int, prefix: str, ids: list[int]
) -> None:
    """Delete HeadingEdit rows keyed on the given cluster/theme ids.

    ``prefix`` is ``"section-cluster-"`` or ``"theme-group-"``; both the
    ``:title`` and ``:desc`` keys are removed.
    """
    if not ids:
        return
    keys = [f"{prefix}{i}:title" for i in ids] + [f"{prefix}{i}:desc" for i in ids]
    db.query(HeadingEdit).filter(
        HeadingEdit.project_id == project_id,
        HeadingEdit.heading_key.in_(keys),
    ).delete(synchronize_session="fetch")


def _prune_arrangements(db: Session, project: Project) -> None:
    """Drop the Screens lens's card placements for quotes that no longer exist.

    A card is keyed by its quote's DOM id (``q-p1-123``, the start in whole seconds, and
    ``q-p1-123-1`` for a second quote starting in that second), so a
    re-analysis that moves a quote's start makes it a new id: its card waits in the board's list,
    and the old id would stay in the arrangement for ever. The board itself is left as the
    researcher made it; only the placements that name no quote go, and a version left with none
    returns to automatic. A row that does not parse is left for the route to skip.
    """
    live = {
        quote_dom_id(pid, start, ordinal)
        for pid, start, ordinal in db.query(
            Quote.participant_id, Quote.start_timecode, Quote.ordinal,
        ).filter(Quote.project_id == project.id).all()
    }
    for row in db.query(ScreenArrangement).filter_by(project_id=project.id).all():
        try:
            cards = json.loads(row.cards)
        except ValueError:
            continue
        if not isinstance(cards, dict):
            continue
        kept = {dom: p for dom, p in cards.items() if dom in live}
        if len(kept) == len(cards):
            continue
        if kept:
            row.cards = json.dumps(kept)
        else:
            db.delete(row)


def _cleanup_stale_data(
    db: Session,
    project: Project,
    current_session_ids: set[str],
    now: datetime,
) -> None:
    """Remove data from previous pipeline runs that no longer exists.

    After a re-run where videos were added or removed, the intermediate
    JSON reflects the new state.  Entities touched during *this* import
    have ``last_imported_at == now``.  Anything older is stale.

    Researcher state (QuoteState, QuoteTag, QuoteEdit, DeletedBadge)
    is preserved for surviving quotes and deleted for stale quotes —
    a quote from a removed session is gone, so its tags are meaningless.

    **Freeze exemption:** a *pinned* quote (see ``_pinned_quote_ids``) is
    never treated as stale *as long as its session still exists*, even if the
    pipeline stops re-emitting that specific quote (boundary drift, a quality
    threshold).  The researcher's star / edit / tag guarantees it continues to
    exist across re-runs — the matcher no longer governs marked quotes.

    The exemption is deliberately scoped to present sessions.  If a whole
    session is removed (deleted recording, **consent withdrawal**), its quotes
    go with it — pinned or not — because the source material is gone and
    governance requires it.  Freeze protects against re-extraction drift, not
    against the researcher removing an interview.
    """
    # Pinned quotes are protected only while their session is still present.
    pinned_ids = _pinned_quote_ids(db, project.id)

    # Notebook blocks removed more than the undo window ago are let go.
    from bristlenose.server.notebook import sweep_detached

    sweep_detached(db, project.id)

    # Scrub the frozen form + durable id from quotes that are no longer pinned
    # (the last star/edit/tag was removed).  frozen_form is a re-identification
    # key — don't leave a frozen copy of the words on a quote the researcher
    # deliberately un-pinned.  Re-pinning later re-mints from the current text.
    db.query(Quote).filter(
        Quote.project_id == project.id,
        Quote.durable_id.isnot(None),
        Quote.id.notin_(pinned_ids) if pinned_ids else sa_text("1=1"),
    ).update(
        {Quote.durable_id: None, Quote.frozen_form: None},
        synchronize_session=False,
    )

    protected_ids: set[int] = set()
    if pinned_ids:
        protected_ids = {
            qid
            for qid, sid in db.query(Quote.id, Quote.session_id)
            .filter(Quote.id.in_(pinned_ids))
            .all()
            if sid in current_session_ids
        }

    # --- Stale quotes (not touched in this import, and not protected) ----
    stale_quotes = (
        db.query(Quote)
        .filter(
            Quote.project_id == project.id,
            (Quote.last_imported_at < now) | (Quote.last_imported_at.is_(None)),
            Quote.id.notin_(protected_ids) if protected_ids else sa_text("1=1"),
        )
        .all()
    )
    if stale_quotes:
        stale_quote_ids = [q.id for q in stale_quotes]
        logger.info(
            "Removing %d stale quotes from previous pipeline run.",
            len(stale_quote_ids),
        )

        # A quote whose session is gone is a consent withdrawal (or a removed
        # recording): its notebook blocks go with it, title and note included,
        # and their nodes leave the document. Any other stale quote is drift; a
        # notebook block for it (only a detached one: an attached block pins its
        # quote) keeps its row and its note, its quote id set NULL by the
        # foreign key, and draws as gone (docs/design-notebook.md §4.6).
        from bristlenose.server.notebook import purge_quotes

        withdrawn = [q.id for q in stale_quotes if q.session_id not in current_session_ids]
        purge_quotes(db, project.id, withdrawn)
        if withdrawn:
            # The quotes' own words leave WAL residue too, notebook or not: truncate
            # the log after this import (secure_delete zeroes the main file).
            db.info["consent_purged"] = Path(project.output_dir)

        # Delete researcher state for stale quotes
        db.query(QuoteState).filter(
            QuoteState.quote_id.in_(stale_quote_ids)
        ).delete(synchronize_session="fetch")
        db.query(QuoteTag).filter(
            QuoteTag.quote_id.in_(stale_quote_ids)
        ).delete(synchronize_session="fetch")
        db.query(QuoteEdit).filter(
            QuoteEdit.quote_id.in_(stale_quote_ids)
        ).delete(synchronize_session="fetch")
        db.query(QuoteBreak).filter(
            QuoteBreak.quote_id.in_(stale_quote_ids)
        ).delete(synchronize_session="fetch")
        db.query(DeletedBadge).filter(
            DeletedBadge.quote_id.in_(stale_quote_ids)
        ).delete(synchronize_session="fetch")
        db.query(ProposedTag).filter(
            ProposedTag.quote_id.in_(stale_quote_ids)
        ).delete(synchronize_session="fetch")
        # A register row says a codebook sent the quote (ruling 4); it goes with
        # the quote, or the quote's delete fails on the foreign key.
        db.query(AutoCodeSentQuote).filter(
            AutoCodeSentQuote.quote_id.in_(stale_quote_ids)
        ).delete(synchronize_session="fetch")

        # Delete join rows
        db.query(ClusterQuote).filter(
            ClusterQuote.quote_id.in_(stale_quote_ids)
        ).delete(synchronize_session="fetch")
        db.query(ThemeQuote).filter(
            ThemeQuote.quote_id.in_(stale_quote_ids)
        ).delete(synchronize_session="fetch")

        # Delete the quotes themselves
        db.query(Quote).filter(
            Quote.id.in_(stale_quote_ids)
        ).delete(synchronize_session="fetch")

    _prune_arrangements(db, project)

    # --- Stale pipeline-created clusters ---------------------------------
    # A *named* group is human-owned (the rename is a claim on the container, per
    # the theme-naming commitment model): the pipeline may never retire it, even
    # when it drains to zero members.  Only the researcher deletes a named group
    # (future UX — a 0-member named group is a valid resting state).  Un-named
    # groups retire as before; a pinned quote they strand surfaces in the
    # Uncategorised floor (routes/quotes.py), never silently hidden.
    named_cluster_ids = _renamed_cluster_ids(db, project.id)
    stale_clusters = (
        db.query(ScreenCluster)
        .filter(
            ScreenCluster.project_id == project.id,
            ScreenCluster.created_by == "pipeline",
            (ScreenCluster.last_imported_at < now)
            | (ScreenCluster.last_imported_at.is_(None)),
            ScreenCluster.id.notin_(named_cluster_ids)
            if named_cluster_ids else sa_text("1=1"),
        )
        .all()
    )
    if stale_clusters:
        stale_cluster_ids = [c.id for c in stale_clusters]
        logger.info(
            "Removing %d stale clusters from previous pipeline run.",
            len(stale_cluster_ids),
        )
        db.query(ClusterQuote).filter(
            ClusterQuote.cluster_id.in_(stale_cluster_ids)
        ).delete(synchronize_session="fetch")
        # Drop any HeadingEdit keyed on a retiring cluster id.  Ids are plain
        # rowids (no AUTOINCREMENT), so a freed id can be reused by a later
        # new cluster — an orphaned rename would then silently resurface on it.
        _delete_heading_edits(db, project.id, "section-cluster-", stale_cluster_ids)
        # And any Screens board arranged on a retiring section's screen (``section:<id>``), for
        # the same reason: a later section given the freed id would inherit the old layout.
        db.query(ScreenArrangement).filter(
            ScreenArrangement.project_id == project.id,
            ScreenArrangement.screen_key.in_([f"section:{cid}" for cid in stale_cluster_ids]),
        ).delete(synchronize_session="fetch")
        db.query(ScreenCluster).filter(
            ScreenCluster.id.in_(stale_cluster_ids)
        ).delete(synchronize_session="fetch")

    # --- Stale pipeline-created themes -----------------------------------
    # Named themes are human-owned and exempt from retirement (see clusters).
    named_theme_ids = _renamed_theme_ids(db, project.id)
    stale_themes = (
        db.query(ThemeGroup)
        .filter(
            ThemeGroup.project_id == project.id,
            ThemeGroup.created_by == "pipeline",
            (ThemeGroup.last_imported_at < now)
            | (ThemeGroup.last_imported_at.is_(None)),
            ThemeGroup.id.notin_(named_theme_ids)
            if named_theme_ids else sa_text("1=1"),
        )
        .all()
    )
    if stale_themes:
        stale_theme_ids = [t.id for t in stale_themes]
        logger.info(
            "Removing %d stale themes from previous pipeline run.",
            len(stale_theme_ids),
        )
        db.query(ThemeQuote).filter(
            ThemeQuote.theme_id.in_(stale_theme_ids)
        ).delete(synchronize_session="fetch")
        _delete_heading_edits(db, project.id, "theme-group-", stale_theme_ids)
        db.query(ThemeGroup).filter(
            ThemeGroup.id.in_(stale_theme_ids)
        ).delete(synchronize_session="fetch")

    # --- Stale sessions --------------------------------------------------
    # Sessions that exist in the DB but not in the current pipeline output
    all_db_sessions = (
        db.query(SessionModel)
        .filter_by(project_id=project.id)
        .all()
    )
    stale_sessions = [s for s in all_db_sessions if s.session_id not in current_session_ids]
    if stale_sessions:
        stale_session_db_ids = [s.id for s in stale_sessions]
        stale_session_str_ids = [s.session_id for s in stale_sessions]
        logger.info(
            "Removing %d stale sessions: %s",
            len(stale_sessions),
            ", ".join(stale_session_str_ids),
        )
        # Delete child rows
        db.query(SourceFile).filter(
            SourceFile.session_id.in_(stale_session_db_ids)
        ).delete(synchronize_session="fetch")
        db.query(TranscriptSegment).filter(
            TranscriptSegment.session_id.in_(stale_session_db_ids)
        ).delete(synchronize_session="fetch")
        # The researcher's splits, joins and moves go with their session: they
        # point at it, and a withdrawn session keeps nothing behind.
        db.query(TranscriptLayoutEdit).filter(
            TranscriptLayoutEdit.session_id.in_(stale_session_db_ids)
        ).delete(synchronize_session="fetch")
        db.query(TopicBoundary).filter(
            TopicBoundary.session_id.in_(stale_session_db_ids)
        ).delete(synchronize_session="fetch")

        # SessionSpeaker + orphaned Person rows
        stale_speakers = (
            db.query(SessionSpeaker)
            .filter(SessionSpeaker.session_id.in_(stale_session_db_ids))
            .all()
        )
        stale_person_ids = [sp.person_id for sp in stale_speakers if sp.person_id is not None]
        db.query(SessionSpeaker).filter(
            SessionSpeaker.session_id.in_(stale_session_db_ids)
        ).delete(synchronize_session="fetch")

        # Only delete persons not referenced by other sessions
        if stale_person_ids:
            still_used = (
                db.query(SessionSpeaker.person_id)
                .filter(SessionSpeaker.person_id.in_(stale_person_ids))
                .all()
            )
            still_used_ids = {row[0] for row in still_used}
            orphan_ids = [pid for pid in stale_person_ids if pid not in still_used_ids]
            if orphan_ids:
                db.query(Person).filter(
                    Person.id.in_(orphan_ids), Person.me.is_(False)
                ).delete(synchronize_session="fetch")

        # Delete the sessions
        db.query(SessionModel).filter(
            SessionModel.id.in_(stale_session_db_ids)
        ).delete(synchronize_session="fetch")

    # --- Clean stale pipeline join rows ----------------------------------
    # Reassignment (a surviving quote moving between sections/themes) is now
    # handled at import time, where a reused cluster/theme rebuilds its pipeline
    # membership from scratch (see _import_quotes_from_clusters).  This is a
    # defensive belt: drop any pipeline join whose quote no longer exists.
    surviving_clusters = (
        db.query(ScreenCluster)
        .filter_by(project_id=project.id, created_by="pipeline")
        .all()
    )
    for cluster in surviving_clusters:
        # Get all pipeline-assigned joins for this cluster
        pipeline_cqs = (
            db.query(ClusterQuote)
            .filter_by(cluster_id=cluster.id, assigned_by="pipeline")
            .all()
        )
        for cq in pipeline_cqs:
            # If the quote no longer exists, remove the join
            quote = db.get(Quote, cq.quote_id)
            if not quote:
                db.delete(cq)

    surviving_themes = (
        db.query(ThemeGroup)
        .filter_by(project_id=project.id, created_by="pipeline")
        .all()
    )
    for theme in surviving_themes:
        pipeline_tqs = (
            db.query(ThemeQuote)
            .filter_by(theme_id=theme.id, assigned_by="pipeline")
            .all()
        )
        for tq in pipeline_tqs:
            quote = db.get(Quote, tq.quote_id)
            if not quote:
                db.delete(tq)
