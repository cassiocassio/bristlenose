"""Renaming a project reaches everything that shows its name.

The Mac sidebar's rename used to stop at the sidebar: the report, the
exports and the agents kept the folder's name from the first analysis
(docs/design-project-name.md). ``PATCH /api/projects/{id}`` is now the one
writer of the report's name; these tests read the name back the way each
reader does, so a reader that stops following the database fails here.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from bristlenose.server.app import create_app
from bristlenose.server.grounding import assemble_corpus_context
from bristlenose.server.importer import import_project
from bristlenose.server.mcp_server import _tool_get_project_overview
from tests.conftest import AuthTestClient

_FIXTURE = Path(__file__).parent / "fixtures" / "smoke-test" / "input"
_SERVER_DIR = Path(__file__).resolve().parent.parent / "bristlenose" / "server"
_FRONTEND_BUILT = (_SERVER_DIR / "static" / "index.html").is_file() and (
    _SERVER_DIR / "static-export" / "app.js"
).is_file()


@pytest.fixture()
def study(tmp_path: Path):
    """A copy of the smoke study, so the rename can write its metadata.json."""
    root = tmp_path / "input"
    # The fixture's gitignored database and logs are not part of the study.
    shutil.copytree(
        _FIXTURE, root, ignore=shutil.ignore_patterns("bristlenose.db*", "*.log*"),
    )
    app = create_app(project_dir=root, dev=True, db_url="sqlite://")
    return root, app, AuthTestClient(app)


def _metadata_name(root: Path) -> str:
    path = root / "bristlenose-output" / ".bristlenose" / "intermediate" / "metadata.json"
    return json.loads(path.read_text(encoding="utf-8"))["project_name"]


def test_a_rename_reaches_every_reader(study) -> None:
    root, app, client = study
    assert client.get("/api/projects/1/info").json()["project_name"] != "Renamed Study"

    resp = client.patch("/api/projects/1", json={"name": "Renamed Study"})
    assert resp.status_code == 200
    assert resp.json() == {"name": "Renamed Study", "changed": True}

    # The report (every SPA name reader goes through /info).
    assert client.get("/api/projects/1/info").json()["project_name"] == "Renamed Study"
    # The downloads.
    for path in ("/api/projects/1/export/quotes.csv", "/api/projects/1/export/quotes.xlsx"):
        cd = client.get(path).headers["content-disposition"]
        assert "Renamed Study" in cd, (path, cd)
    # The agents: MCP's overview and the chat lens's corpus header.
    db = app.state.db_factory()
    try:
        assert _tool_get_project_overview(db, 1, None)["project"]["name"] == "Renamed Study"
        assert "Renamed Study" in assemble_corpus_context(db, 1).text
    finally:
        db.close()
    # The copy that travels with the folder.
    assert _metadata_name(root) == "Renamed Study"


def test_a_reimport_keeps_the_rename(study) -> None:
    root, app, client = study
    client.patch("/api/projects/1", json={"name": "Renamed Study"})
    db = app.state.db_factory()
    try:
        assert import_project(db, root).name == "Renamed Study"
        db.commit()
    finally:
        db.close()
    assert client.get("/api/projects/1/info").json()["project_name"] == "Renamed Study"


def test_a_rename_outlasts_a_name_given_with_p(study) -> None:
    """A run given ``-p`` flags its name, and the import applies it (the CLI
    rename). The endpoint must put its own name into ``metadata.json``, or
    every later import would put the ``-p`` name back over the rename."""
    from bristlenose.stages.s12_render_output import write_pipeline_metadata

    root, app, client = study
    write_pipeline_metadata(root / "bristlenose-output", "Given With P", name_given=True)
    db = app.state.db_factory()
    try:
        assert import_project(db, root).name == "Given With P"
        db.commit()
    finally:
        db.close()

    client.patch("/api/projects/1", json={"name": "Renamed Study"})
    db = app.state.db_factory()
    try:
        assert import_project(db, root).name == "Renamed Study"
        db.commit()
    finally:
        db.close()
    assert client.get("/api/projects/1/info").json()["project_name"] == "Renamed Study"


@pytest.mark.skipif(not _FRONTEND_BUILT, reason="frontend build not found")
def test_the_html_export_carries_the_rename(study) -> None:
    _, _, client = study
    client.patch("/api/projects/1", json={"name": "Renamed Study"})
    resp = client.get("/api/projects/1/export")
    assert "Renamed Study" in resp.headers["content-disposition"]
    # The export embeds /info for the offline report's header.
    assert "Renamed Study" in resp.text


@pytest.mark.parametrize(
    ("sent", "status", "stored"),
    [
        ("", 422, None),
        ("   ", 422, None),
        ("  Acme  ", 200, "Acme"),
        # No cap and no character rule beyond the sidebar's: a stricter rule
        # would refuse the sidebar's name on every sync, for ever.
        ("x" * 300, 200, "x" * 300),
        ("日本語の調査 🏠", 200, "日本語の調査 🏠"),
    ],
)
def test_the_name_rule_is_the_sidebars(study, sent: str, status: int, stored: str | None) -> None:
    root, _, client = study
    before_info = client.get("/api/projects/1/info").json()["project_name"]
    before_meta = _metadata_name(root)

    resp = client.patch("/api/projects/1", json={"name": sent})

    assert resp.status_code == status
    after = client.get("/api/projects/1/info").json()["project_name"]
    if stored is None:
        assert after == before_info
        assert _metadata_name(root) == before_meta
    else:
        assert resp.json()["name"] == stored
        assert after == stored
        assert _metadata_name(root) == stored


def test_an_unchanged_name_writes_nothing(study) -> None:
    root, _, client = study
    client.patch("/api/projects/1", json={"name": "Renamed Study"})
    meta = root / "bristlenose-output" / ".bristlenose" / "intermediate" / "metadata.json"
    stamp = meta.stat().st_mtime_ns

    resp = client.patch("/api/projects/1", json={"name": "Renamed Study"})

    assert resp.json() == {"name": "Renamed Study", "changed": False}
    assert meta.stat().st_mtime_ns == stamp


def test_a_database_left_behind_is_healed(study) -> None:
    """metadata.json already right, the database not (a failure between the
    two writes, or a restored output): the next push heals it and says so."""
    root, app, client = study
    client.patch("/api/projects/1", json={"name": "Renamed Study"})
    db = app.state.db_factory()
    try:
        from bristlenose.server.models import Project

        db.get(Project, 1).name = "Old"
        db.commit()
    finally:
        db.close()

    resp = client.patch("/api/projects/1", json={"name": "Renamed Study"})

    assert resp.json() == {"name": "Renamed Study", "changed": True}
    assert client.get("/api/projects/1/info").json()["project_name"] == "Renamed Study"


def test_an_unknown_project_is_404(study) -> None:
    _, _, client = study
    assert client.patch("/api/projects/99", json={"name": "X"}).status_code == 404


def test_the_metadata_write_leaves_no_temp_file(study) -> None:
    root, _, client = study
    client.patch("/api/projects/1", json={"name": "Renamed Study"})
    intermediate = root / "bristlenose-output" / ".bristlenose" / "intermediate"
    assert not [p.name for p in intermediate.iterdir() if p.name.endswith(".tmp")]
