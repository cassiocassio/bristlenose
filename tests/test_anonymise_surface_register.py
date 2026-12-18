"""Every surface that can send participant names out answers to the one Anonymise.

docs/design-user-preferences.md, slice 5. Shaped like
``test_serve_export_coverage.py``: the routes are read from ``app.openapi()``, so a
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

# Job control, status and reveal answer about a job; they send no quote.
_CONTROL = re.compile(r"/(status|cancel|reveal)$")


def _routes() -> dict[tuple[str, str], dict]:
    app = create_app(project_dir=_FIXTURE_DIR, dev=False, db_url="sqlite://")
    out: dict[tuple[str, str], dict] = {}
    for path, ops in app.openapi()["paths"].items():
        for method, op in ops.items():
            out[(method.upper(), path)] = op
    return out


def _sends_quotes(path: str) -> bool:
    if _CONTROL.search(path):
        return False
    return "/export" in path or "/miro/" in path or "figjam" in path


def test_every_route_that_sends_quotes_is_classified() -> None:
    found = {key for key in _routes() if _sends_quotes(key[1])}
    # Miro's sign-in: a token and an address, no quote.
    found -= {("POST", "/api/projects/{project_id}/miro/connect"),
              ("POST", "/api/projects/{project_id}/miro/disconnect"),
              ("GET", "/api/projects/{project_id}/miro/auth-url"),
              ("GET", "/api/miro/callback")}
    classified = FOLLOWS_PREFERENCE | set(CARRIES_NO_NAMES)
    assert found - classified == set(), (
        "a route that sends quotes out is in neither class: decide whether it follows "
        "the Anonymise preference or never carries names, and list it here"
    )
    assert classified - found == set(), "a classified route no longer exists"


def test_no_route_takes_an_anonymise_it_does_not_resolve() -> None:
    """A route with an ``anonymise`` input is one that follows the preference."""
    for key, op in _routes().items():
        names = {p["name"] for p in op.get("parameters", [])}
        if "anonymise" in names:
            assert key in FOLLOWS_PREFERENCE, key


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
