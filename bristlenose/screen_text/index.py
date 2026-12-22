"""One recording in, a screen-text index out.

One ffmpeg pass decodes a frame for every ``EVERY``-second slot to raw BGRA on a pipe: the first
frame at or after the slot's time, which is the frame a still seeked there shows, with ``showinfo``
giving each frame's real time (never assume the first frame is at 0). Each frame goes to the engine.
Lines are folded as search folds them. An **episode** is one line at one place, with the runs of time
it was on screen (one missing sample bridged); a line that moves (the page scrolled) is a new
episode at its new place, so "what was on screen at t, and where" is the episodes whose runs cover t.
Lines on at least half of the text-dense samples are flagged **sticky** (chrome: names under call
tiles, bookmarks). **Moments** are the samples whose non-sticky lines differ from the last kept
moment by Jaccard < 0.6.

What is stored is less than what was read (``docs/design-screens.md`` §4.3). Every address loses
its query string, and its fragment unless that is an app's route (``address.minimise``). Sticky
lines are not stored at all, except an address, which is what a screen is keyed on: the screens
are derived from the rest, and chrome is where the call's names and the bookmarks are.

Measured (``experiments/screen-text/README.md``): about 2 minutes per hour of 1080p video with
Vision on an M2 Max, ~200 MB. Frames wider than ``MAX_WIDTH`` are scaled down first, which bounds
memory for 4K screen captures without costing legibility at 1920.
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import os
import re
import shutil
import subprocess
import threading
import unicodedata
from collections import deque
from collections.abc import Callable, Iterator
from fractions import Fraction
from pathlib import Path
from typing import Any

from bristlenose.screen_text import INDEX_VERSION
from bristlenose.screen_text.address import minimise, url_norm
from bristlenose.screen_text.engine import Frame, Line, ScreenTextEngine
from bristlenose.utils.bundled_binary import binary_command

logger = logging.getLogger(__name__)

EVERY = 4.0
MAX_WIDTH = 1920
JACCARD = 0.6
STICKY = 0.5
DENSE_LINES = 25
MIN_CONF = 0.5
#: An episode is a line at a place; places are this coarse so OCR jitter is not a move.
PLACE_X, PLACE_Y = 0.04, 0.015

_KEEP = "@./:-_#&+%'"


def fold(s: str) -> str:
    """Fold text as search folds it: lower case, accents off, ß → ss, punctuation to spaces.

    A full stop inside a word stays (``ikea.com``, ``3.5``); one that ends a word goes, so "bed."
    in a sentence is the word "bed" on screen (25 Nov 2026: a quote's "bed." matched no line)."""
    s = s.replace("ß", "ss").replace("’", "'").replace("‘", "'").replace("€", " € ").replace("£", " £ ")
    s = unicodedata.normalize("NFKD", s.lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = "".join(c if c.isalnum() or c in _KEEP or c in "€£" else " " for c in s)
    s = re.sub(r"\.+(?=\s|$)", " ", s)
    return re.sub(r"\s+", " ", s).strip()


# ── Decoding ─────────────────────────────────────────────────────────────


def probe_size(video: Path) -> tuple[int, int]:
    """The frame size ffmpeg will decode, after rotation metadata."""
    out = subprocess.run(
        [binary_command("ffprobe"), "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height:stream_side_data=rotation",
         "-of", "json", str(video)], capture_output=True, text=True, encoding="utf-8", timeout=60, check=True).stdout
    streams = json.loads(out).get("streams") or []
    if not streams or not streams[0].get("width") or not streams[0].get("height"):
        raise ValueError(f"{video.name} has no video stream")
    stream = streams[0]
    w, h = int(stream["width"]), int(stream["height"])
    rot = 0
    for sd in stream.get("side_data_list", []) or []:
        if "rotation" in sd:
            rot = abs(int(sd["rotation"])) % 360
    return (h, w) if rot in (90, 270) else (w, h)


def probe_duration(video: Path) -> float | None:
    """The container's duration in seconds, or None when it does not say."""
    out = subprocess.run(
        [binary_command("ffprobe"), "-v", "error", "-show_entries", "format=duration", "-of", "json", str(video)],
        capture_output=True, text=True, encoding="utf-8", timeout=60, check=True).stdout
    try:
        return float(json.loads(out)["format"]["duration"])
    except (KeyError, TypeError, ValueError):
        return None


def scaled_size(w: int, h: int, max_width: int = MAX_WIDTH) -> tuple[int, int]:
    if w <= max_width:
        return w - w % 2, h - h % 2
    nh = round(h * max_width / w)
    return max_width, nh - nh % 2


#: A picture starting this late after its first slot's time does not stand for that slot (a screen
#: share joined late); one a few frames in, behind leading audio, does.
LATE_START = Fraction(1)


def slots_for(t: Fraction, last: int | None, step: Fraction) -> tuple[range, int | None]:
    """The slots a sampled frame at *t* fills after slot *last* (None before the first), and the
    new last slot. A frame fills its own slot and any empty ones before it, as ``-ss`` would show
    it there. A slot already filled is not filled again: ffmpeg starts ``select`` afresh when a
    recording changes size mid-stream, and refilling shifted every later slot a step late."""
    k = math.floor(t / step)
    if last is None:
        return (range(0) if t - k * step >= LATE_START else range(k, k + 1)), k
    if k <= last:
        return range(0), last
    return range(last + 1, k + 1), k


def sample_frames(video: Path, every: float = EVERY, should_stop: Callable[[], bool] = lambda: False
                  ) -> Iterator[Frame]:
    """Yield a frame for each *every*-second slot, streamed (an hour of 1080p never sits in memory).

    The frame for the slot at T is the first frame at or after T: the frame ``ffmpeg -ss T``
    decodes, so a still cut at a sample's time shows what was read there. ffmpeg's ``fps`` filter
    fills a slot with the last frame up to half an interval later instead, which on a screen
    recording is often a different screen (a menu opened in those two seconds, 25 Nov 2026). A
    slot no frame starts in (a still screen, recorded at a variable rate) takes the next frame,
    as ``-ss`` does (``slots_for``)."""
    w, h = scaled_size(*probe_size(video))
    duration = probe_duration(video)
    size = w * h * 4
    e = f"{every:g}"
    step = Fraction(e)  # the same width ffmpeg's expression divides by
    proc = subprocess.Popen(
        [binary_command("ffmpeg"), "-nostdin", "-hide_banner", "-loglevel", "info", "-i", str(video), "-an",
         # The first frame of each slot that has one; showinfo then gives each its exact pts.
         "-vf", f"select='isnan(prev_selected_t)+gt(floor(t/{e})\\,floor(prev_selected_t/{e}))',"
                f"scale={w}:{h}:flags=area,showinfo",
         # passthrough: the rawvideo muxer is CFR by default and duplicates a leading frame when
         # the video track starts late, a frame showinfo never saw, so times and frames drift.
         "-fps_mode", "passthrough", "-f", "rawvideo", "-pix_fmt", "bgra", "-"],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    # Exact times, from the integer pts and the time base: pts_time is printed to six significant
    # figures, which an hour in is a hundredth of a second, enough to put a frame in the wrong slot.
    times: list[Fraction] = []
    base: list[Fraction] = []
    tail: deque[str] = deque(maxlen=12)
    got_time = threading.Condition()

    def read_err() -> None:
        assert proc.stderr is not None
        for line in proc.stderr:
            m = re.search(rb"\bpts:\s*(-?\d+)\s+pts_time:", line)
            tb = re.search(rb"config in time_base:\s*(\d+)/(\d+)", line)
            if tb and int(tb.group(2)):
                base.append(Fraction(int(tb.group(1)), int(tb.group(2))))
            elif m and base:
                with got_time:
                    times.append(int(m.group(1)) * base[0])
                    got_time.notify_all()
            elif line.strip():
                tail.append(line.decode("utf-8", "replace").strip())
        with got_time:
            got_time.notify_all()

    reader = threading.Thread(target=read_err, daemon=True)
    reader.start()
    n = 0
    slot: int | None = None  # the last slot yielded
    try:
        assert proc.stdout is not None
        while True:
            if should_stop():
                return
            buf = proc.stdout.read(size)
            if len(buf) < size:
                break
            # showinfo writes the frame's line before the frame leaves the filter graph, but the
            # two pipes are read independently: wait briefly for the matching time.
            with got_time:
                def time_ready(n: int = n) -> bool:
                    return len(times) > n or not reader.is_alive()

                got_time.wait_for(time_ready, timeout=10)
                if len(times) <= n:
                    raise RuntimeError(f"no time for frame {n}" + ("" if base else " (no time base)"))
                t = times[n]
            n += 1
            fill, slot = slots_for(t, slot, step)
            for s in fill:
                if should_stop():  # a long still stretch is many slots from one frame
                    return
                yield Frame(width=w, height=h, bgra=buf, t=round(float(s * step), 2))
        # A decode that ends early is not an index: a cut-off file or a decoder error would
        # otherwise be cached as a recording with fewer screens than it has.
        rc = proc.wait(timeout=60)
        reader.join(timeout=5)
        if rc != 0:
            raise RuntimeError(f"ffmpeg exited {rc}: {' | '.join(tail)[-400:]}")
        last = float(times[n - 1]) if n else None
        if duration and duration > every and (last is None or last < duration - 2 * every):
            got = f"{last:.0f}" if last is not None else "0"
            raise RuntimeError(f"decoded only {got} s of {duration:.0f} s")
    finally:
        if proc.poll() is None:
            proc.kill()
        proc.wait()
        reader.join(timeout=5)


# ── Indexing ─────────────────────────────────────────────────────────────


def _place(box: list[float]) -> tuple[int, int]:
    return round(box[0] / PLACE_X), round(box[1] / PLACE_Y)


def index_frames(frames: Iterator[Frame], engine: ScreenTextEngine, every: float = EVERY) -> dict[str, Any]:
    """Read every frame and build the index record (without its cache key)."""
    samples: list[tuple[float, dict[str, Line]]] = []
    size = [0, 0]
    raw = 0
    for fr in frames:
        size = [fr.width, fr.height]
        keep: dict[str, Line] = {}
        lines = engine.recognize(fr)
        raw += len(lines)
        for ln in lines:
            text = minimise(ln["text"])
            f = fold(text)
            if ln["conf"] >= MIN_CONF and len(f) >= 2 and f not in keep:
                keep[f] = {**ln, "text": text}
        samples.append((fr.t, keep))
    dense = [k for _, k in samples if len(k) >= DENSE_LINES]
    freq: dict[str, int] = {}
    for k in dense:
        for f in k:
            freq[f] = freq.get(f, 0) + 1
    sticky = {f for f, c in freq.items() if dense and c / len(dense) >= STICKY}
    episodes: dict[tuple[str, tuple[int, int]], dict[str, Any]] = {}
    for t, k in samples:
        for f, ln in k.items():
            if f in sticky and url_norm(ln["text"]) is None:
                continue  # chrome is not stored; an address is, minimised, for the screen key
            key = (f, _place(ln["box"]))
            e = episodes.setdefault(key, {"text": ln["text"], "box": ln["box"], "sticky": f in sticky, "runs": []})
            if e["runs"] and t - e["runs"][-1][1] <= 2 * every + 0.01:
                # The run bridges a sample that did not read the line: kept, so a still at that
                # moment does not show the line where it last was (the page may have scrolled).
                missed = [s for s, _ in samples if e["runs"][-1][1] + 0.01 < s < t - 0.01]
                if missed:
                    e.setdefault("missed", []).extend(missed)
                e["runs"][-1][1] = t
            else:
                e["runs"].append([t, t])
    moments: list[float] = []
    last: set[str] | None = None
    for t, k in samples:
        body = set(k) - sticky
        if last is None or ((body | last) and len(body & last) / len(body | last) < JACCARD):
            moments.append(t)
            last = body
    return {"version": INDEX_VERSION, "engine": engine.name, "engine_version": engine.version,
            "every": every, "size": size, "samples": len(samples), "raw_lines": raw, "moments": moments,
            "episodes": list(episodes.values())}


# ── Files ────────────────────────────────────────────────────────────────


def index_dir(output_dir: Path) -> Path:
    """Everything screen text keeps for a project: the indexes, and the stills under ``stills/``.
    The screens themselves are derived in memory and never written."""
    return output_dir / ".bristlenose" / "intermediate" / "screen-text"


def delete_at_rest(output_dir: Path) -> int:
    """Delete everything screen text keeps for this project; the number of files deleted.

    For an explicit off (``screen_text.explicitly_off()``): the researcher turned reading shared
    screens off, so what was read goes too. A symlink in its place is refused, not followed."""
    d = index_dir(output_dir)
    if not d.exists() and not d.is_symlink():
        return 0
    n = sum(1 for p in d.rglob("*") if p.is_file()) if not d.is_symlink() else 0
    try:
        shutil.rmtree(d)
    except OSError as exc:
        logger.warning("Screen text: switched off, but could not delete what it had read: %s",
                       type(exc).__name__)
        return 0
    logger.info("Screen text: switched off; deleted this project's screen text (%d files)", n)
    return n


def purge_stale(output_dir: Path) -> int:
    """Delete indexes written by an older ``INDEX_VERSION``, and their sessions' stills; the
    number of indexes deleted.

    A newer version keeps less (addresses minimised, chrome not stored), so an older index must
    not outlive the change merely because its recording can no longer be read again."""
    d = index_dir(output_dir)
    if d.is_symlink() or not d.is_dir():
        return 0
    n = 0
    for path in d.glob("*.json"):
        try:
            rec = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            rec = None
        version = rec.get("version") if isinstance(rec, dict) else None
        if isinstance(version, int) and version >= INDEX_VERSION:
            continue  # current, or written by a newer Bristlenose sharing this project
        try:
            path.unlink()
        except OSError:
            continue
        n += 1
        stills = d / "stills"
        if stills.is_dir() and not stills.is_symlink():
            for still in stills.glob(f"{path.stem}_*.jpg"):
                still.unlink(missing_ok=True)
    # Stills from before they were named by session (``<sid>_<tag>.jpg``) are never served again,
    # so nothing else would ever delete them, and a withdrawn participant's prune cannot find them.
    stills = d / "stills"
    if stills.is_dir() and not stills.is_symlink():
        for still in stills.glob("*.jpg"):
            if "_" not in still.stem:
                still.unlink(missing_ok=True)
    if n:
        logger.info("Screen text: deleted %d index(es) from an older version", n)
    return n


def cache_key(video: Path, engine: ScreenTextEngine) -> str:
    st = video.stat()
    raw = f"{INDEX_VERSION}|{engine.name}|{engine.version}|{video.name}|{st.st_size}|{int(st.st_mtime)}"
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


def read_index(path: Path) -> dict[str, Any] | None:
    try:
        rec = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not (isinstance(rec, dict) and rec.get("version") == INDEX_VERSION
            and isinstance(rec.get("episodes"), list) and isinstance(rec.get("moments"), list)
            and isinstance(rec.get("samples"), int) and isinstance(rec.get("key"), str)):
        return None
    return rec


_STORED_KEYS: dict[str, tuple[int, int, int, str | None]] = {}


def stored_key(path: Path) -> str | None:
    """The cache key the index at *path* was written for, or None when there is no readable index.

    Memoised on the file's inode, mtime and size (an index is replaced whole, never edited), so a
    caller that asks often (the job on every pass, the status route on every poll) pays a stat, and
    parses an index only when it has been rewritten."""
    try:
        st = path.stat()
    except OSError:
        return None
    hit = _STORED_KEYS.get(str(path))
    stamp = (st.st_ino, st.st_mtime_ns, st.st_size)
    if hit is not None and hit[:3] == stamp:
        return hit[3]
    rec = read_index(path)
    key = rec["key"] if rec is not None else None
    _STORED_KEYS[str(path)] = (*stamp, key)
    return key


def is_current(path: Path, video: Path, engine: ScreenTextEngine) -> bool:
    rec = read_index(path)
    try:
        return bool(rec and rec.get("key") == cache_key(video, engine))
    except OSError:
        return False


def write_index(path: Path, record: dict[str, Any]) -> None:
    """Written whole and renamed into place: a reader on another thread never sees half of one.

    Never recreates a study that left the disk under the server: ``StudyFolderGoneError``
    (``utils.fs.make_study_dirs``)."""
    from bristlenose.utils.fs import make_study_dirs

    make_study_dirs(path.parent)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(record, ensure_ascii=True), encoding="utf-8")
    os.replace(tmp, path)


def build_index(video: Path, engine: ScreenTextEngine, out_path: Path,
                should_stop: Callable[[], bool] = lambda: False) -> bool:
    """Index *video* into *out_path* unless a current index is there. True when one exists after.

    A pass stopped by *should_stop* writes nothing: a half-read recording is not an index."""
    if out_path.exists() and is_current(out_path, video, engine):
        return True
    key = cache_key(video, engine)
    stopped = False

    def stop() -> bool:
        nonlocal stopped
        stopped = stopped or should_stop()
        return stopped

    record = index_frames(sample_frames(video, should_stop=stop), engine)
    if stopped:
        return False
    write_index(out_path, {**record, "key": key})
    logger.info("Screen text: %s · %d samples · %d lines · %d moments", out_path.stem,
                record["samples"], len(record["episodes"]), len(record["moments"]))
    return True
