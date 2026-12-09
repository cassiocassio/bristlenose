"""The notebook's clips for sharing (docs/design-notebook.md §12.4).

A job cuts each open clip in the renderer's **frozen manifest**, encodes it to
send (``FFmpegBackend.share_encode``), and only then writes the notebook's text
beside the clips, from the same manifest, so every link names a file that was
made. One clip per block, no merging. Its own queue: Extract Video Clips'
``_jobs`` is never touched, so one cannot cancel or block the other.

**"Done" requires every manifest file to exist and be non-empty.** Otherwise
the job ends ``incomplete`` with the manifest numbers it could not make, and
the text leaves their links out rather than pointing at nothing.

The folder is ``<output>/notebook/``: ``notebook.md`` and ``clips/``. Each
export is built in a hidden folder beside it and swapped in whole. It then
removes only what the last one recorded it wrote (``.notebook-export.json``),
by names of a known-good shape, inside the folder, never through a link, and
never anything else a researcher put there.
"""

from __future__ import annotations

import asyncio
import dataclasses
import json
import logging
import re
import shutil
from pathlib import Path
from typing import Any

from fastapi import HTTPException

from bristlenose.server.busy import tracked
from bristlenose.server.clip_backend import FFmpegBackend
from bristlenose.server.clip_manifest import ClipSpec, apply_padding
from bristlenose.server.clip_subtitles import Cue, to_webvtt
from bristlenose.server.notebook_render import (
    Block,
    Clip,
    Rendered,
    to_docx,
    to_markdown,
    to_page_html,
)

logger = logging.getLogger(__name__)

#: project id → job. Never Extract Video Clips' ``clips_export._jobs``.
_jobs: dict[int, dict[str, Any]] = {}

RECORD = ".notebook-export.json"
TEXT_NAME = "notebook.md"
PAGE_NAME = "notebook.html"
WORD_NAME = "notebook.docx"
#: What each Export menu choice downloads, beside the clips (owner, 3 Dec 2026:
#: a clip the researcher opened travels with what they publish).
FORMAT_FILES = {"html": PAGE_NAME, "md": TEXT_NAME, "docx": WORD_NAME}

# Job states the client reads as codes and words in its own language.
RUNNING, COMPLETED, INCOMPLETE, CANCELLED, FAILED = (
    "running", "completed", "incomplete", "cancelled", "failed",
)


@dataclasses.dataclass(frozen=True)
class Planned:
    """One manifest clip, with what the cut needs."""

    clip: Clip
    spec: ClipSpec
    cues: list[Cue]


def plan(
    rendered: Rendered,
    session_media: dict[str, tuple[Path, bool]],
    session_durations: dict[str, float],
    cues_for: Any,
) -> tuple[list[Planned], list[int]]:
    """The manifest's clips with their sources, and the numbers with no media.

    ``cues_for(spec)`` builds a clip's subtitles from the live transcript; it is
    called now, while the caller's database session is open.
    """
    planned: list[Planned] = []
    no_media: list[int] = []
    for clip in rendered.manifest:
        media = session_media.get(clip.session)
        if media is None:
            no_media.append(clip.n)
            continue
        source, audio_only = media
        start, end = apply_padding(
            clip.start, clip.end, session_durations.get(clip.session, clip.end + 2.0)
        )
        spec = ClipSpec(
            quote_id=clip.block_id,
            participant_id=clip.participant,
            session_id=clip.session,
            source_path=source,
            start=start,
            end=end,
            raw_start=clip.start,
            speaker_name="",  # never in a shared clip's name or pixels
            quote_gist="",
            is_audio_only=audio_only,
            is_starred=False,
            is_hero=False,
        )
        planned.append(Planned(clip, spec, cues_for(spec)))
    return planned, no_media


#: A name the record may hold: our own flat file names, in the folder or in
#: ``clips/``. A known-good shape, not a list of bad ones: no separator of any
#: platform, no drive, no dot-file.
_RECORDED_NAME = re.compile(r"^(clips/)?[^/\\:.][^/\\:]*$")


def _recorded(dest: Path) -> list[str]:
    """The names the last export recorded, the unsafe ones left out."""
    try:
        data = json.loads((dest / RECORD).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    files = data.get("files") if isinstance(data, dict) else None
    if not isinstance(files, list):
        return []
    return [n for n in files if isinstance(n, str) and _RECORDED_NAME.match(n)]


def _remove(dest: Path, name: str) -> None:
    """Remove one recorded file, if it is a file (or a link) inside ``dest``."""
    target = dest / name
    try:
        if not target.parent.resolve().is_relative_to(dest.resolve()):
            return
        if target.is_symlink() or target.is_file():
            target.unlink()  # a link itself, never what it points at
    except OSError:
        logger.warning("Could not remove %s from the last notebook export", name, exc_info=True)


def _write_record(dest: Path, names: list[str]) -> None:
    tmp = dest / (RECORD + ".new")
    tmp.write_text(json.dumps({"files": sorted(set(names))}), encoding="utf-8")
    tmp.replace(dest / RECORD)


def unsafe_folder(dest: Path) -> bool:
    """The export folder or its clips folder is a link (a study folder received
    from someone else can carry one): writing or deleting through it would reach
    somewhere else."""
    return any(p.is_symlink() for p in (dest, dest / "clips")) or (
        dest.exists() and not dest.is_dir()
    )


def _with_files(
    rendered: Rendered,
    made: dict[int, str],
    captions: dict[int, str] | None = None,
    cues: dict[int, tuple[tuple[float, float, str], ...]] | None = None,
) -> Rendered:
    """The rendered notebook with each clip's real file name, and the clips that
    were not made taken out of the text (a link must name a file that exists)."""

    def fix(blocks: list[Block]) -> list[Block]:
        out: list[Block] = []
        for b in blocks:
            if b.clip is not None:
                file = made.get(b.clip.n)
                n = b.clip.n
                clip = None
                if file:
                    clip = dataclasses.replace(
                        b.clip,
                        file=file,
                        captions=(captions or {}).get(n),
                        cues=(cues or {}).get(n, ()),
                        audio=file.endswith(".m4a"),
                    )
                b = dataclasses.replace(b, clip=clip)
            if b.items:
                b = dataclasses.replace(b, items=[fix(item) for item in b.items])
            out.append(b)
        return out

    manifest = [
        dataclasses.replace(c, file=made[c.n], captions=(captions or {}).get(c.n))
        for c in rendered.manifest
        if c.n in made
    ]
    return dataclasses.replace(rendered, blocks=fix(rendered.blocks), manifest=manifest)


@tracked("notebook-share")
async def run(
    project_id: int,
    job: dict[str, Any],
    rendered: Rendered,
    planned: list[Planned],
    no_media: list[int],
    dest: Path,
) -> None:
    """Encode every planned clip, write the text from the manifest, then put the
    whole export in place.

    It is built in a hidden folder beside the last one and swapped in only once
    complete, so a run that is cancelled, fails or is killed leaves the last
    export as it was, and a half-written clip never reaches ``clips/``.
    """
    backend = FFmpegBackend()
    made: dict[int, str] = {}
    captions: dict[int, str] = {}
    page_cues: dict[int, tuple[tuple[float, float, str], ...]] = {}
    build: Path | None = None
    try:
        if unsafe_folder(dest):
            job["status"] = FAILED
            job["reason"] = "unsafe_folder"
            return
        dest.mkdir(parents=True, exist_ok=True)
        for stale in dest.glob(".building-*"):  # left by a run that was killed
            if stale.is_dir() and not stale.is_symlink():
                shutil.rmtree(stale, ignore_errors=True)
        build = dest / f".building-{job.get('jobId', 'x')}"
        (build / "clips").mkdir(parents=True)
        burned = 0
        for i, p in enumerate(planned):
            if job.get("status") == CANCELLED or _jobs.get(project_id) is not job:
                break
            job["progress"] = i
            out, did_burn = await asyncio.to_thread(
                backend.share_encode,
                p.spec.source_path, p.spec.start, p.spec.end, p.cues,
                build / "clips" / f"{p.clip.stem}.mp4",
            )
            # Done means on disk and not empty: checked here, not taken on trust.
            if out is not None and out.is_file() and out.stat().st_size > 0:
                made[p.clip.n] = out.name
                burned += int(did_burn)
                if p.cues and not did_burn:
                    # Not drawn in (this ffmpeg can't): beside it, for the page's
                    # captions track and any player that reads a .vtt.
                    vtt = f"{p.clip.stem}.vtt"
                    (build / "clips" / vtt).write_text(to_webvtt(p.cues), encoding="utf-8")
                    captions[p.clip.n] = vtt
                    page_cues[p.clip.n] = tuple(
                        (c.start, c.end, "\n".join(c.lines)) for c in p.cues
                    )
        if job.get("status") == CANCELLED or _jobs.get(project_id) is not job:
            return  # the last export stays as it was
        final = _with_files(rendered, made, captions, page_cues)
        (build / TEXT_NAME).write_text(to_markdown(final), encoding="utf-8")
        (build / WORD_NAME).write_bytes(await asyncio.to_thread(to_docx, final))
        new = [
            WORD_NAME,
            TEXT_NAME,
            *(f"clips/{name}" for name in made.values()),
            *(f"clips/{name}" for name in captions.values()),
        ]
        try:
            # The page, from the same manifest: its videos are the clips beside it.
            page = await asyncio.to_thread(
                to_page_html, final, locale=job.get("locale"), fallback_title=job.get("title", "")
            )
            (build / PAGE_NAME).write_text(page, encoding="utf-8")
            new.append(PAGE_NAME)
        except HTTPException:
            # No export bundle (a development checkout that never ran the export
            # build): the text and the clips still go, and the export is not
            # complete (the page is the export, §12.3). Anything else is a bug and
            # fails the job.
            logger.warning("Notebook page not written: no export bundle", exc_info=True)
            job["pageMissing"] = True
        # A cancel that came while the page was being built: the last export stays.
        if job.get("status") == CANCELLED or _jobs.get(project_id) is not job:
            return

        old = _recorded(dest)
        # Recorded first, old and new together: a run killed during the swap
        # still names everything it may have left for the next to clear.
        _write_record(dest, old + new)
        for name in old:
            if name not in new:
                _remove(dest, name)
        (dest / "clips").mkdir(exist_ok=True)
        for name in new:
            (build / name).replace(dest / name)
        _write_record(dest, new)

        missing = sorted({c.n for c in rendered.manifest} - set(made))
        job["missing"] = missing
        job["noMedia"] = no_media
        job["made"] = len(made)
        job["subtitlesBurned"] = burned
        job["progress"] = len(planned)
        job["status"] = INCOMPLETE if missing or job.get("pageMissing") else COMPLETED
    except Exception:
        logger.exception("Notebook share export failed")
        job["status"] = FAILED
    finally:
        if build is not None:
            shutil.rmtree(build, ignore_errors=True)
        job["folder"] = str(dest)


def export_files(dest: Path, fmt: str) -> list[str]:
    """The last export's files for ``fmt``: the chosen file and the clips (with
    their captions) beside it, as names inside ``dest``. Only files the export
    recorded, only plain files, and only ones inside ``dest`` (the record's own
    name rules). The zip (a browser) and the Mac's Save Notebook As (a folder,
    file by file) both read this list."""
    wanted = FORMAT_FILES[fmt]
    names = [n for n in _recorded(dest) if n == wanted or n.startswith("clips/")]
    if wanted not in names:
        raise FileNotFoundError(wanted)
    root = dest.resolve()
    out: list[str] = []
    for name in sorted(names):
        f = dest / name
        if f.is_symlink() or not f.is_file() or not f.resolve().is_relative_to(root):
            continue
        out.append(name)
    if wanted not in out:  # recorded but gone, or no longer a plain file: no page, no export
        raise FileNotFoundError(wanted)
    return out


def zip_export(dest: Path, fmt: str, folder: str) -> bytes:
    """The last export as one zip, its files (``export_files``) under ``folder/``."""
    import io
    import zipfile

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name in export_files(dest, fmt):
            f = dest / name
            # A video is already compressed: stored, not deflated again.
            kind = zipfile.ZIP_STORED if f.suffix in (".mp4", ".m4a") else zipfile.ZIP_DEFLATED
            z.write(f, f"{folder}/{name}", compress_type=kind)
    return buf.getvalue()


def status(project_id: int) -> dict[str, Any]:
    """The job's state. ``stopping`` is true from a cancel until the clip being
    cut finishes and the job has really ended: a new export is refused until
    then, so the Mac keeps "Cancelling…" on the row until it reads false
    (review, 9 Dec 2026)."""
    job = _jobs.get(project_id)
    if job is None:
        return {"status": "none"}
    out = {k: v for k, v in job.items() if k != "task"}
    task = job.get("task")
    out["stopping"] = job.get("status") == CANCELLED and task is not None and not task.done()
    return out
