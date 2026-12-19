"""Real FFmpeg round trip for clip subtitles.

Skips when ffmpeg or ffprobe is not installed. Proves two things no mock
can: the subtitle track lands in the file with its cues timed from the
clip's start, and the cut starts on the requested frame rather than the
keyframe before it, which is what keeps those cues in sync.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from bristlenose.server.clip_backend import FFmpegBackend
from bristlenose.server.clip_subtitles import Token, build_cues, to_srt


@pytest.fixture(scope="session")
def ffprobe() -> None:
    """Every test here reads its result back with ``ffprobe`` (and the burn path runs it
    too), so it needs that binary as well as ``ffmpeg`` (tests/conftest.py)."""
    if shutil.which("ffprobe") is None:
        pytest.skip("ffprobe not on PATH")


pytestmark = pytest.mark.usefixtures("ffmpeg", "ffprobe")

_FPS = 25


def _run(*args: str) -> str:
    return subprocess.run(args, capture_output=True, text=True, check=True).stdout


def _video_source(path: Path) -> Path:
    # 20 s, a keyframe every 5 s, so a cut at 7 s falls between keyframes.
    _run(
        "ffmpeg", "-hide_banner", "-loglevel", "error",
        "-f", "lavfi", "-i", f"testsrc2=size=320x180:rate={_FPS}:duration=20",
        "-f", "lavfi", "-i", "sine=frequency=440:duration=20",
        "-c:v", "mpeg4", "-g", str(5 * _FPS), "-c:a", "aac", "-shortest", "-y", str(path),
    )
    return path


def _audio_source(path: Path) -> Path:
    _run(
        "ffmpeg", "-hide_banner", "-loglevel", "error",
        "-f", "lavfi", "-i", "sine=frequency=440:duration=20",
        "-c:a", "aac", "-y", str(path),
    )
    return path


def _srt(tmp_path: Path) -> Path:
    tokens = [
        Token("So", 7.5, 7.8, "m1"), Token("why?", 7.9, 8.2, "m1"),
        Token("It", 9.0, 9.2, "p1"), Token("broke.", 9.3, 9.8, "p1"),
    ]
    path = tmp_path / "clip.srt"
    path.write_text(to_srt(build_cues(tokens, 7.0, 12.0, "p1")), encoding="utf-8")
    return path


def _frame_md5s(path: Path) -> list[str]:
    out = _run("ffmpeg", "-hide_banner", "-loglevel", "error", "-i", str(path),
               "-map", "0:v", "-f", "framemd5", "-")
    return [line.rsplit(",", 1)[1].strip() for line in out.splitlines()
            if line and not line.startswith("#")]


def test_video_clip_carries_a_mov_text_track_in_sync(tmp_path: Path) -> None:
    source = _video_source(tmp_path / "src.mp4")
    clip = FFmpegBackend().extract_clip(
        source, tmp_path / "clip.mp4", 7.0, 12.0, _srt(tmp_path), "eng",
    )
    assert clip is not None

    codecs = _run("ffprobe", "-v", "error", "-show_entries", "stream=codec_name",
                  "-of", "csv=p=0", str(clip)).split()
    assert "mov_text" in codecs
    # The language tag is what lets a player's "subtitles in my language"
    # setting find the track (measured in QuickTime, 29 Sep 2026).
    lang = _run("ffprobe", "-v", "error", "-select_streams", "s",
                "-show_entries", "stream_tags=language", "-of", "csv=p=0", str(clip))
    assert lang.strip() == "eng"

    # The first frame shown is the source frame at exactly 7.00 s.
    first = _frame_md5s(clip)[0]
    assert _frame_md5s(source).index(first) == 7 * _FPS

    # Cues are timed from the clip's start, both speakers subtitled.
    as_srt = _run("ffmpeg", "-hide_banner", "-loglevel", "error", "-i", str(clip),
                  "-map", "0:s", "-f", "srt", "-")
    assert "00:00:00,500 -->" in as_srt
    assert "why?" in as_srt and "broke." in as_srt


def test_audio_only_clip_carries_the_track_too(tmp_path: Path) -> None:
    source = _audio_source(tmp_path / "src.m4a")
    clip = FFmpegBackend().extract_clip(
        source, tmp_path / "clip.m4a", 7.0, 12.0, _srt(tmp_path),
    )
    assert clip is not None
    codecs = _run("ffprobe", "-v", "error", "-show_entries", "stream=codec_name",
                  "-of", "csv=p=0", str(clip)).split()
    assert "mov_text" in codecs


def _black_source(path: Path, size: str) -> Path:
    # A black picture, so any bright pixel is the burned-in text.
    _run(
        "ffmpeg", "-hide_banner", "-loglevel", "error",
        "-f", "lavfi", "-i", f"color=c=black:size={size}:rate={_FPS}:duration=6",
        "-f", "lavfi", "-i", "sine=frequency=440:duration=6",
        "-c:v", "mpeg4", "-c:a", "aac", "-shortest", "-y", str(path),
    )
    return path


def _grey_frame(video: Path, at: float) -> tuple[int, int, bytes]:
    w, h = (int(x) for x in _run(
        "ffprobe", "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=width,height", "-of", "csv=p=0", str(video),
    ).strip().split(",")[:2])
    raw = subprocess.run(
        ["ffmpeg", "-hide_banner", "-loglevel", "error", "-ss", f"{at}", "-i", str(video),
         "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "gray", "-"],
        capture_output=True, check=True,
    ).stdout
    return w, h, raw


def _bright_columns(frame: tuple[int, int, bytes]) -> list[int]:
    w, h, raw = frame
    return sorted({i % w for i in range(len(raw)) if raw[i] > 180})


def _burn(tmp_path: Path, size: str, lines: tuple[str, ...]) -> Path:
    from bristlenose.server.clip_subtitles import Cue

    backend = FFmpegBackend()
    if not backend.can_burn_subtitles():
        pytest.skip("this ffmpeg has no libass subtitles filter (e.g. Homebrew's)")
    clip = backend.extract_clip(_black_source(tmp_path / "src.mp4", size),
                                tmp_path / "clip.mp4", 0.0, 5.0)
    assert clip is not None
    burned = backend.burn_subtitles(
        clip, [Cue(0.0, 2.0, "p1", "white", lines)], tmp_path / "clip (subtitled).mp4",
    )
    assert burned is not None
    return burned


def test_burned_copy_has_the_text_in_its_pixels(tmp_path: Path) -> None:
    burned = _burn(tmp_path, "320x180", ("Burned in.",))
    during, after = _grey_frame(burned, 1.0), _grey_frame(burned, 3.5)
    lit = _bright_columns(during)
    assert lit, "no text was drawn while the cue was up"
    assert not _bright_columns(after), "text is still there after the cue ended"
    w = during[0]
    assert w * 0.1 < lit[0] and lit[-1] < w * 0.9  # centred, inside the margins


def test_portrait_text_stays_inside_the_frame(tmp_path: Path) -> None:
    """Two full 37-character lines on an upright phone frame: sized from the
    height, they ran off both edges."""
    burned = _burn(tmp_path, "180x320", (
        "I thought the settings page would be", "where I could change the notifications",
    ))
    frame = _grey_frame(burned, 1.0)
    lit = _bright_columns(frame)
    assert lit and lit[0] > 2 and lit[-1] < frame[0] - 3


_NAMING_METADATA = (
    ";FFMETADATA1\n"
    "title=Interview with Zelda Quixote\nartist=Zelda Quixote\ncomment=Zelda Quixote\n"
    "[CHAPTER]\nTIMEBASE=1/1000\nSTART=0\nEND=10000\ntitle=Zelda Quixote intro\n"
)


def _naming_source(tmp_path: Path, plain: Path, *, rotate: bool = False) -> Path:
    """``plain`` with the recording's own name in every place FFmpeg keeps one: the
    file's tags, a chapter, and each stream's tags (``handler_name``, as a
    phone or a recorder writes it)."""
    meta = tmp_path / "meta.txt"
    meta.write_text(_NAMING_METADATA, encoding="utf-8")
    source = tmp_path / f"src{plain.suffix}"
    _run(
        "ffmpeg", "-hide_banner", "-loglevel", "error",
        *(["-display_rotation", "90"] if rotate else []),
        "-i", str(plain), "-i", str(meta), "-map", "0", "-map_metadata", "1",
        "-map_chapters", "1",
        "-metadata:s", "handler_name=Zelda Quixote microphone",
        "-metadata:s", "title=Zelda Quixote",
        "-c", "copy", "-y", str(source),
    )
    return source


def _every_tag(path: Path) -> str:
    return _run("ffprobe", "-v", "error", "-show_entries",
                "format_tags:stream_tags:chapters:chapter_tags", "-of", "json", str(path))


@pytest.mark.parametrize("kind", ["video", "video+subtitles", "audio", "audio+subtitles"])
def test_a_clip_leaves_the_recordings_own_metadata_behind(tmp_path: Path, kind: str) -> None:
    """A recording's title, artist, chapters and stream tags often name the
    participant; a stream copy kept them in every clip (Codex reviews, 19 Dec 2026:
    the global tags first, then a stream's ``handler_name``)."""
    audio = kind.startswith("audio")
    plain = (_audio_source(tmp_path / "plain.m4a") if audio
             else _video_source(tmp_path / "plain.mp4"))
    source = _naming_source(tmp_path, plain)
    planted = _every_tag(source)
    # The controls: ffprobe sees the name in the file, a stream and a chapter.
    assert '"artist": "Zelda Quixote"' in planted
    assert '"handler_name": "Zelda Quixote microphone"' in planted
    assert "Zelda Quixote intro" in planted
    clip = FFmpegBackend().extract_clip(
        source, tmp_path / ("clip.m4a" if audio else "clip.mp4"), 7.0, 12.0,
        _srt(tmp_path) if kind.endswith("subtitles") else None, "eng",
    )
    assert clip is not None
    every_tag = _every_tag(clip)
    assert "Zelda" not in every_tag
    # No chapter at all, not one with its title stripped: a marker is the recording's.
    assert not json.loads(every_tag).get("chapters")
    if kind.endswith("subtitles"):
        assert '"language": "eng"' in every_tag


def test_a_clip_keeps_a_phone_videos_rotation(tmp_path: Path) -> None:
    """Rotation is the stream's display matrix, not a tag: dropping the tags must
    leave an upright phone video upright."""
    source = _naming_source(tmp_path, _video_source(tmp_path / "plain.mp4"), rotate=True)
    probe = ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
             "stream_side_data=rotation", "-of", "json"]
    assert '"rotation"' in _run(*probe, str(source))  # the control
    clip = FFmpegBackend().extract_clip(source, tmp_path / "clip.mp4", 7.0, 12.0, None, "eng")
    assert clip is not None
    assert _run(*probe, str(source)).count("rotation") == _run(*probe, str(clip)).count(
        "rotation")
    assert '"rotation": -90' in _run(*probe, str(clip)) or '"rotation": 90' in _run(
        *probe, str(clip))


@pytest.mark.parametrize("with_subtitles", [False, True])
def test_a_clip_never_carries_the_recordings_cover_picture(
    tmp_path: Path, with_subtitles: bool
) -> None:
    """An .mp4 that is a sound recording with a cover picture is filed as video (by
    its extension), so its clip is an .mp4 too, and `0:v:0` mapped the picture,
    which can show the participant, as the clip's one frame (Codex review round
    5, 19 Dec 2026). `0:V:0` leaves an attached picture out."""
    audio = _audio_source(tmp_path / "plain.m4a")
    cover = tmp_path / "cover.png"
    _run("ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "lavfi",
         "-i", "color=c=red:size=64x64", "-frames:v", "1", "-y", str(cover))
    source = tmp_path / "src.mp4"
    _run("ffmpeg", "-hide_banner", "-loglevel", "error", "-i", str(audio), "-i", str(cover),
         "-map", "0", "-map", "1", "-c", "copy", "-disposition:v:0", "attached_pic",
         "-y", str(source))
    # The control: the source's only video stream is the attached picture.
    picture = _run("ffprobe", "-v", "error", "-select_streams", "v",
                   "-show_entries", "stream=width:stream_disposition=attached_pic",
                   "-of", "csv=p=0", str(source)).split()
    assert picture == ["64,1"]

    clip = FFmpegBackend().extract_clip(
        source, tmp_path / "clip.mp4", 7.0, 12.0,
        _srt(tmp_path) if with_subtitles else None, "eng",
    )
    assert clip is not None
    kinds = _run("ffprobe", "-v", "error", "-show_entries", "stream=codec_type",
                 "-of", "csv=p=0", str(clip)).split()
    assert "video" not in kinds
    assert "audio" in kinds
