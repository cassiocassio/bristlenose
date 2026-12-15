"""Every released version of each researcher-work or identity file reads, with every value.

Plan step 4c of ``docs/design-schema-evolution.md``. Each fixture under
``tests/fixtures/file-corpus/<kind>/`` was written by a released version's own writer
(``scripts/build-file-corpus.py``), at every tag where that writer changed. The rulebook
settled that no file is rewritten when a study opens: each reader accepts every released
version, forever, and writes the current one when it next saves. These tests are what
holds that: today's reader on each fixture keeps every value the old release wrote, and a
save then writes the current version without losing one.

When one goes red, today's reader is wrong, not the fixture.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
CORPUS = ROOT / "tests" / "fixtures" / "file-corpus"


def _fixtures(kind: str) -> list[Path]:
    return sorted(d for d in (CORPUS / kind).iterdir() if (d / "fixture.json").is_file())


def _meta(fixture: Path) -> dict:
    return json.loads((fixture / "fixture.json").read_text(encoding="utf-8"))


def _place(fixture: Path, tmp_path: Path) -> Path:
    """A copy of the fixture's study, so nothing a test does reaches the corpus."""
    study = tmp_path / "study"
    shutil.copytree(fixture, study, ignore=shutil.ignore_patterns("fixture.json"))
    return study


# --- sessions.json ----------------------------------------------------------------------
#
# The builder ran each release twice on one study (a plain transcript, a Zoom web-portal
# video and transcript, an audio file, the same name in two subfolders; a role flip and a
# session with no participant on the second run). Today's run on the same recordings is
# compared with what the release recorded, recording by recording.


def _today_run(fixture: Path, tmp_path: Path):  # noqa: ANN202
    """Load the old registry and run today's ingest and numbering on the same recordings.

    The recordings are touched to now first, so today can only read a worse or equal
    start from them than one the old release stored (a fresh clone does the same).
    """
    import os
    import time

    from bristlenose.session_registry import SessionRegistry
    from bristlenose.stages.s01_ingest import discover_files, group_into_sessions

    study = _place(fixture, tmp_path)
    out, inp = study / "bristlenose-output", study / "input"
    # Re-created, not just touched: a copy keeps the builder's creation date on APFS, and
    # a stored start equal to today's would make the tie rule untestable (review).
    now = time.time()
    for f in [f for f in inp.rglob("*") if f.is_file()]:
        data = f.read_bytes()
        f.unlink()
        f.write_bytes(data)
        os.utime(f, (now, now))
    old = json.loads((out / ".bristlenose" / "sessions.json").read_text(encoding="utf-8"))
    found = discover_files(inp)
    files = found[0] if isinstance(found, tuple) else found
    reg = SessionRegistry.load(out)
    sessions = reg.apply(group_into_sessions(files), inp)
    reg.settle_starts(sessions, inp)
    today = {f.path.relative_to(inp).as_posix(): s.session_id for s in sessions for f in s.files}
    return old, _meta(fixture)["result"], reg, sessions, today, inp


def _unchanged_groups(expected: dict, sessions, inp: Path) -> list[tuple[str, str]]:  # noqa: ANN001
    """(old sid, today's sid) for each session grouped today exactly as the release did."""
    old_groups: dict[str, set[str]] = {}
    for name, sid in expected["sid_by_file"].items():
        old_groups.setdefault(sid, set()).add(name)
    pairs = []
    for s in sessions:
        names = {f.path.relative_to(inp).as_posix() for f in s.files}
        olds = {expected["sid_by_file"][n] for n in names}
        if len(olds) == 1 and old_groups[next(iter(olds))] == names:
            pairs.append((next(iter(olds)), s.session_id))
    return pairs


@pytest.mark.parametrize("fixture", _fixtures("sessions"), ids=lambda p: p.name)
def test_a_session_grouped_as_before_keeps_its_number_speakers_pins_and_start(
        fixture: Path, tmp_path: Path) -> None:
    old, expected, reg, sessions, _today, inp = _today_run(fixture, tmp_path)
    pairs = _unchanged_groups(expected, sessions, inp)
    assert pairs, "no session is grouped as before: the fixture tests nothing"
    for old_sid, sid in pairs:
        assert sid == old_sid, f"a session grouped as before was renumbered {old_sid}→{sid}"
        assert reg.speakers_for(sid) == expected["speakers"][old_sid]
        if old_sid in (old.get("pins") or {}):
            assert {label: pin.to_json() for label, pin in reg.pins[sid].items()} == (
                old["pins"][old_sid])
        if old_sid in (old.get("starts") or {}):
            assert reg.starts[sid] == old["starts"][old_sid], (
                f"{sid}'s stored start was replaced by this run's equal or worse one")
    assert reg.participants_issued == old["participants_issued"]


@pytest.mark.parametrize("fixture", _fixtures("sessions"), ids=lambda p: p.name)
def test_a_regrouped_session_keeps_its_recordings_number(
        fixture: Path, tmp_path: Path) -> None:
    """A recording keeps the number it had, whatever else joined or left its session.

    The rule commit c93ef9161 stated for Zoom's pair: the stray transcript folds into the
    video's session. Where a session gained files, it is the recording's number; where one
    split, one part keeps it.
    """
    _old, expected, _reg, sessions, _today, inp = _today_run(fixture, tmp_path)
    media = {".mp4", ".m4a", ".mov", ".wav", ".mp3"}
    for s in sessions:
        names = [f.path.relative_to(inp).as_posix() for f in s.files]
        anchors = [n for n in names if Path(n).suffix in media] or names
        olds = {expected["sid_by_file"][n] for n in anchors}
        if len(olds) == 1:
            old_sid = next(iter(olds))
            holders = [t for t in sessions
                       if any(expected["sid_by_file"][f.path.relative_to(inp).as_posix()] == old_sid
                              for f in t.files)]
            if len(holders) == 1:
                assert s.session_id == old_sid, (
                    f"{names} had {old_sid} and now has {s.session_id}")
            else:  # one session split in two: one part keeps the number
                assert old_sid in {t.session_id for t in holders}, (
                    f"{old_sid} split and neither part kept its number")
    # A session merged into another (a stray transcript folding into its video's) may
    # leave no session behind: its number stays reserved (the save test checks that).


@pytest.mark.parametrize("fixture", _fixtures("sessions"), ids=lambda p: p.name)
def test_a_run_on_an_old_registry_saves_the_current_version_dropping_no_curation(
        fixture: Path, tmp_path: Path) -> None:
    """load, apply, settle and save, as a run does; then every old number's work is there."""
    from bristlenose.session_registry import REGISTRY_VERSION, SessionRegistry

    old, _expected, reg, _sessions, _today, _inp = _today_run(fixture, tmp_path)
    reg.save()
    out = reg.path.parent.parent
    new = json.loads(reg.path.read_text(encoding="utf-8"))
    again = SessionRegistry.load(out)
    assert new["version"] == REGISTRY_VERSION
    reserved = set(new["sessions"].values())
    for sid, labels in old["speakers"].items():
        assert sid in reserved, f"{sid}'s number is no longer reserved"
        for label, code in labels.items():
            assert again.speakers_for(sid).get(label) == code, f"{sid} lost {label!r}"
    for sid, pins in (old.get("pins") or {}).items():
        for label, pin in pins.items():
            assert again.pins[sid][label].to_json() == pin
    for sid, start in (old.get("starts") or {}).items():
        assert again.starts.get(sid) == start, f"{sid}'s stored start changed or was dropped"
    assert again.participants_issued >= old["participants_issued"]


def test_every_registry_version_today_reads_has_a_released_fixture() -> None:
    from bristlenose.session_registry import _READABLE_VERSIONS, REGISTRY_VERSION

    versions = {json.loads((f / "bristlenose-output" / ".bristlenose" / "sessions.json")
                           .read_text(encoding="utf-8"))["version"]
                for f in _fixtures("sessions")}
    assert versions == set(_READABLE_VERSIONS) == set(range(1, REGISTRY_VERSION + 1))


# --- study.json -------------------------------------------------------------------------


@pytest.mark.parametrize("fixture", _fixtures("study-marker"), ids=lambda p: p.name)
def test_an_old_study_marker_keeps_its_identity(fixture: Path, tmp_path: Path) -> None:
    from bristlenose import study_marker

    out = _place(fixture, tmp_path) / "bristlenose-output"
    old = json.loads((out / ".bristlenose" / "study.json").read_text(encoding="utf-8"))
    assert study_marker.read(out) == old["study_id"]
    assert study_marker.copied_from(out) == old["copied_from"]


@pytest.mark.parametrize("fixture", _fixtures("study-marker"), ids=lambda p: p.name)
def test_an_old_study_marker_is_never_reminted(fixture: Path, tmp_path: Path) -> None:
    """Minting a new id for an old study splits it in two in the Mac's sidebar."""
    from bristlenose import study_marker

    out = _place(fixture, tmp_path) / "bristlenose-output"
    path = out / ".bristlenose" / "study.json"
    before = path.read_bytes()
    old = json.loads(before)
    assert study_marker.read_or_mint(out, minted_by="run") == old["study_id"]
    assert path.read_bytes() == before


# --- people.yaml ------------------------------------------------------------------------


@pytest.mark.parametrize("fixture", _fixtures("people"), ids=lambda p: p.name)
def test_an_old_people_file_keeps_every_name_the_researcher_gave(
        fixture: Path, tmp_path: Path) -> None:
    """Every editable value survives today's read and today's write."""
    from bristlenose.people import load_people_file, write_people_file

    out = _place(fixture, tmp_path) / "bristlenose-output"
    old = yaml.safe_load((out / "people.yaml").read_text(encoding="utf-8"))
    people = load_people_file(out)
    assert people is not None
    assert set(people.participants) == set(old["participants"])
    for pid, entry in old["participants"].items():
        editable = people.participants[pid].editable.model_dump()
        for name, value in entry["editable"].items():
            assert editable.get(name) == value, f"{pid}.editable.{name} lost on read"

    # The reader that puts names into the app swallows a failure and imports none.
    from bristlenose.server.importer import _load_people_for_import

    imported = _load_people_for_import(out)
    assert imported is not None, "serve's import read no names from this file"
    # Every field the importer carries, named here, so a reader that returns less fails.
    for pid, entry in old["participants"].items():
        for name in ("full_name", "short_name", "role", "persona", "notes"):
            assert imported[pid][name] == entry["editable"].get(name, ""), (
                f"{pid}.{name} lost on import")

    write_people_file(people, out)
    again = yaml.safe_load((out / "people.yaml").read_text(encoding="utf-8"))
    for pid, entry in old["participants"].items():
        for name, value in entry["editable"].items():
            assert again["participants"][pid]["editable"][name] == value, (
                f"{pid}.editable.{name} lost on save")


# --- coverage ---------------------------------------------------------------------------


def _local_tags() -> list[str]:
    try:
        out = subprocess.run(["git", "-C", str(ROOT), "tag", "--list", "v*"],
                             capture_output=True, text=True, timeout=30, check=True).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    return out.split()


def test_every_release_that_changed_a_writer_has_a_fixture(
        monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    """After a release is tagged, a changed writer's file is archived before anything else.

    CI's checkout has no tags, so this runs where tags exist: the maintainer's machine.
    """
    if not _local_tags():
        pytest.skip("no release tags in this checkout (CI's shallow clone)")
    import importlib.util
    import sys

    spec = importlib.util.spec_from_file_location(
        "bn_build_file_corpus", ROOT / "scripts" / "build-file-corpus.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    monkeypatch.setattr(sys, "argv", ["build-file-corpus.py", "--check"])
    code = mod.main()
    assert code == 0, (capsys.readouterr().out
                       + "Run `.venv/bin/python scripts/build-file-corpus.py` and commit "
                       "tests/fixtures/file-corpus/")


#: The frozen module's bytes. The test below compares it with each release, but needs the
#: tags, which CI's shallow checkout lacks; this hash fails anywhere if the file changes.
_FROZEN_RULES_DIGEST = "662087543d6dfd88e9623859faa9360c85350f6e6434409be7054aec45bf8258"


def test_the_frozen_key_rules_never_change() -> None:
    import hashlib

    import bristlenose.session_keys_v037 as frozen

    data = Path(frozen.__file__).read_bytes().replace(b"\r\n", b"\n")  # a Windows checkout
    assert hashlib.sha256(data).hexdigest() == _FROZEN_RULES_DIGEST, (
        "bristlenose/session_keys_v037.py is frozen: it must stay what 0.33.0 to 0.37.0 "
        "shipped (open decision 10)")


@pytest.mark.parametrize("tag", ["v0.33.0", "v0.34.0", "v0.35.0", "v0.36.0", "v0.37.0"])
def test_the_frozen_key_rules_are_what_each_release_shipped(tag: str) -> None:
    """``session_keys_v037`` is a record: every definition in it is the tag's, verbatim."""
    import ast

    if tag not in _local_tags():
        pytest.skip(f"{tag} is not in this clone")
    shipped = subprocess.run(
        ["git", "-C", str(ROOT), "show", f"{tag}:bristlenose/stages/s01_ingest.py"],
        capture_output=True, text=True, timeout=30, check=True).stdout
    frozen = (ROOT / "bristlenose" / "session_keys_v037.py").read_text(encoding="utf-8")

    def definitions(src: str) -> dict[str, str]:
        out = {}
        for node in ast.parse(src).body:
            if isinstance(node, ast.FunctionDef):
                out[node.name] = ast.get_source_segment(src, node)
            elif isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
                out[node.targets[0].id] = ast.get_source_segment(src, node)
        return out

    mine, theirs = definitions(frozen), definitions(shipped)
    assert mine, "the frozen module defines nothing"
    for name, source in mine.items():
        assert theirs.get(name) == source, f"{name} is not {tag}'s"
