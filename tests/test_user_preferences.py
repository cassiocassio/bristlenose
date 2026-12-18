"""The researcher-wide preferences file and the Anonymise resolver (slice 1).

docs/design-user-preferences.md. Every test runs with its own ``XDG_CONFIG_HOME``
(``tests/conftest.py`` ``_isolate_machine_config``), so the file here is never the
developer's own.
"""

from __future__ import annotations

import json
import os
import stat
from pathlib import Path

import pytest

from bristlenose import preferences
from bristlenose.preferences import (
    PREFERENCES_VERSION,
    PreferencesNotWritableError,
    preferences_path,
    read_preferences,
    resolve_anonymise,
    seed_anonymise_if_absent,
    write_preference,
)
from bristlenose.server.app import create_app
from tests.conftest import AuthTestClient

_FIXTURE_DIR = Path(__file__).parent / "fixtures" / "smoke-test" / "input"


def _write_raw(text: str) -> Path:
    path = preferences_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


# ── The file ────────────────────────────────────────────────────────────────


class TestFile:
    def test_it_lives_in_the_user_config_folder(self) -> None:
        assert preferences_path() == Path(os.environ["XDG_CONFIG_HOME"]) / "bristlenose" / (
            "preferences.json"
        )

    def test_no_file_reads_as_nothing_stored(self) -> None:
        assert read_preferences() == {}

    def test_a_write_is_versioned_and_owner_only(self) -> None:
        write_preference("anonymise", True)
        path = preferences_path()
        assert json.loads(path.read_text(encoding="utf-8")) == {
            "version": PREFERENCES_VERSION, "anonymise": True,
        }
        if os.name == "posix":
            assert stat.S_IMODE(path.stat().st_mode) == 0o600

    def test_a_write_keeps_keys_this_build_does_not_know(self) -> None:
        _write_raw(json.dumps({"version": 1, "anonymise": False, "later": {"x": 1}}))
        write_preference("anonymise", True)
        data = json.loads(preferences_path().read_text(encoding="utf-8"))
        assert data == {"version": 1, "anonymise": True, "later": {"x": 1}}

    def test_a_newer_file_is_read_but_never_rewritten(self) -> None:
        """Schema evolution R7: an older build never rewrites a newer file."""
        raw = json.dumps({"version": PREFERENCES_VERSION + 1, "anonymise": True, "new": 1})
        path = _write_raw(raw)
        assert resolve_anonymise() is True
        with pytest.raises(PreferencesNotWritableError):
            write_preference("anonymise", False)
        assert path.read_text(encoding="utf-8") == raw

    @pytest.mark.parametrize(
        "raw",
        ["{not json", "[]", '{"version": "one", "anonymise": false}', '{"anonymise": "no"}'],
    )
    def test_an_unreadable_file_withholds_names_and_is_never_saved_over(self, raw) -> None:
        """Only someone who chose has a file, so a damaged one fails toward no names."""
        path = _write_raw(raw)
        assert resolve_anonymise() is True
        with pytest.raises(PreferencesNotWritableError):
            write_preference("anonymise", False)
        assert path.read_text(encoding="utf-8") == raw


# ── Resolution ──────────────────────────────────────────────────────────────


class TestResolve:
    def test_default_is_off(self) -> None:
        assert resolve_anonymise() is False

    def test_the_stored_value_governs(self) -> None:
        write_preference("anonymise", True)
        assert resolve_anonymise() is True
        write_preference("anonymise", False)
        assert resolve_anonymise() is False

    def test_an_explicit_override_wins_both_ways(self) -> None:
        write_preference("anonymise", True)
        assert resolve_anonymise(override=False) is False
        write_preference("anonymise", False)
        assert resolve_anonymise(override=True) is True

    @pytest.mark.parametrize(("env", "stored", "expected"), [("1", False, True), ("0", True, False)])
    def test_the_mac_carrier_wins_over_the_file(self, env, stored, expected, monkeypatch) -> None:
        write_preference("anonymise", stored)
        monkeypatch.setenv("BRISTLENOSE_MCP_ANONYMISE", env)
        assert resolve_anonymise() is expected

    def test_a_hosted_serve_never_reads_the_file(self, monkeypatch) -> None:
        """The Mac passes the real HOME, so a dev sidecar could reach the CLI's file."""
        write_preference("anonymise", True)
        monkeypatch.setenv("_BRISTLENOSE_HOSTED_BY_DESKTOP", "1")
        assert resolve_anonymise() is False

    def test_a_change_is_seen_without_a_restart(self) -> None:
        """Read on every resolve: two serves (two studies) see one choice."""
        assert resolve_anonymise() is False
        write_preference("anonymise", True)
        assert resolve_anonymise() is True


# ── Seeding from a study's old per-project flag ─────────────────────────────


class TestSeed:
    def test_a_flagged_study_seeds_on_once(self) -> None:
        assert seed_anonymise_if_absent(project_flag=True) is True
        assert read_preferences()["anonymise"] is True
        assert seed_anonymise_if_absent(project_flag=True) is False

    def test_an_unflagged_study_writes_nothing(self) -> None:
        assert seed_anonymise_if_absent(project_flag=False) is False
        assert not preferences_path().exists()

    def test_a_stored_off_beats_a_flagged_study(self) -> None:
        write_preference("anonymise", False)
        assert seed_anonymise_if_absent(project_flag=True) is False
        assert resolve_anonymise() is False

    def test_an_unreadable_file_is_left_alone(self) -> None:
        path = _write_raw("{broken")
        assert seed_anonymise_if_absent(project_flag=True) is False
        assert path.read_text(encoding="utf-8") == "{broken"

    def test_a_hosted_serve_never_seeds(self, monkeypatch) -> None:
        monkeypatch.setenv("_BRISTLENOSE_HOSTED_BY_DESKTOP", "1")
        monkeypatch.setenv("BRISTLENOSE_MCP_ANONYMISE", "0")
        assert seed_anonymise_if_absent(project_flag=True) is False
        assert not preferences_path().exists()

    def test_opening_a_flagged_study_seeds_the_global(self, tmp_path: Path) -> None:
        """The wiring: a serve started on a study whose agent flag is on."""
        from bristlenose.server.models import Project

        db_url = f"sqlite:///{tmp_path / 'study.db'}"
        first = create_app(project_dir=_FIXTURE_DIR, dev=True, db_url=db_url)
        db = first.state.db_factory()
        try:
            db.query(Project).one().mcp_anonymise = True
            db.commit()
        finally:
            db.close()
        assert not preferences_path().exists()

        create_app(project_dir=_FIXTURE_DIR, dev=True, db_url=db_url)
        assert read_preferences()["anonymise"] is True


# ── The agent switch, merged ────────────────────────────────────────────────


class TestAgentSettingsAreTheGlobal:
    def test_a_write_in_one_study_is_seen_by_another(self) -> None:
        a = AuthTestClient(create_app(project_dir=_FIXTURE_DIR, dev=True, db_url="sqlite://"))
        b = AuthTestClient(create_app(project_dir=_FIXTURE_DIR, dev=True, db_url="sqlite://"))
        assert b.get("/api/projects/1/agent-settings").json() == {"anonymise": False}
        assert a.put("/api/projects/1/agent-settings", json={"anonymise": True}).status_code == 200
        assert b.get("/api/projects/1/agent-settings").json() == {"anonymise": True}
        assert read_preferences()["anonymise"] is True

    def test_a_hosted_serve_refuses_the_write(self, monkeypatch) -> None:
        client = AuthTestClient(create_app(project_dir=_FIXTURE_DIR, dev=True, db_url="sqlite://"))
        monkeypatch.setenv("_BRISTLENOSE_HOSTED_BY_DESKTOP", "1")
        monkeypatch.setenv("BRISTLENOSE_MCP_ANONYMISE", "0")
        assert client.put(
            "/api/projects/1/agent-settings", json={"anonymise": True}
        ).status_code == 409
        assert not preferences_path().exists()

    def test_an_unwritable_file_refuses_the_write(self) -> None:
        _write_raw("{broken")
        client = AuthTestClient(create_app(project_dir=_FIXTURE_DIR, dev=True, db_url="sqlite://"))
        assert client.put(
            "/api/projects/1/agent-settings", json={"anonymise": False}
        ).status_code == 409


def test_the_module_never_reads_the_instance_database() -> None:
    """The preference is not in the free-to-rebuild instance DB."""
    source = Path(preferences.__file__).read_text(encoding="utf-8")
    assert "bristlenose.db" not in source
