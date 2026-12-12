"""The refusal names who made a study newer, in the owner's words (plan step 6).

The words were approved on 12 Dec 2026 in docs/mockups/newer-study-refusal.html: a
release says to update with this install's own command, a .dmg beta says only that beta
or a later version opens it, a development build names its build and points at its
copy, and the other side's kind is named only when it differs. The Mac gets the facts
on one machine line and says it in its own words.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest
import typer

from bristlenose.server.db import StudyIsNewerError
from bristlenose.server.study_format import LastWriter
from bristlenose.utils.newer_study import desktop_facts, terminal_lines

OURS = "0.50.2"


def _exc(channel: str | None, version: str = "0.52.0", build: str = "",
         copy: Path | None = None) -> StudyIsNewerError:
    writer = None if channel is None else LastWriter(version, build, "ffffffffffff", channel)
    return StudyIsNewerError("This study's database is from a newer Bristlenose.", writer, copy)


@pytest.mark.parametrize(("writer", "reader", "expected"), [
    ("store", "brew", ["Bristlenose 0.52 for Mac last updated this project, and this version "
                       "(0.50.2) can’t open it.",
                       "Update with: brew upgrade cassiocassio/bristlenose/bristlenose"]),
    ("pipx", "pipx", ["Bristlenose 0.52 last updated this project, and this version (0.50.2) "
                      "can’t open it.", "Update with: pipx upgrade bristlenose"]),
    ("brew", "snap", ["Bristlenose 0.52 last updated this project, and this version (0.50.2) "
                      "can’t open it.", "Update with: sudo snap refresh bristlenose"]),
    ("uv", "uv", ["Bristlenose 0.52 last updated this project, and this version (0.50.2) "
                  "can’t open it.", "Update with: uv tool upgrade bristlenose"]),
    ("dmg", "pip", ["A beta of Bristlenose 0.52 for Mac updated this project, so only that "
                    "beta or a later version can open it."]),
    (None, "pip", ["A newer Bristlenose last updated this project, and this version (0.50.2) "
                   "can’t open it.", "Update with: pip install --upgrade bristlenose"]),
    ("pip", "source", ["Bristlenose 0.52 last updated this project, and this version (0.50.2) "
                       "can’t open it."]),
])
def test_the_terminal_says_who_and_what_to_do(
        writer: str | None, reader: str, expected: list[str]) -> None:
    assert terminal_lines(_exc(writer), reader, OURS) == expected


@pytest.mark.parametrize("channel", ["debug", "source"])
def test_a_development_build_names_its_build_and_its_copy(channel: str, tmp_path: Path) -> None:
    copy = tmp_path / "pre-upgrade-from-029.sqlite"
    lines = terminal_lines(_exc(channel, "0.50.0", "3f9c2a1", copy), "brew", OURS)
    assert lines == ["A development build (0.50.0, 3f9c2a1) last updated this project, and no "
                     "released Bristlenose can open it yet.",
                     "Its pre-upgrade copy is in .bristlenose."]
    # Without a copy that build made, the line about it is not said (row 11, screen 9).
    assert terminal_lines(_exc(channel, "0.50.0", "3f9c2a1"), "brew", OURS) == lines[:1]


def test_the_same_minor_keeps_the_patch() -> None:
    line = terminal_lines(_exc("brew", "0.50.3"), "brew", OURS)[0]
    assert line.startswith("Bristlenose 0.50.3 last updated")


def test_the_mac_gets_facts_not_sentences(tmp_path: Path) -> None:
    facts = desktop_facts(_exc("debug", "0.50.0", "3f9c2a1",
                               tmp_path / "pre-upgrade-from-029.sqlite"))
    assert facts == {"reason": "newer_study", "writer_kind": "development",
                     "writer_version": "0.50.0", "writer_build": "3f9c2a1",
                     "writer_on_mac": True, "copy": "pre-upgrade-from-029.sqlite"}
    assert desktop_facts(_exc(None))["writer_kind"] == "unknown"
    assert desktop_facts(_exc("pipx"))["writer_on_mac"] is False


def _newer_project(tmp_path: Path) -> Path:
    from bristlenose.server.db import get_engine, init_db

    project = tmp_path / "study"
    db = project / "bristlenose-output" / ".bristlenose" / "bristlenose.db"
    db.parent.mkdir(parents=True)
    engine = get_engine(f"sqlite:///{db}")
    init_db(engine)
    engine.dispose()
    con = sqlite3.connect(db)
    con.execute("UPDATE alembic_version SET version_num = 'zz_from_the_future'")
    con.execute("UPDATE study_format SET version = '0.99.0', build = 'abc', channel = 'store'")
    con.commit()
    con.close()
    return project


@pytest.mark.parametrize("door", ["serve", "run"])
def test_hosted_by_the_mac_it_sends_the_facts_and_exits_75(
        door: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str]) -> None:
    from bristlenose.cli import _create_admitted_app, _refuse_unsafe_study
    from bristlenose.utils.study_startup import STUDY_STARTUP_REFUSAL_EXIT_CODE

    monkeypatch.setenv("_BRISTLENOSE_HOSTED_BY_DESKTOP", "1")
    project = _newer_project(tmp_path)
    with pytest.raises(typer.Exit) as exit_info:
        if door == "serve":
            _create_admitted_app(project, False, False)
        else:
            _refuse_unsafe_study(project / "bristlenose-output")
    assert exit_info.value.exit_code == STUDY_STARTUP_REFUSAL_EXIT_CODE
    line = next(x for x in capsys.readouterr().out.splitlines()
                if x.startswith("@study-startup-refused "))
    facts = json.loads(line.removeprefix("@study-startup-refused "))
    assert (facts["reason"], facts["writer_kind"], facts["writer_version"],
            facts["writer_on_mac"]) == ("newer_study", "release", "0.99.0", True)


def test_in_the_terminal_it_says_it_and_exits_2(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str]) -> None:
    from bristlenose.cli import _refuse_unsafe_study

    monkeypatch.delenv("_BRISTLENOSE_HOSTED_BY_DESKTOP", raising=False)
    with pytest.raises(typer.Exit) as exit_info:
        _refuse_unsafe_study(_newer_project(tmp_path) / "bristlenose-output")
    assert exit_info.value.exit_code == 2
    out = " ".join(capsys.readouterr().out.split())
    assert "Bristlenose 0.99 for Mac last updated this project" in out
    assert "@study-startup-refused" not in out
