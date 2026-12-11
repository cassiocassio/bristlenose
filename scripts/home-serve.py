#!/usr/bin/env python3
"""Serve the home page to this Mac only, so Safari can use it as a homepage.

    python3 scripts/home-serve.py            # http://localhost:8686/

What it is: one file server that hands out the dashboards home.py writes into ~/bristlenose-home, and nothing
else. It never runs a job. It has exactly one write route, POST /api/wave, which can add, move or remove the wave
marker on a line of the backlog and do nothing else; it exists only when BN_WAVE_FILE names the file, and is otherwise
refused (503). It needs this server's own Origin, a per-install secret header, a small exact JSON body, and goes through
scripts/wave_io.py, which backs up and refuses rather than overwrite. Every other method and path stays refused.
The secret is a CSRF token, not a password: the page that holds it is served to any local client that sets a Host header,
so another program on this Mac can read it and write the same markers. What it stops is a web page on the internet.

Why it is safe to leave running (each rule has a test in tests/test_home_serve.py):
- It binds 127.0.0.1 only, never 0.0.0.0 and never ::, so nothing off this Mac can connect.
- It answers only requests whose Host header is localhost or 127.0.0.1 on its own port, so a web
  page on the internet cannot reach it through DNS rebinding (the browser sends the attacker's
  name as Host).
- GET and HEAD only; any other method is refused. The only paths are /, /home.html and /d/<key> for the
  five fixed dashboard keys; there is no directory listing, and no part of the request is ever joined to a
  path (a key names a file in links.json, which home.py writes), so there is no traversal to attempt.
- The file is read fresh on every request, so a new home.py run shows on the next reload. It is
  refused if it is a symlink or not a regular file.
- Responses carry no-store, nosniff, no-referrer, frame-ancestors none and same-origin resource
  headers. The page's own Content-Security-Policy (a meta tag naming its two scripts) still applies.
- It answers "no home page yet" rather than serving from a folder that is group- or world-writable.

Not here by design: auth (the Host check and loopback bind are the boundary; any program running as
you can already read the file), TLS (nothing leaves this Mac), logging of requests.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import stat
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import wave_api  # noqa: E402

PORT = 8686
HOST = "127.0.0.1"
PAGE_DIR = Path.home() / "bristlenose-home"
PAGE_NAME = "home.html"
PATHS = ("/", "/home.html")
KEYS = ("counts", "release", "bugs", "wave", "launch", "visitors", "days")      # the dashboards the page links to: /d/<key>; same list as LOCAL_KEYS in home_lib.py
LINKS_NAME = "links.json"                           # written by home.py: key -> absolute .html path
MAX_BYTES = 8 * 1024 * 1024

HEADERS = {
    "Content-Type": "text/html; charset=utf-8",
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
    "Content-Security-Policy": "frame-ancestors 'none'",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Cross-Origin-Opener-Policy": "same-origin",
}

# Another dashboard is a different page with its own scripts. It may run, but it may not send anything
# anywhere, be framed, or post a form: a report built from the host's logs is partly strangers' text.
DASHBOARD_CSP = "connect-src 'none'; form-action 'none'; frame-ancestors 'none'; base-uri 'none'"
# The table and board pages may send wave commands back to this server, and nothing else: it may call only its own origin, and only
# the scripts that are in this repo's own template (hashed from the template file, never from the page as served) may run,
# so text from a stranger that reaches the page is not script and cannot use the key the page holds.
WRITE_KEYS = ("bugs", "wave")
TABLE_TEMPLATE = Path(__file__).resolve().parent / "backlog-table.template.html"
WAVE_TEMPLATE = Path(__file__).resolve().parent / "wave-board.template.html"
# The dashboard built from strangers' text (the host's logs) gets an opaque origin: whatever runs there cannot open a
# write page and read the key out of it, because the two no longer share an origin.
SANDBOXED = ("visitors",)
SANDBOX_CSP = DASHBOARD_CSP + "; sandbox allow-scripts allow-popups allow-popups-to-escape-sandbox"
WAVE_PATH = "/api/wave"
MAX_BODY = 4096
JSON_HEADERS = {"Content-Type": "application/json; charset=utf-8"}
_SCRIPT = re.compile(rb"<script\b([^>]*)>(.*?)</script\s*>", re.I | re.S)

NOT_BUILT = (b"<!doctype html><html><head><meta charset=utf-8><title>Not built yet</title></head><body>"
             b"<p style=\"font:14px/1.5 -apple-system,system-ui,sans-serif;margin:2em auto;max-width:36em;padding:0 16px\">"
             b"The <b>__NAME__</b> dashboard has not been built yet. It is made by <code>scripts/home.py</code>"
             b" (the hourly refresh runs it), from the data that dashboard reads.</p></body></html>")

WAITING = (
    "<!doctype html><meta charset=utf-8><title>Bristlenose home</title>"
    "<p style=\"font:16px system-ui;margin:3em auto;max-width:34em\">No home page yet. "
    "Run <code>scripts/home.py</code> once, then reload.</p>"
)


def script_hashes(body: bytes) -> list[str]:
    """CSP hash sources of the page's inline scripts that would run (a src script or a JSON data block does not count)."""
    out = []
    for attrs, text in _SCRIPT.findall(body):
        if re.search(rb"\bsrc\s*=", attrs) or re.search(rb"type\s*=\s*[\"']?application/json", attrs, re.I):
            continue
        out.append("'sha256-" + base64.b64encode(hashlib.sha256(text).digest()).decode("ascii") + "'")
    return out


def trusted_hashes(templates: tuple[Path, ...] | None = None) -> frozenset[str]:
    """The scripts we wrote: hashed from the templates in this repo, not from anything a build put in the page."""
    out: set[str] = set()
    for t in templates or (TABLE_TEMPLATE, WAVE_TEMPLATE):
        try:
            out |= set(script_hashes(t.read_bytes()))
        except OSError as e:
            print(f"home-serve: cannot read the page template {t.name} ({type(e).__name__}); its page will not be trusted", file=sys.stderr)
    return frozenset(out)


def write_csp(body: bytes, trusted: frozenset[str]) -> str:
    """A write page's policy: its own origin for connect, and only the scripts that are in the trusted set. A script in
    the page that is not (one a stranger got in) simply does not run."""
    ok = [h for h in script_hashes(body) if h in trusted]
    src = " ".join(dict.fromkeys(ok)) or "'none'"
    return (f"default-src 'none'; style-src 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; script-src {src}; "
            "object-src 'none'; form-action 'none'; frame-ancestors 'none'; base-uri 'none'")


def with_wave_key(body: bytes, key: str) -> bytes:
    """The secret goes into the page at the moment it is served, in a meta tag (data, not script), never into a file."""
    m = re.search(rb"<head(?=[\s>])[^>]*>", body, re.I)
    b = re.search(rb"<body\b", body, re.I)
    if m and b and b.start() < m.start():
        m = None                                      # a head after the body is not the head: no key
    tag = f'<meta name="bn-wave" content="{key}">'.encode("ascii")
    return body[:m.end()] + tag + body[m.end():] if m else body


STALE_NOTE = (b'<p style="font:14px/1.5 -apple-system,system-ui,sans-serif;margin:16px;padding:8px 12px;'
              b'border:1px solid #8e6a00;background:#fff;color:#161616">This page was built from an older copy of the page '
              b'template than this server has, so its buttons are switched off. Run <code>scripts/home.py</code> to rebuild it, '
              b'then reload.</p>')


def with_stale_note(body: bytes) -> bytes:
    """Plain text straight after <body>, so a page whose script is not trusted says why instead of showing nothing."""
    m = re.search(rb"<body[^>]*>", body, re.I)
    return body[:m.end()] + STALE_NOTE + body[m.end():] if m else STALE_NOTE + body


def origin_ok(origin: str | None, port: int) -> bool:
    """A browser always sends Origin on a cross-site POST. It must be present and be this server's own, port included."""
    return bool(origin) and origin in (f"http://localhost:{port}", f"http://127.0.0.1:{port}")


def host_ok(host_header: str | None, port: int) -> bool:
    """Only this machine's own names, on this server's port. A missing Host is refused."""
    if not host_header:
        return False
    return host_header.strip().lower() in (f"localhost:{port}", f"127.0.0.1:{port}")


def read_page(page_dir: Path = PAGE_DIR) -> bytes | None:
    """The page bytes, or None when there is nothing safe to serve."""
    target = page_dir / PAGE_NAME
    try:
        st = os.lstat(str(target))                  # lstat: a symlink is refused, not followed
    except OSError:
        return None
    if not stat.S_ISREG(st.st_mode) or st.st_size > MAX_BYTES:
        return None
    try:
        with open(str(target), "rb") as fh:
            return fh.read(MAX_BYTES + 1)
    except OSError:
        return None


def read_linked(key: str, page_dir: Path = PAGE_DIR) -> bytes | None:
    """The dashboard file home.py registered under this fixed key, or None. The request never names a
    path: it names one of KEYS, and the path comes from links.json in the private folder. Refused if
    it is not a regular .html file (a symlink is refused), is outside the home folder, or is too big."""
    if key not in KEYS:
        return None
    try:
        with open(str(page_dir / LINKS_NAME), "rb") as fh:
            table = json.loads(fh.read(65536))
        raw = table[key]
        target = Path(raw)
        if not isinstance(raw, str) or not target.is_absolute() or target.suffix != ".html":
            return None
        if Path.home() not in target.parents:
            return None
        st = os.lstat(str(target))
        if not stat.S_ISREG(st.st_mode) or st.st_size > MAX_BYTES:
            return None
        with open(str(target), "rb") as fh:
            return fh.read(MAX_BYTES + 1)
    except (OSError, ValueError, KeyError, TypeError):
        return None


TABS = (("counts", "Installs"), ("visitors", "Visitors"), ("release", "Release"), ("bugs", "Bugs"), ("wave", "Wave"), ("launch", "Launch"), ("days", "100 days"))


# Other places the owner works from: fixed here, never taken from a file or a request. They open in a new tab.
PLACES = (("GitHub", "https://github.com/cassiocassio/bristlenose"),
          ("CI runs", "https://github.com/cassiocassio/bristlenose/actions"),
          ("App Store Connect", "https://appstoreconnect.apple.com/apps/6790750936"),
          ("Website", "https://bristlenose.app/"))


def nav_html(current: str, available: set[str] | None = None) -> bytes:
    """One strip across the top of every dashboard this server hands out: this Mac's dashboards on the left
    (Home always, the rest when they exist), other places on the right. It is added here, not in each dashboard,
    because the dashboards are made by different scripts. Fixed strings only: nothing from a file or a request goes
    into it. Colours come from the page's own theme variables when it has them, and fall back to neutral greys."""
    items = [("home", "Home", "/")] + [(k, label, f"/d/{k}") for k, label in TABS]          # every tab, always: tabs that come and go would move
    links = "".join(
        f'<a href="{href}"' + (' aria-current="page"' if k == current else "") + f">{label}</a>"
        for k, label, href in items)
    places = "".join(
        f'<a class="bn-out" href="{href}" target="_blank" rel="noopener noreferrer">{label}<span aria-hidden="true"> &#8599;</span>'
        f'<span class="bn-vh"> (opens in a new tab)</span></a>' for label, href in PLACES)
    return (
        # Fixed to the viewport and independent of the page it is added to, so the tabs sit at exactly the same place on
        # every dashboard (one of them pads its body, which moved a flowing bar). html gets the bar's height as padding.
        # Hard-coded colours and font, not the page's variables, so the bar looks the same on every page too.
        "<style>html{padding-top:37px!important;scroll-padding-top:37px}"
        ".bn-nav{position:fixed;top:0;left:0;right:0;height:37px;box-sizing:border-box;z-index:2147483647;display:flex;flex-wrap:nowrap;"
        "overflow-x:auto;gap:0 2px;align-items:stretch;padding:0 12px;margin:0;background:#f4f4f4;color:#161616;border-bottom:1px solid #c6c6c6;"
        "font:12px/1 -apple-system,BlinkMacSystemFont,system-ui,sans-serif;letter-spacing:.32px}"
        ".bn-nav a,.bn-nav .bn-brand{display:flex;align-items:center;white-space:nowrap;padding:0 10px;border-bottom:2px solid transparent;"
        "color:inherit;text-decoration:none;margin:0}"
        ".bn-nav a[aria-current=page]{border-bottom-color:#0f62fe}"            # the current tab is marked by its rule, never by weight: bold would widen it and move the tabs after it

        ".bn-nav a:hover{border-bottom-color:currentColor}.bn-nav a:focus-visible{outline:2px solid #0f62fe;outline-offset:-2px}"
        ".bn-nav .bn-brand{font-weight:600;opacity:.65;margin-right:6px}"
        ".bn-nav .bn-out{color:#525252}.bn-nav .bn-out:first-of-type{margin-left:auto}"
        ".bn-nav .bn-vh{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}"
        "@media(prefers-color-scheme:dark){.bn-nav{background:#262626;color:#f4f4f4;border-bottom-color:#525252}"
        ".bn-nav a[aria-current=page]{border-bottom-color:#78a9ff}.bn-nav a:focus-visible{outline-color:#78a9ff}.bn-nav .bn-out{color:#a8a8a8}}</style>"
        f'<div class="bn-nav" role="navigation" aria-label="Dashboards and other places"><span class="bn-brand">Bristlenose</span>{links}{places}</div>').encode()


def with_nav(body: bytes, current: str, available: set[str]) -> bytes:
    """The nav goes straight after <body ...>; a page with no body tag gets it first. Never changes a byte of the rest."""
    nav = nav_html(current, available)
    m = re.search(rb"<body[^>]*>", body, re.I)
    return body[:m.end()] + nav + body[m.end():] if m else nav + body


def available_keys(page_dir: Path = PAGE_DIR) -> set[str]:
    """The dashboards that exist right now: the keys in links.json whose file is there."""
    return {k for k in KEYS if read_linked(k, page_dir) is not None}


def folder_ok(page_dir: Path = PAGE_DIR) -> bool:
    try:
        st = os.lstat(str(page_dir))
    except OSError:
        return True                                  # not there yet: serve the waiting note
    return stat.S_ISDIR(st.st_mode) and not (st.st_mode & (stat.S_IWGRP | stat.S_IWOTH))


def make_handler(page_dir: Path, backlog: Path | None = None, backup_dir: Path | None = None):
    wave_key = None
    if backlog is not None:
        try:
            wave_key = wave_api.ensure_key(page_dir) if page_dir.is_dir() and folder_ok(page_dir) else None
        except OSError:
            wave_key = None
        if wave_key is None:
            print("home-serve: the wave is OFF (the home folder is missing, not private, or its key cannot be written)", file=sys.stderr)
    backups = backup_dir or (wave_api.wave_io.backup_dir_for(backlog) if backlog is not None else wave_api.wave_io.DEFAULT_BACKUP_DIR)

    class Handler(BaseHTTPRequestHandler):
        server_version = "home"
        sys_version = ""
        protocol_version = "HTTP/1.0"
        timeout = 10                                 # a client that stalls cannot hold the one thread

        def log_message(self, *args):                # no request log: paths are not secrets, but quiet
            pass

        def _send(self, code: int, body: bytes, head_only: bool = False, extra: dict | None = None) -> None:
            self.send_response(code)
            for k, v in {**HEADERS, **(extra or {})}.items():
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if not head_only:
                self.wfile.write(body)

        def _plain(self, code: int, text: str, head_only: bool = False) -> None:
            self.send_response(code)
            for k, v in HEADERS.items():
                self.send_header(k, v)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            data = text.encode("utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            if not head_only:
                self.wfile.write(data)

        def _serve(self, head_only: bool) -> None:
            if not host_ok(self.headers.get("Host"), self.server.server_port):
                self._plain(421, "wrong host\n", head_only)
                return
            path = self.path.split("?", 1)[0].split("#", 1)[0]
            if path.startswith("/d/") and path[3:] in KEYS:
                body = read_linked(path[3:], page_dir) if folder_ok(page_dir) else None
                if body is None:
                    self._send(404, with_nav(NOT_BUILT.replace(b"__NAME__", dict(TABS)[path[3:]].encode()), path[3:], set()), head_only)
                else:
                    page = with_nav(body, path[3:], available_keys(page_dir))
                    csp = SANDBOX_CSP if path[3:] in SANDBOXED else DASHBOARD_CSP
                    # A page that can open a write page in a window must not share its browsing-context group with it.
                    extra = {"Cross-Origin-Opener-Policy": "unsafe-none"}
                    if path[3:] in WRITE_KEYS:
                        extra["Cross-Origin-Opener-Policy"] = "same-origin"
                        fetch_dest = self.headers.get("Sec-Fetch-Dest")
                        if fetch_dest is not None and fetch_dest != "document":
                            # fetch() from another page on this origin could read the key out of the markup: only a page load gets it
                            self._plain(403, "open this page in the browser, not from a script\n", head_only)
                            return
                        if wave_key:
                            trusted = trusted_hashes()       # each time: a template edited since the server started is not a blank page
                            mine = script_hashes(page)
                            if mine and all(x in trusted for x in mine):
                                page = with_wave_key(page, wave_key)
                            else:
                                page = with_stale_note(page)
                            csp = write_csp(page, trusted)
                    extra["Content-Security-Policy"] = csp
                    self._send(200, page, head_only, extra=extra)
                return
            if path in (WAVE_PATH, WAVE_PATH + "/text"):
                self._wave_get(head_only, path)
                return
            if path not in PATHS:
                self._plain(404, "not found\n", head_only)
                return
            body = read_page(page_dir) if folder_ok(page_dir) else None
            if body is None:
                self._send(503, WAITING.encode("utf-8"), head_only)
                return
            self._send(200, with_nav(body, "home", available_keys(page_dir)), head_only)

        def _json(self, code: int, obj: dict, head_only: bool = False) -> None:
            self._send(code, json.dumps(obj).encode("ascii"), head_only, extra=JSON_HEADERS)

        def _wave_get(self, head_only: bool, path: str = WAVE_PATH) -> None:
            if not wave_key:
                self._json(503, {"ok": False, "code": "wave_off"}, head_only)
                return
            if not origin_ok(self.headers.get("Origin"), self.server.server_port) and self.headers.get("Origin") is not None \
                    or not wave_api.key_ok(self.headers.get("X-Bn-Wave"), wave_key):
                self._json(403, {"ok": False, "code": "forbidden"}, head_only)
                return
            if path == WAVE_PATH:
                code, obj = wave_api.board(backlog)
            else:
                q = self.path.split("?", 1)[1].split("#", 1)[0] if "?" in self.path else ""
                m = re.fullmatch(r"h=([0-9a-f]{64})", q)
                code, obj = wave_api.text(backlog, m.group(1) if m else "")
            self._json(code, obj, head_only)

        def _wave_post(self) -> None:
            h = self.headers
            if not host_ok(h.get("Host"), self.server.server_port):
                self._plain(421, "wrong host\n")
                return
            if not wave_key:
                self._json(503, {"ok": False, "code": "wave_off"})
                return
            if not origin_ok(h.get("Origin"), self.server.server_port) or not wave_api.key_ok(h.get("X-Bn-Wave"), wave_key):
                self._json(403, {"ok": False, "code": "forbidden"})
                return
            if h.get("Transfer-Encoding") is not None or h.get("Content-Type") != "application/json":
                self._json(400, {"ok": False, "code": "bad_request"})
                return
            n = h.get("Content-Length", "")
            if not n.isascii() or not n.isdigit() or len(n) > 6 or not 0 < int(n) <= MAX_BODY:
                self._json(400, {"ok": False, "code": "bad_request"})
                return
            body = self.rfile.read(int(n))
            if len(body) != int(n):
                self._json(400, {"ok": False, "code": "bad_request"})
                return
            code, obj = wave_api.apply(backlog, body, backup_dir=backups)
            self._json(code, obj)

        def do_POST(self) -> None:
            if self.path.split("?", 1)[0] == WAVE_PATH:
                self._wave_post()
            else:
                self._refuse()

        def do_GET(self) -> None:
            self._serve(False)

        def do_HEAD(self) -> None:
            self._serve(True)

        def _refuse(self) -> None:
            self.send_response(405)
            self.send_header("Allow", "GET, HEAD")
            self.send_header("Content-Length", "0")
            for k, v in HEADERS.items():
                if k != "Content-Type":
                    self.send_header(k, v)
            self.end_headers()

        do_PUT = _refuse  # noqa: N815 -- http.server dispatches on these exact names
        do_DELETE = _refuse  # noqa: N815
        do_PATCH = _refuse  # noqa: N815
        do_OPTIONS = _refuse  # noqa: N815

    return Handler


def make_server(port: int = PORT, page_dir: Path = PAGE_DIR, host: str = HOST, backlog: Path | None = None,
                backup_dir: Path | None = None) -> ThreadingHTTPServer:
    """host is a parameter only so a test can ask for port 0 on loopback; the default is the rule. `backlog` is the
    file the wave may change: None means the wave is off and nothing here can write anything."""
    srv = ThreadingHTTPServer((host, port), make_handler(page_dir, backlog, backup_dir))
    srv.daemon_threads = True                        # a slow client holds its own thread, not the only one
    return srv


def main() -> int:
    if len(sys.argv) > 1:
        print(__doc__)
        return 0 if sys.argv[1] in ("-h", "--help") else 2
    try:
        env = os.environ.get("BN_WAVE_FILE")           # the wave is off unless a file is named: first a copy, later the real one
        srv = make_server(backlog=Path(env) if env else None)
        print(f"home-serve: wave {'on, writing ' + env if env else 'off'}", flush=True)
    except OSError as e:
        print(f"home-serve: cannot listen on {HOST}:{PORT}: {e}", file=sys.stderr)
        return 1
    print(f"home-serve: http://localhost:{PORT}/  (this Mac only)", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
