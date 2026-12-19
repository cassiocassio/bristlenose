"""Delete Session: one interview out of a study, on purpose (docs/design-delete-session.md).

The researcher's act, and the consent-withdrawal path. One call deletes the session's
transcript, quotes, curation and record and everything Bristlenose made from it, and moves
every file the session was made from to the Trash. A file that won't go to the Trash is
moved into ``Deleted by Bristlenose`` at the top of the project folder instead, which the
file scan never walks (``s01_ingest.DELETED_DIR_NAME``). No run, no model call.

Two steps, so a confirmation can say exactly what will go:

- :func:`prepare` moves nothing. It finds the session's files the way a run would (ingest's
  grouping, then the session registry), counts the work that goes with it, says why it
  can't be done now if it can't, and returns a digest of what it found.
- :func:`delete` takes the session id and that digest. If the folder no longer matches the
  digest it refuses: a stale yes never moves files the researcher didn't see listed.

**Order, crash-safe.** The files move first, with a journal
(``.bristlenose/session-deletion.json``) that records each destination as it goes: if one
file will go nowhere, the ones already moved are moved back and nothing has changed. Then
Bristlenose's own files of the session go, the session is stamped ``removed_by_run_at``
(step 3a: written by the researcher's removal) and the study is imported again, so the
importer's own cleanup deletes every row of it, as it does for a removed recording. A
start finds an unfinished journal and finishes it (:func:`finish_unfinished`): moved back if
the moving was cut off, carried through if the purge was.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import logging
import os
import re
import shutil
import stat
import tempfile
from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from bristlenose.curation_counts import CurationCounts
from bristlenose.stages.s01_ingest import DELETED_DIR_NAME as DELETED_DIR_NAME  # re-exported

logger = logging.getLogger(__name__)

JOURNAL_NAME = "session-deletion.json"
JOURNAL_VERSION = 1

#: Why a delete can't go ahead now. Codes, not sentences: each surface words them.
REFUSE_UNKNOWN = "unknown_session"
REFUSE_RUNNING = "run_in_progress"
REFUSE_BUSY = "work_in_progress"
#: Another delete is going on in this serve (its own refusal: the wording differs from a paid pass).
REFUSE_DELETING = "delete_in_progress"
REFUSE_CHANGED = "files_changed"
REFUSE_UNFINISHED = "unfinished_delete"

#: Report files that carry every participant's words and that the next Analyse writes again.
_STATIC_REPORT_GLOBS = ("bristlenose-*-report.html", "bristlenose-*-report.md",
                        "analysis.html", "codebook.html")

_SID = re.compile(r"s[1-9]\d*")


class DeletionRefusedError(Exception):
    """The delete didn't start; nothing changed. ``code`` is one of the ``REFUSE_*``."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class DeletionFailedError(Exception):
    """A file would go neither to the Trash nor to the bin folder; the others were moved back.

    ``stranded`` is True when some couldn't be: the journal stays, and the next start tries again.
    """

    def __init__(self, message: str, *, stranded: bool = False) -> None:
        super().__init__(message)
        self.stranded = stranded


class DeleteInProgressError(RuntimeError):
    """Another process is deleting a session from this study now: its journal is live."""


@dataclass(frozen=True)
class SessionFile:
    path: Path
    #: Relative to the project folder, with forward slashes: what the sheet lists.
    rel: str
    #: A file ingest set aside (a copy, or one added after the session was analysed).
    set_aside: bool = False


@dataclass
class Preview:
    session_id: str
    session_number: int
    files: list[SessionFile]
    quotes: int
    #: Nil when the database could not be read: the sheet says so, as Re-analyse's does.
    counts: CurationCounts | None
    last_session: bool
    refusal: str | None
    digest: str


@dataclass
class Outcome:
    session_id: str
    trashed: list[str] = field(default_factory=list)
    binned: list[str] = field(default_factory=list)


# ── finding the session ─────────────────────────────────────────────────


def output_dir_of(project_dir: Path) -> Path:
    from bristlenose.output_paths import project_output_dir

    return project_output_dir(project_dir)


def _journal_path(output_dir: Path) -> Path:
    return output_dir / ".bristlenose" / JOURNAL_NAME


def known_sessions(output_dir: Path) -> set[str]:
    """Every session id the study holds anywhere: database, registry, transcripts."""
    sids: set[str] = set()
    db_file = output_dir / ".bristlenose" / "bristlenose.db"
    if db_file.is_file():
        import sqlite3

        from bristlenose.server.study_format import read_only_uri

        try:
            con = sqlite3.connect(read_only_uri(db_file), uri=True)
            try:
                sids.update(r[0] for r in con.execute("SELECT session_id FROM sessions"))
            finally:
                con.close()
        except sqlite3.Error:
            logger.warning("could not read the study's sessions", exc_info=True)
    try:
        from bristlenose.session_registry import SessionRegistry

        sids.update(SessionRegistry.load(output_dir).sessions.values())
    except ValueError:
        pass  # an unreadable registry: the run refuses it loudly, not this
    for folder in ("transcripts-raw", "transcripts-cooked"):
        d = output_dir / folder
        if d.is_dir():
            sids.update(p.stem for p in d.glob("s*.txt"))
    # A tombstone (``deleted:sN``) names a session that is already gone.
    return {s for s in sids if _SID.fullmatch(s)} - _tombstoned(output_dir)


def _tombstoned(output_dir: Path) -> set[str]:
    try:
        from bristlenose.session_registry import SessionRegistry

        reg = SessionRegistry.load(output_dir)
    except ValueError:
        return set()
    return {v for k, v in reg.sessions.items() if k.startswith(TOMBSTONE_PREFIX)}


def _session_files(project_dir: Path, output_dir: Path, session_id: str) -> list[SessionFile]:
    """The files a run would take this session from, set-aside ones included.

    Ingest's grouping and the registry, as a run applies them, read-only (nothing saved).
    A Zoom local folder's other files (a chat log, a second track nobody reads) go with it
    when no other session has a file in that folder.
    """
    from bristlenose.manifest import load_manifest
    from bristlenose.pipeline import _may_order_by_start, _set_aside_late_files
    from bristlenose.session_registry import SessionRegistry
    from bristlenose.stages.s01_ingest import _zoom_local_dir_of, ingest
    from bristlenose.utils.fs import is_os_metadata

    sessions = ingest(project_dir, order_by_start=_may_order_by_start(output_dir))
    if not sessions:
        return []
    registry = SessionRegistry.load(output_dir)
    sessions = registry.apply(sessions, project_dir, fetch=False)
    _set_aside_late_files(sessions, load_manifest(output_dir), project_dir, registry)
    mine = next((s for s in sessions if s.session_id == session_id), None)
    if mine is None:
        return []
    out_real = output_dir.resolve()
    others = {f.path.resolve() for s in sessions if s is not mine for f in s.files}

    def inside_output(p: Path) -> bool:
        return p.resolve().is_relative_to(out_real)

    picked: dict[Path, SessionFile] = {}
    for f in mine.files:
        if inside_output(f.path):
            continue
        picked[f.path.resolve()] = SessionFile(f.path, _rel(f.path, project_dir), f.error is not None)
    zoom_dirs = {
        f.path.parent for f in mine.files if _zoom_local_dir_of(f.path, project_dir) is not None
    }
    for folder in zoom_dirs:
        try:
            entries = sorted(folder.iterdir())
        except OSError:
            continue
        if any(p.parent == folder for p in others):
            continue
        for p in entries:
            r = p.resolve()
            if (p.is_file() and not p.is_symlink() and not p.name.startswith(".")
                    and not is_os_metadata(p) and r not in picked and not inside_output(p)):
                picked[r] = SessionFile(p, _rel(p, project_dir), True)
    return sorted(picked.values(), key=lambda sf: sf.rel)


def _rel(path: Path, project_dir: Path) -> str:
    try:
        return path.relative_to(project_dir).as_posix()
    except ValueError:
        return path.name


def _identity(path: Path) -> dict[str, Any] | None:
    """What makes the file at ``path`` this file and not another one put there since.

    Taken from the entry itself (a link is the link), so recovery bins a recorded path only
    while it still names what the delete saw (review, 19 Dec 2026).
    """
    try:
        st = path.lstat()
    except OSError:
        return None
    return {"dir": stat.S_ISDIR(st.st_mode), "size": st.st_size,
            "mtime_ns": st.st_mtime_ns, "ino": st.st_ino}


def _recorded_file(project_dir: Path, sf: SessionFile) -> dict[str, Any]:
    return {"path": str(sf.path), "rel": sf.rel,
            "under_root": sf.path.is_relative_to(project_dir),
            "set_aside": sf.set_aside, "id": _identity(sf.path)}


def _digest(session_id: str, files: list[SessionFile]) -> str:
    h = hashlib.sha256(session_id.encode())
    for sf in files:
        try:
            st = sf.path.stat()
            stamp = f"{st.st_size}:{st.st_mtime_ns}"
        except OSError:
            stamp = "gone"
        h.update(f"\0{sf.rel}\0{stamp}".encode())
    return h.hexdigest()[:32]


def _run_in_progress(output_dir: Path) -> bool:
    from bristlenose.run_condition import RunStateEnum, pid_file_liveness, read_condition

    try:
        cond = read_condition(output_dir, pid_file_liveness(output_dir))
    except Exception:
        logger.warning("could not read the run condition; refusing to delete", exc_info=True)
        return True
    return cond.latest is not None and cond.latest.state == RunStateEnum.IN_PROGRESS


def _quote_count(output_dir: Path, session_id: str) -> int:
    db_file = output_dir / ".bristlenose" / "bristlenose.db"
    if db_file.is_file():
        import sqlite3

        from bristlenose.server.study_format import read_only_uri

        try:
            con = sqlite3.connect(read_only_uri(db_file), uri=True)
            try:
                row = con.execute(
                    "SELECT COUNT(*) FROM quotes WHERE project_id = 1 AND session_id = ?",
                    (session_id,),
                ).fetchone()
                return int(row[0])
            finally:
                con.close()
        except Exception:
            logger.warning("could not count the session's quotes", exc_info=True)
    data = _read_json(output_dir / ".bristlenose" / "intermediate" / "extracted_quotes.json")
    if isinstance(data, list):
        return sum(1 for q in data if isinstance(q, dict) and q.get("session_id") == session_id)
    return 0


def prepare(
    project_dir: Path, session_id: str, *, busy_kinds: Iterable[str] = (),
) -> Preview:
    """What deleting ``session_id`` would do. Moves nothing, writes nothing."""
    from bristlenose import curation_counts

    output_dir = output_dir_of(project_dir)
    known = known_sessions(output_dir)
    refusal: str | None = None
    kinds = list(busy_kinds)
    if session_id not in known:
        refusal = REFUSE_UNKNOWN
    elif "delete" in kinds:
        # Before the journal check: a delete in flight has written its own journal.
        refusal = REFUSE_DELETING
    elif _journal_path(output_dir).exists():
        refusal = REFUSE_UNFINISHED
    elif _run_in_progress(output_dir):
        refusal = REFUSE_RUNNING
    elif kinds:
        refusal = REFUSE_BUSY
    files = _session_files(project_dir, output_dir, session_id) if refusal != REFUSE_UNKNOWN else []
    return Preview(
        session_id=session_id,
        session_number=int(session_id[1:]) if _SID.fullmatch(session_id) else 0,
        files=files,
        quotes=_quote_count(output_dir, session_id) if refusal != REFUSE_UNKNOWN else 0,
        counts=curation_counts.read(output_dir, session_id),
        last_session=known == {session_id},
        refusal=refusal,
        digest=_digest(session_id, files),
    )


# ── moving the files ────────────────────────────────────────────────────


TrashFn = Callable[[Path], Path]


def system_trash(path: Path) -> Path:
    """Move ``path`` to the Trash of its volume; return where it went. Raises if it won't go.

    The Mac's own ``FileManager.trashItem``, through PyObjC (the app's sidecar ships it).
    The probe of 17 Dec 2026 moved files from the internal disk, an external drive, iCloud
    Drive, Dropbox and OneDrive; asking first whether a volume has a Trash said "no" for three
    of those, so the only check is to try.
    """
    try:
        from Foundation import NSURL, NSFileManager
    except ImportError as exc:
        raise OSError("no system Trash here") from exc
    ok, result, err = NSFileManager.defaultManager().trashItemAtURL_resultingItemURL_error_(
        NSURL.fileURLWithPath_(str(path)), None, None,
    )
    if not ok or result is None:
        raise OSError(str(err) if err is not None else "the Trash refused it")
    return Path(str(result.path()))


def has_system_trash() -> bool:
    """Whether :func:`system_trash` can work here (the Mac, with PyObjC)."""
    try:
        import Foundation  # noqa: F401
    except ImportError:
        return False
    return True


def _bin_destination(project_dir: Path, rel: str) -> Path:
    """Where a file goes in the bin folder: its own relative path, never over another file."""
    dest = project_dir / DELETED_DIR_NAME / rel
    n = 2
    while _present(dest):
        stem, suffix = Path(rel).stem, Path(rel).suffix
        dest = (project_dir / DELETED_DIR_NAME / rel).with_name(f"{stem} {n}{suffix}")
        n += 1
    return dest


def _move_to_bin(project_dir: Path, sf: SessionFile) -> Path:
    dest = _bin_destination(project_dir, sf.rel)
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(sf.path), str(dest))
    return dest


def _present(path: Path) -> bool:
    """Whether something is at ``path``: a link counts, whether or not its target is there.

    One test for every move and every look back (review, 19 Dec 2026): ``exists()`` alone
    follows a link, so a link put back whose target was then unplugged read as lost.
    """
    return path.exists() or path.is_symlink()


def _move_back(source: Path, dest: Path) -> bool:
    """Put a moved file back where it was, never over a file that is there now."""
    if _present(source):
        logger.warning("a file is back at its old place already; leaving the moved copy alone")
        return False
    if not _present(dest):
        return False
    source.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(dest), str(source))
    return True


# ── the journal ─────────────────────────────────────────────────────────


def _write_journal(output_dir: Path, data: dict[str, Any]) -> None:
    path = _journal_path(output_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    _atomic_write_text(path, json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def _atomic_write_text(path: Path, text: str) -> None:
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


# ── deleting ────────────────────────────────────────────────────────────


def delete(
    project_dir: Path,
    session_id: str,
    digest: str,
    *,
    busy_kinds: Iterable[str] = (),
    trash: TrashFn | None = system_trash,
    db_factory: Callable[[], Any] | None = None,
) -> Outcome:
    """Delete the session, if the folder still matches the preview's ``digest``.

    ``trash`` None sends every file to the bin folder (a CLI without the Mac's Trash).
    ``db_factory`` is the serve's own session factory; without it the study's database is
    opened here (the CLI), and upgraded under the rulebook like any opening, before any
    file moves: a database that won't open raises its own refusal (``init_db``'s) with
    nothing changed, never after the files have gone.
    Raises :class:`DeletionRefusedError` with nothing changed, or :class:`DeletionFailedError` with
    every moved file moved back.
    """
    from bristlenose.utils import study_lock

    output_dir = output_dir_of(project_dir)
    # Taken, then looked: every check runs under the study's lock, which a starting run holds
    # shared and a recovery exclusive, so nothing they do can fall between a look and the
    # first move (found by review, 19 Dec 2026). Never waited for: a run holds it for hours.
    with study_lock.exclusive(output_dir, wait=0) as taken:
        if not taken:
            # Which words, only: the lock has decided.
            raise DeletionRefusedError(
                REFUSE_DELETING if _journal_path(output_dir).exists() else REFUSE_RUNNING
            )
        _refuse_if_report_set_aside(output_dir)
        preview = prepare(project_dir, session_id, busy_kinds=busy_kinds)
        if preview.refusal is not None:
            raise DeletionRefusedError(preview.refusal)
        if digest != preview.digest:
            raise DeletionRefusedError(REFUSE_CHANGED)
        engine = None
        if db_factory is None:
            # Found 18 Dec 2026: a damaged database was opened only after the move, so the
            # files went to the Trash, the outputs were purged and the rows stayed.
            engine, db_factory = _open_study_db(output_dir)
        try:
            if db_factory is not None:
                _refuse_if_changed_elsewhere(db_factory)
            _seed_registry_if_absent(project_dir, output_dir, db_factory)
            return _delete_opened(project_dir, output_dir, session_id, preview, trash, db_factory)
        finally:
            if engine is not None:
                engine.dispose()


def _seed_registry_if_absent(
    project_dir: Path, output_dir: Path, db_factory: Callable[[], Any] | None,
) -> None:
    """Write down a study's numbering before its first delete, if no registry holds it yet.

    Found by review, confirmed with a real `transcribe` (19 Dec 2026): in a study analysed
    before ``sessions.json``, the delete wrote a registry holding only its tombstone, so the
    next run numbered the survivors after it, and one interview's transcript and curation went
    onto another's number. The numbering a run would give is recorded now, before any file
    moves, and only if it agrees with the database's sessions and their files; otherwise the
    delete refuses rather than guess. Written before the journal: a crash after it leaves a
    registry that says what the study already is, which a run would have written anyway.
    """
    from bristlenose.pipeline import _may_order_by_start
    from bristlenose.session_registry import SessionRegistry, registry_path
    from bristlenose.stages.s01_ingest import ingest

    if registry_path(output_dir).exists():
        return
    recorded = _recorded_numbering(project_dir, db_factory) if db_factory is not None else {}
    registry = SessionRegistry.load(output_dir)
    sessions = registry.apply(
        ingest(project_dir, order_by_start=_may_order_by_start(output_dir)), project_dir,
        fetch=False,
    )
    found = {s.session_id: {f.path.resolve() for f in s.files} for s in sessions}
    if not recorded or set(found) != set(recorded) or any(
        not paths or not paths <= found[sid] for sid, paths in recorded.items()
    ):
        logger.warning("the study's numbering can't be established; the delete refuses")
        raise DeletionRefusedError(REFUSE_CHANGED)
    registry.save()


def _recorded_numbering(
    project_dir: Path, db_factory: Callable[[], Any],
) -> dict[str, set[Path]]:
    """Each session the database holds, with the files it was imported from."""
    from bristlenose.server.models import Session as SessionRow
    from bristlenose.server.models import SourceFile

    db = db_factory()
    try:
        out: dict[str, set[Path]] = {}
        for row in db.query(SessionRow).all():
            paths = out.setdefault(row.session_id, set())
            for f in db.query(SourceFile).filter_by(session_id=row.id):
                p = Path(f.path)
                paths.add((p if p.is_absolute() else project_dir / p).resolve())
        return out
    finally:
        db.close()


def _refuse_if_report_set_aside(output_dir: Path) -> None:
    """Put back a report a crashed Re-analyse set aside, then refuse, whatever came of it.

    Found by measuring row 61 (19 Dec 2026): with the report set aside, the study on disk is
    the dead run's partial output, so a delete purged that, and the next start put the report
    back with the session in it. Under the study's lock no run is live (a run holds it shared
    from before its stash), so the run's own reclaim is safe here. The confirmation was built
    from the tree that has just changed, so this delete refuses; the retry previews the report.
    """
    from bristlenose.utils import output_backup

    if not output_backup.backup_path_for(output_dir).exists():
        return
    try:
        output_backup.reclaim_stale(output_dir)
    except Exception:
        logger.warning("could not put back a report set aside before a delete", exc_info=True)
    raise DeletionRefusedError(REFUSE_CHANGED)


def _refuse_if_changed_elsewhere(db_factory: Callable[[], Any]) -> None:
    """Raise ``StudyChangedElsewhereError`` before any file moves, if another build upgraded
    the study under this one: the commit guard refuses too, but only once the files have
    gone and the outputs are purged (found by review, 19 Dec 2026)."""
    from bristlenose.server.db import refuse_if_changed_elsewhere

    db = db_factory()
    try:
        refuse_if_changed_elsewhere(db)
    finally:
        db.close()


def _open_study_db(output_dir: Path) -> tuple[Any, Callable[[], Any] | None]:
    """Open the study's database for a delete, or ``(None, None)`` when it was never made."""
    db_file = output_dir / ".bristlenose" / "bristlenose.db"
    if not db_file.is_file():
        return None, None
    from sqlalchemy.orm import sessionmaker

    from bristlenose.server.db import get_engine, init_db, sqlite_url

    engine = get_engine(sqlite_url(db_file))
    try:
        init_db(engine)
    except BaseException:
        engine.dispose()
        raise
    return engine, sessionmaker(bind=engine)


def _delete_opened(
    project_dir: Path, output_dir: Path, session_id: str, preview: Preview,
    trash: TrashFn | None, db_factory: Callable[[], Any] | None,
) -> Outcome:
    journal: dict[str, Any] = {
        "version": JOURNAL_VERSION, "session_id": session_id, "state": "moving",
        # Everything the session is, as the preview found it: recovery moves these and nothing
        # else, never asking the folder again once files have left it (review, 19 Dec 2026).
        # Each with its identity, and found again under the study's own folder, wherever
        # that is when recovery runs.
        "files": [_recorded_file(project_dir, sf) for sf in preview.files],
        "moves": [],
    }
    _write_journal(output_dir, journal)
    outcome = Outcome(session_id)
    try:
        for sf in preview.files:
            # Named before it moves, so a crash mid-move leaves no file nobody knows of.
            move: dict[str, Any] = {"from": str(sf.path), "to": None, "where": None}
            journal["moves"].append(move)
            _write_journal(output_dir, journal)
            where, dest = _move_one(project_dir, sf, trash)
            move.update({"to": str(dest), "where": where})
            _write_journal(output_dir, journal)
            (outcome.trashed if where == "trash" else outcome.binned).append(sf.rel)
    except Exception as exc:
        if _undo_moves(journal["moves"]):
            # Some files couldn't be put back: keep the journal, so the next start tries
            # again and the folder isn't read as the whole session.
            raise DeletionFailedError(
                f"{exc}; some files could not be moved back", stranded=True,
            ) from exc
        _journal_path(output_dir).unlink(missing_ok=True)
        raise DeletionFailedError(str(exc)) from exc
    journal["state"] = "purging"
    _write_journal(output_dir, journal)
    # A purge that raises leaves its journal for the next start, which may finish it as soon
    # as this delete lets go of the study's lock.
    _finish_purge(project_dir, output_dir, session_id, db_factory, expect=journal)
    logger.info(
        "deleted session %s: %d file(s) to the Trash, %d to the bin folder",
        session_id, len(outcome.trashed), len(outcome.binned),
    )
    return outcome


def _move_one(project_dir: Path, sf: SessionFile, trash: TrashFn | None) -> tuple[str, Path]:
    if trash is not None:
        try:
            return "trash", trash(sf.path)
        except OSError:
            logger.info("a file wouldn't go to the Trash; moving it to the bin folder")
    return "bin", _move_to_bin(project_dir, sf)


def _undo_moves(moves: list[dict[str, Any]]) -> list[str]:
    """Put every moved file back. Returns the files still away from their place."""
    stranded: list[str] = []
    for m in reversed(moves):
        source = Path(str(m.get("from")))
        if not m.get("to"):
            # Cut off mid-move: either it never left, or it went somewhere unrecorded.
            if not _present(source):
                stranded.append(source.name)
            continue
        try:
            if not _move_back(source, Path(str(m["to"]))) and not _present(source):
                stranded.append(source.name)
        except OSError:
            logger.warning("could not move a file back after a failed delete", exc_info=True)
            stranded.append(source.name)
    if stranded:
        logger.warning("%d file(s) of a failed delete could not be moved back", len(stranded))
    return stranded


def _can_undo(moves: list[dict[str, Any]]) -> bool:
    """Whether every file a delete moved is either back already or still where it went."""
    for m in moves:
        source = Path(str(m.get("from")))
        if _present(source):
            continue
        to = m.get("to")
        if not to or not _present(Path(str(to))):
            return False
    return True


def _rewrite_journal_if(output_dir: Path, expect: dict[str, Any], new: dict[str, Any]) -> bool:
    """Write ``new`` only over the journal ``expect`` that was read, as :func:`_unlink_if`.

    Narrows, not exclusion: where there is no flock (the fail-open ruling) a recovery is best
    effort, and this keeps a stale one from writing over a newer delete's journal (review,
    19 Dec 2026). The study's lock is what excludes.
    """
    if _read_json(_journal_path(output_dir)) != expect:
        logger.info("the delete journal changed while it was being finished; left in place")
        return False
    _write_journal(output_dir, new)
    return True


def _finish_forward(
    project_dir: Path, output_dir: Path, path: Path, data: dict[str, Any],
) -> dict[str, Any] | None:
    """Move the recorded files still in place to the bin folder; return the journal to purge.

    Returns None, having done nothing more, if the journal is no longer the one read.
    Marked ``forward`` first, so a crash here, or a file that comes back later, never turns
    the delete back with half its files gone. A file that won't move is left where it is,
    and the delete goes on: it is no reason to keep the study refusing runs.
    """
    read, data = data, {**data, "forward": True}
    if not _rewrite_journal_if(output_dir, read, data):
        return None
    sid = str(data["session_id"])
    for f in data["files"]:
        rel = str(f["rel"])
        # Under the study's folder as it is now: the delete may have been made through a
        # link since removed, or the study moved (review, 19 Dec 2026).
        source = project_dir / rel if f.get("under_root") else Path(str(f["path"]))
        if not _present(source):
            continue  # moved by the delete, or gone
        if _identity(source) != f["id"]:
            # Something else is at that path now: never the session's to move.
            logger.warning("a file of a deleted session was replaced since; left in place")
            continue
        sf = SessionFile(source, rel, bool(f.get("set_aside")))
        try:
            _move_to_bin(project_dir, sf)
        except OSError:
            logger.warning("a file of a deleted session wouldn't move; left in place",
                           exc_info=True)
    read, data = data, {**data, "state": "purging"}
    if not _rewrite_journal_if(output_dir, read, data):
        return None
    logger.info("a delete of %s whose files couldn't all go back is being finished", sid)
    return data


def _names_its_files(data: dict[str, Any]) -> bool:
    """Whether the journal records the session's files, each with where and what it was."""
    files = data.get("files")
    return isinstance(files, list) and bool(files) and all(
        isinstance(f, dict) and f.get("path") and f.get("rel") and isinstance(f.get("id"), dict)
        for f in files
    )


def has_unfinished(output_dir: Path) -> bool:
    """Whether a delete left its journal: cheap, and taken under no lock."""
    return _journal_path(output_dir).exists()


def settle_shared(
    project_dir: Path, output_dir: Path, take: Callable[[], bool], drop: Callable[[], None],
    *, db_factory: Callable[[], Any] | None = None, wait: float = 60.0, attempts: int = 3,
) -> str | None:
    """Take a shared hold on the study's lock with no delete half-done under it.

    ``take`` takes the hold (False on contention) and ``drop`` lets it go. Taken, then
    looked: a journal seen under the hold is finished under the lock exclusive, then the
    hold is taken and the folder looked at again, since another delete may have started
    and died while nothing was held (found by review, 19 Dec 2026). Returns holding, with
    None for a clean study or "stranded" when recovery raised (a delete whose files can't
    go back is finished, never stranded). Raises :class:`DeleteInProgressError`, holding nothing, on contention or when a
    journal is still there after ``attempts`` recoveries.
    """
    for attempt in range(attempts + 1):
        if not take():
            drop()
            raise DeleteInProgressError("a session is being deleted from this study now")
        if not has_unfinished(output_dir):
            return None
        drop()
        if attempt == attempts:
            raise DeleteInProgressError("a delete's journal is still there after recovery")
        try:
            result = finish_unfinished(project_dir, db_factory, wait=wait)
        except DeleteInProgressError:
            raise
        except Exception:
            # The study still opens; the journal stays for a later start to finish.
            logger.exception("could not finish a Delete Session that was cut off")
            result = "stranded"
        if result == "stranded":
            if not take():
                drop()
                raise DeleteInProgressError("a session is being deleted from this study now")
            return "stranded"
    raise AssertionError("unreachable")


@contextlib.contextmanager
def settled(
    project_dir: Path, db_factory: Callable[[], Any] | None = None, *, wait: float = 60.0,
) -> Iterator[str | None]:
    """:func:`settle_shared` for a block: the study's lock held shared until it ends.

    For a serve's import: a delete can't start between the look and the import, nor purge
    what the import has read and then see it recreated (found by review, 19 Dec 2026). A
    running analysis holds the lock shared too, so a start beside one never waits.
    """
    from bristlenose.utils import study_lock

    output_dir = output_dir_of(project_dir)
    stack = contextlib.ExitStack()

    def take() -> bool:
        nonlocal stack
        stack = contextlib.ExitStack()
        return stack.enter_context(study_lock.shared(output_dir, wait))

    try:
        state = settle_shared(project_dir, output_dir, take, lambda: stack.close(),
                              db_factory=db_factory, wait=wait)
    except BaseException:
        stack.close()
        raise
    with stack:
        yield state


def finish_unfinished(
    project_dir: Path, db_factory: Callable[[], Any] | None = None, *, wait: float = 60.0,
) -> str | None:
    """Finish a delete a crash cut off. Returns what was done ("moved_back", "finished") or None.

    Moving cut off: the files go back where they were and the session stays, or, when any
    of them can't, the delete is finished: the rest go to the bin folder and the session
    goes. Purging cut off: carried through, so the session goes. Called by a serve start before it imports,
    and by a run before it scans.

    Under the study's lock, exclusive: a live delete holds it, so a journal read under it is
    one nobody is writing. A holder that outlasts ``wait`` seconds (a delete in another
    process, or a run) raises :class:`DeleteInProgressError` with nothing touched.
    """
    from bristlenose.utils import study_lock

    output_dir = output_dir_of(project_dir)
    path = _journal_path(output_dir)
    with study_lock.exclusive(output_dir, wait) as taken:
        if not taken:
            raise DeleteInProgressError("a session is being deleted from this study now")
        data = _read_json(path)
        if not isinstance(data, dict):
            if path.exists():
                logger.warning("an unreadable delete journal; setting it aside")
                path.replace(path.with_suffix(".unreadable"))
            return None
        return _finish_claimed(project_dir, output_dir, path, data, db_factory)


def _finish_claimed(
    project_dir: Path, output_dir: Path, path: Path, data: dict[str, Any],
    db_factory: Callable[[], Any] | None,
) -> str | None:
    sid = data.get("session_id")
    if not isinstance(sid, str) or not _SID.fullmatch(sid):
        path.replace(path.with_suffix(".unreadable"))
        return None
    if data.get("state") == "moving":
        raw = data.get("moves")
        moves = [m for m in raw if isinstance(m, dict)] if isinstance(raw, list) else []
        if not data.get("forward") and _can_undo(moves) and not _undo_moves(moves):
            _unlink_if(path, data)
            logger.info("a delete of %s was cut off while moving files; moved them back", sid)
            return "moved_back"
        if not _names_its_files(data):
            # No record of the session's files: finishing would have to ask the folder, which
            # has lost some of them. Kept, so the study says a delete is unfinished.
            logger.warning("a cut-off delete of %s names no files; leaving its journal", sid)
            return "stranded"
        # Some files can't go back (the Trash was emptied, a file was removed): the delete
        # is finished instead, as the researcher asked for it. Leaving it kept its journal
        # for good, and every run refused the study after it (owner, 19 Dec 2026).
        _require_registry(output_dir)
        forward = _finish_forward(project_dir, output_dir, path, data)
        if forward is None:
            return None  # another recovery or delete wrote the journal meanwhile
        data = forward
    _finish_purge(project_dir, output_dir, sid, db_factory, expect=data)
    logger.info("finished a delete of %s that was cut off", sid)
    return "finished"


def _require_registry(output_dir: Path) -> None:
    """Refuse to finish a delete in a study whose numbering nobody recorded.

    A tombstone alone would have the next run number every other session after it (review,
    19 Dec 2026). A delete seeds the registry before it moves anything, so only a journal
    from before that, or a registry removed by hand, gets here: nothing more is moved or
    purged, the journal stays, and the study refuses, rather than renumber.
    """
    from bristlenose.session_registry import registry_path

    if not registry_path(output_dir).exists():
        raise RuntimeError("the study has no session registry to record the delete in")


def _finish_purge(
    project_dir: Path, output_dir: Path, session_id: str, db_factory: Callable[[], Any] | None,
    *, expect: dict[str, Any],
) -> None:
    """Everything after the files moved. Each step can run again, so a crash just repeats it.

    ``expect`` is the journal this purge acts on: only that one is removed at the end, never
    one a new delete wrote meanwhile.
    """
    _require_registry(output_dir)
    purge_outputs(output_dir, session_id)
    _delete_rows(project_dir, output_dir, session_id, db_factory)
    # A background pass (scene strips, Screens) that was reading the session's recording
    # may have written its file since; it is not a busy kind, so sweep once more.
    _purge_per_session_files(output_dir, session_id)
    _unlink_if(_journal_path(output_dir), expect)


def _unlink_if(path: Path, expect: dict[str, Any]) -> None:
    """Remove the journal only if it is still the one acted on."""
    if _read_json(path) == expect:
        path.unlink(missing_ok=True)
    else:
        logger.info("the delete journal changed while it was being finished; left in place")


# ── Bristlenose's own files of the session ──────────────────────────────

TOMBSTONE_PREFIX = "deleted:"


def _purge_per_session_files(output_dir: Path, session_id: str) -> None:
    from bristlenose.pipeline import _PER_SESSION_DIRS, _PER_SESSION_FILE_RE

    for rel in _PER_SESSION_DIRS:
        folder = output_dir / rel
        if not folder.is_dir():
            continue
        for p in folder.iterdir():
            m = _PER_SESSION_FILE_RE.match(p.name)
            if p.is_file() and m is not None and m.group(1) == session_id:
                p.unlink(missing_ok=True)


def purge_outputs(output_dir: Path, session_id: str) -> None:
    _purge_per_session_files(output_dir, session_id)
    _purge_screens_export(output_dir, session_id)
    hashes = _purge_intermediates(output_dir, session_id)
    _purge_people(output_dir, session_id)
    _purge_registry(output_dir, session_id)
    _purge_manifests(output_dir, session_id, hashes)
    # Neither says which session a line came from. The summary lists original personal
    # data; the next redacting run writes it again. The feed is the in-run animation's.
    for name in ("pii_summary.txt", "shoal-feed.jsonl"):
        (output_dir / ".bristlenose" / name).unlink(missing_ok=True)
    for pattern in _STATIC_REPORT_GLOBS:
        for p in output_dir.glob(pattern):
            p.unlink(missing_ok=True)


def _purge_screens_export(output_dir: Path, session_id: str) -> None:
    from bristlenose.screen_text.export_folder import FOLDER, prune_removed_sessions, read_manifest

    _files, sessions = read_manifest(output_dir / FOLDER)
    keep = set(sessions.values()) - {session_id}
    prune_removed_sessions(output_dir, keep)


def _drop_session(value: Any, sid: str) -> tuple[Any, bool]:
    """``value`` without the session: list items that carry its id, map entries keyed by it."""
    changed = False
    if isinstance(value, list):
        out = []
        for item in value:
            # ``session_id`` in stage outputs; ``session`` in the discussion record's turns,
            # quotes and asks.
            if isinstance(item, dict) and sid in (item.get("session_id"), item.get("session")):
                changed = True
                continue
            new, c = _drop_session(item, sid)
            changed |= c
            # A section or theme left with no quotes goes too: the report never shows one.
            if (c and isinstance(item, dict) and isinstance(item.get("quotes"), list)
                    and item["quotes"] and isinstance(new, dict) and not new.get("quotes")
                    and ("screen_label" in item or "theme_label" in item)):
                continue
            out.append(new)
        return out, changed
    if isinstance(value, dict):
        out_d = {}
        for k, v in value.items():
            if k == sid:
                changed = True
                continue
            if k == "sessions" and isinstance(v, list):
                # The discussion record lists its sessions by ``id``.
                kept = [i for i in v if not (isinstance(i, dict) and i.get("id") == sid)]
                if len(kept) != len(v):
                    changed = True
                    v = kept
            new, c = _drop_session(v, sid)
            changed |= c
            out_d[k] = new
        return out_d, changed
    return value, False


def _purge_intermediates(output_dir: Path, session_id: str) -> dict[str, str]:
    """Filter the session out of every stage output; returns {old hash: new hash}.

    The manifest holds each file's hash and the next run trusts a cache only if it still
    matches, so the swap keeps the other sessions' paid work trusted.
    """
    from bristlenose.hashing import hash_bytes

    inter = output_dir / ".bristlenose" / "intermediate"
    if not inter.is_dir():
        return {}
    before: dict[str, bytes] = {}
    for p in sorted(inter.glob("*.json")):
        if p.name == "metadata.json":
            continue
        try:
            before[p.name] = p.read_bytes()
        except OSError:
            continue
    after = dict(before)
    for name, raw in before.items():
        try:
            data = json.loads(raw)
        except ValueError:
            continue
        new, changed = _drop_session(data, session_id)
        if name == "discussion.json" and isinstance(new, dict) and changed:
            new = _refresh_discussion(inter, new)
        if changed:
            text = json.dumps(new, indent=2, ensure_ascii=False) + "\n"
            _atomic_write_text(inter / name, text)
            after[name] = text.encode("utf-8")
    swaps = {hash_bytes(before[n]): hash_bytes(after[n]) for n in before if before[n] != after[n]}
    # cluster_and_group records one hash of both files together.
    pair = ("screen_clusters.json", "theme_groups.json")
    if all(n in before for n in pair):
        old = hash_bytes(b"".join(before[n] for n in pair))
        new_h = hash_bytes(b"".join(after[n] for n in pair))
        if old != new_h:
            swaps[old] = new_h
    return swaps


def _refresh_discussion(inter: Path, record: dict[str, Any]) -> dict[str, Any]:
    """Keep the discussion record matched to the quotes it was built from, now one fewer."""
    raw = _read_json(inter / "extracted_quotes.json")
    if not isinstance(raw, list) or not record.get("quotes_sha"):
        return record
    try:
        from bristlenose.discussion.stage import quotes_sha
        from bristlenose.models import ExtractedQuote

        kept = [q for q in raw if isinstance(q, dict)]
        record["quotes_sha"] = quotes_sha([ExtractedQuote.model_validate(q) for q in kept])
    except Exception:
        logger.warning("could not re-key the discussion record", exc_info=True)
    return record


def _purge_people(output_dir: Path, session_id: str) -> None:
    """Drop the session's participants from people.yaml. A moderator's entry is shared."""
    from bristlenose.people import UnreadablePeopleFileError, load_people_file, write_people_file

    try:
        people = load_people_file(output_dir)
    except UnreadablePeopleFileError:
        logger.warning("people.yaml can't be read; its entries for the session stay")
        return
    if people is None:
        return
    gone = [pid for pid, e in people.participants.items()
            if pid.startswith("p") and e.computed.session_id == session_id]
    if not gone:
        return
    for pid in gone:
        del people.participants[pid]
    write_people_file(people, output_dir)


def _purge_registry(output_dir: Path, session_id: str) -> None:
    """Forget the session's files, speakers and start, and keep its number from being reused."""
    from bristlenose.session_registry import (
        FP_PREFIX,
        SessionRegistry,
        _name_carry_key,
        carried_starts_path,
    )

    try:
        reg = SessionRegistry.load(output_dir)
    except ValueError:
        logger.warning("the session registry can't be read; it keeps the session's entries")
        return
    keys = [k for k, v in reg.sessions.items() if v == session_id]
    tomb = TOMBSTONE_PREFIX + session_id
    if keys == [tomb] and session_id not in reg.speakers:
        return
    for k in keys:
        del reg.sessions[k]
        if k.startswith(FP_PREFIX):
            reg.hints.pop(k, None)
    # The number stays taken: new sessions are numbered after the highest one held.
    reg.sessions[tomb] = session_id
    reg.speakers.pop(session_id, None)
    reg.pins.pop(session_id, None)
    reg.starts.pop(session_id, None)
    reg.save()
    carried = carried_starts_path(output_dir)
    data = _read_json(carried)
    if isinstance(data, dict):
        # A carried start is keyed by the bare fingerprint, or by a name's carry key.
        drop = {k[len(FP_PREFIX):] for k in keys if k.startswith(FP_PREFIX)} | {
            _name_carry_key(k) for k in keys if not k.startswith(FP_PREFIX)}
        starts = data.get("starts")
        target = starts if isinstance(starts, dict) else data
        if any(k in target for k in drop):
            for k in drop:
                target.pop(k, None)
            _atomic_write_text(carried, json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def _purge_manifests(output_dir: Path, session_id: str, swaps: dict[str, str]) -> None:
    for name in ("pipeline-manifest.json", "pipeline-manifest.resume.json"):
        path = output_dir / ".bristlenose" / name
        data = _read_json(path)
        if not isinstance(data, dict) or not isinstance(data.get("stages"), dict):
            continue
        changed = False
        for stage in data["stages"].values():
            if not isinstance(stage, dict):
                continue
            if stage.get("content_hash") in swaps:
                stage["content_hash"] = swaps[stage["content_hash"]]
                changed = True
            sessions = stage.get("sessions")
            if isinstance(sessions, dict):
                if session_id in sessions:
                    del sessions[session_id]
                    changed = True
                for rec in sessions.values():
                    if isinstance(rec, dict) and rec.get("content_hash") in swaps:
                        rec["content_hash"] = swaps[rec["content_hash"]]
                        changed = True
        if changed:
            _atomic_write_text(path, json.dumps(data, indent=2, ensure_ascii=False) + "\n")


# ── the study's rows ────────────────────────────────────────────────────


def _delete_rows(
    project_dir: Path, output_dir: Path, session_id: str, db_factory: Callable[[], Any] | None,
) -> None:
    db_file = output_dir / ".bristlenose" / "bristlenose.db"
    if db_factory is None and not db_file.is_file():
        return  # never imported: no rows
    engine = None
    if db_factory is None:
        from sqlalchemy.orm import sessionmaker

        from bristlenose.server.db import get_engine, init_db, sqlite_url

        engine = get_engine(sqlite_url(db_file))
        init_db(engine)
        db_factory = sessionmaker(bind=engine)
    try:
        db = db_factory()
        try:
            _stamp_and_clean(db, project_dir, session_id)
            _scrub_signals(db)
        finally:
            db.close()
        _vacuum(engine if engine is not None else _bind_of(db_factory))
    finally:
        if engine is not None:
            engine.dispose()


def _bind_of(db_factory: Callable[[], Any]) -> Any:
    db = db_factory()
    try:
        return db.get_bind()
    finally:
        db.close()


def _stamp_and_clean(db: Any, project_dir: Path, session_id: str) -> None:
    """Stamp the session as removed and import, so the importer's cleanup deletes its rows.

    With no transcripts left (the last session) the import keeps everything, since that
    looks like a half-copied folder, so its cleanup is called directly with no sessions.
    """
    from sqlalchemy import text as sa_text

    from bristlenose.server import importer
    from bristlenose.server.models import Project, Quote
    from bristlenose.server.models import Session as SessionModel

    # Freed pages are zeroed as the rows go, so the words don't wait on the VACUUM after,
    # which can fail while another connection reads.
    db.execute(sa_text("PRAGMA secure_delete = ON"))
    now = datetime.now(timezone.utc)
    db.query(SessionModel).filter(
        SessionModel.session_id == session_id, SessionModel.removed_by_run_at.is_(None),
    ).update({SessionModel.removed_by_run_at: now}, synchronize_session=False)
    db.commit()
    output_dir = output_dir_of(project_dir)
    if _transcripts_remain(output_dir):
        importer.import_project(db, project_dir)
    else:
        # The importer reads no transcripts as a half-copied folder and keeps everything,
        # so its cleanup is called directly. Its "older than this import" test is aimed at
        # this session alone: only its quotes are marked unimported, and the cut-off is
        # before any real import, so no other session's quote, section or theme is stale.
        others = {s for (s,) in db.query(SessionModel.session_id)} - {session_id}
        db.query(Quote).filter(Quote.session_id == session_id).update(
            {Quote.last_imported_at: None}, synchronize_session=False,
        )
        before_any_import = datetime(1970, 1, 1, tzinfo=timezone.utc)
        for project in db.query(Project).all():
            if importer._cleanup_stale_data(db, project, others, before_any_import):
                importer._delete_pre_upgrade_copies(db)
        db.commit()
    # Never report a delete the database didn't make: the journal stays and the next
    # start tries again.
    if (db.query(SessionModel.id).filter(SessionModel.session_id == session_id).first()
            or db.query(Quote.id).filter(Quote.session_id == session_id).first()):
        raise RuntimeError(f"session {session_id}'s rows survived the delete")


def _transcripts_remain(output_dir: Path) -> bool:
    """Whether the importer will find a transcript (the deleted session's are gone)."""
    for folder in ("transcripts-raw", "transcripts-cooked"):
        d = output_dir / folder
        if d.is_dir() and any(d.glob("s*.txt")):
            return True
    return False


def _scrub_signals(db: Any) -> None:
    """Take the session's quotes out of every stored Signals report; drop the prose cache.

    The reader's own filter, so it is arithmetic and calls no model. The elaboration cache
    can't say which quotes its prose drew on, so it is emptied; a stored report keeps its
    prose, and nothing builds a new one until the researcher's next codebook change.
    """
    from bristlenose.server import speaker_slots
    from bristlenose.server.models import ElaborationCache, SignalSnapshot
    from bristlenose.server.signal_snapshots import (
        filter_snapshot_to_counted,
        quote_reference_for_row,
        snapshot_payload,
    )

    for project_id in {s.project_id for s in db.query(SignalSnapshot.project_id).distinct()}:
        counted = Counter(
            quote_reference_for_row(q) for q in speaker_slots.analysis_quotes(db, project_id)
        )
        for snap in db.query(SignalSnapshot).filter_by(project_id=project_id).all():
            try:
                payload = snapshot_payload(snap)
            except (TypeError, ValueError):
                db.delete(snap)  # unreadable: it may hold the session's words
                continue
            snap.payload = json.dumps(
                filter_snapshot_to_counted(payload, counted),
                ensure_ascii=False, separators=(",", ":"),
            )
    db.query(ElaborationCache).delete(synchronize_session=False)
    db.commit()


def _vacuum(engine: Any) -> None:
    """Rewrite the database file so the deleted words don't stay in its free pages."""
    try:
        with engine.connect() as con:
            con = con.execution_options(isolation_level="AUTOCOMMIT")
            con.exec_driver_sql("PRAGMA wal_checkpoint(TRUNCATE)")
            con.exec_driver_sql("VACUUM")
            con.exec_driver_sql("PRAGMA wal_checkpoint(TRUNCATE)")
    except Exception:
        logger.warning("could not compact the study's database after a delete", exc_info=True)
