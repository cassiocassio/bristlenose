#!/usr/bin/env python3
"""Serve the home page to this Mac only, so Safari can use it as a homepage.

    python3 scripts/home-serve.py            # http://localhost:8686/

What it is: one file server that can hand out exactly one file, ~/bristlenose-home/home.html
(written by scripts/home.py), and nothing else. It never runs a job, never reads a request
body, and has no write route.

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

import json
import os
import re
import stat
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

PORT = 8686
HOST = "127.0.0.1"
PAGE_DIR = Path.home() / "bristlenose-home"
PAGE_NAME = "home.html"
PATHS = ("/", "/home.html")
KEYS = ("counts", "release", "bugs", "launch", "visitors", "days")      # the dashboards the page links to: /d/<key>; same list as LOCAL_KEYS in home_lib.py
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

NOT_BUILT = (b"<!doctype html><html><head><meta charset=utf-8><title>Not built yet</title></head><body>"
             b"<p style=\"font:14px/1.5 -apple-system,system-ui,sans-serif;margin:2em auto;max-width:36em;padding:0 16px\">"
             b"The <b>__NAME__</b> dashboard has not been built yet. It is made by <code>scripts/home.py</code>"
             b" (the hourly refresh runs it), from the data that dashboard reads.</p></body></html>")

WAITING = (
    "<!doctype html><meta charset=utf-8><title>Bristlenose home</title>"
    "<p style=\"font:16px system-ui;margin:3em auto;max-width:34em\">No home page yet. "
    "Run <code>scripts/home.py</code> once, then reload.</p>"
)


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


TABS = (("counts", "Installs"), ("visitors", "Visitors"), ("release", "Release"), ("bugs", "Bugs"), ("launch", "Launch"), ("days", "100 days"))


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


def make_handler(page_dir: Path):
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
                    self._send(200, with_nav(body, path[3:], available_keys(page_dir)), head_only, extra={"Content-Security-Policy": DASHBOARD_CSP})
                return
            if path not in PATHS:
                self._plain(404, "not found\n", head_only)
                return
            body = read_page(page_dir) if folder_ok(page_dir) else None
            if body is None:
                self._send(503, WAITING.encode("utf-8"), head_only)
                return
            self._send(200, with_nav(body, "home", available_keys(page_dir)), head_only)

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

        do_POST = _refuse  # noqa: N815 -- http.server dispatches on these exact names
        do_PUT = _refuse  # noqa: N815
        do_DELETE = _refuse  # noqa: N815
        do_PATCH = _refuse  # noqa: N815
        do_OPTIONS = _refuse  # noqa: N815

    return Handler


def make_server(port: int = PORT, page_dir: Path = PAGE_DIR, host: str = HOST) -> HTTPServer:
    """host is a parameter only so a test can ask for port 0 on loopback; the default is the rule."""
    return HTTPServer((host, port), make_handler(page_dir))


def main() -> int:
    if len(sys.argv) > 1:
        print(__doc__)
        return 0 if sys.argv[1] in ("-h", "--help") else 2
    try:
        srv = make_server()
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
