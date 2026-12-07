"""Shared grounding core for assistant surfaces over a project's corpus.

This module is the canonical seam named by ``docs/design-chat-lens.md`` §7:
both the in-app chat lens and the MCP-server workstream ground their answers
in the same corpus assembly, the same quote-id validation, and the same
model-facing invariants. Whichever workstream needs more generality extends
*this* module — do not grow a parallel sibling.

Public API::

    assemble_corpus_context(db, project_id, max_chars=…)  → CorpusContext
    resolve_quote_ids(quote_ids, corpus)                  → (resolved, rejected)
    load_signals(db, project_id, lens, top_n=…)           → SignalsResult
    INVARIANTS                                            — statements for the model

Anonymisation boundary: the corpus identifies humans by speaker code only
(``p1``, ``m1``…). This module never reads ``Person`` rows, so real names
cannot leak into a prompt by construction.

Curation layer: hidden quotes are excluded (the researcher curated them
out), starred quotes are marked, and researcher-edited text replaces the
pipeline text — the corpus is the researcher's report, not the raw pile.

Note: ``routes/data.py`` carries an older private DOM-id resolver that
predates this module (it maps ids to ORM rows for state writes). This
module's validation is deliberately stricter: an id is valid only if it
was actually *in the assembled corpus* — a hidden or truncated-out quote
is not citable even though it exists in the DB.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from sqlalchemy.orm import Session as SASession

#: Character budget for the assembled corpus (~30k tokens at 4 chars/token).
#: A real project is a few hundred curated quotes (~20k tokens), so the
#: default fits whole projects; oversized corpora truncate *visibly* (the
#: cut is stated in the corpus text and reported in CorpusContext).
DEFAULT_MAX_CHARS = 120_000

#: Model-facing statements of the data model's arithmetic. Shared vocabulary
#: with the MCP workstream (design-mcp-server.md §3/§3a) — state these to any
#: model reasoning over the corpus, on every surface.
INVARIANTS: tuple[str, ...] = (
    "Every quote appears in exactly one report section; do not sum counts "
    "across sections and themes and treat the total as the corpus size.",
    "A quote can carry tags from several codebook groups and counts once per "
    "group in tag analyses, so tag counts are only comparable within one "
    "analysis, never across analyses.",
    "Speakers are identified by code only (p1 = participant, m1 = moderator, "
    "o1 = observer). Never guess who a speaker is, and never join a speaker "
    "with any person outside this study's data.",
    "Moderator and observer codes are numbered across the study in the order "
    "each person first appears, so m1 is the same person in every session it "
    "appears in. m? (or o?) is a moderator (or observer) nobody has identified "
    "yet; two of them are not known to be the same person.",
    "Never compare raw counts across studies of different sizes; any "
    "cross-study comparison needs each study's denominators (participant "
    "and quote counts) stated alongside it.",
    "If the corpus does not answer a question, say so plainly instead of "
    "filling the gap from general knowledge — an uncited research claim "
    "presented next to real findings is worse than no claim.",
    "When the data carries a coverage note, the analysis has not finished: "
    "state how much it covers in the answer (\"based on 6 of 10 sessions\"), "
    "and know that quotes may not belong to any section or theme yet.",
)


def delivery_coverage(state: object) -> dict[str, object] | None:
    """How much of a first analysis the database holds, while it is partial.

    None once there is a whole report (``state.progress`` is None). Both
    surfaces state it (docs/design-progressive-lenses.md §5.5): the MCP tools
    attach it to every result, the chat lens puts it beside the invariants.
    """
    progress = getattr(state, "progress", None)
    if progress is None:
        return None
    total = len(progress.readable)
    project_dir = getattr(state, "project_dir", None)
    if project_dir is not None:
        from bristlenose.output_paths import project_output_dir
        from bristlenose.server.lens_readiness import read_ingest_facts

        total = max(total, len(read_ingest_facts(project_output_dir(project_dir))))
    return {
        "analysis": "stopped" if progress.ended else "running",
        "sessions_readable": len(progress.readable),
        "sessions_total": total,
        "sessions_with_quotes": len(progress.quoted),
    }


def coverage_sentence(coverage: dict[str, object]) -> str:
    """The coverage note as one statement for a prompt."""
    verb = "stopped before it finished" if coverage["analysis"] == "stopped" else "is still running"
    return (
        f"Coverage note: this analysis {verb}. The data covers "
        f"{coverage['sessions_readable']} of {coverage['sessions_total']} sessions, "
        f"{coverage['sessions_with_quotes']} of them with quotes."
    )


def load_autocode_state(db: Any, project_id: int) -> dict[str, Any]:
    """Ask-only AutoCode status and pending proposals on visible evidence.

    The review reads all confidence levels; hidden and role-set-aside quotes
    are excluded just as they are from that review.
    """
    from bristlenose.server.models import AutoCodeJob, ProposedTag
    from bristlenose.server.speaker_slots import analysis_quotes

    jobs = db.query(AutoCodeJob).filter_by(project_id=project_id).order_by(AutoCodeJob.id).all()
    counted = {q.id for q in analysis_quotes(db, project_id)}
    rows = []
    for job in jobs:
        pending = sum(
            p.quote_id in counted
            for p in db.query(ProposedTag).filter_by(job_id=job.id, status="pending")
        )
        rows.append({"framework_id": job.framework_id, "status": job.status, "pending": pending})
    return {"jobs": rows, "pending": sum(row["pending"] for row in rows)}


def load_session_status(db: Any, project_id: int, app_state: Any) -> dict[str, Any]:
    """The Sessions lens's processing states, without names, paths or quote data."""
    from types import SimpleNamespace

    from bristlenose.server.models import Session as SessionModel
    from bristlenose.server.routes.sessions import SessionResponse, _with_unread_sessions

    sessions = db.query(SessionModel).filter_by(project_id=project_id).order_by(SessionModel.session_number).all()
    rows = [SessionResponse(
        session_id=s.session_id, session_number=s.session_number, session_date=None,
        duration_seconds=s.duration_seconds, has_media=s.has_media, has_video=s.has_video,
        speakers=[], journey_labels=[], journey=[], sentiment_counts={}, source_files=[],
    ) for s in sessions]
    request = SimpleNamespace(app=SimpleNamespace(state=app_state))
    rows = _with_unread_sessions(rows, request)
    return {"sessions": [{"session_id": row.session_id, "session_number": row.session_number,
                          "state": row.state, "failure_reason": row.failure_reason} for row in rows]}


def load_talk_share(db: Any, project_id: int) -> dict[str, Any]:
    """Whole-session speaking-time percentages, independent of quote visibility."""
    from bristlenose.server.models import Session as SessionModel
    from bristlenose.server.speaker_slots import is_team, slot_map

    sessions = db.query(SessionModel).filter_by(project_id=project_id).order_by(SessionModel.session_number).all()
    identities = slot_map(db, project_id)
    rows = []
    for session in sessions:
        slots = session.session_speakers
        # Old imports did not store these statistics. Zero for every slot is
        # indistinguishable from missing data, so do not present it as silence.
        participants = [sp for sp in slots if not is_team(sp)
                        and identities[(session.session_id, sp.speaker_code)].shown]
        # A moderator's statistics do not make participant talk available.
        available = any((sp.pct_time_speaking or 0) > 0 for sp in participants)
        people = [{"code": identities[(session.session_id, sp.speaker_code)].code, "role": "participant",
                   "available": bool((sp.pct_time_speaking or 0) > 0),
                   "percent_of_session": sp.pct_time_speaking}
                  for sp in participants] if available else []
        rows.append({"session_id": session.session_id, "session_number": session.session_number,
                     "available": available, "speakers": people})
    return {"sessions": rows}


def load_report_coverage(db: Any, project_id: int) -> dict[str, Any]:
    """Per-session audible words represented by visible participant quotes.

    Like the dashboard, a transcript segment is covered when its start falls
    in a quote range; the denominator includes participant and team speech.
    Ask excludes hidden evidence and never returns the transcript text.
    """
    from bristlenose.server.models import Session as SessionModel
    from bristlenose.server.models import TranscriptSegment
    from bristlenose.server.routes.dashboard import _is_moderator_code
    from bristlenose.server.speaker_slots import analysis_quotes, is_team, slot_map

    sessions = db.query(SessionModel).filter_by(project_id=project_id).order_by(SessionModel.session_number).all()
    slots = slot_map(db, project_id)
    ranges: dict[str, list[tuple[float, float]]] = {}
    for quote in analysis_quotes(db, project_id):
        ranges.setdefault(quote.session_id, []).append((quote.start_timecode, quote.end_timecode))
    segments = db.query(TranscriptSegment).filter(TranscriptSegment.session_id.in_([s.id for s in sessions])).all()
    totals: dict[int, list[int]] = {s.id: [0, 0] for s in sessions}
    by_id = {s.id: s for s in sessions}
    for segment in segments:
        if segment.inaudible:
            continue
        session = by_id[segment.session_id]
        words = len(segment.text.split())
        totals[session.id][0] += words
        slot = slots.get((session.session_id, segment.speaker_code))
        team = is_team(slot.row) if slot is not None else _is_moderator_code(segment.speaker_code)
        if not team and any(start <= segment.start_time <= end for start, end in ranges.get(session.session_id, [])):
            totals[session.id][1] += words
    return {"sessions": [{"session_id": s.session_id, "session_number": s.session_number,
                          "available": totals[s.id][0] > 0,
                          "percent_in_report": round(100 * totals[s.id][1] / totals[s.id][0])
                          if totals[s.id][0] else None} for s in sessions]}


def discussion_guide_freshness(record: dict[str, Any], project_dir: Any) -> str:
    """Compare the recorded guide with a readable current guide, without returning its contents."""
    import stat
    from pathlib import Path

    from bristlenose.discussion.guide import NO_GUIDE_SHA, find_guide, guide_home
    from bristlenose.output_paths import project_output_dir

    stored = record.get("guide_sha")
    had_guide = record.get("guide")
    if (not isinstance(stored, str) or not stored or not isinstance(had_guide, bool) or project_dir is None
            or (had_guide and stored == NO_GUIDE_SHA) or (not had_guide and stored != NO_GUIDE_SHA)):
        return "unverified"
    root = Path(project_dir)
    if not root.is_dir():
        return "unverified"
    output = project_output_dir(root)
    candidates = tuple(dict.fromkeys((output, output.parent, root)))
    # The existing locator treats a directory it cannot enumerate as absent.
    # That is not enough evidence for an absence claim here.
    try:
        for candidate in candidates:
            try:
                mode = candidate.stat().st_mode
            except FileNotFoundError:
                continue
            if not stat.S_ISDIR(mode):
                return "unverified"
            next(candidate.iterdir(), None)
    except OSError:
        return "unverified"
    guide = find_guide(guide_home(*candidates))
    if guide is None:
        return "current" if stored == NO_GUIDE_SHA else "unverified"
    if guide.problem:
        return "unavailable"
    return "current" if stored == guide.sha else "changed"


def load_discussion_state(db: Any, project_id: int, project_dir: Any) -> dict[str, Any]:
    """Guide items and territory evidence, limited to quotes Ask may read.

    The Discussion lens sends hidden quotes to its own store for instant undo.
    Ask must filter at this boundary, before handing anything to a model.
    """
    from collections import Counter

    from bristlenose.server.routes.discussion import get_discussion_payload
    from bristlenose.server.speaker_slots import analysis_quotes, evidence_quotes

    payload = get_discussion_payload(db, project_id, project_dir)
    record = payload.record
    if record is None:
        return {"status": payload.status}
    def dom_id(q: Any) -> str:
        return quote_dom_id(q.participant_id, q.start_timecode, q.ordinal)

    counts = Counter(dom_id(q) for q in evidence_quotes(db, project_id))
    visible = {dom_id(q): q.session_id for q in analysis_quotes(db, project_id) if counts[dom_id(q)] == 1}

    def safe_item(item: dict[str, Any]) -> dict[str, Any]:
        # An unplanned item's verbatim is a moderator turn, not guide text.
        source = item.get("source")
        label = item.get("terse")
        if source == "asked":
            raw = item.get("verbatim")
            short = " ".join(label.split()).casefold() if isinstance(label, str) else ""
            spoken = " ".join(raw.split()).casefold() if isinstance(raw, str) else ""
            # structure.py falls back to the first 24 characters of the turn
            # when it has no normalised label. Never use that as a match key.
            if not short or not spoken or spoken.startswith(short):
                label = None
        return {"id": item.get("id"), "label": label,
                "question": item.get("verbatim") if source in ("planned", "both") else None,
                "source": source, "asks": [{"turn": a.get("turn"), "session": a.get("session")}
                                           for a in item.get("asks", [])]}

    sections = []
    unresolved_items = 0
    for section in record.get("sections", []):
        if section.get("kind") != "instruction":
            unresolved_items += sum(item.get("source") not in ("planned", "both", "asked")
                                    for item in section.get("items", []))
        items = [safe_item(item) for item in section.get("items", [])
                 if item.get("source") in ("planned", "both", "asked")]
        sections.append({"id": section.get("id"), "title": section.get("title"),
                         "heading": section.get("heading"), "origin": section.get("origin"),
                         "kind": section.get("kind"), "items": items})
    quotes = [{"quote_id": q["dom_id"], "text": q.get("text", ""),
               "participant": q.get("participant"), "session_id": q.get("session"),
               "timecode": q.get("time"), "section": q.get("section"),
               "after_item": q.get("after_item")}
              for q in record.get("quotes", [])
              if q.get("dom_id") in visible and visible[q["dom_id"]] == q.get("session")]
    sessions = [{"id": s.get("id"), "number": s.get("number"), "state": s.get("state")}
                for s in record.get("sessions", [])]
    standalone = [safe_item(item) for item in record.get("standalone", [])
                  if item.get("source") in ("planned", "both", "asked")]
    unresolved_items += sum(item.get("source") not in ("planned", "both", "asked")
                            for item in record.get("standalone", []))
    spine = [{"id": section.get("id"), "title": section.get("title"), "kind": section.get("kind"),
              "items": [{"id": item.get("id"), "question": item.get("text")}
                        for item in section.get("items", [])]}
             for section in record.get("spine", [])] if record.get("guide", False) else []
    return {"status": payload.status, "guide": record.get("guide", False),
            "guide_problem": record.get("guide_problem", ""),
            "guide_freshness": discussion_guide_freshness(record, project_dir), "sessions": sessions,
            "sections": sections, "standalone": standalone, "spine": spine,
            "unresolved_items": unresolved_items, "quotes": quotes}


def match_discussion_topic(state: dict[str, Any], topic: str) -> dict[str, Any]:
    """Find literal topic phrases, preferring normalised labels to guide words.

    ``topic`` is a topic phrase, not a whole natural-language question. Return
    every match in the first matching layer; the caller must handle ambiguity
    and meaning-based fallback. No moderator turn or quote text is searched.
    This helper is not registered as an Ask or MCP tool.
    """
    import unicodedata

    def words(value: Any) -> tuple[str, ...]:
        if not isinstance(value, str):
            return ()
        text = unicodedata.normalize("NFKC", value).casefold()
        return tuple(re.findall(r"[^\W_]+", text))

    needle = words(topic)
    if (state.get("status") not in ("ready", "partial")
            or (state.get("guide") is True and state.get("guide_freshness") != "current")):
        return {"status": "unavailable", "layer": None, "matches": []}
    if not needle:
        return {"status": "no_match", "layer": None, "matches": []}

    def contains(value: Any) -> bool:
        haystack = words(value)
        return any(haystack[i:i + len(needle)] == needle for i in range(len(haystack) - len(needle) + 1))

    def is_guide_prefix(item: dict[str, Any]) -> bool:
        label, question = item.get("label"), item.get("question")
        if item.get("source") not in ("planned", "both") or not isinstance(label, str):
            return False
        if not isinstance(question, str) or not question.strip():
            return True  # Cannot tell a normalised label from a guide-text fallback.
        short = " ".join(unicodedata.normalize("NFKC", label).split()).casefold()
        original = " ".join(unicodedata.normalize("NFKC", question).split()).casefold()
        return bool(short) and original.startswith(short)

    normalized: list[dict[str, Any]] = []
    guide: list[dict[str, Any]] = []
    seen: dict[str, set[tuple[str, str, str | None]]] = {"normalized": set(), "guide": set()}

    def add(layer: str, kind: str, ident: Any, section_id: Any, label: Any) -> None:
        if not isinstance(ident, str) or not ident or not contains(label):
            return
        if section_id is not None and not isinstance(section_id, str):
            return
        key = (kind, ident, section_id)
        if key in seen[layer]:
            return
        seen[layer].add(key)
        (normalized if layer == "normalized" else guide).append(
            {"kind": kind, "id": ident, "section_id": section_id, "label": label})

    item_parents: dict[str, set[str | None]] = {}
    section_ids: set[str] = set()
    for section in state.get("sections", []):
        if section.get("kind") == "instruction":
            continue
        sid = section.get("id")
        if not isinstance(sid, str) or not sid:
            continue
        section_ids.add(sid)
        heading, title = section.get("heading"), section.get("title")
        # Older records fall back to the original title when no normalised
        # heading exists. Do not mislabel that fallback as a normalised match.
        if section.get("origin") == "emergent" or words(heading) != words(title):
            add("normalized", "section", sid, sid, heading)
        if section.get("origin") == "emergent":
            add("normalized", "section", sid, sid, section.get("title"))
        elif state.get("guide") is True:
            add("guide", "section", sid, sid, section.get("title"))
        for item in section.get("items", []):
            iid = item.get("id")
            if not isinstance(iid, str) or not iid:
                continue
            if item.get("source") in ("planned", "both"):
                item_parents.setdefault(iid, set()).add(sid)
            if not is_guide_prefix(item):
                add("normalized", "item", iid, sid, item.get("label"))
            if state.get("guide") is True and item.get("source") in ("planned", "both"):
                add("guide", "item", iid, sid, item.get("question"))
    for item in state.get("standalone", []):
        iid = item.get("id")
        if not isinstance(iid, str) or not iid:
            continue
        if item.get("source") in ("planned", "both"):
            item_parents.setdefault(iid, set()).add(None)
        if not is_guide_prefix(item):
            add("normalized", "item", iid, None, item.get("label"))
        if state.get("guide") is True and item.get("source") in ("planned", "both"):
            add("guide", "item", iid, None, item.get("question"))

    for section in state.get("spine", []) if state.get("guide") is True else []:
        if section.get("kind") == "instruction":
            continue
        sid = section.get("id")
        if isinstance(sid, str) and sid in section_ids:
            add("guide", "section", sid, sid, section.get("title"))
        for item in section.get("items", []):
            iid = item.get("id")
            parents = item_parents.get(iid, set()) if isinstance(iid, str) else set()
            if len(parents) == 1:
                add("guide", "item", iid, next(iter(parents)), item.get("question"))

    matches = normalized or guide
    return {"status": "ambiguous" if len(matches) > 1 else "matched" if matches else "no_match",
            "layer": "normalized" if normalized else "guide" if guide else None, "matches": matches}


def discussion_guide_coverage(state: dict[str, Any], project_session_ids: list[str]) -> dict[str, Any]:
    """Guide questions not observed, without claiming absence from unread sessions.

    The caller supplies the current project's session IDs, so a stale or
    incomplete record cannot pass as a complete inventory. This local helper
    is not registered as a tool. A partial analysis returns
    ``not_observed`` rather than ``unasked``; ambiguous item IDs and malformed
    ask records are counted as unresolved rather than asserted absent.
    """
    from collections import Counter

    def empty(status: str) -> dict[str, Any]:
        return {"status": status, "complete": False, "unasked": [], "not_observed": [], "unresolved": 0}

    if state.get("status") not in ("ready", "partial"):
        return empty("unavailable")
    if state.get("guide_problem"):
        return empty("guide_unavailable")
    freshness = state.get("guide_freshness")
    if freshness == "changed":
        return empty("guide_changed")
    if freshness == "unavailable":
        return empty("guide_unavailable")
    if freshness != "current":
        return empty("guide_unverified")
    if state.get("guide") is not True:
        return empty("no_guide")

    sessions = state.get("sessions", [])
    if not isinstance(sessions, list):
        sessions = []
    session_ids = [s.get("id") for s in sessions if isinstance(s, dict) and isinstance(s.get("id"), str) and s["id"]]
    known = set(session_ids)
    expected = [sid for sid in project_session_ids if isinstance(sid, str) and sid]
    complete = (state["status"] == "ready" and bool(sessions) and len(session_ids) == len(sessions)
                and len(known) == len(sessions) and all(s.get("state") == "ok" for s in sessions)
                and len(expected) == len(project_session_ids) and len(set(expected)) == len(expected)
                and known == set(expected))
    items: list[tuple[str | None, dict[str, Any]]] = []
    counts: Counter[str] = Counter()
    for section in state.get("sections", []):
        for item in section.get("items", []):
            if isinstance(item.get("id"), str) and item["id"]:
                counts[item["id"]] += 1
        if section.get("kind") == "instruction":
            continue
        sid = section.get("id") or ""
        for item in section.get("items", []):
            if item.get("source") in ("planned", "both"):
                items.append((sid, item))
    for item in state.get("standalone", []):
        if isinstance(item.get("id"), str) and item["id"]:
            counts[item["id"]] += 1
        if item.get("source") in ("planned", "both"):
            items.append((None, item))
    raw_unresolved = state.get("unresolved_items", 0)
    unresolved = raw_unresolved if isinstance(raw_unresolved, int) and raw_unresolved >= 0 else 1
    spine = state.get("spine")
    if not isinstance(spine, list) or not spine:
        unresolved += 1
    else:
        guide_counts: Counter[str] = Counter()
        guide_items: dict[str, list[tuple[str | None, Any]]] = {}
        for section in spine:
            if section.get("kind") == "instruction":
                continue
            guide_section = section.get("id")
            for item in section.get("items", []):
                iid = item.get("id")
                if isinstance(iid, str) and iid:
                    guide_counts[iid] += 1
                    guide_items.setdefault(iid, []).append((guide_section, item.get("question")))
                else:
                    unresolved += 1
        planned_counts = Counter(item.get("id") for _, item in items
                                 if isinstance(item.get("id"), str) and item["id"])
        unresolved += sum((guide_counts - planned_counts).values()) + sum((planned_counts - guide_counts).values())
        for sid, item in items:
            matches = guide_items.get(item.get("id"), [])
            if len(matches) == 1:
                guide_section, question = matches[0]
                if (not isinstance(question, str) or not question.strip() or question != item.get("question")
                        or (guide_section is not None and guide_section != sid)):
                    unresolved += 1
    unasked: list[dict[str, Any]] = []
    not_observed: list[dict[str, Any]] = []
    for sid, item in items:
        iid, asks = item.get("id"), item.get("asks")
        if (not isinstance(iid, str) or not iid or counts[iid] != 1 or not isinstance(asks, list)
                or not isinstance(item.get("question"), str) or not item["question"].strip()
                or (sid is not None and (not isinstance(sid, str) or not sid))):
            unresolved += 1
            continue
        if any(not isinstance(a, dict) or not isinstance(a.get("session"), str) or a["session"] not in known
               for a in asks):
            unresolved += 1
            continue
        if asks:
            continue
        if item.get("source") == "both":
            unresolved += 1
            continue
        row = {"id": iid, "section_id": sid, "label": item.get("label"), "question": item.get("question")}
        (unasked if complete else not_observed).append(row)
    if unresolved:
        # A complete session inventory is not a complete question inventory
        # when any item's identity or ask record cannot be trusted.
        complete = False
        not_observed.extend(unasked)
        unasked = []
    return {"status": "available", "complete": complete, "unasked": unasked,
            "not_observed": not_observed, "unresolved": unresolved}


def load_screens_state(request: Any, db: Any, project_id: int) -> dict[str, Any]:
    """Screen names and visible quote IDs, without stills or raw screen text.

    The lens includes hidden quotes for its own controls. Recheck eligibility
    here, and fail closed on duplicate DOM IDs or a mismatched session. When
    the lens is unavailable, cached screens are withheld. This helper is not
    registered as an Ask or MCP tool.
    """
    from bristlenose.server.routes.screens import derive_project_screens

    payload, _ = derive_project_screens(request, db, project_id)
    return _filter_screens_state(payload, db, project_id)


def _filter_screens_state(payload: dict[str, Any], db: Any, project_id: int) -> dict[str, Any]:
    from collections import Counter

    from bristlenose.server.speaker_slots import analysis_quotes, evidence_quotes

    evidence = evidence_quotes(db, project_id)
    def dom_id(q: Any) -> str:
        return quote_dom_id(q.participant_id, q.start_timecode, q.ordinal)

    counts = Counter(dom_id(q) for q in evidence)
    allowed = {dom_id(q): q.session_id for q in analysis_quotes(db, project_id) if counts[dom_id(q)] == 1}
    screens = []
    available = payload.get("enabled", False) and payload.get("unavailable") is None
    for screen in payload.get("screens", []) if available else []:
        tabs = []
        for tab in screen.get("tabs", []):
            session = tab.get("session_id")
            candidates = [p.get("dom_id") for p in tab.get("pins", [])] + tab.get("loose", [])
            ids = list(dict.fromkeys(qid for qid in candidates if qid in allowed and allowed[qid] == session))
            tabs.append({"session_id": session, "quote_ids": ids})
        screens.append({"key": screen.get("key"), "name": screen.get("name"), "tabs": tabs})
    return {"enabled": payload.get("enabled", False), "unavailable": payload.get("unavailable"),
            "pending": payload.get("pending", False), "videos": payload.get("videos", 0),
            "indexed": payload.get("indexed", 0), "failed_count": len(payload.get("failed", {})),
            "blank_count": len(payload.get("blank", [])), "screens": screens}


def match_screens_topic(payload: dict[str, Any], topic: str) -> dict[str, Any]:
    """Find literal phrases in titles the Screens lens displays, locally only.

    Return positions in this exact response, not screen keys or screen text.
    Callers must re-read/revalidate before using a result: positions are not
    durable references. This helper is not registered as an Ask or MCP tool.
    """
    import unicodedata

    if payload.get("enabled") is not True or payload.get("unavailable", "missing") is not None:
        return {"status": "unavailable", "complete": False, "positions": []}
    screens = payload.get("screens")
    if not isinstance(screens, list):
        return {"status": "unavailable", "complete": False, "positions": []}

    videos, indexed = payload.get("videos"), payload.get("indexed")
    failed, pending = payload.get("failed"), payload.get("pending")
    complete = (type(videos) is int and type(indexed) is int and 0 <= indexed <= videos
                and indexed == videos and isinstance(failed, dict) and not failed
                and pending is False)

    def words(value: Any) -> tuple[str, ...]:
        if not isinstance(value, str):
            return ()
        return tuple(re.findall(r"[^\W_]+", unicodedata.normalize("NFKC", value).casefold()))

    needle = words(topic)
    if not needle:
        return {"status": "invalid_query", "complete": complete, "positions": []}
    positions: list[int] = []
    for i, screen in enumerate(screens):
        if not isinstance(screen, dict):
            complete = False
            continue
        key, name, tabs = screen.get("key"), screen.get("name"), screen.get("tabs")
        if not isinstance(key, str) or not isinstance(name, str) or not isinstance(tabs, list):
            complete = False
            continue
        if any(not isinstance(tab, dict) or not isinstance(tab.get("heading"), str) for tab in tabs):
            complete = False
            continue
        headings = list(dict.fromkeys(tab["heading"] for tab in tabs if tab["heading"]))
        # Section titles and non-path names are displayed as the name. For
        # path screens, each version uses its heading and the navigator
        # combines distinct headings, falling back to the path only when
        # no heading exists (screenModel.ts: screenTitle).
        titles = ([" · ".join(headings), *headings] if headings else [name]) if (
            not key.startswith("section:") and name.startswith("/")) else [name]
        for title in titles:
            haystack = words(title)
            if any(haystack[j:j + len(needle)] == needle for j in range(len(haystack) - len(needle) + 1)):
                positions.append(i)
                break
    status = "matched" if positions else "no_match" if complete else "incomplete"
    return {"status": status, "complete": complete, "positions": positions}


def find_screen_quote_ids(request: Any, db: Any, project_id: int, topic: str) -> dict[str, Any]:
    """Join one literal screen match to current visible quote IDs, locally only.

    Derive exactly once: matcher positions are valid only within that response.
    Ambiguity never merges evidence. No screen key, screen text, image or quote
    text is returned. This helper is not registered as an Ask or MCP tool.
    """
    from bristlenose.server.routes.screens import derive_project_screens

    payload, _ = derive_project_screens(request, db, project_id)
    match = match_screens_topic(payload, topic)
    positions = match["positions"]
    status = "ambiguous" if len(positions) > 1 else match["status"]
    result: dict[str, Any] = {"status": status, "complete": match["complete"], "quote_ids": []}
    if status != "matched":
        return result
    # Filtering and matching consume the same snapshot; never expose its key.
    selected = {**payload, "screens": [payload["screens"][positions[0]]]}
    filtered = _filter_screens_state(selected, db, project_id)
    result["quote_ids"] = list(dict.fromkeys(
        qid for screen in filtered["screens"] for tab in screen["tabs"] for qid in tab["quote_ids"]
    ))
    return result


def resolve_local_screen_quotes(db: Any, project_id: int, quote_ids: list[str]) -> dict[str, Any]:
    """Revalidate local Screens evidence and resolve the researcher's current edits.

    This is unregistered groundwork, not a provider tool. A caller must not
    treat its output as a durable grant: hiding, role changes and re-imports
    can invalidate it, so it must re-resolve on each use. Quote resolution
    alone does not revalidate membership of any particular screen.
    """
    from collections import Counter

    from bristlenose.server.models import QuoteEdit
    from bristlenose.server.speaker_slots import analysis_quotes, evidence_quotes

    def dom_id(q: Any) -> str:
        return quote_dom_id(q.participant_id, q.start_timecode, q.ordinal)

    evidence = evidence_quotes(db, project_id)
    counts = Counter(dom_id(q) for q in evidence)
    visible = {dom_id(q): q for q in analysis_quotes(db, project_id) if counts[dom_id(q)] == 1}
    seen: set[str] = set()
    selected = []
    rejected = 0
    for qid in quote_ids:
        if not isinstance(qid, str):
            rejected += 1
            continue
        if qid in seen:
            continue
        seen.add(qid)
        quote = visible.get(qid)
        if quote is None:
            rejected += 1
        else:
            selected.append((qid, quote))

    edits: dict[int, str] = {}
    if selected:
        for edit in (db.query(QuoteEdit).filter(QuoteEdit.quote_id.in_([q.id for _, q in selected]))
                     .order_by(QuoteEdit.edited_at.asc(), QuoteEdit.id.asc())):
            edits[edit.quote_id] = edit.edited_text
    return {"quotes": [{"quote_id": qid, "participant": q.participant_id, "session_id": q.session_id,
                        "text": edits.get(q.id, q.text)} for qid, q in selected], "rejected": rejected}


# ---------------------------------------------------------------------------
# Data structures
# ---------------------------------------------------------------------------


@dataclass
class CorpusQuote:
    """One quote as it appears in the assembled corpus."""

    dom_id: str
    participant_id: str
    session_id: str
    text: str
    sentiment: str
    tags: list[str] = field(default_factory=list)
    starred: bool = False
    where: str = ""
    start_timecode: float = 0.0


@dataclass
class CorpusContext:
    """A project's corpus formatted for an LLM prompt, plus its id universe.

    ``quotes_by_index`` is the generator-facing citation space (§5a
    Correction 2): quotes carry server-constructed ``[1]``, ``[2]``…
    markers in the prompt, so the model cites integers and a fabricated
    citation degrades to an out-of-range int caught by arithmetic.
    ``quotes_by_id`` keys the same quotes by their report DOM id — the
    stable identifier every downstream surface (rendering, deep links,
    the MCP workstream) speaks.
    """

    text: str
    quotes_by_id: dict[str, CorpusQuote]
    quotes_by_index: dict[int, CorpusQuote]
    quote_count: int
    total_quotes: int
    hidden_excluded: int
    truncated: bool
    char_count: int


# ---------------------------------------------------------------------------
# Corpus assembly
# ---------------------------------------------------------------------------


#: A hundred hours. Unbounded, a crafted id reached SQLite as an integer it cannot
#: hold and every route that resolves ids answered 500 (review, 17 Oct 2026).
_MAX_DOM_TIMECODE = 100 * 3600
#: Quotes one speaker starts in one second. Bounded for the same reason.
_MAX_DOM_ORDINAL = 10_000
_DIGITS = re.compile(r"[0-9]+")


def quote_dom_id(participant_id: str, start_timecode: float, ordinal: int) -> str:
    """The report's quote id: ``q-{participant}-{int(start)}``, with ``-{ordinal}``
    appended for every quote after the first that the speaker starts in that second.

    The one builder (``tests/test_quote_dom_id.py`` refuses any other spelling of a built
    id). The ordinal is required — a default of 0 is how a caller forgets it — and the
    sealed static render, whose quotes carry none, passes 0. Ordinal 0 keeps the form
    every stored key, URL anchor and Screens card already uses, so a project with no
    same-second pair reads exactly as before (R86).
    """
    base = f"q-{participant_id}-{int(start_timecode)}"
    return f"{base}-{ordinal}" if ordinal >= 1 else base


def parse_quote_dom_id(dom_id: str) -> tuple[str, int, int]:
    """``q-p1-123`` → ``("p1", 123, 0)``; ``q-p1-123-1`` → ``("p1", 123, 1)``.

    A speaker code is ``[pmo]\\d+`` (``assign_speaker_codes``), so the id's tail is
    the numbers: the start second, then the ordinal when a second number follows
    it. A participant carrying a dash is still read as long as its own tail is
    not two numbers (``q-long-name-123`` → ``long-name``). Raises ``ValueError``
    for anything else, including a number past the bounds above.
    """
    if not dom_id.startswith("q-"):
        raise ValueError(f"Invalid quote DOM ID: {dom_id}")
    tokens = dom_id[2:].split("-")
    if len(tokens) < 2:
        raise ValueError(f"Invalid quote DOM ID: {dom_id}")
    ordinal = 0
    if len(tokens) >= 3 and _DIGITS.fullmatch(tokens[-1]) and _DIGITS.fullmatch(tokens[-2]):
        ordinal = int(tokens.pop())
    if not _DIGITS.fullmatch(tokens[-1]):
        raise ValueError(f"Invalid timecode in DOM ID: {dom_id}")
    timecode = int(tokens.pop())
    participant_id = "-".join(tokens)
    if not participant_id:
        raise ValueError(f"Invalid quote DOM ID: {dom_id}")
    if timecode > _MAX_DOM_TIMECODE or ordinal > _MAX_DOM_ORDINAL:
        raise ValueError(f"Timecode out of range in DOM ID: {dom_id}")
    return participant_id, timecode, ordinal


def _quote_line(index: int, cq: CorpusQuote) -> str:
    """One corpus line: server-constructed citation index, speaker,
    metadata, then the quote text.

    The bracketed integer — not the DOM id — is the only citation token
    the model is given (§5a Correction 2, the LlamaIndex numbered-marker
    discipline). Ids stay server-side.
    """
    meta: list[str] = [cq.participant_id]
    if cq.sentiment:
        meta.append(cq.sentiment)
    if cq.tags:
        meta.append("tags: " + ", ".join(cq.tags))
    if cq.starred:
        meta.append("starred")
    return f'- [{index}] ({"; ".join(meta)}) "{cq.text}"'


def assemble_corpus_context(
    db: SASession,
    project_id: int,
    max_chars: int = DEFAULT_MAX_CHARS,
) -> CorpusContext:
    """Assemble a project's quotes into a deterministic prompt corpus.

    Order mirrors the report: sections (screen clusters by display order,
    quotes by start timecode) then themes (by id, quotes by session +
    timecode). Uncategorised pinned quotes — rare orphans that lost their
    grouping — are not included. Truncation at ``max_chars`` is stated in
    the corpus text itself and reported on the returned context; nothing
    is dropped silently.
    """
    from bristlenose.server.models import (
        ClusterQuote,
        Project,
        Quote,
        QuoteEdit,
        QuoteState,
        QuoteTag,
        ScreenCluster,
        TagDefinition,
        ThemeGroup,
        ThemeQuote,
    )

    project = db.query(Project).filter_by(id=project_id).first()
    project_name = project.name if project else f"project {project_id}"

    from bristlenose.server import speaker_slots
    from bristlenose.server.heading_names import HeadingNames

    headings = HeadingNames.load(db, project_id)

    all_quotes = speaker_slots.evidence_quotes(db, project_id)
    quote_by_pk: dict[int, Quote] = {q.id: q for q in all_quotes}
    quote_pks = list(quote_by_pk.keys())

    # Researcher state: starred / hidden, edited text, tag names.
    starred_pks: set[int] = set()
    hidden_pks: set[int] = set()
    if quote_pks:
        for state in db.query(QuoteState).filter(QuoteState.quote_id.in_(quote_pks)):
            if state.is_starred:
                starred_pks.add(state.quote_id)
            if state.is_hidden:
                hidden_pks.add(state.quote_id)

    edited_text: dict[int, str] = {}
    if quote_pks:
        edits = (
            db.query(QuoteEdit)
            .filter(QuoteEdit.quote_id.in_(quote_pks))
            .order_by(QuoteEdit.edited_at.asc(), QuoteEdit.id.asc())
            .all()
        )
        for edit in edits:  # ascending order: the latest edit wins
            edited_text[edit.quote_id] = edit.edited_text

    tags_by_pk: dict[int, list[str]] = {}
    if quote_pks:
        tag_rows = (
            db.query(QuoteTag.quote_id, TagDefinition.name)
            .join(TagDefinition, QuoteTag.tag_definition_id == TagDefinition.id)
            .filter(QuoteTag.quote_id.in_(quote_pks))
            .order_by(TagDefinition.name)
            .all()
        )
        for quote_pk, tag_name in tag_rows:
            tags_by_pk.setdefault(quote_pk, []).append(tag_name)

    def _corpus_quote(q: Quote, where: str) -> CorpusQuote:
        return CorpusQuote(
            dom_id=quote_dom_id(q.participant_id, q.start_timecode, q.ordinal),
            participant_id=q.participant_id,
            session_id=q.session_id,
            text=edited_text.get(q.id, q.text),
            sentiment=q.sentiment or "",
            tags=tags_by_pk.get(q.id, []),
            starred=q.id in starred_pks,
            where=where,
            start_timecode=q.start_timecode,
        )

    # Grouping joins, mirroring routes/quotes.py.
    cluster_to_pks: dict[int, list[int]] = {}
    if quote_pks:
        for link in db.query(ClusterQuote).filter(ClusterQuote.quote_id.in_(quote_pks)):
            cluster_to_pks.setdefault(link.cluster_id, []).append(link.quote_id)
    theme_to_pks: dict[int, list[int]] = {}
    if quote_pks:
        for tq in db.query(ThemeQuote).filter(ThemeQuote.quote_id.in_(quote_pks)):
            theme_to_pks.setdefault(tq.theme_id, []).append(tq.quote_id)

    # Build (heading, quotes) blocks in report order.
    blocks: list[tuple[str, str, list[CorpusQuote]]] = []  # (kind, heading, quotes)
    clusters = (
        db.query(ScreenCluster)
        .filter_by(project_id=project_id)
        .order_by(ScreenCluster.display_order)
        .all()
    )
    for cluster in clusters:
        members = [
            quote_by_pk[pk]
            for pk in cluster_to_pks.get(cluster.id, [])
            if pk in quote_by_pk and pk not in hidden_pks
        ]
        members.sort(key=lambda q: q.start_timecode)
        if members:
            label = headings.section(cluster)
            blocks.append(("Section", label, [_corpus_quote(q, label) for q in members]))

    themes = (
        db.query(ThemeGroup)
        .filter_by(project_id=project_id)
        .order_by(ThemeGroup.id)
        .all()
    )
    for theme in themes:
        members = [
            quote_by_pk[pk]
            for pk in theme_to_pks.get(theme.id, [])
            if pk in quote_by_pk and pk not in hidden_pks
        ]
        members.sort(key=lambda q: (q.session_id, q.start_timecode))
        if members:
            label = headings.theme(theme)
            blocks.append(("Theme", label, [_corpus_quote(q, label) for q in members]))

    # Speaker roster from codes only (anonymisation boundary).
    codes = sorted({q.participant_id for q in all_quotes if q.id not in hidden_pks})

    total_visible = len([q for q in all_quotes if q.id not in hidden_pks])

    # Render with a character budget. The cut is per whole quote line and is
    # announced in the corpus itself.
    lines: list[str] = [f"# Study: {project_name}", ""]
    if codes:
        lines.append("Speakers: " + ", ".join(codes))
        lines.append("")

    quotes_by_id: dict[str, CorpusQuote] = {}
    quotes_by_index: dict[int, CorpusQuote] = {}
    included = 0
    truncated = False
    char_count = sum(len(line) + 1 for line in lines)
    for kind, heading, block_quotes in blocks:
        if truncated:
            break
        header_line = f"## {kind}: {heading}"
        char_count += len(header_line) + 2
        lines.append(header_line)
        for cq in block_quotes:
            line = _quote_line(included + 1, cq)
            if char_count + len(line) + 1 > max_chars:
                truncated = True
                break
            lines.append(line)
            char_count += len(line) + 1
            quotes_by_id[cq.dom_id] = cq
            included += 1
            quotes_by_index[included] = cq
        lines.append("")

    if truncated:
        lines.append(
            f"[corpus truncated: {included} of {total_visible} quotes included]"
        )

    text = "\n".join(lines).strip() + "\n"
    return CorpusContext(
        text=text,
        quotes_by_id=quotes_by_id,
        quotes_by_index=quotes_by_index,
        quote_count=included,
        total_quotes=total_visible,
        hidden_excluded=len(hidden_pks),
        truncated=truncated,
        char_count=len(text),
    )


# ---------------------------------------------------------------------------
# Citation validation
# ---------------------------------------------------------------------------


def resolve_quote_indices(
    quote_indices: list[int],
    corpus: CorpusContext,
) -> tuple[list[CorpusQuote], list[int]]:
    """Split cited indices into (resolved corpus quotes, rejected ints).

    The generator-facing citation space is server-constructed (§5a
    Correction 2): the model only ever saw ``[1]``…``[n]`` markers, so a
    fabricated citation is an out-of-range integer and validation is
    arithmetic, not string matching. Anything not in
    ``corpus.quotes_by_index`` — zero, negative, past-the-end, or a
    non-integer that pydantic let through — lands in ``rejected``.

    Order is preserved; duplicate indices are dropped after their first
    appearance.
    """
    resolved: list[CorpusQuote] = []
    rejected: list[int] = []
    seen: set[int] = set()
    for raw in quote_indices:
        try:
            index = int(raw)
        except (TypeError, ValueError):
            continue
        if index in seen:
            continue
        seen.add(index)
        quote = corpus.quotes_by_index.get(index)
        if quote is not None:
            resolved.append(quote)
        else:
            rejected.append(index)
    return resolved, rejected


def resolve_quote_ids(
    quote_ids: list[str],
    corpus: CorpusContext,
) -> tuple[list[CorpusQuote], list[str]]:
    """Split cited ids into (resolved corpus quotes, rejected id strings).

    The stable-id sibling of ``resolve_quote_indices``, for surfaces that
    speak report DOM ids (the MCP workstream's tool responses resolve ids
    this way). The check is corpus membership, deliberately stricter than
    DB presence: a model can only honestly cite what was in the context
    it was shown. An invented id, a malformed id, an id from another
    project, or an id for a hidden/truncated-out quote all land in
    ``rejected`` — without this check the citations are theatre.

    Order is preserved; duplicate ids are dropped after their first
    appearance. Any surface that presents citations must surface the
    ``rejected`` count too — silently dropping refused citations makes the
    validation invisible exactly when it fired.
    """
    resolved: list[CorpusQuote] = []
    rejected: list[str] = []
    seen: set[str] = set()
    for raw_id in quote_ids:
        cited = str(raw_id).strip()
        if not cited or cited in seen:
            continue
        seen.add(cited)
        quote = corpus.quotes_by_id.get(cited)
        if quote is not None:
            resolved.append(quote)
        else:
            rejected.append(cited)
    return resolved, rejected


# ---------------------------------------------------------------------------
# Curated signal detection (the report view)
# ---------------------------------------------------------------------------

def _mcp_anonymise_active(project: object) -> bool:
    """Which Anonymise switch governs this process?

    ``BRISTLENOSE_MCP_ANONYMISE`` present → the desktop's GLOBAL switch
    (Settings ▸ MCP Agents, off by default) — it wins BOTH ways and the
    per-project DB flag is ignored entirely: v1 deliberately has one
    switch, not a per-project matrix (decided 1 Aug 2026; the per-project
    UI was retired as over-build). Absent (the CLI, tests) → the
    per-project ``projects.mcp_anonymise`` flag, unchanged.
    """
    override = os.environ.get("BRISTLENOSE_MCP_ANONYMISE")
    if override is not None:
        return override.strip().lower() in {"1", "true", "yes", "on"}
    return bool(getattr(project, "mcp_anonymise", False))


def resolve_speaker_names(db: SASession, project_id: int) -> dict[str, str]:
    """Speaker code → display name, honouring the Anonymise switch.

    Returns {} when anonymise is active (see ``_mcp_anonymise_active`` for
    which switch governs) — the ONLY gate through which assistant surfaces
    may reach the persons table. Display-name policy mirrors the
    quotes/sessions routes (short name, else full name). The desktop's
    global switch rides the serve env (applied on the prefs-changed
    restart, like every other Settings preference); the CLI/DB flag is
    read at call time as before.

    Keyed by identity code (route C, ``speaker_slots``): a moderator's code is
    project-wide, so ``m2`` names one person. An unidentified ``m?`` has no
    entry, nor does a moderator no paragraph is credited to (design-people.md
    §L4 P1: the agent sees the speakers the page shows).
    """
    from bristlenose.server.models import Project
    from bristlenose.server.speaker_slots import shown_identities

    project = db.get(Project, project_id)
    if project is None or _mcp_anonymise_active(project):
        return {}
    names: dict[str, str] = {}
    for code, person in shown_identities(db, project_id).items():
        display = person.short_name or person.full_name or ""
        if display:
            names[code] = display
    return names


def session_team(db: SASession, project_id: int) -> dict[str, list[tuple[str, str]]]:
    """Session id → its moderators and observers as (identity code, role).

    Codes only, no names — ungated like the rest of the code roster. An
    unidentified slot is listed as ``m?`` / ``o?``. A speaker no paragraph is
    credited to is left out, as the page leaves them out (design-people.md
    §L4 P1).
    """
    from bristlenose.server.speaker_slots import is_team, project_slots

    result: dict[str, list[tuple[str, str]]] = {}
    for slot in project_slots(db, project_id):
        if is_team(slot.row) and slot.shown:
            result.setdefault(slot.session_id, []).append((slot.code, slot.role))
    return result


def resolve_session_speaker_names(
    db: SASession, project_id: int,
) -> dict[str, dict[str, str]]:
    """Session id → moderator/observer identity code → display name.

    The same gate as ``resolve_speaker_names`` (``{}`` under Anonymise), and
    the same display policy. An unidentified slot has no entry. Participants
    are not here: the flat map names them.
    """
    from bristlenose.server.models import Project
    from bristlenose.server.speaker_slots import is_team, project_slots

    project = db.get(Project, project_id)
    if project is None or _mcp_anonymise_active(project):
        return {}
    result: dict[str, dict[str, str]] = {}
    for slot in project_slots(db, project_id):
        if not is_team(slot.row) or not slot.name or not slot.shown:
            continue
        result.setdefault(slot.session_id, {})[slot.code] = slot.name
    return result


#: Lenses ``load_signals`` accepts.
SIGNAL_LENSES: tuple[str, ...] = ("sentiment", "tags")


@dataclass
class SignalsResult:
    """Signals computed over the curated corpus, plus their context."""

    signals: list[Any]  # list[bristlenose.signals.models.Signal]
    total_participants: int
    group_colour_sets: dict[str, str]  # tags lens only; empty for sentiment



def load_signals(
    db: SASession,
    project_id: int,
    lens: str = "sentiment",
    top_n: int = 12,
) -> SignalsResult:
    """Signal detection over the CURATED corpus — the researcher's report view.

    Deliberately diverges from the signals routes (which compute over the
    raw engine view): hidden quotes are excluded, researcher-edited text
    replaces pipeline text, and unreviewed AutoCode proposals contribute
    nothing (accepted tags — ``QuoteTag`` rows — are the only tag truth).
    The computation itself is the shipped ``bristlenose/signals`` maths,
    not a parallel implementation.
    """
    from dataclasses import dataclass as _dc
    from dataclasses import field as _field

    from bristlenose.models import Sentiment
    from bristlenose.server.models import (
        ClusterQuote,
        CodebookGroup,
        DeletedBadge,
        ProjectCodebookGroup,
        QuoteEdit,
        QuoteState,
        QuoteTag,
        ScreenCluster,
        TagDefinition,
        ThemeGroup,
        ThemeQuote,
    )
    from bristlenose.signals.detect import detect_signals
    from bristlenose.signals.generic_detect import QuoteRecord, detect_signals_generic
    from bristlenose.signals.generic_matrix import (
        QuoteContribution,
        build_matrix_from_contributions,
    )
    from bristlenose.signals.matrix import build_section_matrix, build_theme_matrix

    if lens not in SIGNAL_LENSES:
        msg = f"unknown lens {lens!r} — valid lenses: {list(SIGNAL_LENSES)}"
        raise ValueError(msg)

    from bristlenose.server import speaker_slots

    all_quotes = speaker_slots.evidence_quotes(db, project_id)
    if not all_quotes:
        return SignalsResult(signals=[], total_participants=0, group_colour_sets={})
    quote_pks = [q.id for q in all_quotes]

    hidden_pks: set[int] = {
        state.quote_id
        for state in db.query(QuoteState).filter(QuoteState.quote_id.in_(quote_pks))
        if state.is_hidden
    }
    edited_text: dict[int, str] = {}
    edits = (
        db.query(QuoteEdit)
        .filter(QuoteEdit.quote_id.in_(quote_pks))
        .order_by(QuoteEdit.edited_at.asc(), QuoteEdit.id.asc())
        .all()
    )
    for edit in edits:  # ascending order: the latest edit wins
        edited_text[edit.quote_id] = edit.edited_text

    # The researcher's removed sentiment badges are curation too — a
    # de-badged quote must not drive a sentiment cell (report view).
    deleted_badges: set[tuple[int, str]] = {
        (row.quote_id, row.sentiment)
        for row in db.query(DeletedBadge).filter(DeletedBadge.quote_id.in_(quote_pks))
    }

    visible = [q for q in all_quotes if q.id not in hidden_pks]
    if not visible:
        return SignalsResult(signals=[], total_participants=0, group_colour_sets={})
    visible_pks = {q.id for q in visible}
    total_participants = len({
        q.participant_id for q in visible if q.participant_id.startswith("p")
    })

    clusters = (
        db.query(ScreenCluster)
        .filter_by(project_id=project_id)
        .order_by(ScreenCluster.display_order)
        .all()
    )
    themes = (
        db.query(ThemeGroup)
        .filter_by(project_id=project_id)
        .order_by(ThemeGroup.id)
        .all()
    )
    from bristlenose.server.heading_names import HeadingNames

    headings = HeadingNames.load(db, project_id)
    cluster_members: dict[int, list[int]] = {}
    for cq in db.query(ClusterQuote).filter(ClusterQuote.quote_id.in_(visible_pks)):
        cluster_members.setdefault(cq.cluster_id, []).append(cq.quote_id)
    theme_members: dict[int, list[int]] = {}
    for tq in db.query(ThemeQuote).filter(ThemeQuote.quote_id.in_(visible_pks)):
        theme_members.setdefault(tq.theme_id, []).append(tq.quote_id)
    quote_by_pk = {q.id: q for q in visible}

    if lens == "sentiment":

        @_dc
        class _QuoteAdapter:
            text: str
            participant_id: str
            session_id: str
            start_timecode: float
            sentiment: Sentiment | None
            intensity: int
            segment_index: int
            ordinal: int

        @_dc
        class _ClusterAdapter:
            screen_label: str
            display_order: int
            quotes: list[Any] = _field(default_factory=list)

        @_dc
        class _ThemeAdapter:
            theme_label: str
            quotes: list[Any] = _field(default_factory=list)

        adapters: dict[int, object] = {}
        for q in visible:
            sent: Sentiment | None = None
            if q.sentiment and (q.id, q.sentiment) not in deleted_badges:
                try:
                    sent = Sentiment(q.sentiment)
                except ValueError:
                    pass
            adapters[q.id] = _QuoteAdapter(
                text=edited_text.get(q.id, q.text),
                participant_id=q.participant_id,
                session_id=q.session_id,
                start_timecode=q.start_timecode,
                sentiment=sent,
                intensity=q.intensity,
                segment_index=q.segment_index,
                ordinal=q.ordinal,
            )

        cluster_adapters = []
        for c in clusters:
            ca = _ClusterAdapter(screen_label=headings.section(c), display_order=c.display_order)
            ca.quotes = [adapters[pk] for pk in cluster_members.get(c.id, [])]
            cluster_adapters.append(ca)
        theme_adapters = []
        for t in themes:
            ta = _ThemeAdapter(theme_label=headings.theme(t))
            ta.quotes = [adapters[pk] for pk in theme_members.get(t.id, [])]
            theme_adapters.append(ta)

        section_matrix = build_section_matrix(cluster_adapters)  # type: ignore[arg-type]
        theme_matrix = build_theme_matrix(theme_adapters)  # type: ignore[arg-type]
        result = detect_signals(
            section_matrix,
            theme_matrix,
            cluster_adapters,  # type: ignore[arg-type]
            theme_adapters,  # type: ignore[arg-type]
            total_participants,
            top_n=top_n,
        )
        return SignalsResult(
            signals=list(result.signals),
            total_participants=total_participants,
            group_colour_sets={},
        )

    # lens == "tags" — accepted tags only, over active codebook groups.
    pcg_rows = (
        db.query(ProjectCodebookGroup)
        .filter_by(project_id=project_id)
        .order_by(ProjectCodebookGroup.sort_order)
        .all()
    )
    from bristlenose.server.models import UNCATEGORISED_GROUP_NAME

    # Mirror the analysis route's group scope: the Uncategorised holding pen
    # (where ad-hoc tags land by default) is not an analytical column.
    groups = [
        g
        for g in (db.get(CodebookGroup, r.codebook_group_id) for r in pcg_rows)
        if g and g.name != UNCATEGORISED_GROUP_NAME
    ]
    if not groups:
        return SignalsResult(
            signals=[], total_participants=total_participants, group_colour_sets={},
        )
    group_id_to_name = {g.id: g.name for g in groups}
    colour_sets = {g.name: g.colour_set for g in groups}
    col_labels = [g.name for g in groups]

    tag_defs = (
        db.query(TagDefinition)
        .filter(TagDefinition.codebook_group_id.in_(group_id_to_name.keys()))
        .all()
    )
    tag_def_to_group = {td.id: group_id_to_name[td.codebook_group_id] for td in tag_defs}
    tag_def_to_name = {td.id: td.name for td in tag_defs}
    if not tag_def_to_group:
        return SignalsResult(
            signals=[], total_participants=total_participants, group_colour_sets={},
        )

    quote_section: dict[int, str] = {}
    for c in clusters:
        for pk in cluster_members.get(c.id, []):
            quote_section[pk] = headings.section(c)
    quote_theme: dict[int, str] = {}
    for t in themes:
        for pk in theme_members.get(t.id, []):
            quote_theme[pk] = headings.theme(t)

    accepted = (
        db.query(QuoteTag)
        .filter(
            QuoteTag.tag_definition_id.in_(tag_def_to_group.keys()),
            QuoteTag.quote_id.in_(visible_pks),
        )
        .all()
    )
    quote_groups: dict[int, dict[str, list[str]]] = {}
    for qt in accepted:
        gname = tag_def_to_group.get(qt.tag_definition_id)
        tname = tag_def_to_name.get(qt.tag_definition_id, "")
        if gname is None:
            continue
        names = quote_groups.setdefault(qt.quote_id, {}).setdefault(gname, [])
        if tname and tname not in names:
            names.append(tname)
    if not quote_groups:
        return SignalsResult(
            signals=[], total_participants=total_participants, group_colour_sets={},
        )

    section_contributions: list[QuoteContribution] = []
    theme_contributions: list[QuoteContribution] = []
    section_lookup: dict[str, list[QuoteRecord]] = {}
    theme_lookup: dict[str, list[QuoteRecord]] = {}
    for pk, per_group in quote_groups.items():
        quote = quote_by_pk.get(pk)
        if quote is None:
            continue
        section_label = quote_section.get(pk)
        theme_label = quote_theme.get(pk)
        for gname, tag_names in per_group.items():
            record = QuoteRecord(
                text=edited_text.get(pk, quote.text),
                participant_id=quote.participant_id,
                session_id=quote.session_id,
                start_seconds=quote.start_timecode,
                intensity=quote.intensity,
                tag_names=tag_names,
                segment_index=quote.segment_index,
                ordinal=quote.ordinal,
            )
            if section_label:
                section_contributions.append(QuoteContribution(
                    row_label=section_label,
                    col_label=gname,
                    participant_id=quote.participant_id,
                    intensity=quote.intensity,
                    weight=1.0,
                ))
                section_lookup.setdefault(f"{section_label}|{gname}", []).append(record)
            if theme_label:
                theme_contributions.append(QuoteContribution(
                    row_label=theme_label,
                    col_label=gname,
                    participant_id=quote.participant_id,
                    intensity=quote.intensity,
                    weight=1.0,
                ))
                theme_lookup.setdefault(f"{theme_label}|{gname}", []).append(record)

    section_matrix = build_matrix_from_contributions(
        section_contributions, [headings.section(c) for c in clusters], col_labels,
    )
    theme_matrix = build_matrix_from_contributions(
        theme_contributions, [headings.theme(t) for t in themes], col_labels,
    )
    signals, _, _ = detect_signals_generic(
        section_matrix,
        theme_matrix,
        col_labels,
        total_participants,
        section_lookup,
        theme_lookup,
        top_n=top_n,
    )
    return SignalsResult(
        signals=signals,
        total_participants=total_participants,
        group_colour_sets=colour_sets,
    )
