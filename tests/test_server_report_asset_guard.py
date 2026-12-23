"""The file-serving routes must not leak private files even with authentication.

``/report/*`` and ``/media/*`` are gated, and the path guard separately limits
what an authenticated client can read. These tests exercise that guard.

What must never be reachable (root ``CLAUDE.md``): ``.bristlenose/pii_summary.txt``
and ``.bristlenose/llm-calls.jsonl``, both re-identification keys; and nothing
outside the served root at all.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from bristlenose.server.app import create_app
from tests.conftest import AuthTestClient

_VITE_INDEX_HTML = """\
<!doctype html>
<html lang="en">
  <head><script type="module" crossorigin src="/assets/main-abc123.js"></script></head>
  <body><div id="bn-app-root" data-project-id="1"></div></body>
</html>
"""

_PII_KEY = "Sarah Jones -> [NAME] at 00:01:23"
_OUTSIDE = "outside the output dir"


def _seed_project(project_dir: Path) -> None:
    """A project with the private files a real run leaves behind."""
    (project_dir / "outside.txt").write_text(_OUTSIDE, encoding="utf-8")

    output_dir = project_dir / "bristlenose-output"
    internal = output_dir / ".bristlenose"
    internal.mkdir(parents=True)
    (internal / "pii_summary.txt").write_text(_PII_KEY, encoding="utf-8")
    (internal / "llm-calls.jsonl").write_text('{"session_id": "s1"}\n', encoding="utf-8")
    (internal / "report.css").write_text("/* a dotdir file with an allowed suffix */", encoding="utf-8")

    assets = output_dir / "assets"
    (assets / "thumbnails").mkdir(parents=True)
    (assets / "bristlenose-theme.css").write_text("body { color: red; }", encoding="utf-8")
    (assets / "bristlenose-logo.png").write_bytes(b"\x89PNG fake")
    (assets / "bristlenose-player.html").write_text("<!doctype html><title>player</title>", encoding="utf-8")
    (assets / "thumbnails" / "s1.jpg").write_bytes(b"fake-jpg")
    # A symlink inside the served root that points out of it, and one that
    # stays inside the output dir but lands in the dot-directory.
    (assets / "escape.css").symlink_to(project_dir / "outside.txt")
    (assets / "leak.css").symlink_to(Path("..") / ".bristlenose" / "report.css")
    (output_dir / "report.css").write_text("/* output root, outside assets/ */", encoding="utf-8")
    # Inside /media/'s root (the project dir), lands on the key — refused on
    # suffix since /media/ became recordings-only.
    (project_dir / "notes.txt").symlink_to(
        Path("bristlenose-output") / ".bristlenose" / "pii_summary.txt"
    )
    # Allowed suffix at both ends, lands in the dot-directory — only the
    # post-resolve dot check stops this one.
    (internal / "cache.wav").write_bytes(b"dotdir audio")
    (project_dir / "clip.wav").symlink_to(
        Path("bristlenose-output") / ".bristlenose" / "cache.wav"
    )
    (output_dir / "bristlenose-x-report.html").write_text("<p>static report: Sarah Jones</p>", encoding="utf-8")

    (output_dir / "people.yaml").write_text("participants:\n  p1: {full_name: Sarah Jones}\n", encoding="utf-8")
    (output_dir / "sessions").mkdir()
    (output_dir / "sessions" / "transcript_s1.html").write_text("<p>transcript</p>", encoding="utf-8")


@pytest.fixture(params=["prod", "dev"])
def client(
    request: pytest.FixtureRequest, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[TestClient]:
    """Authenticated client against the prod mount and the ``serve --dev`` mount."""
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    _seed_project(project_dir)

    if request.param == "dev":
        monkeypatch.setenv("_BRISTLENOSE_DEV", "1")
        app = create_app(project_dir=project_dir, dev=True, db_url="sqlite://")
    else:
        monkeypatch.delenv("_BRISTLENOSE_DEV", raising=False)
        static_dir = tmp_path / "static"
        (static_dir / "assets").mkdir(parents=True)
        (static_dir / "index.html").write_text(_VITE_INDEX_HTML, encoding="utf-8")
        (static_dir / "assets" / "main-abc123.js").write_text("// bundle", encoding="utf-8")
        with patch("bristlenose.server.app._STATIC_DIR", static_dir):
            app = create_app(project_dir=project_dir, dev=False, db_url="sqlite://")
    yield AuthTestClient(app)


class TestReportPrivateFilesRefused:
    @pytest.mark.parametrize(
        "url",
        [
            "/report/.bristlenose/pii_summary.txt",
            "/report/.bristlenose/llm-calls.jsonl",
            # An allowed suffix does not make a dot-directory servable.
            "/report/.bristlenose/report.css",
            "/report/%2Ebristlenose/pii_summary.txt",
            "/report/assets/leak.css",
            "/report/assets/%2E%2E/.bristlenose/report.css",
        ],
    )
    def test_dot_directory(self, client: TestClient, url: str) -> None:
        resp = client.get(url)
        assert resp.status_code == 404
        assert _PII_KEY not in resp.text

    @pytest.mark.parametrize(
        "url",
        [
            "/report/..%2Foutside.txt",
            "/report/%2E%2E/outside.txt",
            "/report/assets/..%2F..%2Foutside.txt",
            "/report/assets/escape.css",
        ],
    )
    def test_escape_from_output_dir(self, client: TestClient, url: str) -> None:
        resp = client.get(url)
        assert resp.status_code == 404
        assert _OUTSIDE not in resp.text

    @pytest.mark.parametrize(
        "url",
        [
            # people.yaml carries real names; the SPA never loads it.
            "/report/people.yaml",
            # The SPA loads only from assets/ — the static report and
            # transcript pages are full-name-bearing and not served.
            "/report/bristlenose-x-report.html",
            "/report/sessions/transcript_s1.html",
            "/report/report.css",
            "/report/assets/thumbnails/s1.txt",
        ],
    )
    def test_outside_the_asset_allowlist(self, client: TestClient, url: str) -> None:
        resp = client.get(url)
        assert resp.status_code == 404
        assert "Sarah Jones" not in resp.text

    def test_nul_byte_is_not_a_server_error(self, client: TestClient) -> None:
        assert client.get("/report/assets/x.css%00").status_code == 404


class TestReportAssetsStillServed:
    @pytest.mark.parametrize(
        "url",
        [
            "/report/assets/bristlenose-logo.png",
            "/report/assets/bristlenose-player.html",
            "/report/assets/thumbnails/s1.jpg",
        ],
    )
    def test_legitimate_asset(self, client: TestClient, url: str) -> None:
        assert client.get(url).status_code == 200

    def test_theme_css(self, client: TestClient) -> None:
        assert client.get("/report/assets/bristlenose-theme.css").status_code == 200


class TestLogoIsThePackages:
    """The header and footer logos come from the running version, never the
    study's ``assets/`` folder.

    The static render used to copy them there, and until 28 Oct 2026 serve
    re-rendered at startup, so every served study had a copy. Serve no longer
    renders (``4e8cc854a``), so a study whose render never ran — a first
    analysis still under way, a transcribe-only study, a run that failed before
    its render stage — had no logo file, and the SPA's ``<img>`` 404'd: a broken
    image in the header of every page. Same rule the theme CSS follows since
    17 Oct 2026: the running version's, served live.
    """

    _LOGOS = ("bristlenose-logo.png", "bristlenose-logo-dark.png")

    @staticmethod
    def _package_logo(name: str) -> bytes:
        from bristlenose.stages.s12_render.theme_assets import _LOGO_DARK_PATH, _LOGO_PATH

        return (_LOGO_DARK_PATH if "dark" in name else _LOGO_PATH).read_bytes()

    @pytest.mark.parametrize("name", _LOGOS)
    def test_served_bytes_are_the_packages_not_the_studys_copy(
        self, client: TestClient, name: str
    ) -> None:
        resp = client.get(f"/report/assets/{name}")
        assert resp.status_code == 200
        assert resp.headers["content-type"] == "image/png"
        assert resp.content == self._package_logo(name)
        assert resp.content != b"\x89PNG fake"

    @pytest.mark.parametrize("name", _LOGOS)
    def test_a_study_with_no_baked_logo_still_has_one(
        self, client: TestClient, name: str
    ) -> None:
        assets = Path(client.app.state.project_dir) / "bristlenose-output" / "assets"
        for logo in self._LOGOS:
            (assets / logo).unlink(missing_ok=True)
        resp = client.get(f"/report/assets/{name}")
        assert resp.status_code == 200
        assert resp.content == self._package_logo(name)

    def test_favicon_is_the_website_icon_not_a_404(self, client: TestClient) -> None:
        """Browsers ask for /favicon.ico on every load; a 404 was a console error (BR-21)."""
        import bristlenose

        data = Path(bristlenose.__file__).parent / "data"
        resp = client.get("/favicon.ico")
        assert resp.status_code == 200
        assert resp.headers["content-type"] == "image/x-icon"
        assert resp.content == (data / "favicon.ico").read_bytes()
        resp = client.get("/favicon.svg")
        assert resp.status_code == 200
        assert resp.headers["content-type"].startswith("image/svg+xml")
        assert resp.content == (data / "favicon.svg").read_bytes()

    def test_favicon_answers_with_no_report_mounted(self, tmp_path: Path) -> None:
        """Not tied to the report mount: a project with no output dir still has one."""
        app = create_app(project_dir=tmp_path, dev=True, db_url="sqlite://")
        client = TestClient(app, base_url="http://127.0.0.1")
        assert client.get("/favicon.ico").status_code == 200


class TestMediaPrivateFilesRefused:
    """``/media/`` serves the whole project dir and allows ``.txt`` — the same key."""

    @pytest.mark.parametrize(
        "url",
        [
            "/media/bristlenose-output/.bristlenose/pii_summary.txt",
            "/media/bristlenose-output/%2Ebristlenose/pii_summary.txt",
            "/media/notes.txt",
        ],
    )
    def test_dot_directory(self, client: TestClient, url: str) -> None:
        resp = client.get(url)
        assert resp.status_code in (403, 404)
        assert _PII_KEY not in resp.text

    def test_symlink_into_dot_directory(self, client: TestClient) -> None:
        resp = client.get("/media/clip.wav")
        assert resp.status_code == 403
        assert b"dotdir audio" not in resp.content

    def test_media_still_served(self, client: TestClient) -> None:
        (Path(client.app.state.project_dir) / "interview.mp4").write_bytes(b"fake-mp4")
        assert client.get("/media/interview.mp4").status_code == 200
