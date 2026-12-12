"""How releases 0.33.0 to 0.37.0 keyed a session by name. Frozen: never edit.

A ``sessions.json`` written by those releases (registry versions 1 and 2) holds
only name keys, made by these rules, which today's grouping no longer computes:
0.38.0 split the same name in two subfolders into two sessions, and 0.42.0 paired
a Zoom web-portal video with its transcript. ``SessionRegistry.apply`` asks these
rules only for a session today's keys miss, so a study last run on those releases
keeps each recording's number (docs/design-schema-evolution.md, open decision 10,
ruled 12 Dec 2026).

The code below is ``bristlenose/stages/s01_ingest.py`` at tag ``v0.37.0``,
copied verbatim; it is byte-identical in every release from 0.33.0 to 0.37.0.
``tests/test_file_corpus.py`` checks the copy against the tags. Like a released
migration, it is a record of what a release did, not code to improve.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from bristlenose.models import InputFile

_TEAMS_SUFFIX_RE = re.compile(
    r"[\s-]+\d{8}_\d{6}(utc)?-(meeting recording|meeting transcript)$",
    re.IGNORECASE,
)

_ZOOM_CLOUD_TAIL_RE = re.compile(
    r"_\d{9,11}_[a-z]{3}_\d{1,2}_\d{4}$",
    re.IGNORECASE,
)

_ZOOM_CLOUD_PREFIX_RE = re.compile(
    r"^audio transcript_",
    re.IGNORECASE,
)

_ZOOM_LOCAL_DIR_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}\s+\d{2}\.\d{2}\.\d{2}\s+.+\s+\d{9,11}$",
)

_GMEET_PAREN_RE = re.compile(
    r"\s+\(\d{4}-\d{1,2}-\d{1,2}\s+at\s+.+?\)\s*$",
    re.IGNORECASE,
)

_GMEET_TRANSCRIPT_SUFFIX_RE = re.compile(
    r"\s*[-–]\s*transcript$",
    re.IGNORECASE,
)

_GMEET_TAIL_RE = re.compile(
    r"\s*[-–]\s*"                          # " - " before the timestamp
    r"\d{4}[_/.-]\d{2}[_/.-]\d{2}"         # 2026_08_15  /  2026/08/15
    r"\s+\d{1,2}[_:.]\d{2}"                # 23_02       /  23:02
    r"(?:\s+[a-z]{2,5}(?:[+-]\d{1,2})?)?"  # BST / UTC / GMT-5   (optional)
    r"\s*[-–]\s*"                          # " - " before the kind
    r".{1,30}$",                           # Recording / Gravació / 錄影 …
    re.IGNORECASE,
)

_BN_DOWNLOAD_PREFIX_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}\s+\d{4}\s*[—–-]\s*",
)

_BN_DOWNLOAD_STAMP_RE = re.compile(
    r"^(?P<stamp>\d{4}-\d{2}-\d{2}\s+\d{4})\s*[—–-]\s*(?P<title>.+)$",
)

def _normalise_stem(stem: str) -> str:
    """Normalise a filename stem for session matching.

    Strips platform-specific naming suffixes so that a video file and its
    transcript end up with the same key even when the platforms use different
    filename conventions.

    Expects *stem* to already be lowercased.
    """
    # 1. Legacy suffixes (existing behaviour)
    for suffix in ("_transcript", "_subtitles", "_captions", "_sub", "_srt"):
        if stem.endswith(suffix):
            stem = stem[: -len(suffix)]
            break

    # 2. Bristlenose's own download naming, first: a file we fetched wears no
    #    vendor convention at all, so none of the platform rules below can see
    #    it. Stripping the stamp is what lets it meet a hand-fetched transcript.
    stem = _BN_DOWNLOAD_PREFIX_RE.sub("", stem)

    # 3. Teams: strip "-Meeting Recording" / "-meeting transcript" + date prefix
    stem = _TEAMS_SUFFIX_RE.sub("", stem)

    # 4. Zoom cloud: strip "Audio Transcript_" prefix and trailing "_ID_DATE"
    stem = _ZOOM_CLOUD_PREFIX_RE.sub("", stem)
    stem = _ZOOM_CLOUD_TAIL_RE.sub("", stem)

    # 5. Google Meet: the dated tail first — it needs the trailing kind in order
    #    to match, and `_GMEET_TRANSCRIPT_SUFFIX_RE` would otherwise eat it.
    stem = _GMEET_TAIL_RE.sub("", stem)
    stem = _GMEET_TRANSCRIPT_SUFFIX_RE.sub("", stem)
    stem = _GMEET_PAREN_RE.sub("", stem)

    return stem.strip()

def _is_zoom_local_dir(dir_name: str) -> bool:
    """Return True if *dir_name* matches the Zoom local recording folder pattern."""
    return bool(_ZOOM_LOCAL_DIR_RE.match(dir_name))

def _stamp_and_title(stem: str) -> tuple[str | None, str]:
    """Split a lowercased stem into Bristlenose's download stamp and its key.

    Returns ``(stamp, key)`` — ``stamp`` is ``"2026-09-03 1000"`` for a file
    our import named and ``None`` for everything else; ``key`` is the
    normalised stem both kinds of file match on.
    """
    m = _BN_DOWNLOAD_STAMP_RE.match(stem)
    stamp = m.group("stamp") if m else None
    return stamp, _normalise_stem(stem)

def session_key(files: list[InputFile]) -> str:
    """The stable identity of a session's file group — what the grouping keys on.

    Derived from the files rather than from the sid, so the same interview gets
    the same key on every run however the sessions around it change. Mirrors
    the three grouping passes: a Zoom local folder is its own key; a group that
    holds a file carrying our download stamp is keyed by (stamp, title), since
    an unstamped file only ever joins such a group; anything else is keyed by
    its normalised stem. A later transcript joining an existing recording does
    not change the key, which is the point — the session keeps its number.
    """
    for f in files:
        parent = f.path.parent.name
        if parent and _is_zoom_local_dir(parent):
            return f"zoom:{parent}"
    for f in files:
        stamp, key = _stamp_and_title(f.path.stem.lower())
        if stamp is not None:
            return f"stamp:{stamp}|{key}"
    _stamp, key = _stamp_and_title(files[0].path.stem.lower())
    return f"stem:{key}"
