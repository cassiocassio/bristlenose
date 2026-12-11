"""scripts/home-serve.py: one file, this Mac only. Each safety rule in its docstring has a test here."""

from __future__ import annotations

import importlib.util
import os
import re
import socket
import stat
import sys
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("home_serve", ROOT / "scripts" / "home-serve.py")
hs = importlib.util.module_from_spec(spec)
sys.modules["home_serve"] = hs
spec.loader.exec_module(hs)

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="home runs on the maintainer's Mac")

PAGE = b"<!doctype html><title>x</title><p>hello"


@pytest.fixture()
def served(tmp_path):
    d = tmp_path / "bristlenose-home"
    d.mkdir(mode=0o700)
    (d / "home.html").write_bytes(PAGE)
    (tmp_path / "secret.txt").write_text("secret", encoding="utf-8")
    srv = hs.make_server(0, d)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    yield srv, d, tmp_path
    srv.shutdown()
    srv.server_close()


def raw(srv, request: str) -> bytes:
    with socket.create_connection(("127.0.0.1", srv.server_port), timeout=5) as s:
        s.sendall(request.encode("ascii"))
        out = b""
        while True:
            chunk = s.recv(65536)
            if not chunk:
                return out
            out += chunk


def strip_nav(body: bytes) -> bytes:
    """The page as it was before the server added the tab bar."""
    return re.sub(rb"<style>html\{padding-top.*?</div>", b"", body, count=1, flags=re.S)


def get(srv, path="/", host=None, method="GET"):
    host = f"localhost:{srv.server_port}" if host is None else host
    head = f"{method} {path} HTTP/1.1\r\n" + (f"Host: {host}\r\n" if host else "") + "\r\n"
    out = raw(srv, head)
    status = int(out.split(b" ", 2)[1])
    header, _, body = out.partition(b"\r\n\r\n")
    return status, header.decode("latin-1").lower(), body


def test_it_listens_on_loopback_only(served):
    srv, *_ = served
    assert srv.server_address[0] == "127.0.0.1"
    assert hs.HOST == "127.0.0.1"                       # the default a real launch uses


def test_the_page_is_served_at_both_paths_with_the_safety_headers(served):
    srv, *_ = served
    for p in ("/", "/home.html", "/?x=1"):
        status, header, body = get(srv, p)
        assert status == 200 and strip_nav(body) == PAGE
        for need in ("cache-control: no-store", "x-content-type-options: nosniff", "referrer-policy: no-referrer",
                     "x-frame-options: deny", "frame-ancestors 'none'", "cross-origin-resource-policy: same-origin"):
            assert need in header, (p, need)


def test_a_new_file_shows_on_the_next_request(served):
    srv, d, _ = served
    (d / "home.html").write_bytes(b"<p>second")
    assert strip_nav(get(srv)[2]) == b"<p>second"


@pytest.mark.parametrize("host", ["evil.example", "evil.example:1", "localhost", "localhost:1", "127.0.0.1.evil.example",
                                  "[::1]:8686", ""])
def test_a_foreign_or_missing_host_is_refused_dns_rebinding(served, host):
    srv, *_ = served
    status, _, body = get(srv, "/", host=host)
    assert status == 421 and PAGE not in body


def test_the_loopback_ip_as_host_is_allowed(served):
    srv, *_ = served
    assert get(srv, "/", host=f"127.0.0.1:{srv.server_port}")[0] == 200
    assert get(srv, "/", host=f"LOCALHOST:{srv.server_port}")[0] == 200


@pytest.mark.parametrize("path", ["/secret.txt", "/../secret.txt", "/%2e%2e/secret.txt", "/home.html/",
                                  "/home.html%00.txt", "/etc/passwd", "/.", "/index.html"])
def test_no_other_path_serves_anything(served, path):
    srv, *_ = served
    status, _, body = get(srv, path)
    assert status == 404 and b"secret" not in body and PAGE not in body


@pytest.mark.parametrize("method", ["POST", "PUT", "DELETE", "PATCH", "OPTIONS"])
def test_only_get_and_head_are_allowed(served, method):
    srv, *_ = served
    assert get(srv, "/", method=method)[0] == 405


def test_head_has_headers_and_no_body(served):
    srv, *_ = served
    status, header, body = get(srv, "/", method="HEAD")
    assert status == 200 and body == b"" and int(re.search(r"content-length: (\d+)", header).group(1)) > len(PAGE)   # the tab bar is part of what a GET would send


def test_a_missing_page_says_what_to_run_and_serves_nothing_else(served):
    srv, d, _ = served
    (d / "home.html").unlink()
    status, _, body = get(srv)
    assert status == 503 and b"scripts/home.py" in body


def test_a_symlink_in_place_of_the_page_is_not_followed(served):
    srv, d, tmp = served
    (d / "home.html").unlink()
    (d / "home.html").symlink_to(tmp / "secret.txt")
    status, _, body = get(srv)
    assert status == 503 and b"secret" not in body


def test_a_group_or_world_writable_folder_is_not_served(served):
    srv, d, _ = served
    os.chmod(str(d), 0o770)
    assert get(srv)[0] == 503
    os.chmod(str(d), stat.S_IRWXU)
    assert get(srv)[0] == 200


def test_an_oversize_page_is_refused(served, monkeypatch):
    srv, *_ = served
    monkeypatch.setattr(hs, "MAX_BYTES", 5)
    assert get(srv)[0] == 503


def test_a_stalled_client_does_not_hold_the_server(served):
    srv, *_ = served
    s = socket.create_connection(("127.0.0.1", srv.server_port), timeout=5)
    s.sendall(b"GET / HTTP/1.1\r\nHost: x")                  # never finishes the request
    try:
        assert hs.make_handler(Path("/nonexistent")).timeout <= 10
    finally:
        s.close()


def test_the_built_page_and_a_real_one_are_served_unchanged(served):
    """The server must not rewrite the page: its CSP hashes are over its own bytes."""
    srv, d, _ = served
    real = (b"<!doctype html><meta http-equiv=Content-Security-Policy content=\"default-src 'none'\">"
            b"<script>1</script>")
    (d / "home.html").write_bytes(real)
    assert strip_nav(get(srv)[2]) == real


def test_the_login_agents_are_per_user_and_run_only_the_two_scripts():
    spec2 = importlib.util.spec_from_file_location("home_login_install", ROOT / "scripts" / "home-login-install.py")
    li = importlib.util.module_from_spec(spec2)
    spec2.loader.exec_module(li)
    p = li.plists()
    assert set(p) == {li.SERVE, li.REFRESH}
    serve, refresh = p[li.SERVE]["ProgramArguments"], p[li.REFRESH]["ProgramArguments"]
    assert serve[1] == "-I" and serve[2].endswith("scripts/home-serve.py") and len(serve) == 3   # isolated, stdlib python: no venv, no shell
    assert refresh[1].endswith("scripts/home.py") and refresh[2:] == ["--no-open"]
    assert p[li.SERVE]["KeepAlive"] is True and p[li.REFRESH]["StartInterval"] == 3600
    assert str(li.AGENTS).endswith("Library/LaunchAgents")                        # per user: no /Library, no root


def test_the_server_port_and_dashboard_keys_agree_with_the_page_builder():
    sys.path.insert(0, str(ROOT / "scripts"))
    import home_lib as hl
    assert hl.HOME_PORT == hs.PORT and tuple(hl.LOCAL_KEYS) == tuple(hs.KEYS)


def test_a_linked_dashboard_is_served_by_fixed_key_and_nothing_else(served, monkeypatch):
    srv, d, tmp = served
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp))
    board = tmp / "board.html"
    board.write_bytes(b"<p>board")
    import json
    (d / "links.json").write_text(json.dumps({"release": str(board), "bugs": "/etc/hosts", "counts": str(tmp / "secret.txt")}), encoding="utf-8")
    status, _, body = get(srv, "/d/release")
    assert status == 200 and strip_nav(body) == b"<p>board"
    for path in ("/d/bugs", "/d/counts", "/d/launch", "/d/nope", "/d/../secret.txt", "/d/release/x", "/d/"):
        status, _, body = get(srv, path)
        assert status == 404 and b"secret" not in body and body != b"<p>board", path


def test_a_linked_symlink_or_outside_home_file_is_refused(served, monkeypatch):
    srv, d, tmp = served
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp))
    import json
    real = tmp / "real.html"
    real.write_bytes(b"<p>real")
    link = tmp / "link.html"
    link.symlink_to(real)
    (d / "links.json").write_text(json.dumps({"release": str(link)}), encoding="utf-8")
    assert get(srv, "/d/release")[0] == 404
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp / "elsewhere"))
    (d / "links.json").write_text(json.dumps({"release": str(real)}), encoding="utf-8")
    assert get(srv, "/d/release")[0] == 404


def test_a_linked_dashboard_cannot_send_anything_anywhere(served, monkeypatch):
    srv, d, tmp = served
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp))
    import json
    page = tmp / "visitors.html"
    page.write_bytes(b"<p>report")
    (d / "links.json").write_text(json.dumps({"visitors": str(page)}), encoding="utf-8")
    status, header, _ = get(srv, "/d/visitors")
    assert status == 200 and "connect-src 'none'" in header and "form-action 'none'" in header and "frame-ancestors 'none'" in header


def _linked(srv, d, tmp, monkeypatch, keys):
    import json
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp))
    table = {}
    for k in keys:
        f = tmp / f"{k}.html"
        f.write_bytes(b"<!doctype html><html><body class=x><h1>" + k.encode() + b"</h1></body></html>")
        table[k] = str(f)
    (d / "links.json").write_text(json.dumps(table), encoding="utf-8")


def test_every_dashboard_gets_the_tab_bar_with_its_own_tab_marked_and_the_rest_unchanged(served, monkeypatch):
    srv, d, tmp = served
    _linked(srv, d, tmp, monkeypatch, ("counts", "release"))
    _, _, body = get(srv, "/d/release")
    text = body.decode("utf-8")
    assert text.count('aria-current="page"') == 1 and 'href="/d/release" aria-current="page"' in text
    assert 'href="/"' in text and 'href="/d/counts"' in text and 'href="/d/bugs"' in text and 'href="/d/visitors"' in text   # every tab, always: none comes or goes
    assert text.index("<body class=x>") < text.index("bn-nav") < text.index("<h1>release</h1>")  # straight after body, page otherwise intact
    assert text.endswith("<h1>release</h1></body></html>")


def test_home_gets_the_bar_with_home_marked(served, monkeypatch):
    srv, d, tmp = served
    _linked(srv, d, tmp, monkeypatch, ("bugs",))
    (d / "home.html").write_bytes(b"<!doctype html><html><body><main>home</main></body></html>")
    text = get(srv, "/")[2].decode("utf-8")
    assert 'href="/" aria-current="page"' in text and 'href="/d/bugs"' in text and text.endswith("<main>home</main></body></html>")


def test_a_page_with_no_body_tag_still_gets_the_bar_first_and_keeps_every_byte(served, monkeypatch):
    srv, d, tmp = served
    import json
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp))
    f = tmp / "release.html"
    f.write_bytes(b"<p>plain fragment")
    (d / "links.json").write_text(json.dumps({"release": str(f)}), encoding="utf-8")
    body = get(srv, "/d/release")[2]
    assert body.startswith(b"<style>html{padding-top") and body.endswith(b"<p>plain fragment")


def test_the_tab_bar_is_fixed_text_nothing_from_a_file_goes_into_it():
    out = hs.nav_html("release", {"counts", "<script>alert(1)</script>"}).decode("utf-8")
    assert "<script>" not in out and "alert" not in out


def test_the_tab_bar_goes_after_the_doctype_even_when_the_body_tag_is_far_down(served, monkeypatch):
    srv, d, tmp = served
    import json
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp))
    f = tmp / "visitors.html"
    f.write_bytes(b"<!DOCTYPE html><html><head><style>" + b"x" * 200000 + b"</style></head><body><p>report</p></body></html>")
    (d / "links.json").write_text(json.dumps({"visitors": str(f)}), encoding="utf-8")
    text = get(srv, "/d/visitors")[2]
    assert text.startswith(b"<!DOCTYPE html>") and text.index(b"<body>") < text.index(b"bn-nav") < text.index(b"<p>report</p>")


def test_every_page_carries_the_same_fixed_list_of_other_places_in_new_tabs(served, monkeypatch):
    srv, d, tmp = served
    _linked(srv, d, tmp, monkeypatch, ("release",))
    for path in ("/", "/d/release"):
        text = get(srv, path)[2].decode("utf-8")
        for label, href in hs.PLACES:
            assert f'href="{href}" target="_blank" rel="noopener noreferrer">{label}' in text, (path, label)
        assert text.count('class="bn-out"') == len(hs.PLACES)


def test_the_other_places_are_fixed_https_urls_on_our_own_accounts_and_never_from_data():
    for label, href in hs.PLACES:
        assert href.startswith(("https://github.com/cassiocassio/", "https://appstoreconnect.apple.com/apps/6790750936", "https://bristlenose.app/")), label
    out = hs.nav_html("home", {"<script>x</script>"}).decode("utf-8")
    assert "<script>" not in out and out.count('role="navigation"') == 1 and "<nav" not in out and 'aria-label="Dashboards and other places"' in out


def test_the_bar_is_fixed_and_looks_the_same_on_every_page_whatever_the_page_does():
    css = hs.nav_html("home", set()).decode("utf-8")
    assert "position:fixed;top:0;left:0;right:0;height:37px" in css          # out of the page's flow: a padded body cannot move it
    assert "html{padding-top:37px!important" in css                          # the page below it starts at the same place everywhere
    assert "var(--" not in css.split("</style>")[0].replace("var(--", "", 0) or "var(--" not in css   # no dependence on a page's own variables
    assert "flex-wrap:nowrap" in css and "prefers-color-scheme:dark" in css


def test_the_current_tab_is_marked_without_changing_its_width_so_no_tab_moves(served, monkeypatch):
    srv, d, tmp = served
    _linked(srv, d, tmp, monkeypatch, ("counts", "release"))
    css = hs.nav_html("release", {"counts", "release"}).decode("utf-8")
    assert "a[aria-current=page]{border-bottom-color:" in css and "font-weight:600;border-bottom" not in css


def test_every_tab_is_there_even_when_no_dashboard_has_been_built(served):
    srv, *_ = served
    text = get(srv, "/")[2].decode("utf-8")
    for key, label in hs.TABS:
        assert f'href="/d/{key}"' in text and f">{label}</a>" in text, key


def test_a_tab_whose_dashboard_is_not_built_opens_a_page_that_says_so_with_the_bar_still_on_it(served):
    srv, *_ = served
    status, _, body = get(srv, "/d/visitors")
    text = body.decode("utf-8")
    assert status == 404 and "has not been built yet" in text and "Visitors" in text
    assert 'aria-current="page"' in text and text.count("bn-nav") >= 2           # the bar is there and marks this tab
    assert "/Users/" not in text                                                  # it names no path
