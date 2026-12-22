"""The Screens lens's data: screens derived from each recording's screen-text index, and stills.

``GET /api/projects/{id}/screens`` answers what the lens draws: every screen, each participant's
still on it (time and crop), the quotes pinned to on-screen lines and the quotes said there with no
pin. Quotes travel as DOM ids; the SPA joins them to the quotes store, so star, hide and tags are
the report's own. ``GET …/screens/still`` returns one cropped frame as a data URI, cached on disk.
``GET …/screens/status`` is the Mac app's progress row and the lens's switch: counts, recording
seconds, the reading rate and whether any screen was found, from the database and a stat per
recording. It decodes nothing, and derives screens only when the indexes change; its ``available``
is the one copy of the rule for whether the lens shows. ``GET …/screens/arrangements`` and
``PUT …/screens/arrangement`` hold the researcher's arrangement of each board, one version per write.

Why something cannot be read travels as a reason code (``bristlenose.screen_text.Unavailable`` /
``ReadFailure``), never a sentence; the SPA and the Mac app say it in the researcher's language.
A recording with no index, no failure and an idle job is ``not_read``, so a poller always stops.

All of them are about participants' screens: behind the bearer, never under ``/report/assets/``,
server-only in an export (``routes/export.py``). The job that writes the indexes runs only when
switched on (``screen_text.wanted``: the Mac app's default, or ``serve --dev``). Switched off,
``/screens`` and ``/screens/status`` answer 200 with ``enabled: false`` (the lens and the progress
row must be able to see "off"), ``/screens/arrangements`` answers an empty list, and
``/screens/still`` and the arrangement PUT answer 404.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import re
import subprocess
import threading
from collections import Counter
from collections.abc import Iterable
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from bristlenose import screen_text
from bristlenose.output_paths import project_output_dir
from bristlenose.screen_text import ReadFailure, Unavailable
from bristlenose.screen_text.index import cache_key, index_dir, read_index, stored_key
from bristlenose.screen_text.screens import (
    SECTION,
    NamedScreen,
    SessionInput,
    derive_screens,
    named_eligible,
    visits_of,
)
from bristlenose.server import speaker_slots
from bristlenose.server.grounding import quote_dom_id
from bristlenose.server.heading_names import HeadingNames
from bristlenose.server.models import (
    ClusterQuote,
    Project,
    Quote,
    QuoteEdit,
    ScreenArrangement,
    ScreenCluster,
)
from bristlenose.server.scene_strips import video_sessions
from bristlenose.server.screen_text_job import session_durations
from bristlenose.utils.bundled_binary import binary_command
from bristlenose.utils.fs import CloudFetchTimeoutError, ensure_materialised, make_study_dirs

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api")

_CACHE: dict[tuple[Any, ...], list[dict[str, Any]]] = {}
#: By the indexes' identity (the first part of ``_CACHE``'s key): whether they alone show a screen
#: keyed on what was on screen (an address or a title), which quotes never make or remove, and
#: whether any session may have its screens named by sections (``named_eligible``).
_HAS_PAGE_SCREENS: dict[tuple[Any, ...], tuple[bool, bool]] = {}
#: Whether the study has any screen at all, page or section, by the indexes' identity and the
#: sections' (``_sections_ident``): a section's quotes make its screen where no page keys one.
_HAS_SCREENS: dict[tuple[Any, ...], bool] = {}
_DERIVE_LOCK = threading.Lock()
_STILL_MAX_W = 1600


def _get_db(request: Request) -> Session:
    db: Session = request.app.state.db_factory()
    return db


def _output_dir(request: Request) -> Path | None:
    project_dir: Path | None = getattr(request.app.state, "project_dir", None)
    return None if project_dir is None else project_output_dir(project_dir)


def screens_enabled(request: Request) -> bool:
    return screen_text.wanted(bool(getattr(request.app.state, "dev", False)))


def shown_text(db: Session, quotes: list[Quote]) -> dict[int, str]:
    """Each quote's words as its card shows them: the researcher's latest correction, else the
    quote. A pin's line goes to words the card highlights, so quotes are matched on these, never
    on the transcript span around them (25 Nov 2026: a line went to "shopping bag", said in the
    span and not in the quote, and nothing in the card lit up)."""
    edits: dict[int, str] = {}
    if quotes:
        for e in (db.query(QuoteEdit).filter(QuoteEdit.quote_id.in_([q.id for q in quotes]))
                  .order_by(QuoteEdit.id)):
            edits[e.quote_id] = e.edited_text
    return {q.id: edits.get(q.id) or q.text for q in quotes}


def _ident(project_id: int, mtimes: dict[str, int]) -> tuple[Any, ...]:
    """The indexes' identity: which sessions have a current one, and when each was written."""
    return (project_id, tuple(sorted(mtimes.items())))


def _remember_has_screens(ident: tuple[Any, ...], screens: list[dict[str, Any]]) -> None:
    _HAS_SCREENS.clear()  # one project per server; the latest identity is all that is wanted
    _HAS_SCREENS[ident] = bool(screens)


def _remember_page_facts(ident: tuple[Any, ...], has_page: bool,
                         recs: Iterable[dict[str, Any]]) -> tuple[bool, bool]:
    facts = (has_page, any(named_eligible(rec, visits_of(rec)) for rec in recs))
    _HAS_PAGE_SCREENS.clear()  # one project per server
    _HAS_PAGE_SCREENS[ident] = facts
    return facts


def _evidence_ident(db: Session, project_id: int) -> tuple[Any, ...]:
    """Which quotes count as evidence, as ``speaker_slots.evidence_out`` decides it (a speaker
    recoded as moderator, words moved off a participant): a section screen exists only for the
    evidence quotes, so a recode must re-derive ``has_screens``. A small set; fit for the poll."""
    out = speaker_slots.evidence_out(db, project_id)
    return tuple(sorted(out)), tuple(sorted(out.quotes))


def _sections_ident(db: Session, project_id: int) -> tuple[int, int, int]:
    """A cheap fingerprint of which quote is in which section: changes when a re-import or a
    researcher's move changes membership. One aggregate query, fit for the 3 s status poll."""
    row = (db.query(func.count(ClusterQuote.id), func.coalesce(func.sum(ClusterQuote.cluster_id), 0),
                    func.coalesce(func.sum(ClusterQuote.cluster_id * ClusterQuote.quote_id), 0))
           .join(ScreenCluster, ScreenCluster.id == ClusterQuote.cluster_id)
           .filter(ScreenCluster.project_id == project_id).one())
    return int(row[0]), int(row[1]), int(row[2])


def _named_screens(db: Session, project_id: int, dom_of: dict[int, str]) -> list[NamedScreen]:
    """The project's sections as screens: key ``section:<id>``, their quotes' DOM ids (only quotes
    that count as evidence, ``dom_of``). Named with the pipeline's label; the researcher's rename
    is applied after the cache (``_with_section_names``), so a rename never re-derives."""
    members: dict[int, set[str]] = {}
    for cid, qid in (db.query(ClusterQuote.cluster_id, ClusterQuote.quote_id)
                     .join(ScreenCluster, ScreenCluster.id == ClusterQuote.cluster_id)
                     .filter(ScreenCluster.project_id == project_id).all()):
        if qid in dom_of:
            members.setdefault(cid, set()).add(dom_of[qid])
    labels = dict(db.query(ScreenCluster.id, ScreenCluster.screen_label)
                  .filter(ScreenCluster.project_id == project_id).all())
    return [NamedScreen(f"{SECTION}{cid}", labels.get(cid, ""), frozenset(ds))
            for cid, ds in sorted(members.items())]


def _with_section_names(db: Session, project_id: int,
                        screens: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The screens with each section's name as the researcher sees it (``HeadingNames``: the rename
    if there is one, else the pipeline's label; an empty rename falls back to the label, so a
    screen is never untitled). Copies: the cached dicts are never changed."""
    if not any(sc["key"].startswith(SECTION) for sc in screens):
        return screens
    names = HeadingNames.load(db, project_id)
    labels = dict(db.query(ScreenCluster.id, ScreenCluster.screen_label)
                  .filter(ScreenCluster.project_id == project_id).all())
    out = []
    for sc in screens:
        if sc["key"].startswith(SECTION):
            cid = int(sc["key"][len(SECTION):])
            sc = {**sc, "name": names.section_edit(cid) or labels.get(cid, sc["name"])}
        out.append(sc)
    return out


# The shape ``screen_text/screens.py``'s ``derive_screens`` returns, field for field.
# ``tests/test_screens_status.py::test_the_models_carry_every_field_derive_screens_returns`` pins
# the two against each other.


class ScreenPin(BaseModel):
    dom_id: str
    #: x, y, w, h in the still's crop coordinates (0–1 of the cropped page).
    box: list[float]
    phrase: str
    line: str


class ScreenTab(BaseModel):
    """One session's view of one screen."""

    session_id: str
    code: str
    #: The still's time in the recording, seconds.
    t: float
    #: x0, y0, x1, y1 of the page within the frame, 0–1.
    crop: list[float]
    heading: str
    #: [t0, t1] for each time the session was on this screen.
    visits: list[list[float]]
    pins: list[ScreenPin]
    #: DOM ids of the quotes said on this screen that are pinned to no line.
    loose: list[str]


class Screen(BaseModel):
    key: str
    name: str
    tabs: list[ScreenTab]
    #: The version shown first: the one on which the most quotes, anyone's, find their line.
    default_tab: int
    quotes: int


class ScreensResponse(BaseModel):
    enabled: bool
    unavailable: Unavailable | None
    pending: bool
    reading: str | None
    videos: int
    indexed: int
    failed: dict[str, ReadFailure]
    blank: list[str]
    screens: list[Screen]


class StillResponse(BaseModel):
    src: str


class ScreensStatusResponse(BaseModel):
    enabled: bool
    unavailable: Unavailable | None
    running: bool
    #: Recordings not waiting to be read: a current index, or a reason why there is none.
    done: int
    #: Sessions with a video recording.
    total: int
    #: Recording seconds, from the database's session durations (unknown counts 0).
    seconds_done: float
    seconds_total: float
    #: Recording seconds read per wall-clock second by the current (or last) pass; null until
    #: that pass has read one recording.
    rate: float | None
    #: At least one screen derived from this study's indexes and sections. False with nothing
    #: indexed, and for recordings that are all talking heads (text, but no address or title to
    #: key a screen on, and too little text for a section to name one).
    has_screens: bool
    #: At least one screen keyed on what a recording showed (an address or a title), from the
    #: indexes alone. The AutoCode house default reads this, not ``has_screens``: whether it spends
    #: is unchanged by section screens.
    has_page_screens: bool
    #: Whether the Screens lens is offered: `screens_available`, the one copy of the rule. The SPA's
    #: nav and the Mac's rail, ⌘7 and View menu row read this, never re-derive it.
    available: bool


def screens_available(status: dict[str, Any]) -> bool:
    """Show the Screens lens iff reading is on and possible here, and either a screen has been
    found or recordings are still to be read (there will be). A study read to the end with no screen
    in it (talking heads, or no recordings) has no lens."""
    if not status["enabled"] or status["unavailable"] is not None:
        return False
    still_reading = status["total"] > 0 and (status["running"] or status["done"] < status["total"])
    return bool(status["has_screens"]) or still_reading


@router.get("/projects/{project_id}/screens", response_model=ScreensResponse)
def get_screens(project_id: int, request: Request, db: Session = Depends(_get_db)) -> dict[str, Any]:
    """Every screen the recordings show, with each session's still, pins and unpinned quotes."""
    try:
        if not db.get(Project, project_id):
            raise HTTPException(status_code=404, detail="Project not found")
        return derive_project_screens(request, db, project_id)[0]
    finally:
        db.close()


def derive_project_screens(
    request: Request, db: Session, project_id: int,
) -> tuple[dict[str, Any], dict[str, str]]:
    """The /screens answer, and each quote's session (its DOM id to the session it was said in).

    Shared by the lens's GET and the screens exports, so both see the same screens. The caller
    owns ``db``."""
    owner: dict[str, str] = {}
    job = getattr(request.app.state, "screen_text", None)
    enabled = screens_enabled(request)
    # Off is its own answer, as on /screens/status: why it could not run is moot.
    unavailable: Unavailable | None = (None if not enabled
                                       else job.unavailable() if job is not None else "no_job")
    out_dir = _output_dir(request)
    videos = video_sessions(db)
    failed = dict(getattr(job, "failed", {}) or {}) if job is not None else {}
    base: dict[str, Any] = {"enabled": enabled, "unavailable": unavailable,
            "pending": bool(job is not None and job.running),
            "reading": job.current if job is not None else None,
            "videos": len(videos), "indexed": 0,
            "failed": {sid: why for sid, why in failed.items() if sid in videos},
            "blank": [], "screens": []}
    if not enabled or out_dir is None:
        return base, owner
    idir = index_dir(out_dir)
    indexes: dict[str, tuple[int, dict[str, Any]]] = {}
    for sid in videos:
        path = idir / f"{sid}.json"
        try:
            mtime = path.stat().st_mtime_ns
        except OSError:
            continue
        rec = read_index(path)
        if rec is None:
            continue
        if job is not None:
            # An index of a recording that has since changed is not this recording's: the
            # job will read it again, and until then it is pending, not indexed.
            try:
                if rec["key"] != cache_key(videos[sid], job.engine):
                    continue
            except OSError:
                continue
        indexes[sid] = (mtime, rec)
        if not rec.get("raw_lines") and rec.get("samples"):
            base["blank"].append(sid)  # the engine read frames and found no text in any
    base["indexed"] = len(indexes)
    if job is not None:
        in_run = job.run_in_progress()
        for sid in videos:
            if sid not in indexes:
                why = job.why_unread(sid, in_run)
                if why is not None:
                    base["failed"][sid] = why
    if not indexes:
        return base, owner

    quotes = speaker_slots.evidence_quotes(db, project_id)
    shown = shown_text(db, quotes)
    by_session: dict[str, list[dict[str, Any]]] = {}
    codes: dict[str, Counter[str]] = {}
    dom_of: dict[int, str] = {}
    for q in quotes:
        dom_id = quote_dom_id(q.participant_id, q.start_timecode, q.ordinal)
        dom_of[q.id] = dom_id
        owner[dom_id] = q.session_id
        by_session.setdefault(q.session_id, []).append({
            "dom_id": dom_id,
            "start": float(q.start_timecode), "end": float(q.end_timecode),
            "text": shown[q.id],
        })
        codes.setdefault(q.session_id, Counter())[q.participant_id] += 1
    ident = _ident(project_id, {sid: m for sid, (m, _) in indexes.items()})
    named = _named_screens(db, project_id, dom_of)
    # Membership, not names: a rename is applied after the cache and never re-derives.
    members = tuple((ns.key, tuple(sorted(ns.dom_ids))) for ns in named)
    key = (*ident, len(quotes), max((q.id for q in quotes), default=0),
           max((str(q.last_imported_at) for q in quotes), default=""), members,
           hash(tuple(sorted(shown.items()))))  # a researcher's correction re-matches its quote
    screens = _CACHE.get(key)
    if screens is None:
        with _DERIVE_LOCK:  # one derivation at a time: a second request waits for the first's
            screens = _CACHE.get(key)
            if screens is None:
                sessions = [SessionInput(sid, codes[sid].most_common(1)[0][0] if sid in codes else sid,
                                         rec, by_session.get(sid, []))
                            for sid, (_, rec) in indexes.items()]
                screens = derive_screens(sessions, named)
                _CACHE.clear()  # one project per server; the latest derivation is all that is wanted
                _CACHE[key] = screens
                _remember_has_screens(
                    (*ident, _sections_ident(db, project_id), _evidence_ident(db, project_id)), screens)
                # The page facts (the house default's money signal) come from the indexes alone. Only
                # where no session may be named by sections is this derivation that one, so only
                # then does it answer them; otherwise the poll derives them quote-free itself.
                recs = [rec for _, rec in indexes.values()]
                if not any(named_eligible(rec, visits_of(rec)) for rec in recs):
                    _remember_page_facts(ident, bool(screens), recs)
    base["screens"] = _with_section_names(db, project_id, screens)
    return base, owner


class StillError(Exception):
    """No still for that moment; the message is the route's English detail."""


def render_still(out_dir: Path, session_id: str, video: Path, t: float,
                 crop: tuple[float, float, float, float], w: int | None) -> bytes:
    """One frame of a session's recording, cropped to the page, as JPEG bytes.

    ``w`` scales it to that width; None keeps the crop at the recording's own resolution (the
    exports). Cached under the screen-text stills, named for the session so the pipeline's
    per-session prune removes a withdrawn participant's stills."""
    x0, y0, x1, y1 = crop
    try:
        st = video.stat()
    except OSError as exc:
        raise StillError("No recording") from exc
    # Keyed on the session and the file's identity, not its name: two sessions' recordings are
    # often both called zoom_0.mp4, and a trimmed re-drop keeps its name.
    crop_s = ",".join(f"{v:g}" for v in crop)
    ident = f"{session_id}|{video}|{st.st_size}|{int(st.st_mtime)}|{t:.2f}|{w or 'full'}|{crop_s}"
    tag = hashlib.sha256(ident.encode()).hexdigest()[:16]
    cache = index_dir(out_dir) / "stills" / f"{session_id}_{tag}.jpg"
    if cache.exists():
        return cache.read_bytes()
    vf = f"crop=iw*{x1 - x0:.4f}:ih*{y1 - y0:.4f}:iw*{x0:.4f}:ih*{y0:.4f}"
    if w is not None:
        vf += f",scale={w}:-2"
    try:
        ensure_materialised(video)
        jpg = subprocess.run(
            [binary_command("ffmpeg"), "-nostdin", "-loglevel", "error", "-ss", f"{t:.2f}", "-i", str(video),
             "-frames:v", "1", "-vf", vf, "-q:v", "3" if w is not None else "2", "-f", "mjpeg", "-"],
            capture_output=True, check=True, timeout=60).stdout
    except CloudFetchTimeoutError as exc:
        raise StillError("The recording wasn't downloaded in time") from exc
    except subprocess.CalledProcessError as exc:
        err = exc.stderr.decode("utf-8", "replace")[-300:] if isinstance(exc.stderr, bytes) else ""
        logger.warning("No still for %s at %.1f: ffmpeg exit %s %s", session_id, t, exc.returncode, err)
        raise StillError("ffmpeg could not read that frame") from exc
    except (OSError, subprocess.SubprocessError) as exc:
        logger.warning("No still for %s at %.1f: %s", session_id, t, type(exc).__name__)
        raise StillError("No still") from exc
    if not jpg:
        raise StillError("No still")
    try:
        make_study_dirs(cache.parent)  # never recreates a study that left the disk
        tmp = cache.with_name(f"{cache.name}.{os.getpid()}.{threading.get_ident()}.tmp")
        tmp.write_bytes(jpg)
        tmp.replace(cache)
    except OSError:
        pass  # a cache miss next time, not an error now
    return jpg


_CROP = re.compile(r"^(0(\.\d+)?|1(\.0+)?),(0(\.\d+)?|1(\.0+)?),(0(\.\d+)?|1(\.0+)?),(0(\.\d+)?|1(\.0+)?)$")


@router.get("/projects/{project_id}/screens/still", response_model=StillResponse)
def get_still(
    project_id: int,
    request: Request,
    session_id: str = Query(..., max_length=64),
    t: float = Query(..., ge=0, le=86400),
    w: int = Query(1200, ge=80, le=_STILL_MAX_W),
    crop: str = Query("0,0,1,1", max_length=80),
    db: Session = Depends(_get_db),
) -> dict[str, str]:
    """One frame of a session's recording, cropped to the page and scaled, as a data URI."""
    try:
        if not db.get(Project, project_id):
            raise HTTPException(status_code=404, detail="Project not found")
        if not screens_enabled(request):
            raise HTTPException(status_code=404, detail="Screens are off")
        if not _CROP.match(crop):
            raise HTTPException(status_code=422, detail="crop is x0,y0,x1,y1 in 0–1")
        x0, y0, x1, y1 = (float(v) for v in crop.split(","))
        if x1 - x0 < 0.05 or y1 - y0 < 0.05:
            raise HTTPException(status_code=422, detail="crop is too small")
        video = video_sessions(db).get(session_id)
        out_dir = _output_dir(request)
        if video is None or out_dir is None:
            raise HTTPException(status_code=404, detail="No recording")
    finally:
        db.close()
    try:
        jpg = render_still(out_dir, session_id, video, t, (x0, y0, x1, y1), w)
    except StillError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"src": "data:image/jpeg;base64," + base64.b64encode(jpg).decode("ascii")}


@router.get("/projects/{project_id}/screens/status", response_model=ScreensStatusResponse)
def get_screens_status(project_id: int, request: Request,
                       db: Session = Depends(_get_db)) -> dict[str, Any]:
    """How far the screen-text job has got, for the Mac app's progress row, and whether the lens
    has anything to show. Polled every 3 s, so cheap by design: the database and a stat per
    recording (an index parsed only when it has been rewritten) and one aggregate over section
    membership. It never decodes a frame or reads a recording's bytes, and derives screens only when
    the indexes' or the sections' identity changes — once per index the job writes or per change of
    membership, never per poll; with nothing indexed, ``has_screens`` is false without deriving.

    ``available`` says whether the SPA and the Mac app show the Screens lens (`screens_available`):
    a study with screens, or one still being read."""
    try:
        if not db.get(Project, project_id):
            raise HTTPException(status_code=404, detail="Project not found")
        job = getattr(request.app.state, "screen_text", None)
        out: dict[str, Any] = {"enabled": screens_enabled(request),
               "unavailable": job.unavailable() if job is not None else "no_job",
               "running": False, "done": 0, "total": 0, "seconds_done": 0.0, "seconds_total": 0.0,
               "rate": None, "has_screens": False, "has_page_screens": False}
        out_dir = _output_dir(request)
        if not out["enabled"]:
            out["unavailable"] = None  # off is its own answer; why it could not run is moot
            out["available"] = False
            return out
        videos = video_sessions(db)
        # Not filtered by project, like video_sessions: the two must agree on which sessions
        # count, or a database holding a forked second row reads a total with no durations.
        durations = session_durations(db)
        sections = (_sections_ident(db, project_id), _evidence_ident(db, project_id))
    finally:
        db.close()
    out["total"] = len(videos)
    out["seconds_total"] = sum(durations.get(sid, 0.0) for sid in videos)
    if job is None or out_dir is None:
        out["available"] = screens_available(out)
        return out
    out["running"] = bool(job.running)
    out["rate"] = job.rate
    idir = index_dir(out_dir)
    in_run = job.run_in_progress()
    mtimes: dict[str, int] = {}
    for sid, video in videos.items():
        path = idir / f"{sid}.json"
        try:
            current = stored_key(path) == cache_key(video, job.engine)
            if current:
                mtimes[sid] = path.stat().st_mtime_ns
        except OSError:
            current = False
        if current or job.why_unread(sid, in_run) is not None:
            out["done"] += 1
            out["seconds_done"] += durations.get(sid, 0.0)
    out["has_page_screens"], eligible = _page_facts(project_id, idir, mtimes)
    out["has_screens"] = out["has_page_screens"] or (eligible and _has_screens(
        request, project_id, idir, mtimes, sections))
    out["available"] = screens_available(out)
    return out


def _read_indexes(idir: Path, mtimes: dict[str, int]) -> dict[str, dict[str, Any]] | None:
    recs = {}
    for sid in mtimes:
        rec = read_index(idir / f"{sid}.json")
        if rec is None:
            return None  # replaced as we read; the next poll has a new identity
        recs[sid] = rec
    return recs


def _page_facts(project_id: int, idir: Path, mtimes: dict[str, int]) -> tuple[bool, bool]:
    """Whether the current indexes alone show a screen keyed on an address or a title, and whether
    any session may be named by sections: cached on their identity, which ``/screens`` shares, so a
    poll costs a lookup and a derivation runs once per change to the indexes. Without quotes or
    sections: they never make or remove a page screen."""
    if not mtimes:
        return False, False
    ident = _ident(project_id, mtimes)
    hit = _HAS_PAGE_SCREENS.get(ident)
    if hit is not None:
        return hit
    with _DERIVE_LOCK:
        hit = _HAS_PAGE_SCREENS.get(ident)
        if hit is not None:
            return hit
        recs = _read_indexes(idir, mtimes)
        if recs is None:
            return False, False
        screens = derive_screens([SessionInput(sid, sid, rec, []) for sid, rec in recs.items()])
        return _remember_page_facts(ident, bool(screens), recs.values())


def _has_screens(request: Request, project_id: int, idir: Path, mtimes: dict[str, int],
                 sections: tuple[tuple[int, int, int], tuple[Any, ...]]) -> bool:
    """Whether a section names a screen where no page keys one: derived with the quotes, as
    ``/screens`` derives, cached on the indexes' and the sections' identity (which ``/screens``
    writes too), so a poll costs a lookup and a derivation runs once per change."""
    if not mtimes or not sections[0][0]:
        return False
    ident = (*_ident(project_id, mtimes), *sections)
    hit = _HAS_SCREENS.get(ident)
    if hit is not None:
        return hit
    with _DERIVE_LOCK:
        hit = _HAS_SCREENS.get(ident)
        if hit is not None:
            return hit
        recs = _read_indexes(idir, mtimes)
        if recs is None:
            return False
        db: Session = request.app.state.db_factory()
        try:
            dom_of: dict[int, str] = {}
            by_session: dict[str, list[dict[str, Any]]] = {}
            quotes = speaker_slots.evidence_quotes(db, project_id)
            shown = shown_text(db, quotes)
            for q in quotes:
                dom_id = quote_dom_id(q.participant_id, q.start_timecode, q.ordinal)
                dom_of[q.id] = dom_id
                by_session.setdefault(q.session_id, []).append({
                    "dom_id": dom_id, "start": float(q.start_timecode),
                    "end": float(q.end_timecode), "text": shown[q.id]})
            named = _named_screens(db, project_id, dom_of)
        finally:
            db.close()
        screens = derive_screens(
            [SessionInput(sid, sid, rec, by_session.get(sid, [])) for sid, rec in recs.items()], named)
        _remember_has_screens(ident, screens)
        return bool(screens)


# ── Arrangements: the researcher's layout of a board, per version ──────────────────────────
#
# A researcher edit, stored like the report's other edits (data.py) but scoped to one version of
# one screen per write: the whole arrangement of that version replaces what was there, and no
# other version is touched, so a partial body can never wipe a neighbour (the full-map PUT is how
# the codebook switches once wiped each other). models.ScreenArrangement has the shape.

# Generous bounds on what a board can write. Positions are fractions of the screengrab, and a
# card dragged well off it reaches a few widths; `out` is pixels from its edge; `z` rises by one
# per move from 30. A value past these is corrupt, and is refused rather than stored.
_Fraction = Annotated[float, Field(allow_inf_nan=False, ge=-100, le=100)]
_Pixels = Annotated[float, Field(allow_inf_nan=False, ge=-100_000, le=100_000)]
_Stack = Annotated[float, Field(allow_inf_nan=False, ge=0, le=1_000_000)]


class EdgeIntent(BaseModel):
    kind: Literal["edge"]
    edge: Literal["L", "R", "T", "B"]
    along: _Fraction
    out: _Pixels
    z: _Stack


class OverIntent(BaseModel):
    kind: Literal["over"]
    x: _Fraction
    y: _Fraction
    z: _Stack


Intent = Annotated[EdgeIntent | OverIntent, Field(discriminator="kind")]
#: Quote dom ids are short (`q-p1-123`); a board holds tens of cards. Generous bounds that refuse
#: a body no board could have written.
_MAX_CARDS = 2000


class ArrangementVersion(BaseModel):
    screen_key: str = Field(min_length=1, max_length=2000)
    session_id: str = Field(min_length=1, max_length=64)
    #: Null returns the version to automatic (Tidy): its row goes.
    cards: dict[Annotated[str, Field(min_length=1, max_length=128)], Intent] | None = Field(
        max_length=_MAX_CARDS)


class ArrangementsResponse(BaseModel):
    versions: list[ArrangementVersion]


@router.get("/projects/{project_id}/screens/arrangements", response_model=ArrangementsResponse)
def get_arrangements(project_id: int, request: Request,
                     db: Session = Depends(_get_db)) -> dict[str, Any]:
    """Every custom arrangement in this project; none while the lens is off. A row that no longer
    reads as an arrangement (hand-edited, or from a newer build) is skipped and logged, never
    served half-parsed."""
    try:
        if not db.get(Project, project_id):
            raise HTTPException(status_code=404, detail="Project not found")
        if not screens_enabled(request):
            return {"versions": []}
        versions = []
        for row in db.query(ScreenArrangement).filter_by(project_id=project_id).all():
            try:
                versions.append(ArrangementVersion(
                    screen_key=row.screen_key, session_id=row.session_id, cards=json.loads(row.cards),
                ).model_dump())
            except (ValueError, ValidationError):
                logger.warning("Screens: an arrangement that does not parse was skipped (row %d)", row.id)
        return {"versions": versions}
    finally:
        db.close()


@router.put("/projects/{project_id}/screens/arrangement")
def put_arrangement(project_id: int, body: ArrangementVersion, request: Request,
                    db: Session = Depends(_get_db)) -> dict[str, str]:
    """Replace one version's arrangement; null cards return it to automatic. Refused while the lens
    is off, as /screens/still is: an explicit off deleted what screen text kept, arrangements
    included, and nothing may write it back."""
    try:
        if not db.get(Project, project_id):
            raise HTTPException(status_code=404, detail="Project not found")
        if not screens_enabled(request):
            raise HTTPException(status_code=404, detail="Screens are off")
        cards = None if body.cards is None else json.dumps(
            {d: p.model_dump() for d, p in body.cards.items()})
        # Two windows freezing the same new version at once both find no row; the second insert
        # meets the unique constraint, and is retried as the update it should have been.
        for attempt in (1, 2):
            row = (db.query(ScreenArrangement)
                   .filter_by(project_id=project_id, screen_key=body.screen_key,
                              session_id=body.session_id)
                   .one_or_none())
            if cards is None:
                if row is not None:
                    db.delete(row)
            elif row is None:
                db.add(ScreenArrangement(project_id=project_id, screen_key=body.screen_key,
                                         session_id=body.session_id, cards=cards))
            else:
                row.cards = cards
            try:
                db.commit()
                break
            except IntegrityError:
                db.rollback()
                if attempt == 2:
                    raise
        return {"status": "ok"}
    finally:
        db.close()


def delete_arrangements(db: Session) -> int:
    """Delete every arrangement in this database; the number deleted. For the researcher's explicit
    off: a screen key is a page's path read from a participant's screen, so it goes with the rest
    of what screen text kept.

    Not filtered by project, on purpose: the database file is the project's (one per project
    folder), so every row in it is this project's, whatever project rows a forked or moved folder
    left. A filter by stored folder path would miss the rows of a moved folder, and leave a
    participant's page paths behind after an explicit off."""
    try:
        n = db.query(ScreenArrangement).delete(synchronize_session=False)
        db.commit()
        return int(n)
    finally:
        db.close()

