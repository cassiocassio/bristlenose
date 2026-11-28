"""Video thumbnail extraction: keyframe selection heuristic and FFmpeg wrapper."""

from __future__ import annotations

import logging
import platform
import subprocess
from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING

from bristlenose.utils.bundled_binary import binary_command
from bristlenose.utils.fs import CloudFetchTimeoutError, ensure_materialised

if TYPE_CHECKING:
    from bristlenose.models import FullTranscript, InputSession

logger = logging.getLogger(__name__)

# Heuristic constants
_WINDOW_SECONDS = 180.0  # First 3 minutes
_FALLBACK_SECONDS = 60.0  # If no participant found, grab frame at 1 min

# FFmpeg output settings — 4× display width (96 px CSS) for retina.
_THUMB_WIDTH = 384
_THUMB_QUALITY = 5  # JPEG quality scale: 2 = best, 31 = worst


def choose_thumbnail_time(
    transcript: FullTranscript,
    *,
    window_seconds: float = _WINDOW_SECONDS,
    fallback_seconds: float = _FALLBACK_SECONDS,
) -> float:
    """Choose the best timestamp for a thumbnail frame.

    Heuristic:
    1. Find the first PARTICIPANT segment within the first *window_seconds*.
    2. Use its *end_time* — the boundary between segments where the
       participant's mouth is likely closed (better still frame).
    3. If no participant segment found, return *fallback_seconds*.
    4. If the video is shorter than *fallback_seconds*, return 0.0.

    Args:
        transcript: Full transcript with speaker roles assigned.
        window_seconds: Only consider segments within this many seconds.
        fallback_seconds: Default timestamp when no participant found.

    Returns:
        Timestamp in seconds for the keyframe.
    """
    from bristlenose.models import SpeakerRole

    for seg in transcript.segments:
        if seg.start_time > window_seconds:
            break
        if seg.speaker_role == SpeakerRole.PARTICIPANT:
            return seg.end_time

    # Fallback: no participant in the window.
    if transcript.duration_seconds < fallback_seconds:
        return 0.0
    return fallback_seconds


def extract_thumbnail(
    video_path: Path,
    output_path: Path,
    timestamp: float,
    *,
    width: int = _THUMB_WIDTH,
    quality: int = _THUMB_QUALITY,
) -> Path | None:
    """Extract a single JPEG frame from a video file.

    Uses FFmpeg's ``-ss`` (input seeking) for fast keyframe-based seeking,
    then scales to *width* pixels (preserving aspect ratio).

    Args:
        video_path: Path to the source video file.
        output_path: Where to write the JPEG thumbnail.
        timestamp: Time in seconds to seek to.
        width: Target width in pixels (height auto-scaled to preserve ratio).
        quality: JPEG quality (2 = best, 31 = worst).

    Returns:
        Path to the written thumbnail, or ``None`` if extraction failed.
    """
    output_path.parent.mkdir(parents=True, exist_ok=True)

    # Hardware decode on macOS, then software if that fails. An FFmpeg built
    # without VideoToolbox (a source build with --disable-autodetect, found on
    # a native Intel Mac walk, 28 Nov 2026) exits 244 with "No device
    # available for decoder" on every thumbnail. Audio extraction never trips
    # this, because -vn means no video decoder is opened.
    attempts: list[list[str]] = [[]]
    if platform.system() == "Darwin":
        attempts.insert(0, ["-hwaccel", "videotoolbox"])

    try:
        # Fetch first if this is a cloud placeholder, so the download doesn't
        # burn the 30s budget below. A thumbnail is cosmetic, so a fetch that
        # never lands degrades to "no thumbnail" rather than failing the run —
        # but it degrades *loudly* in the log, because this site historically
        # swallowed the reason and thumbnails just silently vanished.
        ensure_materialised(video_path)
    except CloudFetchTimeoutError as exc:
        logger.warning("No thumbnail for %s: %s", video_path.name, exc)
        return None

    try:
        for hwaccel in attempts:
            result = subprocess.run(
                [
                    binary_command("ffmpeg"),
                    *hwaccel,
                    "-ss", str(timestamp),
                    "-i", str(video_path),
                    "-frames:v", "1",
                    "-vf", f"scale={width}:-1",
                    "-q:v", str(quality),
                    "-y",
                    str(output_path),
                ],
                capture_output=True,
                text=True, encoding="utf-8", errors="replace",
                timeout=30,
            )
            if result.returncode == 0:
                break
        else:
            logger.warning(
                "Thumbnail extraction failed for %s: %s",
                video_path.name,
                result.stderr.strip()[-200:],
            )
            return None
    except (subprocess.TimeoutExpired, FileNotFoundError) as exc:
        logger.warning("Could not extract thumbnail from %s: %s", video_path.name, exc)
        return None

    if output_path.exists() and output_path.stat().st_size > 0:
        logger.info("Extracted thumbnail: %s @ %.1fs", video_path.name, timestamp)
        return output_path

    return None


def extract_thumbnails(
    sessions: list[InputSession],
    transcripts: Sequence[FullTranscript],
    thumbnails_dir: Path,
) -> dict[str, Path]:
    """Extract thumbnail frames for all video sessions.

    Skips sessions without video files and sessions where the thumbnail
    already exists on disk (cache-friendly for resume).

    Args:
        sessions: All input sessions (for video file paths).
        transcripts: All transcripts (for speaker role heuristic).
        thumbnails_dir: Directory to write thumbnails into.

    Returns:
        Mapping of session_id to path of the thumbnail JPEG.
    """
    from bristlenose.models import FileType

    # Build transcript lookup.
    transcript_by_sid: dict[str, FullTranscript] = {
        t.session_id: t for t in transcripts
    }

    thumbnail_map: dict[str, Path] = {}

    for session in sessions:
        if not session.has_video:
            continue

        sid = session.session_id
        output_path = thumbnails_dir / f"{sid}.jpg"

        # Find the video file — never one set aside (a copy, or a file that
        # joined the session after it was analysed, #129).
        video_file = next(
            (f for f in session.files if f.file_type == FileType.VIDEO and f.error is None),
            None,
        )

        # Cache: reuse the thumbnail while it still comes from this video.
        if output_path.exists() and output_path.stat().st_size > 0:
            if video_file is None or not video_file.path.exists():
                thumbnail_map[sid] = output_path  # nothing to check against
                continue
            if _thumbnail_is_current(output_path, video_file.path):
                thumbnail_map[sid] = output_path
                continue
            logger.info("Thumbnail for %s is from an older video; regenerating", sid)

        if video_file is None or not video_file.path.exists():
            continue

        # Choose timestamp from transcript heuristic.
        transcript = transcript_by_sid.get(sid)
        if transcript:
            timestamp = choose_thumbnail_time(transcript)
        else:
            timestamp = _FALLBACK_SECONDS

        # Extract.
        result = extract_thumbnail(video_file.path, output_path, timestamp)
        if result is not None:
            thumbnail_map[sid] = result
            _record_thumbnail_source(output_path, video_file.path)

    return thumbnail_map


def _source_stamp(video_path: Path) -> str:
    st = video_path.stat()
    return f"{st.st_size}:{st.st_mtime_ns}"


def _stamp_path(thumbnail: Path) -> Path:
    """``s1.jpg.src`` beside ``s1.jpg``: the size and mtime of the video the
    thumbnail was cut from."""
    return thumbnail.with_name(thumbnail.name + ".src")


def _record_thumbnail_source(thumbnail: Path, video_path: Path) -> None:
    try:
        _stamp_path(thumbnail).write_text(_source_stamp(video_path), encoding="utf-8")
    except OSError as exc:  # cosmetic: a missing stamp only costs a re-cut
        logger.debug("Could not record thumbnail source for %s: %s", thumbnail.name, exc)


def _thumbnail_is_current(thumbnail: Path, video_path: Path) -> bool:
    """Whether *thumbnail* was cut from *video_path* as it is now.

    Until 12 Oct 2026 any ``sN.jpg`` on disk was reused whatever the video had
    become — a re-exported or replaced recording kept the old frame. A
    thumbnail with no record (from before that date) is adopted as-is and
    given one, so it is checked from then on.
    """
    stamp = _stamp_path(thumbnail)
    try:
        current = _source_stamp(video_path)
    except OSError:
        return True
    if not stamp.exists():
        _record_thumbnail_source(thumbnail, video_path)
        return True
    try:
        return stamp.read_text(encoding="utf-8").strip() == current
    except OSError:
        return True
