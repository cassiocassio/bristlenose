"""Export Notebook…'s page (docs/design-notebook.md §12.1, §12.3): one file
that opens from disk, drawing the notebook with the read-only walker.

What a researcher would notice: the report's own data riding in the
notebook's file; typed markup breaking out of the page; a participant named
when they chose to anonymise; a page whose videos point at clips that aren't
there.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest

from bristlenose.server.routes import export as export_mod
from tests.server_fixtures import dom_id as dom
from tests.test_notebook_api import _add, _doc, _ev, _get, _para, _save
from tests.test_notebook_render import NAME, _study


@pytest.fixture()
def bundle(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A stand-in export bundle: CI's pytest job builds no frontend."""
    d = tmp_path / "static-export"
    d.mkdir()
    (d / "app.js").write_text("/*walker*/", encoding="utf-8")
    (d / "app.css").write_text("/*css*/", encoding="utf-8")
    monkeypatch.setattr(export_mod, "_EXPORT_STATIC_DIR", d)
    return d


def _embedded(html: str) -> dict[str, Any]:
    m = re.search(r"window\.BRISTLENOSE_EXPORT=(.*?);\n</script>", html, re.S)
    assert m, "no embedded data"
    return json.loads(m.group(1))


def test_the_page_carries_the_notebook_and_nothing_of_the_report(
    tmp_path: Path, bundle: Path
) -> None:
    _app, client = _study(tmp_path)
    bid = _add(client, dom("p1", 10)).json()["blockId"]
    nb = _get(client)
    evil = "</script><script>alert(1)</script>"
    r = _save(client, nb, _doc(_para(evil), _ev(bid), title="Findings & more"))
    assert r.status_code == 200, r.text
    resp = client.get("/api/projects/1/notebook/export.html?anonymise=true")
    assert resp.status_code == 200
    assert "attachment" in resp.headers["content-disposition"]
    html = resp.text
    assert "<title>Findings &amp; more</title>" in html
    assert evil not in html, "typed markup must not close the data script"
    data = _embedded(html)
    assert data["endpoints"] == {}, "the report's data stays out of the notebook's file"
    kinds = [b["kind"] for b in data["notebook"]["blocks"]]
    assert kinds == ["title", "paragraph", "evidence"]
    assert data["notebook"]["blocks"][1]["inlines"][0]["text"] == evil
    assert NAME not in json.dumps(data)
    assert data["notebook"]["blocks"][2]["who"] == "p1"


def test_the_share_folder_has_the_page_and_its_videos_are_the_clips_beside_it(
    tmp_path: Path, bundle: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tests.test_notebook_share import _rendered, _run_job

    job = _run_job(monkeypatch, tmp_path / "out", _rendered(2), fail={2})
    html = (tmp_path / "out" / "notebook.html").read_text(encoding="utf-8")
    clips = [b.get("clip") for b in _embedded(html)["notebook"]["blocks"]]
    assert clips == ["clips/01 p1 00-10.mp4", None], "a clip not made is not linked"
    assert (tmp_path / "out" / clips[0]).is_file()
    assert job["status"] == "incomplete"


def test_captions_not_drawn_into_a_clip_go_beside_it_for_the_page(
    tmp_path: Path, bundle: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An ffmpeg that can't draw subtitles (Homebrew's) still gives the page its
    captions: the clip's cues, as a .vtt beside it, recorded for the next clean-up."""
    import asyncio

    from bristlenose.server import notebook_share as share
    from bristlenose.server.clip_subtitles import Cue
    from tests.test_notebook_share import _FakeBackend, _rendered

    _FakeBackend.fail, _FakeBackend.empty = set(), set()
    monkeypatch.setattr(share, "FFmpegBackend", _FakeBackend)
    cue = Cue(0.5, 2.0, "p1", "#fff", ("It broke.",))
    rendered = _rendered(1)
    planned, no_media = share.plan(
        rendered, {"s1": (Path("/nowhere.mp4"), False)}, {"s1": 600.0}, lambda spec: [cue]
    )
    job: dict[str, Any] = {"status": share.RUNNING, "jobId": "c"}
    share._jobs[98] = job
    dest = tmp_path / "out"
    asyncio.run(share.run(98, job, rendered, planned, no_media, dest))
    vtt = dest / "clips" / "01 p1 00-10.vtt"
    assert "It broke." in vtt.read_text(encoding="utf-8")
    page = _embedded((dest / "notebook.html").read_text(encoding="utf-8"))
    # In the page's data: a page opened from disk may not fetch the .vtt beside it.
    assert page["notebook"]["blocks"][0]["cues"] == [{"start": 0.5, "end": 2.0, "text": "It broke."}]
    record = json.loads((dest / share.RECORD).read_text(encoding="utf-8"))["files"]
    assert "clips/01 p1 00-10.vtt" in record


def _share(monkeypatch: pytest.MonkeyPatch, dest: Path, page: Any) -> dict[str, Any]:
    import asyncio

    from bristlenose.server import notebook_share as share
    from tests.test_notebook_share import _FakeBackend, _rendered

    _FakeBackend.fail, _FakeBackend.empty = set(), set()
    monkeypatch.setattr(share, "FFmpegBackend", _FakeBackend)
    monkeypatch.setattr(share, "to_page_html", page)
    rendered = _rendered(1)
    planned, no_media = share.plan(
        rendered, {"s1": (Path("/nowhere.mp4"), False)}, {"s1": 600.0}, lambda spec: []
    )
    job: dict[str, Any] = {"status": share.RUNNING, "jobId": "p"}
    share._jobs[97] = job
    asyncio.run(share.run(97, job, rendered, planned, no_media, dest))
    return job


def test_an_export_without_its_page_is_not_complete(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No export bundle (a development checkout): the clips and text still go,
    and the job says the page is missing rather than "completed" (§12.3: the
    page is the export)."""
    from fastapi import HTTPException

    def no_bundle(_r: Any, **_k: Any) -> str:
        raise HTTPException(status_code=500, detail="Export build not found")

    job = _share(monkeypatch, tmp_path / "out", no_bundle)
    assert job["status"] == "incomplete" and job["pageMissing"] is True
    assert (tmp_path / "out" / "notebook.md").is_file()
    assert not (tmp_path / "out" / "notebook.html").exists()


def test_a_bug_in_the_page_fails_the_export_rather_than_hiding(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(_r: Any, **_k: Any) -> str:
        raise KeyError("blocks")

    job = _share(monkeypatch, tmp_path / "out", broken)
    assert job["status"] == "failed"


def test_a_cancel_while_the_page_is_built_keeps_the_last_export(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from bristlenose.server import notebook_share as share

    def cancelled_meanwhile(_r: Any, **_k: Any) -> str:
        share._jobs[97]["status"] = share.CANCELLED
        return "<html></html>"

    job = _share(monkeypatch, tmp_path / "out", cancelled_meanwhile)
    assert job["status"] == "cancelled"
    assert not (tmp_path / "out" / "notebook.md").exists(), "nothing swapped in"


def test_save_as_markdown_downloads_the_notebook(tmp_path: Path) -> None:
    _app, client = _study(tmp_path)
    bid = _add(client, dom("p1", 10)).json()["blockId"]
    nb = _get(client)
    assert _save(client, nb, _doc(_para("Why they stall."), _ev(bid))).status_code == 200
    r = client.get("/api/projects/1/notebook/export.md?anonymise=true")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/markdown")
    assert "attachment" in r.headers["content-disposition"]
    assert "Why they stall." in r.text and "bank link was confusing" in r.text
    assert NAME not in r.text
