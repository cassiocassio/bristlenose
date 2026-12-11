"""A study holding a file from a newer Bristlenose is refused untouched (plan step 4b).

``refuse_a_newer_study`` used to read only the databases. A study can be newer in its
files too: ``study.json`` at a ``schema`` this build doesn't know read as absent, so an
older build could mint the study a new id (R7), and a newer ``sessions.json`` or
manifest would be rewritten by a build that can't read it. Every versioned study file
the register (``bristlenose/data/persisted-files.json``) marks ``on_newer: refuse`` is
now probed before anything is written, the same way and at the same moment as the
database (``docs/design-schema-evolution.md`` R9, plan step 4b).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import tests.study_corpus as sc
from bristlenose import persisted_register

_RESEARCHER_KINDS = {"researcher-work", "identity", "paid-to-rebuild"}


def _register() -> dict:
    return json.loads(persisted_register.REGISTER_PATH.read_text(encoding="utf-8"))


def _refused() -> list[persisted_register.VersionedFile]:
    return list(persisted_register.refused_when_newer())


def _write(path: Path, field: str, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.suffix == ".jsonl":
        path.write_text(json.dumps({"event": "run_started", field: 1}) + "\n"
                        + json.dumps({"event": "run_completed", field: value}) + "\n",
                        encoding="utf-8")
    else:
        path.write_text(json.dumps({field: value, "other": "kept"}), encoding="utf-8")


def _concrete(pattern: str) -> str:
    return pattern.replace("**/", "").replace("*", "s1")


def _study(tmp_path: Path) -> Path:
    """The newest archived study, laid out as a project folder."""
    project = tmp_path / "study"
    project.mkdir()
    sc.place(sc.fixtures()[-1], project)
    return project


def _snapshot(root: Path) -> dict[str, bytes]:
    return {str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


# ── What the register says ──────────────────────────────────────────────────


def test_every_study_version_says_what_a_newer_one_gets() -> None:
    """A versioned study file declares its outcome; work, identity and paid files refuse.

    R7: an unknown or newer version gets an explicit outcome, never "the file isn't
    there". A free-to-rebuild cache may rebuild or ignore a newer one; anything whose
    loss loses work, splits identity or re-pays must stop the older build.
    """
    problems = []
    for e in _register()["entries"]:
        if e["scope"] != "study":
            continue
        versions = [("version", e["version"])] if e.get("version") else []
        versions += list((e.get("versions") or {}).items())
        for label, v in versions:
            if "derived" in v:
                continue  # the database: refused by study_format.probe
            outcome = v.get("on_newer")
            if outcome not in ("refuse", "rebuild", "ignore"):
                problems.append(f"{e['id']} {label}: on_newer {outcome!r}")
            elif e["kind"] in _RESEARCHER_KINDS and outcome != "refuse":
                problems.append(f"{e['id']} {label}: a {e['kind']} file must refuse a newer one")
    assert not problems, problems


def test_every_refusing_version_in_the_register_is_probed() -> None:
    """What the register marks ``refuse`` is exactly what the probe reads, file for file.

    The parametrised tests below iterate the probe's own list, so an entry it dropped
    would just be one test fewer; this compares it with the register independently.
    """
    marked = set()
    for e in _register()["entries"]:
        if isinstance(e.get("version"), dict) and e["version"].get("on_newer") == "refuse":
            marked |= {(e["id"], p) for p in e["paths"]}
        for name, v in (e.get("versions") or {}).items():
            if v.get("on_newer") == "refuse":
                marked |= {(e["id"], p) for p in e["paths"] if p.endswith("/" + name)}
    assert marked == {(vf.entry, vf.pattern) for vf in _refused()}
    assert {".bristlenose/study.json", ".bristlenose/sessions.json"} <= {p for _, p in marked}


def test_a_refusing_entry_the_probe_cannot_read_is_an_error(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A ``versions`` key no path ends in would drop out silently; it raises instead."""
    reg = _register()
    stage = next(e for e in reg["entries"] if e["id"] == "stage-outputs-paid")
    stage["paths"] = [p.replace("discussion.json", "discussion-v2.json") for p in stage["paths"]]
    broken = tmp_path / "register.json"
    broken.write_text(json.dumps(reg), encoding="utf-8")
    monkeypatch.setattr(persisted_register, "REGISTER_PATH", broken)
    persisted_register.refused_when_newer.cache_clear()
    try:
        with pytest.raises(ValueError, match="discussion.json"):
            persisted_register.refused_when_newer()
    finally:
        persisted_register.refused_when_newer.cache_clear()


def test_a_torn_line_does_not_hide_a_newer_event(tmp_path: Path) -> None:
    """A crash mid-write leaves a torn line; the newer line after it is still seen."""
    from bristlenose.server.db import StudyIsNewerError, refuse_a_newer_study

    out = tmp_path / "bristlenose-output"
    events = next(vf for vf in _refused() if vf.pattern.endswith(".jsonl"))
    path = out / events.pattern
    path.parent.mkdir(parents=True)
    path.write_bytes(b'{"event": "run_started", "schema_ver\xe2\x80\n'
                     + json.dumps({"event": "x", events.field: events.current + 1}).encode()
                     + b"\n")
    with pytest.raises(StudyIsNewerError):
        refuse_a_newer_study(out)


# ── The refusal, file by file ────────────────────────────────────────────────


@pytest.mark.parametrize("vf", _refused(), ids=lambda vf: vf.pattern)
def test_a_newer_file_refuses_the_study_untouched(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, vf: persisted_register.VersionedFile
) -> None:
    """Serve start refuses, before crash recovery or the startup check, and writes nothing."""
    from bristlenose.output_paths import project_output_dir
    from bristlenose.server.app import create_app
    from bristlenose.server.db import StudyIsNewerError
    from bristlenose.utils import output_backup, study_startup

    project = _study(tmp_path)
    out = project_output_dir(project)
    _write(out / _concrete(vf.pattern), vf.field, vf.current + 1)

    def must_not_run(_out: Path) -> None:
        raise AssertionError("ran before the newer study was refused")

    monkeypatch.setattr(study_startup, "require_study_startup", must_not_run)
    monkeypatch.setattr(output_backup, "reclaim_after_crash", must_not_run)
    before = _snapshot(tmp_path)
    with pytest.raises(StudyIsNewerError):
        create_app(project_dir=project)
    assert _snapshot(tmp_path) == before


@pytest.mark.parametrize("vf", _refused(), ids=lambda vf: vf.pattern)
def test_the_current_version_and_an_older_one_are_let_through(
        tmp_path: Path, vf: persisted_register.VersionedFile) -> None:
    from bristlenose.server.db import refuse_a_newer_study

    out = tmp_path / "bristlenose-output"
    for version in (vf.current, vf.current - 1):
        _write(out / _concrete(vf.pattern), vf.field, version)
        refuse_a_newer_study(out)  # does not raise


@pytest.mark.parametrize("content", [
    "{not json", '{"schema": "two"}', '{"schema": true}', "[]", '{"no_version": 1}',
])
def test_a_file_it_cannot_read_is_left_to_its_reader(tmp_path: Path, content: str) -> None:
    """Only a version this build can see is newer counts; the rest is the reader's to judge."""
    from bristlenose.server.db import refuse_a_newer_study

    out = tmp_path / "bristlenose-output"
    (out / ".bristlenose").mkdir(parents=True)
    (out / ".bristlenose" / "study.json").write_text(content, encoding="utf-8")
    refuse_a_newer_study(out)  # does not raise


def test_a_newer_file_in_the_set_aside_tree_refuses_too(tmp_path: Path) -> None:
    """A crashed Re-analyse's set-aside tree is a newer build's to recover, as for the database."""
    from bristlenose.server.db import StudyIsNewerError, refuse_a_newer_study
    from bristlenose.utils.output_backup import backup_path_for

    out = tmp_path / "bristlenose-output"
    out.mkdir()
    marker = next(vf for vf in _refused() if vf.pattern == ".bristlenose/study.json")
    _write(backup_path_for(out) / marker.pattern, marker.field, marker.current + 1)
    with pytest.raises(StudyIsNewerError):
        refuse_a_newer_study(out)


def test_the_cli_says_update_for_a_newer_file(tmp_path: Path) -> None:
    """``run`` and ``serve`` share the refusal and its one line, and exit 2."""
    import typer

    from bristlenose import cli

    out = tmp_path / "bristlenose-output"
    marker = next(vf for vf in _refused() if vf.pattern == ".bristlenose/sessions.json")
    _write(out / marker.pattern, marker.field, marker.current + 1)
    with pytest.raises(typer.Exit) as exited:
        cli._refuse_unsafe_study(out)
    assert exited.value.exit_code == 2
