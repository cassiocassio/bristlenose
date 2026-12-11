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
    b'{"op":"unsend","card":1}', b'{"op":"state","card":1,"state":"todo"}',                    # no hash: refused, a card number alone is not enough
    b'{"op":"unsend","card":1,"h":"abc"}', b'{"op":"unsend","card":1,"h":5}',
])
def test_the_parser_refuses_everything_that_is_not_exactly_a_command(body):
    with pytest.raises(wl.Refusal) as e:
        api.parse(body)
    assert e.value.code == "bad_request"


def test_the_parser_accepts_the_three_commands():
    assert api.parse(json.dumps({"op": "send", "h": H1}).encode()) == {"op": "send", "h": H1}
    assert api.parse(json.dumps({"op": "state", "card": 3, "h": H1, "state": "doing"}).encode()) == {"op": "state", "card": 3, "h": H1, "state": "doing"}
    assert api.parse(json.dumps({"op": "unsend", "card": 999999, "h": H1}).encode()) == {"op": "unsend", "card": 999999, "h": H1}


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
    status, out, _ = post(srv, d, {"op": "state", "card": 1, "h": H1, "state": "doing"})
    assert status == 200 and out["state"] == "doing" and log.read_bytes().count(FLAG + b"w1" + "›".encode()) == 1
    assert post(srv, d, {"op": "unsend", "card": 1, "h": H1})[0] == 200 and log.read_bytes() == BODY


def test_two_identical_lines_are_refused_not_guessed(stack):
    srv, d, log, _ = stack
    status, out, _ = post(srv, d, {"op": "send", "h": H2})
    assert (status, out) == (409, {"ok": False, "code": "ambiguous"}) and log.read_bytes() == BODY


def test_an_unknown_hash_or_card_is_refused(stack):
    srv, d, log, _ = stack
    assert post(srv, d, {"op": "send", "h": "0" * 64})[1]["code"] == "no_such_item"
    assert post(srv, d, {"op": "state", "card": 7, "h": H1, "state": "done"})[1]["code"] == "no_such_card"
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
    assert status == 200 and json.loads(body) == {"ok": True, "board": [{"card": 1, "state": "todo", "size": None, "h": H1}]}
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


@pytest.mark.parametrize("q,want", [
    ("", 400), ("?h=", 400), ("?h=abc", 400), ("?h=" + "A" * 64, 400), ("?x=" + "a" * 64, 400),
    ("?h=" + "a" * 64 + "&h=" + "a" * 64, 400), ("?h=" + "0" * 64, 404)])
def test_the_text_route_refuses_anything_but_one_known_hash(stack, q, want):
    srv, d, *_ = stack
    status, out = get_json(srv, d, "/api/wave/text" + q)
    assert status == want and out["ok"] is False and "first" not in json.dumps(out)


def test_the_text_route_needs_the_key_and_refuses_two_identical_lines(stack):
    srv, d, *_ = stack
    assert get_json(srv, d, f"/api/wave/text?h={H1}", key=False)[0] == 403
    assert get_json(srv, d, f"/api/wave/text?h={H2}")[0] == 409


# ---- what the Fable review found (30 Nov 2026)

def test_a_stale_page_cannot_change_the_item_that_took_over_its_card_number(stack):
    """Card numbers are reused: X is card 1, X is taken out, Y becomes card 1. A tab that still thinks card 1 is X must be refused."""
    srv, d, log, _ = stack
    log.write_bytes(b"## 2. Broken\n\n### Must\n\n- **Xa** one\n- **Yb** two\n")
    hx, hy = api.item_hash(b"- **Xa** one"), api.item_hash(b"- **Yb** two")
    assert post(srv, d, {"op": "send", "h": hx})[1]["card"] == 1
    assert post(srv, d, {"op": "unsend", "card": 1, "h": hx})[0] == 200
    assert post(srv, d, {"op": "send", "h": hy})[1]["card"] == 1                  # the number is reused
    before = log.read_bytes()
    for req in ({"op": "unsend", "card": 1, "h": hx}, {"op": "state", "card": 1, "h": hx, "state": "done"}):
        status, out, _ = post(srv, d, req)
        assert (status, out["code"]) == (409, "marker_moved") and log.read_bytes() == before


def test_the_size_cap_is_what_stops_a_padded_command(stack):
    srv, d, log, _ = stack
    cmd = json.dumps({"op": "send", "h": H1}).encode()
    padded = cmd + b" " * (4097 - len(cmd))                        # valid JSON, true Content-Length, one byte over the cap
    status, out, _ = post(srv, d, padded)
    assert status == 400 and log.read_bytes() == BODY
    assert post(srv, d, cmd + b" " * (4096 - len(cmd)))[0] == 200      # exactly at the cap is fine


@pytest.mark.parametrize("origin,ok", [
    ("http://localhost:%P%", True), ("http://127.0.0.1:%P%", True), ("http://localhost:%P%.evil.example", False),
    ("http://127.0.0.1:%P%x", False), ("https://localhost:%P%", False), ("http://localhost:%P%/", False), (None, False), ("", False)])
def test_origin_ok_names_this_server_exactly(origin, ok):
    port = 8686
    assert hs.origin_ok(origin.replace("%P%", str(port)) if origin else origin, port) is ok


def test_a_group_writable_folder_turns_the_wave_off_and_mints_no_key(tmp_path):
    d = tmp_path / "home"
    d.mkdir()
    d.chmod(0o770)
    log = tmp_path / "100days.md"
    log.write_bytes(BODY)
    srv = hs.make_server(0, d, backlog=log, backup_dir=tmp_path / "bk")
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        status, *_ = raw(srv, f"POST /api/wave HTTP/1.1\r\nHost: localhost:{srv.server_port}\r\nContent-Length: 2\r\n\r\n{{}}".encode())
        assert status == 503 and not (d / "wave.key").exists()
    finally:
        srv.shutdown()
        srv.server_close()


def test_a_symlinked_key_file_is_replaced_not_trusted(tmp_path):
    d = tmp_path / "h"
    d.mkdir(mode=0o700)
    elsewhere = tmp_path / "other.key"
    elsewhere.write_text("a" * 64, encoding="ascii")
    elsewhere.chmod(0o600)
    (d / "wave.key").symlink_to(elsewhere)
    k = api.ensure_key(d)
    assert k != "a" * 64 and not (d / "wave.key").is_symlink() and elsewhere.read_text(encoding="ascii") == "a" * 64


@pytest.mark.parametrize("name", ["backlog-table.template.html", "wave-board.template.html"])
def test_the_real_templates_and_the_real_policy_agree(name):
    """Every other policy test uses a toy template. If a real page's script and the trusted set part, the page is dead."""
    template = (ROOT / "scripts" / name).read_bytes()
    page = template.replace(b"/*DATA*/", b'{"items":[],"today":"2026-01-01"}')
    mine = set(hs.script_hashes(page))
    assert mine and mine <= hs.trusted_hashes()
    assert b'name="bn-wave"' in hs.with_wave_key(page, "k" * 64)
    assert "script-src 'sha256-" in hs.write_csp(page, hs.trusted_hashes())


def test_both_pages_that_may_write_are_write_pages_and_no_other_is():
    assert hs.WRITE_KEYS == ("bugs", "wave")


def test_the_text_of_an_item_stops_where_its_own_lines_stop(stack):
    srv, d, log, _ = stack
    log.write_bytes(b"## 2. Broken\n\n### Must\n\n- **One** first\n  under it\n\nA loose paragraph that is not the item\n- **Two** next\n")
    status, out = get_json(srv, d, f"/api/wave/text?h={api.item_hash(b'- **One** first')}")
    assert status == 200 and out["text"] == "- **One** first\n  under it" and out["truncated"] is False


def test_a_very_long_item_says_it_was_cut(stack):
    srv, d, log, _ = stack
    log.write_bytes(b"- **Big** first\n" + b"  " + b"x" * 30000 + b"\n")
    status, out = get_json(srv, d, f"/api/wave/text?h={api.item_hash(b'- **Big** first')}")
    assert status == 200 and out["truncated"] is True and len(out["text"]) <= api.MAX_TEXT


# ---- the review's finds (30 Nov 2026)

def get(srv, path, extra=""):
    return raw(srv, f"GET {path} HTTP/1.1\r\nHost: localhost:{srv.server_port}\r\n{extra}\r\n".encode())


def test_a_page_that_only_a_script_could_ask_for_is_not_given_the_key(stack):
    """A sibling dashboard's script can fetch() a key page and read the key out of the markup; a person's own page load
    says it is a document. Anything else (fetch, iframe, script) gets nothing."""
    srv, d, *_ = stack
    for dest in ("empty", "iframe", "script", "object"):
        status, hdr, body = get(srv, "/d/bugs", f"Sec-Fetch-Dest: {dest}\r\n")
        assert status == 403 and key_of(d).encode() not in body, dest
    for extra in ("Sec-Fetch-Dest: document\r\n", ""):                       # a real page load, or a client that sends none (curl)
        status, hdr, body = get(srv, "/d/bugs", extra)
        assert status == 200 and key_of(d).encode() in body


def test_a_page_that_can_open_a_key_page_in_a_window_does_not_share_its_group_with_it(stack):
    """window.open from another page of this origin keeps a handle on the opened page unless the two disagree on opener policy."""
    srv, d, *_ = stack
    assert get(srv, "/d/bugs")[1]["cross-origin-opener-policy"] == "same-origin"
    assert get(srv, "/d/release")[1]["cross-origin-opener-policy"] == "unsafe-none"
    assert get(srv, "/d/visitors")[1]["cross-origin-opener-policy"] == "unsafe-none"


def test_the_wave_page_gets_the_key_like_the_table_does(stack, monkeypatch):
    srv, d, *_ = stack
    monkeypatch.setattr(hs, "WAVE_TEMPLATE", d / "tmpl.html")
    (d / "links.json").write_text(json.dumps({"bugs": str(d / "t.html"), "wave": str(d / "t.html")}), encoding="utf-8")
    status, hdr, body = get(srv, "/d/wave")
    assert status == 200 and key_of(d).encode() in body and "connect-src 'self'" in hdr["content-security-policy"]
    assert hdr["cross-origin-opener-policy"] == "same-origin"


def test_a_page_built_from_another_copy_of_the_template_says_so_and_gets_no_key_then_works_once_they_agree(stack):
    """The template edited after the server started, or the server and the build run from different checkouts, used to
    leave a blank page with script-src 'none'. Now the page says why, and trust is re-read on every request."""
    srv, d, *_ = stack
    (d / "tmpl.html").write_bytes(b"<html><head></head><body><script>var a=2</script></body></html>")    # the template moved on
    status, hdr, body = get(srv, "/d/bugs")
    assert status == 200 and key_of(d).encode() not in body and b"older copy of the page" in body
    assert "script-src 'none'" in hdr["content-security-policy"]
    (d / "tmpl.html").write_bytes(b"<html><head></head><body><script>var a=1</script></body></html>")    # back in step: no restart needed
    status, hdr, body = get(srv, "/d/bugs")
    assert key_of(d).encode() in body and b"older copy of the page" not in body


def test_a_link_that_points_at_some_other_file_gets_no_key(stack):
    """links.json names the file behind each tab; the key goes only into a page whose scripts are ours."""
    srv, d, *_ = stack
    (d / "other.html").write_bytes(b"<html><head></head><body><script>steal()</script></body></html>")
    (d / "links.json").write_text(json.dumps({"bugs": str(d / "other.html")}), encoding="utf-8")
    status, hdr, body = get(srv, "/d/bugs")
    assert key_of(d).encode() not in body and "script-src 'none'" in hdr["content-security-policy"]


def test_a_template_that_cannot_be_read_is_said_on_stderr_not_silently_untrusted(tmp_path, capsys):
    got = hs.trusted_hashes((tmp_path / "missing.html",))
    assert got == frozenset() and "cannot read the page template missing.html" in capsys.readouterr().err


def test_an_absurd_content_length_is_a_400_not_a_traceback(stack, capfd):
    srv, d, *_ = stack
    status, out, _ = post(srv, d, {"op": "unsend", "card": 1}, length="9" * 5000)
    assert status == 400 and out["code"] == "bad_request"
    assert "Traceback" not in capfd.readouterr().err
