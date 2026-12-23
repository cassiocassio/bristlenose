"""The report and recordings require the current serve's credential."""

import json
import re
import shutil
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from bristlenose.server.app import create_app
from bristlenose.server.middleware import AUTH_COOKIE_NAME as AUTH_COOKIE_PREFIX

AUTH_COOKIE_NAME = f"{AUTH_COOKIE_PREFIX}_80"


@pytest.fixture
def app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("_BRISTLENOSE_DEV", raising=False)
    monkeypatch.setenv("_BRISTLENOSE_AUTH_TOKEN", "test-token")
    monkeypatch.setenv("BRISTLENOSE_EXPERIMENTAL_CODEBOOK_LAB", "1")
    monkeypatch.setenv("BRISTLENOSE_EXPERIMENTAL_CHAT_LENS", "1")
    project = tmp_path / "Secret Project"
    project.mkdir()
    (project / "recording.wav").write_bytes(b"0123456789")
    assets = project / "bristlenose-output" / "assets" / "thumbnails"
    assets.mkdir(parents=True)
    (assets / "s1.jpg").write_bytes(b"image")
    static = tmp_path / "static"
    (static / "assets").mkdir(parents=True)
    (static / "index.html").write_text(
        "<html><head></head><body>SPA</body></html>", encoding="utf-8"
    )
    (static / "assets" / "main.js").write_text("// bundle", encoding="utf-8")
    with patch("bristlenose.server.app._STATIC_DIR", static):
        return create_app(project_dir=project, db_url="sqlite://")


@pytest.fixture
def client(app):
    return TestClient(app, base_url="http://127.0.0.1")


PATHS = [
    "/report",
    "/report/",
    "/report/quotes/",
    "/report/assets/main.js",
    "/report/assets/thumbnails/s1.jpg",
    "/media/recording.wav",
    "/chat-lens",
    "/codebook-lab",
]


@pytest.mark.parametrize("path", PATHS)
@pytest.mark.parametrize("method", ["GET", "HEAD"])
@pytest.mark.parametrize(
    "credentials",
    [
        {},
        {"cookies": {AUTH_COOKIE_NAME: "wrong"}},
        {"cookies": {AUTH_COOKIE_NAME: "test-token"}, "headers": {"Sec-Fetch-Site": "same-site"}},
        {"params": {"t": "wrong"}},
        {"params": {"t": "é"}},
    ],
)
def test_missing_or_wrong_credentials_are_refused(client, path, method, credentials):
    response = client.request(method, path, follow_redirects=False, **credentials)
    assert response.status_code == 401
    assert "test-token" not in response.text
    assert "Secret Project" not in response.text


@pytest.mark.parametrize(
    "path, status",
    [
        ("/report", 301),
        ("/report/", 200),
        ("/report/quotes/", 200),
        ("/report/assets/main.js", 404),  # bundle JS lives under /assets, not /report/assets
        ("/report/assets/thumbnails/s1.jpg", 200),
        ("/media/recording.wav", 200),
        ("/chat-lens", 200),
        ("/codebook-lab", 200),
    ],
)
@pytest.mark.parametrize(
    "credentials",
    [
        {"headers": {"Authorization": "Bearer test-token"}},
        {"cookies": {AUTH_COOKIE_NAME: "test-token"}},
    ],
)
def test_credentials_reach_the_route(client, path, status, credentials):
    assert client.get(path, follow_redirects=False, **credentials).status_code == status


@pytest.mark.parametrize("path", PATHS)
@pytest.mark.parametrize("method", ["GET", "HEAD"])
def test_token_is_exchanged(client, path, method):
    response = client.request(
        method, path, params=[("a", "1"), ("t", "test-token"), ("a", "2")], follow_redirects=False
    )
    assert response.status_code == 303
    assert response.headers["location"] == path + "?a=1&a=2"
    cookie = response.headers["set-cookie"]
    assert f"{AUTH_COOKIE_NAME}=test-token" in cookie and "HttpOnly" in cookie
    assert "Path=/" in cookie and "SameSite=strict" in cookie and "Secure" not in cookie
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["referrer-policy"] == "no-referrer"


def test_media_range_uses_cookie(client):
    response = client.get(
        "/media/recording.wav",
        headers={"Range": "bytes=0-3"},
        cookies={AUTH_COOKIE_NAME: "test-token"},
    )
    assert response.status_code == 206
    assert response.content == b"0123"


def test_unicode_path_survives_the_exchange(client):
    response = client.get("/report/étude/?t=test-token", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/report/%C3%A9tude/"


def test_inherited_url_sensitive_token_is_redeemed(app):
    app.state.auth_token = "a&é"
    client = TestClient(app, base_url="http://127.0.0.1")
    response = client.get("/report/", params={"t": "a&é"}, follow_redirects=False)
    assert response.status_code == 303
    assert client.get("/report/").status_code == 200


def test_reports_on_distinct_ports_keep_their_own_cookies(app, monkeypatch):
    project = app.state.project_dir
    monkeypatch.setenv("_BRISTLENOSE_AUTH_TOKEN", "second-token")
    with patch("bristlenose.server.app._STATIC_DIR", project.parent / "static"):
        second_app = create_app(project_dir=project, db_url="sqlite://")
    first = TestClient(app, base_url="http://127.0.0.1:18081")
    second = TestClient(second_app, base_url="http://127.0.0.1:18082")

    assert first.get("/report/?t=test-token", follow_redirects=False).status_code == 303
    second.cookies.update(first.cookies)
    assert second.get("/report/?t=second-token", follow_redirects=False).status_code == 303
    first.cookies.update(second.cookies)
    assert first.cookies.get("bristlenose_auth_18081") == "test-token"
    assert first.cookies.get("bristlenose_auth_18082") == "second-token"
    for client in (first, second):
        assert client.get("/report/").status_code == 200
        assert client.get("/media/recording.wav", headers={"Range": "bytes=0-3"}).status_code == 206
        assert client.get("/api/projects/1/quotes").status_code != 401

    # An ungated development report refreshes its own cookie, not either report's.
    monkeypatch.setenv("_BRISTLENOSE_AUTH_TOKEN", "dev-token")
    with patch("bristlenose.server.app._STATIC_DIR", project.parent / "static"):
        dev_app = create_app(project_dir=project, dev=True, db_url="sqlite://", report_gate_disabled=True)
    dev = TestClient(dev_app, base_url="http://127.0.0.1:18083")
    dev.cookies.update(first.cookies)
    assert dev.get("/report/").status_code == 200
    first.cookies.update(dev.cookies)
    second.cookies.update(dev.cookies)
    assert first.get("/report/").status_code == 200
    assert second.get("/report/").status_code == 200


@pytest.mark.parametrize("host", ["127.0.0.1:bad", "127.0.0.1:0", "127.0.0.1:99999"])
def test_invalid_host_port_does_not_mint_a_cookie(client, host):
    response = client.get("/report/?t=test-token", headers={"host": host}, follow_redirects=False)
    assert response.status_code == 401
    assert "set-cookie" not in response.headers


def test_valid_cookie_wins_over_stray_token(client):
    response = client.get(
        "/report/?t=stray", cookies={AUTH_COOKIE_NAME: "test-token"}, follow_redirects=False
    )
    assert response.status_code == 200


@pytest.mark.parametrize("path", PATHS)
@pytest.mark.parametrize("method", ["GET", "HEAD"])
def test_valid_token_is_removed_even_with_valid_cookie(client, path, method):
    response = client.request(
        method, path, params=[("keep", "1"), ("t", "test-token")],
        cookies={AUTH_COOKIE_NAME: "test-token"}, follow_redirects=False,
    )
    assert response.status_code == 303
    assert response.headers["location"] == path + "?keep=1"


def test_valid_token_is_removed_even_with_bearer(client):
    response = client.get(
        "/report/?t=test-token", headers={"Authorization": "Bearer test-token"},
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert response.headers["location"] == "/report/"


def test_gate_page_contains_only_the_instruction(client):
    response = client.get("/report/")
    assert response.status_code == 401
    assert "Open the report from its link" in response.text
    assert "<code>bristlenose serve</code>" in response.text
    for secret in ("test-token", "Secret Project", "Sarah Jones", "07700 900123"):
        assert secret not in response.text


def test_gate_does_not_disclose_smoke_fixture_data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("_BRISTLENOSE_DEV", raising=False)
    source = Path(__file__).parent / "fixtures" / "smoke-test" / "input"
    project = tmp_path / "smoke"
    shutil.copytree(
        source, project, ignore=shutil.ignore_patterns("bristlenose.db", "bristlenose.log*")
    )
    (project / "bristlenose-output/people.yaml").write_text(
        "participants:\n  p1: {full_name: Sarah Jones}\n", encoding="utf-8"
    )
    themes = json.loads(
        (project / "bristlenose-output/.bristlenose/intermediate/theme_groups.json").read_text(
            encoding="utf-8"
        )
    )
    quote = themes[0]["quotes"][0]["text"]
    app = create_app(project_dir=project, db_url="sqlite://")
    response = TestClient(app, base_url="http://127.0.0.1").get("/report/")
    assert response.status_code == 401
    assert "Smoke Test" not in response.text
    assert "Sarah Jones" not in response.text
    assert quote not in response.text
    assert app.state.auth_token not in response.text


def test_asset_and_media_refusals_are_json(client):
    for path in ("/report/assets/missing.js", "/media/missing.wav"):
        response = client.get(path)
        assert response.json() == {"detail": "Unauthorized"}


def test_dev_is_ungated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    from bristlenose.server.app import create_dev_app

    monkeypatch.setenv("_BRISTLENOSE_PROJECT_DIR", str(tmp_path))
    app = create_dev_app()
    client = TestClient(app, base_url="http://127.0.0.1")
    assert client.get("/report/", follow_redirects=False).status_code != 401
    assert client.get("/media/missing.wav").status_code != 401


@pytest.mark.parametrize("inherited", [False, True])
def test_other_dev_modes_remain_gated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, inherited: bool):
    if inherited:
        monkeypatch.setenv("_BRISTLENOSE_DEV", "1")
    else:
        monkeypatch.delenv("_BRISTLENOSE_DEV", raising=False)
    app = create_app(project_dir=tmp_path, dev=not inherited, db_url="sqlite://")
    client = TestClient(app, base_url="http://127.0.0.1")
    assert client.get("/report/", follow_redirects=False).status_code == 401
    assert client.get("/media/missing.wav").status_code == 401


def test_every_report_and_media_route_is_gated(app, client):
    paths = {
        route.path
        for route in app.routes
        if hasattr(route, "path")
        and (route.path == "/report" or route.path.startswith(("/report/", "/media/")))
    }
    assert paths
    for path in paths:
        concrete = path.replace("{path:path}", "sample.wav").replace("{path}", "sample.wav")
        assert client.get(concrete, follow_redirects=False).status_code == 401, path


def test_every_get_route_is_gated_or_explicitly_public(app, client):
    """A new token-bearing page cannot silently appear outside the gate."""
    public_exact = {"/api/health", "/api/docs", "/openapi.json", "/favicon.ico", "/favicon.svg"}
    public_prefixes = ("/static/", "/assets/")
    seen = set()

    def walk(routes, prefix=""):
        for route in routes:
            included = getattr(route, "original_router", None)
            if included is not None:
                yield from walk(included.routes, prefix + route.include_context.prefix)
                continue
            path = getattr(route, "path", None)
            if path is None:
                continue
            methods = getattr(route, "methods", None)
            if methods is None or "GET" in methods:
                yield prefix + path

    for path in walk(app.routes):
        seen.add(path)
        if path in public_exact or path.startswith(public_prefixes):
            continue
        concrete = re.sub(r"\{[^}]+\}", "1", path)
        if concrete == "/mcp":
            concrete += "/"
        response = client.get(concrete, follow_redirects=False)
        assert response.status_code == 401, (path, response.status_code)

    assert {"/chat-lens", "/codebook-lab", "/report", "/media/{path:path}"} <= seen


def test_desktop_initial_load_uses_entry_helper():
    source = (
        Path(__file__).resolve().parents[1] / "desktop/Bristlenose/Bristlenose/WebView.swift"
    ).read_text(encoding="utf-8")
    initial = source.split("func makeNSView(context:", 1)[1].split("func updateNSView(", 1)[0]
    assert "ReportEntryURL.make(url, token: authToken)" in initial
    assert "webView.load(URLRequest(url: entryURL))" in initial
    update = source.split("func updateNSView(", 1)[1].split("func dismantleNSView(", 1)[0]
    assert "ReportEntryURL.make(url, token: authToken)" in update
    assert "webView.load(URLRequest(url: entryURL))" in update
