"""Every surface that can send participant names out answers to the one Anonymise.

docs/design-user-preferences.md, slice 5. Shaped like
``test_serve_export_coverage.py``: the routes are read from the routing table of the
prod and the dev app (not only ``app.openapi()``, which leaves hidden routes out), so a
new export route is unclassified until somebody decides which side it is on, and the
build fails rather than the researcher's download.

Two classes:

- ``FOLLOWS_PREFERENCE``: the route takes an optional ``anonymise`` and, when the
  caller omits it, applies the researcher-wide preference (``resolve_anonymise``).
- ``CARRIES_NO_NAMES``: the route never puts a participant's name in what it sends,
  whatever the preference, with the reason.

The SPA's half is pinned from its source: no bridge action may take anonymise from
its payload (the Mac app's old way, which let the popover and the page disagree), and
every action that copies or downloads quotes goes through the shared export actions,
which read the store or let the server decide.
"""

from __future__ import annotations

import inspect
import re
from pathlib import Path

import pytest

from bristlenose.server.app import create_app

_FIXTURE_DIR = Path(__file__).parent / "fixtures" / "smoke-test" / "input"
_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def _a_built_bundle(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The bundle's routes (``/static``, ``/assets``, the logo and player pages) are
    mounted only when a built frontend is there, and CI's pytest job builds none:
    without this the register read five fewer routes on CI than on a Mac with a
    build, and "a classified route no longer exists" failed there and only there."""
    static = tmp_path / "static"
    (static / "assets").mkdir(parents=True)
    (static / "index.html").write_text(
        (_ROOT / "frontend" / "index.html").read_text(encoding="utf-8"), encoding="utf-8"
    )
    monkeypatch.setattr("bristlenose.server.app._STATIC_DIR", static)
_P = "/api/projects/{project_id}"

FOLLOWS_PREFERENCE = {
    ("GET", "/api/projects/{project_id}/export"),
    ("GET", "/api/projects/{project_id}/export/quotes.csv"),
    ("GET", "/api/projects/{project_id}/export/quotes.xlsx"),
    ("POST", "/api/projects/{project_id}/export/clips"),
}

CARRIES_NO_NAMES = {
    # Participants' screens and a count, never a name (docs/design-screens-export.md).
    ("POST", "/api/projects/{project_id}/export/screens"): "screen stills",
    ("POST", "/api/projects/{project_id}/export/screens/miro"): "screen stills",
    # Boards are codes only, whatever the preference (anonymise-global ruling 6).
    ("POST", "/api/projects/{project_id}/miro/export"): "codes only",
    ("POST", "/api/projects/{project_id}/miro/board"): "codes only",
    ("POST", "/api/projects/{project_id}/miro/preview"): "codes only",
    ("GET", "/api/projects/{project_id}/export/figjam-board.json"): "codes only",
}

#: The two routes that set the preference rather than answer to it.
SETS_THE_PREFERENCE = {
    ("GET", "/api/preferences"),
    ("PUT", "/api/preferences"),
    ("GET", f"{_P}/agent-settings"),
    ("PUT", f"{_P}/agent-settings"),
}

#: Every other route, each with why it sends no participant name out of the app. The
#: list is exhaustive on purpose: a route is recognised by being listed, never by how
#: its path is spelt, so a new ``POST /share`` fails here until somebody decides
#: (Codex review, 19 Dec 2026, of a register that matched "/export" in the path).
STAYS_IN_THE_APP: dict[str, set[tuple[str, str]]] = {
    "job control: answers about a job, sends no quote": {
        ("POST", f"{_P}/export/clips/cancel"),
        ("POST", f"{_P}/export/clips/reveal"),
        ("GET", f"{_P}/export/clips/status"),
        ("POST", f"{_P}/export/screens/cancel"),
        ("POST", f"{_P}/export/screens/reveal"),
        ("GET", f"{_P}/export/screens/status"),
        ("POST", f"{_P}/export/screens/miro/cancel"),
        ("GET", f"{_P}/export/screens/miro/status"),
        ("POST", f"{_P}/miro/board/cancel"),
        ("GET", f"{_P}/miro/board/status"),
    },
    "Miro sign-in: a token and an address, no quote": {
        ("POST", f"{_P}/miro/connect"),
        ("POST", f"{_P}/miro/disconnect"),
        ("GET", f"{_P}/miro/auth-url"),
        ("GET", f"{_P}/miro/status"),
        ("GET", "/api/miro/callback"),
    },
    "the app reading or editing its own study, behind the bearer": {
        ("PATCH", f"{_P}"),
        ("GET", f"{_P}/autocode/jobs"),
        ("POST", f"{_P}/autocode/proposals/{{proposal_id}}/accept"),
        ("POST", f"{_P}/autocode/proposals/{{proposal_id}}/deny"),
        ("POST", f"{_P}/autocode/{{framework_id}}"),
        ("POST", f"{_P}/autocode/{{framework_id}}/accept-all"),
        ("POST", f"{_P}/autocode/{{framework_id}}/cancel"),
        ("POST", f"{_P}/autocode/{{framework_id}}/deny-all"),
        ("GET", f"{_P}/autocode/{{framework_id}}/proposals"),
        ("POST", f"{_P}/autocode/{{framework_id}}/recut"),
        ("GET", f"{_P}/autocode/{{framework_id}}/status"),
        ("GET", f"{_P}/codebook"),
        ("POST", f"{_P}/codebook/groups"),
        ("PATCH", f"{_P}/codebook/groups/{{group_id}}"),
        ("DELETE", f"{_P}/codebook/groups/{{group_id}}"),
        ("POST", f"{_P}/codebook/import-template"),
        ("POST", f"{_P}/codebook/merge-tags"),
        ("DELETE", f"{_P}/codebook/remove-framework/{{framework_id}}"),
        ("GET", f"{_P}/codebook/remove-framework/{{framework_id}}/impact"),
        ("POST", f"{_P}/codebook/tags"),
        ("PATCH", f"{_P}/codebook/tags/{{tag_id}}"),
        ("DELETE", f"{_P}/codebook/tags/{{tag_id}}"),
        ("GET", f"{_P}/codebook/tags/{{tag_id}}/builder"),
        ("POST", f"{_P}/codebook/tags/{{tag_id}}/builder/candidates"),
        ("POST", f"{_P}/codebook/tags/{{tag_id}}/builder/decisions"),
        ("PUT", f"{_P}/codebook/tags/{{tag_id}}/builder/prompt"),
        ("POST", f"{_P}/codebook/tags/{{tag_id}}/builder/synthesize"),
        ("GET", f"{_P}/codebook/templates"),
        ("GET", f"{_P}/condition"),
        ("GET", f"{_P}/dashboard"),
        ("GET", f"{_P}/deleted-badges"),
        ("PUT", f"{_P}/deleted-badges"),
        ("PATCH", f"{_P}/deleted-badges"),
        ("GET", f"{_P}/discussion"),
        ("GET", f"{_P}/edits"),
        ("PUT", f"{_P}/edits"),
        ("PATCH", f"{_P}/edits"),
        ("GET", f"{_P}/framework-states"),
        ("PUT", f"{_P}/framework-states"),
        ("GET", f"{_P}/hidden"),
        ("PUT", f"{_P}/hidden"),
        ("PATCH", f"{_P}/hidden"),
        ("GET", f"{_P}/hidden-tag-groups"),
        ("PUT", f"{_P}/hidden-tag-groups"),
        ("PATCH", f"{_P}/hidden-tag-groups"),
        ("GET", f"{_P}/info"),
        ("GET", f"{_P}/last-run"),
        ("GET", f"{_P}/people"),
        ("PUT", f"{_P}/people"),
        ("PATCH", f"{_P}/quote-breaks"),
        ("GET", f"{_P}/quotes"),
        ("GET", f"{_P}/quotes/{{dom_id}}/moderator-question"),
        ("POST", f"{_P}/reassign"),
        ("GET", f"{_P}/screens"),
        ("PUT", f"{_P}/screens/arrangement"),
        ("GET", f"{_P}/screens/arrangements"),
        ("GET", f"{_P}/screens/status"),
        ("GET", f"{_P}/screens/still"),
        ("GET", f"{_P}/sessions"),
        ("POST", f"{_P}/sessions/{{session_id}}/delete"),
        ("GET", f"{_P}/sessions/{{session_id}}/deletion"),
        ("GET", f"{_P}/sessions/{{session_id}}/reanalyse"),
        ("PUT", f"{_P}/sessions/{{session_id}}/speakers/{{speaker_code}}"),
        # The in-app player's captions (SERVER_ONLY in the export).
        ("GET", f"{_P}/sessions/{{session_id}}/subtitles.vtt"),
        ("GET", f"{_P}/sessions/{{session_id}}/turn-frames"),
        ("GET", f"{_P}/signals/codebooks"),
        ("GET", f"{_P}/signals/elaborations"),
        ("GET", f"{_P}/signals/sentiment"),
        ("GET", f"{_P}/signals/snapshot"),
        ("GET", f"{_P}/signals/tags"),
        ("GET", f"{_P}/starred"),
        ("PUT", f"{_P}/starred"),
        ("PATCH", f"{_P}/starred"),
        ("GET", f"{_P}/tag-overview"),
        ("PATCH", f"{_P}/tag-overview"),
        ("GET", f"{_P}/tags"),
        ("PUT", f"{_P}/tags"),
        ("PATCH", f"{_P}/tags"),
        ("GET", f"{_P}/tapestry"),
        ("GET", f"{_P}/transcription-quality"),
        ("GET", f"{_P}/transcripts/{{session_id}}"),
        ("POST", f"{_P}/transcripts/{{session_id}}/join"),
        ("DELETE", f"{_P}/transcripts/{{session_id}}/layout-edits/{{edit_id}}"),
        ("POST", f"{_P}/transcripts/{{session_id}}/reassign"),
        ("POST", f"{_P}/transcripts/{{session_id}}/split"),
        ("GET", f"{_P}/video-map"),
    },
    "the app's own state and files: no study content": {
        ("GET", "/api/agent-activity"),
        ("PUT", "/api/agent-scope"),
        ("GET", "/api/background-work"),
        ("GET", "/api/doctor"),
        ("GET", "/api/health"),
        ("GET", "/api/pipeline"),
        ("GET", "/assets/{path}"),
        ("GET", "/static/{path}"),
        ("GET", "/report/assets/bristlenose-logo-dark.png"),
        ("GET", "/report/assets/bristlenose-logo.png"),
        ("GET", "/report/assets/bristlenose-player.html"),
        ("GET", "/report/assets/bristlenose-theme.css"),
    },
    "the SPA and its media, for the researcher's own browser, behind the bearer": {
        ("GET", "/report"),
        ("GET", "/report/{path}"),
        ("GET", "/media/{path}"),
    },
    # Retired 16 Dec 2026; mounted only under --dev (docs/design-chat-lens.md).
    "dev only: the retired chat lens's lab page": {
        ("POST", "/api/dev/chat-lens/ask"),
        ("GET", "/chat-lens"),
    },
    # Hidden from OpenAPI, so the register missed them until it read the routing
    # table (Codex review of 30639028b). Mounted only under --dev and read in the
    # developer's own browser; nothing here downloads or hands a file over.
    "dev only: run diagnostics and lab pages for the developer's own browser": {
        ("GET", "/api/dev/info"),
        ("GET", "/api/dev/run"),
        ("GET", "/api/dev/run.json"),
        ("GET", "/api/dev/sessions-table-html"),
        ("GET", "/api/dev/telemetry"),
        ("POST", "/api/dev/telemetry"),
        ("DELETE", "/api/dev/telemetry"),
    },
    "the server's own furniture: an icon and its API description, no study content": {
        ("GET", "/favicon.ico"),
        ("GET", "/favicon.svg"),
        ("GET", "/openapi.json"),
        ("GET", "/api/docs"),
        ("GET", "/docs/oauth2-redirect"),
    },
}


def _routes() -> dict[tuple[str, str], dict]:
    return _routes_of(create_app(project_dir=_FIXTURE_DIR, dev=False, db_url="sqlite://"))


def _route_keys(app) -> set[tuple[str, str]]:  # type: ignore[no-untyped-def]
    """Every method and path the app answers, read from its routing table rather
    than its OpenAPI document, which leaves out ``include_in_schema=False`` routes
    (Codex review of 30639028b). Mounted sub-apps (static files, ``/mcp``, the dev
    admin) are not routes of this app and are left out."""
    from starlette.routing import Mount, Route

    out: set[tuple[str, str]] = set()

    def walk(routes) -> None:  # type: ignore[no-untyped-def]
        for r in routes:
            if isinstance(r, Mount):
                continue
            if isinstance(r, Route):
                # Spelt as OpenAPI spells it: ``{path:path}`` is ``{path}`` there.
                path = re.sub(r"\{(\w+):\w+\}", r"{\1}", r.path)
                out.update((m, path) for m in (r.methods or set()) - {"HEAD"})
            elif hasattr(r, "original_router"):  # an included APIRouter
                walk(r.original_router.routes)
            else:
                raise AssertionError(f"a route of a kind the register cannot read: {r!r}")

    walk(app.routes)
    return out


def _live_keys() -> set[tuple[str, str]]:
    """The prod and the dev app together: a dev-only route is classified too."""
    return _route_keys(
        create_app(project_dir=_FIXTURE_DIR, dev=False, db_url="sqlite://")
    ) | _route_keys(create_app(project_dir=_FIXTURE_DIR, dev=True, db_url="sqlite://"))


def _routes_of(app) -> dict[tuple[str, str], dict]:  # type: ignore[no-untyped-def]
    out: dict[tuple[str, str], dict] = {}
    for path, ops in app.openapi()["paths"].items():
        for method, op in ops.items():
            out[(method.upper(), path)] = op
    return out


def _classified() -> set[tuple[str, str]]:
    stays = set().union(*STAYS_IN_THE_APP.values())
    return FOLLOWS_PREFERENCE | set(CARRIES_NO_NAMES) | SETS_THE_PREFERENCE | stays


def _unclassified(routes) -> set[tuple[str, str]]:  # type: ignore[no-untyped-def]
    return set(routes) - _classified()


def test_the_routing_table_holds_every_documented_route() -> None:
    """The walker reads at least what OpenAPI does, on both apps: a walker that lost
    an included router would pass every check below by seeing less."""
    for dev in (False, True):
        app = create_app(project_dir=_FIXTURE_DIR, dev=dev, db_url="sqlite://")
        assert set(_routes_of(app)) <= _route_keys(app)


def test_every_route_is_classified() -> None:
    assert _unclassified(_live_keys()) == set(), (
        "a route is in no class: decide whether it follows the Anonymise preference, "
        "never carries names, or stays in the app, and list it here"
    )


def test_no_route_is_in_two_classes() -> None:
    groups = [FOLLOWS_PREFERENCE, set(CARRIES_NO_NAMES), SETS_THE_PREFERENCE,
              *STAYS_IN_THE_APP.values()]
    assert sum(len(g) for g in groups) == len(_classified())


def test_a_classified_route_still_exists() -> None:
    # Read on the dev app too, where the dev-only routes are mounted.
    assert _classified() - _live_keys() == set(), "a classified route no longer exists"


def test_a_new_route_that_sends_quotes_out_is_caught() -> None:
    """The classifier against a route it has never seen, spelt like none of the others."""
    from fastapi import APIRouter

    app = create_app(project_dir=_FIXTURE_DIR, dev=False, db_url="sqlite://")
    extra = APIRouter(prefix="/api")

    @extra.post("/projects/{project_id}/share")
    def share(project_id: int) -> dict:  # pragma: no cover - never called
        return {}

    app.include_router(extra)
    app.openapi_schema = None
    assert _unclassified(_routes_of(app)) == {("POST", "/api/projects/{project_id}/share")}


def test_a_new_hidden_route_is_caught() -> None:
    """A route left out of the OpenAPI document still sends what it sends."""
    app = create_app(project_dir=_FIXTURE_DIR, dev=False, db_url="sqlite://")

    @app.get("/api/projects/{project_id}/quiet-share", include_in_schema=False)
    def quiet(project_id: int) -> dict:  # pragma: no cover - never called
        return {}

    assert _unclassified(_route_keys(app)) == {
        ("GET", "/api/projects/{project_id}/quiet-share")
    }


def test_a_new_dev_only_route_is_caught(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """The dev app is read too, so a route mounted only under ``--dev`` is classified."""
    real = create_app

    def with_dev_route(*args, **kwargs):  # type: ignore[no-untyped-def]
        app = real(*args, **kwargs)
        if kwargs.get("dev"):
            @app.post("/api/dev/share")
            def share() -> dict:  # pragma: no cover - never called
                return {}
        return app

    monkeypatch.setitem(globals(), "create_app", with_dev_route)
    assert _unclassified(_live_keys()) == {("POST", "/api/dev/share")}


def _body_fields(api: dict, op: dict) -> set[str]:
    schema = (op.get("requestBody") or {}).get("content", {}).get("application/json", {})
    schema = schema.get("schema", {})
    refs = [schema.get("$ref")] + [a.get("$ref") for a in schema.get("anyOf", [])]
    fields: set[str] = set()
    for ref in filter(None, refs):
        fields |= set(api["components"]["schemas"][ref.rsplit("/", 1)[1]].get("properties", {}))
    return fields


def test_no_route_takes_an_anonymise_it_does_not_resolve() -> None:
    """A route with an ``anonymise`` input, in its query or its JSON body, either
    follows the preference or sets it."""
    app = create_app(project_dir=_FIXTURE_DIR, dev=False, db_url="sqlite://")
    api = app.openapi()
    takers = set()
    for key, op in _routes_of(app).items():
        names = {p["name"] for p in op.get("parameters", [])} | _body_fields(api, op)
        if "anonymise" in names:
            takers.add(key)
    assert ("POST", "/api/projects/{project_id}/export/clips") in takers  # sees bodies
    assert takers <= FOLLOWS_PREFERENCE | SETS_THE_PREFERENCE, takers - FOLLOWS_PREFERENCE


@pytest.mark.parametrize("key", sorted(FOLLOWS_PREFERENCE))
def test_a_following_route_defaults_to_the_preference(key: tuple[str, str]) -> None:
    from bristlenose.server.routes import clips_export, export, quotes_export

    handlers = {
        ("GET", "/api/projects/{project_id}/export"): export.export_report,
        ("GET", "/api/projects/{project_id}/export/quotes.csv"): quotes_export.export_quotes_csv,
        ("GET", "/api/projects/{project_id}/export/quotes.xlsx"): quotes_export.export_quotes_xlsx,
        ("POST", "/api/projects/{project_id}/export/clips"): clips_export.start_clip_extraction,
    }
    handler = handlers[key]
    src = inspect.getsource(handler)
    assert "resolve_anonymise(" in src, f"{key} never asks the preference"
    if key[0] == "GET":
        default = inspect.signature(handler).parameters["anonymise"].default
        assert getattr(default, "default", default) is None, f"{key} defaults to a fixed value"
    else:
        assert clips_export.ClipStartRequest.model_fields["anonymise"].default is None


def test_no_bridge_action_takes_anonymise_from_its_payload() -> None:
    src = (_ROOT / "frontend/src/layouts/AppLayout.tsx").read_text(encoding="utf-8")
    switch = src[src.index("bn:menu-action"):]
    taken = re.findall(r"payload as \{[^}]*\banonymise\b", switch)
    assert taken == [], "a bridge action reads anonymise from the Mac's payload again"
    assert 'case "copyAsCSV"' not in switch, "the Copy as CSV path named everyone, always"


def test_the_clipboard_reads_the_preference_itself() -> None:
    src = (_ROOT / "frontend/src/utils/exportActions.ts").read_text(encoding="utf-8")
    body = src[src.index("export async function copyQuotesToClipboard"):]
    body = body[: body.index("\n}\n")]
    assert "getAnonymise()" in body
    sig = body[: body.index(")")]
    assert "anonymise" not in sig, "a caller could hand the clipboard a different answer"



# That no client sends ``anonymise`` to a download is pinned where the request is
# built, by its known-good shape, not by a denylist here:
# exportActions.spreadsheet.test.ts, exportActions.clips.test.ts ("never sends it"),
# ExportDialog.test.tsx ("leaves the choice to the server").
