"""The notebook's clips for sharing (docs/design-notebook.md §12.4).

What a researcher would notice if these broke: a clip that won't play inline in
Slack or Teams (wrong codec, pixel format, or the index at the end); a 4K
screen recording sent at full size; a notebook whose link names a clip that
was never made; an export that says done with clips missing; a file of theirs
in the folder deleted by the next export.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

import pytest

from bristlenose.server import notebook_share as share
from bristlenose.server.clip_backend import FFmpegBackend, _h264_encoder, share_size
from bristlenose.server.notebook_render import Block, Clip, Rendered
from tests.conftest import AuthTestClient
from tests.server_fixtures import dom_id as dom
from tests.test_notebook_api import _add, _app, _doc, _ev, _get, _save, _two_sessions


@pytest.fixture(autouse=True)
def _page_stub(monkeypatch: pytest.MonkeyPatch) -> None:
    """The page is tests/test_notebook_page.py's to check; here it is a stub, so
    these don't depend on whether an export bundle has been built (CI has none)."""
    monkeypatch.setattr(share, "to_page_html", lambda _r, **_k: "<html></html>")


def test_the_share_size_keeps_the_aspect_and_even_sides() -> None:
    assert share_size(3840, 2160) == (1920, 1080)
    assert share_size(1280, 720) == (1280, 720)
    assert share_size(2560, 1601) == (1920, 1200)
    assert share_size(1440, 3200) == (864, 1920)  # a portrait phone: the long side
    assert share_size(961, 541) == (960, 540)


# ── Real ffmpeg ──────────────────────────────────────────────────────────────


def _need_encoder() -> None:
    if shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None:
        pytest.skip("ffmpeg or ffprobe not on PATH")
    if _h264_encoder(shutil.which("ffmpeg") or "ffmpeg") is None:
        pytest.skip("this ffmpeg has no H.264 encoder")


def _probe(path: Path) -> dict[str, Any]:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(path)],
        capture_output=True, text=True, check=True,
    ).stdout
    return json.loads(out)


def _moov_first(path: Path) -> bool:
    data = path.read_bytes()
    return data.find(b"moov") < data.find(b"mdat")


def test_a_large_fast_recording_is_sent_at_1920_and_30_fps_as_h264_aac(tmp_path: Path) -> None:
    _need_encoder()
    src = tmp_path / "big.mp4"
    subprocess.run(
        ["ffmpeg", "-hide_banner", "-loglevel", "error",
         "-f", "lavfi", "-i", "testsrc2=size=2560x1440:rate=60:duration=2",
         "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
         "-c:v", "mpeg4", "-c:a", "mp2", "-shortest", "-y", str(src)],
        check=True,
    )
    out, _ = FFmpegBackend().share_encode(src, 0.5, 1.5, [], tmp_path / "out.mp4")
    assert out is not None
    streams = {s["codec_type"]: s for s in _probe(out)["streams"]}
    v, a = streams["video"], streams["audio"]
    assert (v["codec_name"], v["pix_fmt"]) == ("h264", "yuv420p")
    assert (int(v["width"]), int(v["height"])) == (1920, 1080)
    num, den = (int(x) for x in v["avg_frame_rate"].split("/"))
    assert num / den <= 30.01
    assert a["codec_name"] == "aac"
    assert _moov_first(out), "the index must come first, or a browser waits for the whole file"


@pytest.mark.parametrize("name", ["a.wav", "a.mp3", "sound-only.mp4"])
def test_a_sound_only_recording_is_sent_as_aac(tmp_path: Path, name: str) -> None:
    # A WAV or MP3 can't be stream-copied into .m4a, and an .mp4 holding only
    # sound has no frame to size: each used to come out as a missing clip.
    _need_encoder()
    src = tmp_path / name
    codec = {".wav": "pcm_s16le", ".mp3": "libmp3lame", ".mp4": "aac"}[src.suffix]
    made = subprocess.run(
        ["ffmpeg", "-hide_banner", "-loglevel", "error",
         "-f", "lavfi", "-i", "sine=frequency=440:duration=3", "-c:a", codec, "-y", str(src)],
    )
    if made.returncode != 0:
        pytest.skip(f"this ffmpeg can't make a {src.suffix} to test with")
    out, burned = FFmpegBackend().share_encode(src, 0.5, 2.5, [], tmp_path / "out.mp4")
    assert out is not None and out.suffix == ".m4a" and not burned
    [a] = _probe(out)["streams"]
    assert a["codec_name"] == "aac"


def test_a_slow_recording_keeps_its_frame_rate(tmp_path: Path) -> None:
    _need_encoder()
    src = tmp_path / "slow.mp4"
    subprocess.run(
        ["ffmpeg", "-hide_banner", "-loglevel", "error",
         "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=25:duration=2",
         "-c:v", "mpeg4", "-y", str(src)],
        check=True,
    )
    out, _ = FFmpegBackend().share_encode(src, 0.0, 1.5, [], tmp_path / "out.mp4")
    assert out is not None
    [v] = _probe(out)["streams"]
    num, den = (int(x) for x in v["avg_frame_rate"].split("/"))
    assert abs(num / den - 25) < 0.5


# ── The job, with the cuts faked ─────────────────────────────────────────────


def _rendered(n: int) -> Rendered:
    clips = [Clip(i, f"b{i}", "s1", "p1", 10.0 * i, 10.0 * i + 4, f"{i:02d} p1 00-{i}0") for i in range(1, n + 1)]
    blocks = [Block("evidence", quote=f"quote {c.n}", code="p1", timecode="00:10", clip=c) for c in clips]
    return Rendered(blocks=blocks, manifest=clips, left_out={}, anonymise=True)


class _FakeBackend:
    """Encodes by writing bytes; fails, half-writes or writes nothing on request."""

    fail: set[int] = set()
    empty: set[int] = set()

    def share_encode(self, source: Path, start: float, end: float, cues: Any,
                     output: Path) -> tuple[Path | None, bool]:
        n = int(output.name[:2])
        if n in self.fail:
            output.write_bytes(b"half a clip")  # a killed encode leaves a partial file
            return None, False
        output.write_bytes(b"" if n in self.empty else b"encoded")
        return output, False  # claims success even when empty: the job checks the disk


def _run_job(monkeypatch: pytest.MonkeyPatch, dest: Path, rendered: Rendered,
             fail: set[int] = frozenset(), empty: set[int] = frozenset()) -> dict[str, Any]:
    import asyncio

    _FakeBackend.fail, _FakeBackend.empty = set(fail), set(empty)
    monkeypatch.setattr(share, "FFmpegBackend", _FakeBackend)
    media = {"s1": (Path("/nowhere/s1.mp4"), False)}
    planned, no_media = share.plan(rendered, media, {"s1": 600.0}, lambda spec: [])
    job: dict[str, Any] = {"status": share.RUNNING, "jobId": "t"}
    share._jobs[99] = job
    asyncio.run(share.run(99, job, rendered, planned, no_media, dest))
    return job


def test_done_only_when_every_clip_is_on_disk_and_the_text_names_only_those(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    job = _run_job(monkeypatch, tmp_path, _rendered(3), fail={2}, empty={3})
    assert job["status"] == share.INCOMPLETE
    assert job["missing"] == [2, 3]
    md = (tmp_path / "notebook.md").read_text(encoding="utf-8")
    assert "clips/01 p1 00-10.mp4" in md
    assert "00-20" not in md and "00-30" not in md, "no link to a clip that was not made"
    assert "quote 2" in md, "the quote stays; only its clip link goes"
    assert sorted(p.name for p in (tmp_path / "clips").iterdir()) == ["01 p1 00-10.mp4"], (
        "a failed encode's partial file never reaches the folder"
    )


def test_all_made_is_completed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    job = _run_job(monkeypatch, tmp_path, _rendered(2))
    assert job["status"] == share.COMPLETED and job["missing"] == []


def test_a_new_export_removes_only_what_the_last_one_wrote(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _run_job(monkeypatch, tmp_path, _rendered(3))
    mine = tmp_path / "clips" / "my own edit.mp4"
    mine.write_bytes(b"researcher's file")
    _run_job(monkeypatch, tmp_path, _rendered(1))
    assert mine.exists()
    assert sorted(p.name for p in (tmp_path / "clips").iterdir()) == [
        "01 p1 00-10.mp4", "my own edit.mp4",
    ]


@pytest.mark.parametrize(
    "name",
    ["../precious.txt", "clips/../../precious.txt", "C:\\Users\\x\\precious.txt",
     "clips\\..\\..\\precious.txt", "/abs/precious.txt", ".hidden", "clips/", ""],
)
def test_a_record_names_only_our_own_files(name: str) -> None:
    assert share._RECORDED_NAME.match(name) is None


def test_a_bad_record_does_not_stop_the_next_export(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for bad in ('{"files": ["clips/", "", "clips"]}', "[1, 2]", "not json"):
        (tmp_path / share.RECORD).write_text(bad, encoding="utf-8")
        (tmp_path / "clips").mkdir(exist_ok=True)
        job = _run_job(monkeypatch, tmp_path, _rendered(1))
        assert job["status"] == share.COMPLETED, bad


def test_a_linked_folder_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # A study folder received from someone else can carry a link: writing or
    # deleting through it would reach their chosen place.
    victim = tmp_path / "victim"
    victim.mkdir()
    (victim / "thesis.txt").write_text("keep", encoding="utf-8")
    dest = tmp_path / "notebook"
    dest.mkdir()
    (dest / "clips").symlink_to(victim)
    (dest / share.RECORD).write_text('{"files": ["clips/thesis.txt"]}', encoding="utf-8")
    job = _run_job(monkeypatch, dest, _rendered(1))
    assert job["status"] == share.FAILED and job["reason"] == "unsafe_folder"
    assert sorted(p.name for p in victim.iterdir()) == ["thesis.txt"]


def test_a_failed_run_leaves_the_last_export_as_it_was(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _run_job(monkeypatch, tmp_path, _rendered(2))
    before = sorted(p.name for p in (tmp_path / "clips").iterdir())

    def boom(_r: Rendered) -> str:
        raise OSError("disk full")

    monkeypatch.setattr(share, "to_markdown", boom)
    job = _run_job(monkeypatch, tmp_path, _rendered(3))
    assert job["status"] == share.FAILED
    assert sorted(p.name for p in (tmp_path / "clips").iterdir()) == before
    assert not list(tmp_path.glob(".building-*")), "the half-built export is cleared"
    assert json.loads((tmp_path / share.RECORD).read_text(encoding="utf-8"))["files"] == [
        "clips/01 p1 00-10.mp4", "clips/02 p1 00-20.mp4", "notebook.docx", "notebook.html",
        "notebook.md",
    ]


# ── Through the route ────────────────────────────────────────────────────────


def test_a_clip_with_no_recording_is_named_as_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(share, "FFmpegBackend", _FakeBackend)
    monkeypatch.setattr(
        "bristlenose.server.clip_backend.FFmpegBackend.check_available", lambda self: (True, "")
    )
    client = AuthTestClient(_app(tmp_path, _two_sessions()))
    bid = _add(client, dom("p1", 10)).json()["blockId"]
    nb = _get(client)
    assert _save(client, nb, _doc(_ev(bid)), blocks={bid: {"clipOpen": True}}).status_code == 200
    # One event loop for the whole exchange, so the job outlives the request
    # that started it (not each request's own loop).
    with client:
        r = client.post("/api/projects/1/notebook/share", json={"anonymise": True})
        assert r.status_code == 200, r.text
        for _ in range(100):
            st = client.get("/api/projects/1/notebook/share").json()
            if st["status"] != share.RUNNING:
                break
            time.sleep(0.05)
    assert st["status"] == share.INCOMPLETE
    assert st["noMedia"] == [1] and st["missing"] == [1]
    assert Path(st["folder"], "notebook.md").is_file()


def test_only_the_export_just_finished_is_downloaded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Security review, 6 Dec 2026: after a cancel (another window's, say) the
    download handed over the folder an earlier export left, which may carry the
    names the researcher had just asked to leave out, or quotes since hidden."""
    monkeypatch.setattr(share, "FFmpegBackend", _FakeBackend)
    monkeypatch.setattr(
        "bristlenose.server.clip_backend.FFmpegBackend.check_available", lambda self: (True, "")
    )
    client = AuthTestClient(_app(tmp_path, _two_sessions()))
    bid = _add(client, dom("p1", 10)).json()["blockId"]
    nb = _get(client)
    assert _save(client, nb, _doc(_ev(bid))).status_code == 200
    url = "/api/projects/1/notebook/share/download?format=md"
    with client:
        assert client.post("/api/projects/1/notebook/share", json={"anonymise": True}).status_code == 200
        for _ in range(100):
            if client.get("/api/projects/1/notebook/share").json()["status"] != share.RUNNING:
                break
            time.sleep(0.05)
    assert client.get(url).status_code == 200  # the export just made
    share._jobs[1]["status"] = share.CANCELLED  # the next one was cancelled
    cancelled = client.get(url)
    assert cancelled.status_code == 409 and cancelled.json()["detail"] == "no_finished_export"
    share._jobs.pop(1)  # none since the server started; the folder is from before
    assert client.get(url).status_code == 409


def test_the_download_is_the_chosen_file_with_its_clips_in_one_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Owner, 3 Dec 2026: a clip the researcher opened travels with what they
    publish. The zip is the chosen file and the clips beside it, nothing else of
    the folder (a researcher's own file stays out of it)."""
    import io
    import zipfile

    _run_job(monkeypatch, tmp_path, _rendered(2), fail={2})
    (tmp_path / "clips" / "my own edit.mp4").write_bytes(b"researcher's file")
    for fmt, wanted in (("md", "notebook.md"), ("docx", "notebook.docx"), ("html", "notebook.html")):
        z = zipfile.ZipFile(io.BytesIO(share.zip_export(tmp_path, fmt, "Study notebook")))
        assert sorted(z.namelist()) == sorted(
            [f"Study notebook/{wanted}", "Study notebook/clips/01 p1 00-10.mp4"]
        ), fmt


def test_the_export_files_are_the_chosen_file_and_its_clips_and_nothing_else(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The Mac's Save Notebook As writes the export into a folder file by file
    (8 Dec 2026), from the same list the zip is made of: the chosen file and the
    clips made, never a file of the researcher's, a half-made clip, or a link."""
    _run_job(monkeypatch, tmp_path, _rendered(3), fail={2})
    (tmp_path / "clips" / "my own edit.mp4").write_bytes(b"researcher's file")
    assert share.export_files(tmp_path, "md") == ["clips/01 p1 00-10.mp4", "clips/03 p1 00-30.mp4", "notebook.md"]
    assert share.export_files(tmp_path, "docx")[-1] == "notebook.docx"
    # A recorded clip that has become a link (a study folder from someone else)
    # is left out, as the zip leaves it out.
    outside = tmp_path.parent / "outside.mp4"
    outside.write_bytes(b"elsewhere")
    (tmp_path / "clips" / "03 p1 00-30.mp4").unlink()
    (tmp_path / "clips" / "03 p1 00-30.mp4").symlink_to(outside)
    assert share.export_files(tmp_path, "md") == ["clips/01 p1 00-10.mp4", "notebook.md"]
    (tmp_path / "notebook.md").unlink()
    with pytest.raises(FileNotFoundError):
        share.export_files(tmp_path, "md")


def test_the_files_route_lists_the_export_and_the_file_route_gives_only_those(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """GET share/files lists the export just finished; GET share/file hands over
    one of those names and nothing else, and both refuse an earlier export."""
    monkeypatch.setattr(share, "FFmpegBackend", _FakeBackend)
    monkeypatch.setattr(
        "bristlenose.server.clip_backend.FFmpegBackend.check_available", lambda self: (True, "")
    )
    client = AuthTestClient(_app(tmp_path, _two_sessions()))
    bid = _add(client, dom("p1", 10)).json()["blockId"]
    nb = _get(client)
    assert _save(client, nb, _doc(_ev(bid))).status_code == 200
    with client:
        assert client.post("/api/projects/1/notebook/share", json={"anonymise": True}).status_code == 200
        for _ in range(100):
            st = client.get("/api/projects/1/notebook/share").json()
            if st["status"] != share.RUNNING:
                break
            time.sleep(0.05)
    files = client.get("/api/projects/1/notebook/share/files?format=md")
    assert files.status_code == 200, files.text
    assert files.json() == {"files": ["notebook.md"]}
    page = client.get("/api/projects/1/notebook/share/file", params={"format": "md", "name": "notebook.md"})
    assert page.status_code == 200
    assert page.content == Path(st["folder"], "notebook.md").read_bytes()
    for name in ("../notebook.md", "clips/../notebook.md", share.RECORD, "notebook.html", "/etc/passwd"):
        r = client.get("/api/projects/1/notebook/share/file", params={"format": "md", "name": name})
        assert r.status_code == 404, name
    # Asked by the export's own id, it answers; by another's, it refuses.
    job = st["jobId"]
    assert client.get("/api/projects/1/notebook/share/files", params={"format": "md", "job": job}).status_code == 200
    other = client.get("/api/projects/1/notebook/share/file", params={"format": "md", "name": "notebook.md", "job": "x"})
    assert other.status_code == 409 and other.json()["detail"] == "another_export"
    share._jobs[1]["status"] = share.CANCELLED  # the folder now holds an export not just made
    assert client.get("/api/projects/1/notebook/share/files?format=md").status_code == 409
    gone = client.get("/api/projects/1/notebook/share/file", params={"format": "md", "name": "notebook.md"})
    assert gone.status_code == 409 and gone.json()["detail"] == "no_finished_export"
    share._jobs.pop(1)


def test_a_cancelled_export_says_stopping_until_its_task_has_ended() -> None:
    """Review, 9 Dec 2026: the route says cancelled at once, but the clip being cut
    finishes first, and a new export is refused (409) until it has. The Mac keeps
    "Cancelling…" on the row while ``stopping`` is true, so a second Save waits."""

    class _Task:
        def __init__(self, done: bool) -> None:
            self._done = done

        def done(self) -> bool:
            return self._done

    share._jobs[7] = {"status": share.CANCELLED, "jobId": "j", "task": _Task(False)}
    try:
        st = share.status(7)
        assert st["stopping"] is True and "task" not in st
        share._jobs[7]["task"] = _Task(True)
        assert share.status(7)["stopping"] is False
        share._jobs[7] = {"status": share.RUNNING, "jobId": "j", "task": _Task(False)}
        assert share.status(7)["stopping"] is False  # running is not stopping
    finally:
        share._jobs.pop(7, None)
