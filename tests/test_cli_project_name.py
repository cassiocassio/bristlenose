"""The CLI keeps a project's name, and `-p` renames it, report included.

Before 5 Dec 2026, `run` without `-p` reset `metadata.json` to the input
folder's name on every run, and `run -p New` renamed the report file on disk
but not the report itself: the importer heals `projects.name` only from
`"Untitled"` (`bristlenose/server/gotchas.md`). Design:
`docs/design-project-name.md` § "CLI renames".

Drives the real `run` command into the real `Pipeline.run`, which is stopped
just after it writes `metadata.json`, then imports the result with the real
importer, so the outcome checked is the name the report would show.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from sqlalchemy.orm import Session
from typer.testing import CliRunner

from bristlenose.cli import app
from bristlenose.server.db import create_session_factory, get_engine, init_db
from bristlenose.server.importer import import_project
from bristlenose.stages.s12_render_output import write_pipeline_metadata


class _StopAfterMetadataError(Exception):
    """Raised by the first thing `Pipeline.run` does after writing metadata."""


@pytest.fixture
def runner(monkeypatch: pytest.MonkeyPatch) -> CliRunner:
    """Reach `Pipeline.run` with no keychain, preflight or API-key call, as
    `tests/test_cli_output_backup_wiring.py` does, and stop it once
    `metadata.json` is written."""
    monkeypatch.setattr("bristlenose.cli._print_header", lambda *a, **k: None)
    monkeypatch.setattr("bristlenose.cli._build_estimator", lambda *a, **k: (None, None))
    monkeypatch.setattr("bristlenose.config._populate_keys_from_keychain", lambda s: s)
    monkeypatch.setattr("bristlenose.cli._maybe_guide_provider_setup", lambda s: None)
    monkeypatch.setattr("bristlenose.cli._maybe_auto_doctor", lambda s, c: True)
    monkeypatch.setattr("bristlenose.preflight.api_key.preflight_api_key", lambda **kw: None)

    def _stop(*_a: object, **_k: object) -> None:
        raise _StopAfterMetadataError

    monkeypatch.setattr("bristlenose.pipeline.set_aside_unreadable", _stop)
    return CliRunner()


@pytest.fixture
def db() -> Session:
    engine = get_engine("sqlite://")
    init_db(engine)
    session = create_session_factory(engine)()
    try:
        yield session
    finally:
        session.close()


def _run(runner: CliRunner, input_dir: Path, *extra: str) -> None:
    result = runner.invoke(app, ["run", str(input_dir), "--no-serve", *extra])
    assert isinstance(result.exception, _StopAfterMetadataError), result.output


def _metadata(input_dir: Path) -> dict[str, object]:
    path = input_dir / "bristlenose-output" / ".bristlenose" / "intermediate" / "metadata.json"
    return json.loads(path.read_text(encoding="utf-8"))


def _study(tmp_path: Path, stored_name: str | None = None) -> Path:
    """An interview folder, analysed before under ``stored_name`` if given."""
    input_dir = tmp_path / "interviews"
    input_dir.mkdir()
    if stored_name is not None:
        write_pipeline_metadata(input_dir / "bristlenose-output", stored_name)
    return input_dir


def test_a_first_run_takes_the_folders_name(runner: CliRunner, tmp_path: Path) -> None:
    input_dir = _study(tmp_path)
    _run(runner, input_dir)
    assert _metadata(input_dir) == {"project_name": "interviews"}


def test_a_run_without_p_keeps_the_stored_name(runner: CliRunner, tmp_path: Path) -> None:
    input_dir = _study(tmp_path, "Q1 usability study")
    _run(runner, input_dir)
    assert _metadata(input_dir) == {"project_name": "Q1 usability study"}


def test_run_p_renames_the_report(runner: CliRunner, tmp_path: Path, db: Session) -> None:
    input_dir = _study(tmp_path, "Q1 usability study")
    assert import_project(db, input_dir).name == "Q1 usability study"

    _run(runner, input_dir, "-p", "Checkout study")

    assert _metadata(input_dir)["project_name"] == "Checkout study"
    assert import_project(db, input_dir).name == "Checkout study"


def test_a_later_run_without_p_keeps_the_rename_for_the_import(
    runner: CliRunner, tmp_path: Path, db: Session,
) -> None:
    """Two runs before the serve next imports: the second must not drop the
    first's rename on its way to the report."""
    input_dir = _study(tmp_path, "Q1 usability study")
    assert import_project(db, input_dir).name == "Q1 usability study"

    _run(runner, input_dir, "-p", "Checkout study")
    _run(runner, input_dir)

    assert import_project(db, input_dir).name == "Checkout study"


def test_a_blank_p_is_refused_and_nothing_is_written(tmp_path: Path) -> None:
    input_dir = _study(tmp_path, "Q1 usability study")
    result = CliRunner().invoke(app, ["run", str(input_dir), "--no-serve", "-p", "   "])
    assert result.exit_code == 2, result.output
    assert "A project name cannot be empty." in " ".join(result.output.split())
    assert _metadata(input_dir) == {"project_name": "Q1 usability study"}


def test_clean_keeps_the_stored_name_it_moves_aside(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`--clean` stashes the folder that holds the stored name; the run still
    uses the stored name. Stops at `load_settings`, which comes before the
    stash, so this pins the name, not where the read sits."""
    input_dir = _study(tmp_path, "Q1 usability study")
    out = input_dir / "bristlenose-output"
    (out / "bristlenose-q1-usability-study-report.html").write_text("old", encoding="utf-8")

    seen: dict[str, object] = {}

    class _StopError(Exception):
        pass

    def _capture(**kwargs: object) -> None:
        seen.update(kwargs)
        raise _StopError

    monkeypatch.setattr("bristlenose.cli.load_settings", _capture)
    result = CliRunner().invoke(app, ["run", str(input_dir), "--clean", "--yes", "--no-serve"])
    assert isinstance(result.exception, _StopError), result.output
    assert seen["project_name"] == "Q1 usability study"


def test_analyze_p_renames_the_report(
    runner: CliRunner, tmp_path: Path, db: Session, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`analyze` shares `run`'s rule and writes the same flag."""
    input_dir = _study(tmp_path, "Q1 usability study")
    raw = input_dir / "bristlenose-output" / "transcripts-raw"
    raw.mkdir()
    assert import_project(db, input_dir).name == "Q1 usability study"

    def _stop(*_a: object, **_k: object) -> None:
        raise _StopAfterMetadataError

    monkeypatch.setattr("bristlenose.pipeline.load_transcripts_from_dir", _stop)
    result = runner.invoke(app, ["analyze", str(raw), "-p", "Checkout study"])
    assert isinstance(result.exception, _StopAfterMetadataError), result.output

    assert import_project(db, input_dir).name == "Checkout study"
