"""POST /api/wave: the one write route on the home server. The pure parser first, then real requests over a socket,
including the hostile ones. Everything works on a copy under tmp_path; the real backlog is never named."""

from __future__ import annotations

import importlib.util
import json
import re
import socket
import sys
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import wave_api as api  # noqa: E402
import wave_lib as wl  # noqa: E402

spec = importlib.util.spec_from_file_location("home_serve_wave", ROOT / "scripts" / "home-serve.py")
hs = importlib.util.module_from_spec(spec)
sys.modules["home_serve_wave"] = hs
spec.loader.exec_module(hs)

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="the wave tools are POSIX: the owner's Mac")
FLAG = b"\xe2\x9a\x91"
BODY = b"# T\n\n## 2. Broken\n\n### Must\n\n- **One** \xe2\x80\x94 first\n- **Two** \xe2\x80\x94 second\n- **Two** \xe2\x80\x94 second\n"
H1 = api.item_hash(b"- **One** \xe2\x80\x94 first")
H2 = api.item_hash(b"- **Two** \xe2\x80\x94 second")


# ---- the parser

@pytest.mark.parametrize("body", [
    b"", b"null", b"[]", b"1", b'"x"', b"{", b"{}", b'{"op":"send"}', b'{"op":"nope"}',
    b'{"op":"send","h":"abc"}', b'{"op":"send","h":"' + b"A" * 64 + b'"}',                     # upper-case hex
    b'{"op":"send","h":"' + b"a" * 64 + b'","x":1}',                                          # an extra key
    b'{"op":"state","card":1,"state":"nope"}', b'{"op":"state","card":true,"state":"todo"}',
    b'{"op":"state","card":-1,"state":"todo"}', b'{"op":"state","card":0,"state":"todo"}',
    b'{"op":"state","card":1.0,"state":"todo"}', b'{"op":"state","card":"1","state":"todo"}',
    b'{"op":"state","card":1000000,"state":"todo"}', b'{"op":"state","card":NaN,"state":"todo"}',
    b'{"op":"state","card":Infinity,"state":"todo"}', b'{"op":"unsend","card":1,"card":2}',  # a repeated key
    b'{"op":"unsend","card":1} {"op":"unsend","card":2}', b'{"op":"unsend","card":1}x',
    b'\xff\xfe{"op":"unsend","card":1}', b'{"op":"unsend","card":' + b"9" * 5000 + b"}",
    b"[" * 5000, b'{"op":"unsend","card":1,"state":"todo"}',
])
def test_the_parser_refuses_everything_that_is_not_exactly_a_command(body):
    with pytest.raises(wl.Refusal) as e:
        api.parse(body)
    assert e.value.code == "bad_request"


def test_the_parser_accepts_the_three_commands():
    assert api.parse(json.dumps({"op": "send", "h": H1}).encode()) == {"op": "send", "h": H1}
    assert api.parse(b'{"op":"state","card":3,"state":"doing"}') == {"op": "state", "card": 3, "state": "doing"}
    assert api.parse(b'{"op":"unsend","card":999999}') == {"op": "unsend", "card": 999999}


# ---- over the socket

@pytest.fixture
def stack(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))           # a dashboard file must sit under the home folder
    d = tmp_path / "home"
    d.mkdir(mode=0o700)
    (d / "home.html").write_bytes(b"<!doctype html><title>x</title><p>hi")
    (d / "t.html").write_bytes(b"<!doctype html><html><head><title>t</title></head><body><script>var a=1</script>"
                               b'<script type="application/json" id="data">{"x":1}</script></body></html>')
    (d / "visitors.html").write_bytes(b"<!doctype html><html><head></head><body><script>var v=1</script></body></html>")
    (d / "tmpl.html").write_bytes(b"<html><head></head><body><script>var a=1</script></body></html>")      # the trusted script
    monkeypatch.setattr(hs, "TABLE_TEMPLATE", d / "tmpl.html")
    (d / "links.json").write_text(json.dumps({"bugs": str(d / "t.html"), "release": str(d / "t.html"),
                                              "visitors": str(d / "visitors.html")}), encoding="utf-8")
    log = tmp_path / "100days.md"
    log.write_bytes(BODY)
    srv = hs.make_server(0, d, backlog=log, backup_dir=tmp_path / "backups")
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    yield srv, d, log, tmp_path
    srv.shutdown()
    srv.server_close()


def raw(srv, data: bytes) -> tuple[int, dict, bytes]:
    with socket.create_connection(("127.0.0.1", srv.server_port), timeout=5) as s:
        s.sendall(data)
        s.shutdown(socket.SHUT_WR)                    # a client that has said all it will say
        out = b""
        while chunk := s.recv(65536):
            out += chunk
    head, _, body = out.partition(b"\r\n\r\n")
    lines = head.decode("latin-1").split("\r\n")
    return int(lines[0].split()[1]), {k.lower(): v for k, v in (ln.split(": ", 1) for ln in lines[1:])}, body


def key_of(d: Path) -> str:
    return (d / "wave.key").read_text(encoding="ascii")


def post(srv, d, payload, *, host=True, origin="ok", secret="ok", ctype="application/json", length=None, extra=b"", path="/api/wave"):
    body = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
    port = srv.server_port
    h = f"POST {path} HTTP/1.1\r\n"
    if host:
        h += f"Host: localhost:{port}\r\n"
    if origin == "ok":
        h += f"Origin: http://localhost:{port}\r\n"
    elif origin:
        h += f"Origin: {origin}\r\n"
    if secret == "ok":
        h += f"X-Bn-Wave: {key_of(d)}\r\n"
    elif secret:
        h += f"X-Bn-Wave: {secret}\r\n"
    if ctype:
        h += f"Content-Type: {ctype}\r\n"
    h += f"Content-Length: {len(body) if length is None else length}\r\n"
    status, hdr, out = raw(srv, h.encode() + extra + b"\r\n" + body)
    return status, (json.loads(out) if out.startswith(b"{") else out), hdr


def test_a_send_writes_one_marker_and_a_backup_and_nothing_else(stack):
    srv, d, log, tmp = stack
    status, out, _ = post(srv, d, {"op": "send", "h": H1})
    assert status == 200 and out == {"ok": True, "changed": True, "card": 1, "state": "todo"}
    assert log.read_bytes() == BODY.replace(b"first\n", b"first " + FLAG + b"w1\n")
    assert [p.read_bytes() for p in (tmp / "backups").iterdir()] == [BODY]
    status, out, _ = post(srv, d, {"op": "state", "card": 1, "state": "doing"})
    assert status == 200 and out["state"] == "doing" and log.read_bytes().count(FLAG + b"w1" + "›".encode()) == 1
    assert post(srv, d, {"op": "unsend", "card": 1})[0] == 200 and log.read_bytes() == BODY


def test_two_identical_lines_are_refused_not_guessed(stack):
    srv, d, log, _ = stack
    status, out, _ = post(srv, d, {"op": "send", "h": H2})
    assert (status, out) == (409, {"ok": False, "code": "ambiguous"}) and log.read_bytes() == BODY


def test_an_unknown_hash_or_card_is_refused(stack):
    srv, d, log, _ = stack
    assert post(srv, d, {"op": "send", "h": "0" * 64})[1]["code"] == "no_such_item"
    assert post(srv, d, {"op": "state", "card": 7, "state": "done"})[1]["code"] == "no_such_card"
    assert log.read_bytes() == BODY


@pytest.mark.parametrize("kw", [
    {"origin": None}, {"origin": "null"}, {"origin": "https://evil.example"}, {"origin": "http://localhost"},
    {"origin": "http://localhost:1"}, {"origin": "http://localhost.evil.example:%PORT%"}, {"secret": None},
    {"secret": "0" * 64}, {"secret": "x"}, {"secret": "A" * 64},
])
def test_wrong_origin_or_secret_changes_nothing(stack, kw):
    srv, d, log, tmp = stack
    kw = {k: (v.replace("%PORT%", str(srv.server_port)) if isinstance(v, str) else v) for k, v in kw.items()}
    status, out, _ = post(srv, d, {"op": "send", "h": H1}, **kw)
    assert status == 403 and out == {"ok": False, "code": "forbidden"}
    assert log.read_bytes() == BODY and not (tmp / "backups").exists()


def test_wrong_host_is_refused_before_anything(stack):
    srv, d, log, _ = stack
    status, *_ = post(srv, d, {"op": "send", "h": H1}, host=False)
    assert status == 421 and log.read_bytes() == BODY


@pytest.mark.parametrize("kw", [
    {"ctype": "text/plain"}, {"ctype": "application/json; charset=utf-8"}, {"ctype": "application/x-www-form-urlencoded"},
    {"ctype": None}, {"length": 0}, {"length": 99999}, {"length": "abc"}, {"length": "-1"}, {"length": "1e3"},
    {"extra": b"Transfer-Encoding: chunked\r\n"},
])
def test_wrong_framing_is_refused(stack, kw):
    srv, d, log, _ = stack
    status, out, _ = post(srv, d, {"op": "send", "h": H1}, **kw)
    assert status == 400 and out == {"ok": False, "code": "bad_request"} and log.read_bytes() == BODY


def test_a_body_shorter_than_its_length_is_refused(stack):
    srv, d, log, _ = stack
    body = json.dumps({"op": "send", "h": H1}).encode()
    status, *_ = post(srv, d, body, length=len(body) + 10)
    assert status == 400 and log.read_bytes() == BODY


def test_other_paths_and_methods_stay_refused(stack):
    srv, d, log, _ = stack
    assert post(srv, d, {"op": "send", "h": H1}, path="/api/other")[0] == 405
    assert post(srv, d, {"op": "send", "h": H1}, path="/")[0] == 405
    for m in ("PUT", "DELETE", "PATCH", "OPTIONS"):
        status, *_ = raw(srv, f"{m} /api/wave HTTP/1.1\r\nHost: localhost:{srv.server_port}\r\n\r\n".encode())
        assert status == 405
    assert log.read_bytes() == BODY


def test_the_wave_is_off_unless_a_file_is_named(tmp_path):
    d = tmp_path / "home"
    d.mkdir(mode=0o700)
    srv = hs.make_server(0, d)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        status, hdr, body = raw(srv, f"POST /api/wave HTTP/1.1\r\nHost: localhost:{srv.server_port}\r\nContent-Length: 2\r\n\r\n{{}}".encode())
        assert status == 503 and b"wave_off" in body and not (d / "wave.key").exists()
        assert raw(srv, f"GET /api/wave HTTP/1.1\r\nHost: localhost:{srv.server_port}\r\n\r\n".encode())[0] == 503
    finally:
        srv.shutdown()
        srv.server_close()


def test_the_key_file_is_private_and_stable_and_a_bad_one_is_replaced(tmp_path):
    d = tmp_path / "h"
    d.mkdir(mode=0o700)
    k = api.ensure_key(d)
    assert re.fullmatch(r"[0-9a-f]{64}", k) and (d / "wave.key").stat().st_mode & 0o777 == 0o600
    assert api.ensure_key(d) == k
    (d / "wave.key").write_text("short", encoding="ascii")
    assert api.ensure_key(d) != "short"
    (d / "wave.key").chmod(0o644)
    assert api.ensure_key(d) != k and (d / "wave.key").stat().st_mode & 0o077 == 0


def test_a_symlinked_backlog_is_refused(stack, tmp_path):
    srv, d, log, tmp = stack
    real = tmp_path / "real.md"
    real.write_bytes(BODY)
    log.unlink()
    log.symlink_to(real)
    status, out, _ = post(srv, d, {"op": "send", "h": H1})
    assert status == 409 and out["code"] == "symlink" and real.read_bytes() == BODY


def test_the_page_gets_its_key_and_a_policy_naming_only_its_own_scripts(stack):
    srv, d, *_ = stack
    status, hdr, body = raw(srv, f"GET /d/bugs HTTP/1.1\r\nHost: localhost:{srv.server_port}\r\n\r\n".encode())
    assert status == 200 and f'<meta name="bn-wave" content="{key_of(d)}">'.encode() in body
    csp = hdr["content-security-policy"]
    assert "connect-src 'self'" in csp and "script-src 'sha256-" in csp and csp.count("sha256-") == 1   # the data block is not a script
    script = re.search(r"script-src ([^;]*)", csp).group(1)
    assert "unsafe" not in script and "unsafe-eval" not in csp
    # another dashboard gets no key and may connect nowhere
    status, hdr, body = raw(srv, f"GET /d/release HTTP/1.1\r\nHost: localhost:{srv.server_port}\r\n\r\n".encode())
    assert b"bn-wave" not in body and "connect-src 'none'" in hdr["content-security-policy"]


def test_the_get_board_lists_marked_items_without_any_text(stack):
    srv, d, log, _ = stack
    post(srv, d, {"op": "send", "h": H1})
    status, _, body = raw(srv, f"GET /api/wave HTTP/1.1\r\nHost: localhost:{srv.server_port}\r\n\r\n".encode())
    assert status == 403 and json.loads(body)["code"] == "forbidden"                       # no key, no board
    status, _, body = raw(srv, f"GET /api/wave HTTP/1.1\r\nHost: localhost:{srv.server_port}\r\nX-Bn-Wave: {key_of(d)}\r\n\r\n".encode())
    assert status == 200 and json.loads(body) == {"ok": True, "board": [{"card": 1, "state": "todo", "h": H1}]}
    assert b"first" not in body


def test_an_internal_failure_answers_a_fixed_code_and_nothing_from_the_file(stack, monkeypatch):
    srv, d, log, _ = stack
    monkeypatch.setattr(api.wave_io, "safe_write", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("secret text from the file")))
    status, out, _ = post(srv, d, {"op": "send", "h": H1})
    assert (status, out) == (500, {"ok": False, "code": "internal"})


def test_a_script_a_stranger_got_into_the_page_is_not_allowed_to_run(stack):
    """The policy is built from the trusted template, not from the page as served: an extra script has no hash in it."""
    srv, d, *_ = stack
    page = (d / "t.html").read_bytes().replace(b"<body>", b"<body><td>x<script>evil()</script></td>")
    (d / "t.html").write_bytes(page)
    _, hdr, body = raw(srv, f"GET /d/bugs HTTP/1.1\r\nHost: localhost:{srv.server_port}\r\n\r\n".encode())
    assert b"evil()" in body                                           # it is in the page ...
    csp = hdr["content-security-policy"]
    assert csp.count("sha256-") == 1 and "default-src 'none'" in csp   # ... but only the template's script has a hash
    bad = "'sha256-" + __import__("base64").b64encode(__import__("hashlib").sha256(b"evil()").digest()).decode() + "'"
    assert bad not in csp


def test_a_page_with_no_trusted_script_gets_script_src_none(stack):
    srv, d, *_ = stack
    (d / "t.html").write_bytes(b"<html><head></head><body><script>evil()</script></body></html>")
    _, hdr, _ = raw(srv, f"GET /d/bugs HTTP/1.1\r\nHost: localhost:{srv.server_port}\r\n\r\n".encode())
    assert "script-src 'none'" in hdr["content-security-policy"]


def test_the_page_built_from_strangers_text_is_sandboxed_into_its_own_origin_and_gets_no_key(stack):
    srv, d, *_ = stack
    _, hdr, body = raw(srv, f"GET /d/visitors HTTP/1.1\r\nHost: localhost:{srv.server_port}\r\n\r\n".encode())
    assert "sandbox allow-scripts" in hdr["content-security-policy"] and "allow-same-origin" not in hdr["content-security-policy"]
    assert b"bn-wave" not in body


@pytest.mark.parametrize("page,expect_key", [
    (b"<html><head></head><body></body></html>", True),
    (b"<html><header>x</header><head><title>t</title></head><body></body></html>", True),
    (b"<html><body><head></head></body></html>", False),           # a head after the body is not the head
    (b"<body>no head at all</body>", False),
])
def test_the_key_goes_only_into_a_real_head(page, expect_key):
    out = hs.with_wave_key(page, "k" * 64)
    assert (b'name="bn-wave"' in out) is expect_key
    if expect_key and b"<header>" in page:
        assert out.index(b"bn-wave") > out.index(b"</header>")


def test_a_slow_client_does_not_stop_the_next_request(stack):
    srv, d, *_ = stack
    with socket.create_connection(("127.0.0.1", srv.server_port), timeout=5) as slow:
        slow.sendall(b"GET / HTTP/1.1\r\nHo")                         # never finishes its headers
        assert raw(srv, f"GET / HTTP/1.1\r\nHost: localhost:{srv.server_port}\r\n\r\n".encode())[0] == 200


def get_json(srv, d, path, key=True):
    h = f"GET {path} HTTP/1.1\r\nHost: localhost:{srv.server_port}\r\n" + (f"X-Bn-Wave: {key_of(d)}\r\n" if key else "") + "\r\n"
    status, _, body = raw(srv, h.encode())
    return status, json.loads(body)


def test_the_whole_item_can_be_read_by_hash_with_its_lines_and_no_marker(stack):
    srv, d, log, _ = stack
    log.write_bytes(BODY.replace(b"first\n", b"first\n  more under it\n  and more\n"))
    post(srv, d, {"op": "send", "h": H1})
    status, out = get_json(srv, d, f"/api/wave/text?h={H1}")
    assert status == 200 and out["text"] == "- **One** — first\n  more under it\n  and more" and "⚑" not in out["text"]


@pytest.mark.parametrize("q", ["", "?h=", "?h=abc", "?h=" + "A" * 64, "?x=" + "a" * 64, "?h=" + "a" * 64 + "&h=" + "a" * 64, "?h=" + "0" * 64])
def test_the_text_route_refuses_anything_but_one_known_hash(stack, q):
    srv, d, *_ = stack
    status, out = get_json(srv, d, "/api/wave/text" + q)
    assert status in (400, 404) and out["ok"] is False and "first" not in json.dumps(out)


def test_the_text_route_needs_the_key_and_refuses_two_identical_lines(stack):
    srv, d, *_ = stack
    assert get_json(srv, d, f"/api/wave/text?h={H1}", key=False)[0] == 403
    assert get_json(srv, d, f"/api/wave/text?h={H2}")[0] == 409
