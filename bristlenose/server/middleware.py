"""Token and cookie access control for the local server; see SECURITY.md."""

from __future__ import annotations

import hmac
import html
import json
from pathlib import PurePosixPath
from urllib.parse import parse_qsl, quote, urlencode, urlsplit

from starlette.datastructures import Headers
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import PlainTextResponse, Response
from starlette.types import ASGIApp, Receive, Scope, Send

from bristlenose.server.admin_gate import ADMIN_COOKIE_NAME, AdminGate

# Paths that do not require a bearer token.
# /api/health: version/status only, no project data — desktop needs it pre-auth.
# /api/docs and /openapi.json: Swagger UI and the schema, a dev convenience; the routes exist
# only on `serve --dev` (create_app), so on a normal serve these entries match nothing.
_AUTH_EXEMPT_PREFIXES: tuple[str, ...] = (
    "/api/health",
    "/api/docs",
    "/openapi.json",
)

# Paths that require bearer token validation.
# Report and media use a separate gate below, which also accepts the cookie
# needed by <video> and <audio> elements that cannot send custom headers.
# /mcp is included UNCONDITIONALLY (fail closed even when the mount was
# skipped because the mcp extra isn't installed).
_AUTH_REQUIRED_PREFIXES: tuple[str, ...] = (
    "/api/",
    "/mcp",
)

_UNAUTHORIZED_BODY = json.dumps({"detail": "Unauthorized"}).encode()

# Cookie-name prefix. The port suffix prevents two reports in one browser
# overwriting one another; cookies are still sent to every loopback port.
# The value is the server token, so never trust the cookie on a cross-origin
# request. LoopbackHostMiddleware also refuses DNS-rebound Host names.
AUTH_COOKIE_NAME = "bristlenose_auth"


def _matches_secret(supplied: str | None, expected: str) -> bool:
    """Compare as bytes so non-ASCII input is refused instead of raising."""
    return supplied is not None and hmac.compare_digest(supplied.encode(), expected.encode())


def auth_cookie_name(request: Request) -> str | None:
    """Name the cookie by the port in Host; browsers otherwise share it across ports."""
    try:
        port = urlsplit("//" + request.headers.get("host", "")).port
    except ValueError:
        return None
    if port is None:
        port = 443 if request.url.scheme == "https" else 80
    if not 1 <= port <= 65535:
        return None
    return f"{AUTH_COOKIE_NAME}_{port}"


def _report_token_redirect(request: Request, expected: str) -> Response | None:
    """Redeem a report-entry token without leaving it in the address bar.

    This deliberately lives in middleware, ahead of the route handlers: the
    desktop WebView must establish its cookie before the SPA asks for any
    protected resource.  ``parse_qsl`` preserves the other query items' order;
    a duplicate ``t`` is removed too rather than accidentally retained.
    """
    if request.method not in ("GET", "HEAD"):
        return None
    supplied = request.query_params.get("t")
    if not _matches_secret(supplied, expected):
        return None
    cookie_name = auth_cookie_name(request)
    if cookie_name is None:
        return None
    query = urlencode(
        [
            (key, value)
            for key, value in parse_qsl(request.url.query, keep_blank_values=True)
            if key != "t"
        ],
        doseq=True,
    )
    # Headers are Latin-1 encoded by Starlette: keep the request's escaped
    # path, including non-ASCII names, rather than putting decoded Unicode in
    # Location.  ASGI servers normally supply raw_path; quote is the fallback.
    raw_path = request.scope.get("raw_path")
    location_path = (
        raw_path.decode("ascii")
        if raw_path and raw_path.isascii()
        else quote(request.url.path, safe="/")
    )
    location = location_path + (f"?{query}" if query else "")
    response = Response(
        status_code=303,
        headers={
            "location": location,
            "cache-control": "no-store",
            "referrer-policy": "no-referrer",
        },
    )
    response.set_cookie(
        key=cookie_name,
        value=expected,
        httponly=True,
        secure=False,
        samesite="strict",
        path="/",
    )
    return response

# Hostnames serve answers to.  serve binds 127.0.0.1 only, and every
# legitimate client names it by one of these: the WKWebView and every Swift /
# .mcpb fetch use http://127.0.0.1:<port>, the CLI prints that URL, and the
# `serve --dev` Vite proxy forwards the browser's localhost:5173.
_LOOPBACK_HOSTNAMES: frozenset[str] = frozenset({"127.0.0.1", "localhost", "::1"})


def is_loopback_host(host: str) -> bool:
    """True iff a ``Host`` header names loopback, on any port.

    Parses the bracketed IPv6 form itself: Starlette's TrustedHostMiddleware
    splits on the first ``:``, so ``[::1]:8484`` reads as ``[`` there.
    """
    if host.startswith("["):
        end = host.find("]")
        if end == -1:
            return False
        name, rest = host[1:end], host[end + 1 :]
        if rest and not rest.startswith(":"):
            return False
    else:
        name = host.partition(":")[0]
    return name.lower() in _LOOPBACK_HOSTNAMES


class LoopbackHostMiddleware:
    """Refuse any request whose ``Host`` is not loopback — the DNS-rebinding gate.

    A rebinding page (``http://rebind.attacker.example:8484`` re-resolved to
    127.0.0.1) is same-origin with serve as far as the browser knows, so CORS
    never fires and ``/report/`` would hand it the auth token in the SPA HTML
    plus the auth cookie. The ``Host`` header still carries the attacker's
    name, and a page cannot forge it. Pure ASGI, outermost, so nothing —
    routing, auth, the MCP mount, /admin — runs for a foreign Host.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] in ("http", "websocket") and not is_loopback_host(
            Headers(scope=scope).get("host", "")
        ):
            if scope["type"] == "websocket":
                # Close before accept: the server answers the handshake 403.
                await send({"type": "websocket.close", "code": 1008})
            else:
                await PlainTextResponse("Invalid host header", status_code=400)(
                    scope, receive, send
                )
            return
        await self.app(scope, receive, send)


def _is_own_navigation(request: Request) -> bool:
    """Whether a cookie-authenticated request is the SPA's own navigation.

    The cookie permits report assets, media ranges and export navigations.
    SameSite ignores the port, so a page on another loopback port is
    *same-site* and the cookie rides along on its form POSTs and ``no-cors``
    fetches — measured 28 Sep 2026 in Chromium and WebKit, both sending
    ``Sec-Fetch-Site: same-site``. CORS hides the answer from that page but
    does not stop the request reaching a route, and the bodiless POSTs (start
    an AutoCode run, accept/deny proposals, Miro disconnect) act on arrival.

    So: safe methods only, and not when the browser says another origin sent
    it. An absent ``Sec-Fetch-Site`` passes — WebKit sends none on the
    download navigation itself (measured the same day), and a non-browser
    caller holding the cookie could equally read the token from ``/report/``.
    """
    if request.method not in ("GET", "HEAD"):
        return False
    return _sent_by_own_origin(request)


def _sent_by_own_origin(request: Request) -> bool:
    """False when the browser says another origin sent the request (``same-site``/``cross-site``).

    An absent ``Sec-Fetch-Site`` passes: non-browser callers and WebKit's download
    navigation send none (see ``_is_own_navigation``).
    """
    return request.headers.get("sec-fetch-site", "same-origin") in ("same-origin", "none")


def _foreign_origin(request: Request) -> bool:
    """True when an ``Origin`` header names anywhere but this server (``null`` included).

    The second signal beside ``Sec-Fetch-Site``, which browsers before Safari 16.4 / Firefox 90
    do not send; every current browser sends ``Origin`` on a cross-origin POST, and ``null`` from
    a sandboxed iframe, a ``data:`` page or a cross-scheme redirect. Compared by netloc against
    ``Host`` (``LoopbackHostMiddleware`` has already made that loopback), so the scheme uvicorn
    reads from ``X-Forwarded-Proto`` plays no part. An absent ``Origin`` passes: non-browser
    callers send none. Assumes no ``Referrer-Policy: no-referrer`` on ``/admin`` — under that
    policy a browser sends ``Origin: null`` on the page's own POSTs and SQLAdmin's forms would 403.
    """
    origin = request.headers.get("origin")
    if origin is None:
        return False
    try:
        netloc = urlsplit(origin).netloc.lower()
    except ValueError:  # e.g. "http://[::1": refuse, don't 500
        return True
    # No netloc ("null", junk) is foreign outright, not by luck of an empty Host.
    return not netloc or netloc != request.headers.get("host", "").lower()


class BearerTokenMiddleware(BaseHTTPMiddleware):
    """Protect API, report, lab and media routes with tokens and cookies.

    The token is generated per server instance by ``create_app()`` and stored
    on ``app.state.auth_token``.  The same token is injected into the SPA HTML
    and, when the desktop app hosts the server, printed to stdout for it to
    capture.

    Auth failures return a fixed 401 JSON body, except report navigation paths
    which get a generic entry page. Neither distinguishes a missing token from
    a wrong one.
    """

    async def _admin(
        self,
        request: Request,
        call_next: RequestResponseEndpoint,
        gate: AdminGate,
        path: str,
    ) -> Response:
        expected = getattr(request.app.state, "auth_token", None)
        if expected is not None and _matches_secret(
            request.headers.get("authorization"), f"Bearer {expected}"
        ):
            return await call_next(request)
        if gate.accepts_cookie(request.cookies.get(ADMIN_COOKIE_NAME)):
            return await call_next(request)
        code = request.query_params.get("t")
        if request.method == "GET" and code and gate.redeem(code):
            # Spent: swap it for the session cookie and drop it from the address.
            response = Response(status_code=303, headers={"location": path})
            response.set_cookie(
                ADMIN_COOKIE_NAME, gate.session, path="/admin", httponly=True, samesite="strict",
            )
            return response
        return Response(content=_UNAUTHORIZED_BODY, status_code=401, media_type="application/json")

    async def dispatch(
        self, request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        path = request.url.path

        is_admin = path == "/admin" or path.startswith("/admin/")
        if (
            is_admin
            and request.method not in ("GET", "HEAD")
            and (not _sent_by_own_origin(request) or _foreign_origin(request))
        ):
            # --dev's /admin is full CRUD with no auth (on purpose), and SQLAdmin's edit forms
            # are plain multipart POSTs with no CSRF token: a page on any other site could
            # auto-submit one. Its own forms are same-origin. One guard for both channels: the
            # beta's read-only /admin refuses writes anyway, and this keeps it that way.
            return Response(status_code=403)

        # /admin on a bundled beta (T21): bearer, the admin cookie, or a single-use code that is
        # swapped for the cookie. Absent on --dev, where the gate is never built.
        gate = getattr(request.app.state, "admin_gate", None)
        if gate is not None and is_admin:
            return await self._admin(request, call_next, gate, path)

        # Only serve --dev is ungated, for the desktop External Server scheme.
        is_report = any(
            path == prefix or path.startswith(prefix + "/")
            for prefix in ("/report", "/chat-lens", "/codebook-lab")
        )
        is_media = path.startswith("/media/")
        expected = getattr(request.app.state, "auth_token", None)
        if (is_report or is_media) and not getattr(request.app.state, "report_gate_disabled", False):
            if expected is None:
                return Response(
                    content=_UNAUTHORIZED_BODY, status_code=401, media_type="application/json"
                )
            # Always remove a valid entry token, including in a second window
            # that already holds the cookie or sends a bearer header.
            redirect = _report_token_redirect(request, expected)
            if redirect is not None:
                return redirect
            if _matches_secret(request.headers.get("authorization"), f"Bearer {expected}"):
                return await call_next(request)
            cookie_name = auth_cookie_name(request)
            if (cookie_name is not None and _matches_secret(request.cookies.get(cookie_name), expected)
                    and _is_own_navigation(request)):
                return await call_next(request)
            if is_report and not PurePosixPath(path).suffix:
                from bristlenose.i18n import get_locale, t

                title = html.escape(t("server.reportGate.title"))
                body = html.escape(t("server.reportGate.body")).replace(
                    "`bristlenose serve`", "<code>bristlenose serve</code>"
                )
                return Response(
                    content=(
                        f'<!doctype html><html lang="{html.escape(get_locale(), quote=True)}">'
                        '<head><meta charset="utf-8">'
                        "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">"
                        f"<title>{title}</title><style>body{{font:16px system-ui,sans-serif;"
                        "line-height:1.5;max-width:36rem;margin:12vh auto;padding:0 1.5rem}"
                        "h1{font-size:1.5rem}</style></head>"
                        f"<body><h1>{title}</h1><p>{body}</p></body></html>"
                    ),
                    status_code=401,
                    media_type="text/html",
                    headers={"Cache-Control": "no-store"},
                )
            return Response(
                content=_UNAUTHORIZED_BODY, status_code=401, media_type="application/json"
            )

        # Fast path: only check paths that need auth.
        if not any(path.startswith(p) for p in _AUTH_REQUIRED_PREFIXES):
            return await call_next(request)

        # Exempt paths within /api/.
        if any(path.startswith(p) for p in _AUTH_EXEMPT_PREFIXES):
            return await call_next(request)

        is_mcp = path.startswith("/mcp")
        if is_mcp and request.method == "GET":
            # A naive browser click on the terminal's MCP link: the mounted
            # explainer page is deliberately unauthenticated (no project
            # data, no token — same exemption class as /api/health). MCP
            # protocol GETs ask for text/event-stream, never text/html.
            accept = request.headers.get("accept", "")
            if "text/html" in accept and "text/event-stream" not in accept:
                return await call_next(request)

        # /mcp validates against the MCP-scoped token, everything else
        # against the server token. The two are the same value unless the
        # host injected a separate _BRISTLENOSE_MCP_TOKEN (the macOS app
        # does — its durable Keychain token). Scoping matters because the
        # MCP token is the one credential that deliberately leaves the
        # trust boundary (pasted into another vendor's config file): it
        # must open the read-only /mcp tools and nothing else — never
        # /api/* writes or the persons endpoints.
        if is_mcp:
            mcp_token = getattr(request.app.state, "mcp_token", None)
            if not mcp_token and getattr(request.app.state, "mcp_requires_scoped_token", False):
                # Desktop host, no scoped token: fail closed. Falling back to
                # the server token would let it open /mcp, and the CLI's
                # "one token for everything" promise does not hold here.
                return Response(
                    content=_UNAUTHORIZED_BODY,
                    status_code=401,
                    media_type="application/json",
                )
            expected = mcp_token or getattr(request.app.state, "auth_token", None)
        else:
            expected = getattr(request.app.state, "auth_token", None)
        if expected is None:
            # No token configured (e.g. tests that opt out) — allow through.
            return await call_next(request)

        auth_header = request.headers.get("authorization")
        if _matches_secret(auth_header, f"Bearer {expected}"):
            return await call_next(request)

        # Cookie fallback for plain browser navigations (e.g. export anchor
        # clicks) that don't carry the Authorization header. /mcp is
        # bearer-only: MCP clients always send the header, and keeping the
        # cookie out closes the same-host-different-port ride-along.
        cookie_name = auth_cookie_name(request)
        if (
            not is_mcp
            and cookie_name is not None
            and _matches_secret(request.cookies.get(cookie_name), expected)
            and _is_own_navigation(request)
        ):
            return await call_next(request)

        return Response(
            content=_UNAUTHORIZED_BODY,
            status_code=401,
            media_type="application/json",
        )
