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


# ── Slice 2: every export follows the preference when the caller says nothing ──


def _named_client() -> AuthTestClient:
    from bristlenose.server.models import Person

    app = create_app(project_dir=_FIXTURE_DIR, dev=True, db_url="sqlite://")
    db = app.state.db_factory()
    try:
        for person in db.query(Person).all():
            person.full_name = "Zelda Quixote"
            person.short_name = "Zelda"
        db.commit()
    finally:
        db.close()
    return AuthTestClient(app)


def _csv_names(client: AuthTestClient, query: str = "") -> list[str]:
    import csv
    import io

    text = client.get(f"/api/projects/1/export/quotes.csv{query}").text.lstrip("﻿")
    rows = list(csv.reader(io.StringIO(text)))
    col = rows[0].index("Participant name")
    return [row[col] for row in rows[1:]]


class TestExportsFollowThePreference:
    def test_the_spreadsheet_names_participants_by_default(self) -> None:
        assert set(_csv_names(_named_client())) == {"Zelda Quixote"}

    def test_the_spreadsheet_withholds_names_when_stored_on(self) -> None:
        write_preference("anonymise", True)
        assert set(_csv_names(_named_client())) == {""}

    def test_an_explicit_choice_still_wins(self) -> None:
        write_preference("anonymise", True)
        assert set(_csv_names(_named_client(), "?anonymise=false")) == {"Zelda Quixote"}

    def test_the_xlsx_withholds_names_when_stored_on(self) -> None:
        import io

        from openpyxl import load_workbook

        def workbook_text() -> str:
            body = _named_client().get("/api/projects/1/export/quotes.xlsx").content
            book = load_workbook(io.BytesIO(body))
            return "\n".join(
                str(c.value) for sheet in book.worksheets for row in sheet.iter_rows() for c in row
            )

        # Substring over every cell of every sheet: a whole-cell check passed with the
        # full name present (Codex review, 19 Dec 2026). The control proves it can see one.
        assert "Zelda" in workbook_text()
        write_preference("anonymise", True)
        assert "Zelda" not in workbook_text()

    def test_the_mac_push_governs_a_hosted_serve(self, monkeypatch) -> None:
        client = _named_client()
        monkeypatch.setenv("_BRISTLENOSE_HOSTED_BY_DESKTOP", "1")
        monkeypatch.setenv("BRISTLENOSE_MCP_ANONYMISE", "0")
        echo = client.put("/api/preferences", json={"anonymise": True}).json()
        assert (echo["anonymise"], echo["hosted"]) == (True, True)
        assert set(_csv_names(client)) == {""}
        assert not preferences_path().exists()

    def test_the_html_report_embeds_what_it_was_exported_with(self, tmp_path, monkeypatch) -> None:
        from starlette.requests import Request

        from bristlenose.server.routes import export as export_mod

        # CI's pytest job has no built frontend: stand in for the single-file build.
        (tmp_path / "app.js").write_text("// stub", encoding="utf-8")
        (tmp_path / "app.css").write_text("/* stub */", encoding="utf-8")
        monkeypatch.setattr(export_mod, "_EXPORT_STATIC_DIR", tmp_path)

        app = _named_client().app
        captured: dict = {}
        orig = export_mod._build_export_html

        def spy(data: dict, css: str) -> str:
            captured.update(data)
            return orig(data, css)

        write_preference("anonymise", True)
        req = Request({"type": "http", "app": app, "headers": [], "method": "GET",
                       "path": "/", "query_string": b""})
        export_mod._build_export_html = spy  # type: ignore[assignment]
        try:
            resp = export_mod.export_report(1, req, anonymise=None, locale="")
        finally:
            export_mod._build_export_html = orig  # type: ignore[assignment]
        assert captured["anonymised"] is True
        assert resp.headers["x-bristlenose-anonymised"] == "true"
        assert "Zelda" not in json.dumps(captured["endpoints"])

    def test_clips_follow_the_preference_when_the_body_says_nothing(self) -> None:
        from unittest.mock import patch

        from bristlenose.server.routes import clips_export

        clips_export._jobs.clear()  # a job another test left for project 1 would be a 409
        write_preference("anonymise", True)
        seen: list[bool] = []

        def manifest(*args, anonymise: bool, **kwargs):
            seen.append(anonymise)
            return []

        with patch(
            "bristlenose.server.routes.clips_export.FFmpegBackend.check_available",
            return_value=(True, ""),
        ), patch("bristlenose.server.routes.clips_export.build_clip_manifest", manifest):
            resp = _named_client().post("/api/projects/1/export/clips", json={"ids": ["q-p1-10"]})
        assert resp.json()["status"] == "no_clips"
        assert seen == [True]


class TestPreferencesApi:
    def test_get_reports_the_resolved_value(self) -> None:
        client = _named_client()
        assert client.get("/api/preferences").json() == {"anonymise": False, "hosted": False}
        write_preference("anonymise", True)
        assert client.get("/api/preferences").json()["anonymise"] is True

    def test_put_on_the_cli_stores_it_for_every_study(self) -> None:
        a, b = _named_client(), _named_client()
        assert a.put("/api/preferences", json={"anonymise": True}).json()["anonymise"] is True
        assert b.get("/api/preferences").json()["anonymise"] is True

    def test_put_refuses_a_file_it_cannot_save_over(self) -> None:
        _write_raw("{broken")
        assert _named_client().put(
            "/api/preferences", json={"anonymise": False}
        ).status_code == 409

    def test_a_push_beats_the_start_time_carrier(self, monkeypatch) -> None:
        monkeypatch.setenv("_BRISTLENOSE_HOSTED_BY_DESKTOP", "1")
        monkeypatch.setenv("BRISTLENOSE_MCP_ANONYMISE", "1")
        client = _named_client()
        assert client.put("/api/preferences", json={"anonymise": False}).json()["anonymise"] is False
        assert resolve_anonymise() is False


class TestTheArtefactSaysWhatItGot:
    """F3–F6 (Codex review, 19 Dec 2026): a download says which way it went, and a
    late push from the Mac can't undo a newer one."""

    @pytest.mark.parametrize("path", ["export/quotes.csv", "export/quotes.xlsx"])
    @pytest.mark.parametrize("on", [True, False])
    def test_a_spreadsheet_says_what_it_applied(self, path: str, on: bool) -> None:
        write_preference("anonymise", not on)
        resp = _named_client().get(f"/api/projects/1/{path}?anonymise={str(on).lower()}")
        assert resp.headers["x-bristlenose-anonymised"] == ("true" if on else "false")

    def test_a_spreadsheet_on_the_default_says_what_the_preference_gave(self) -> None:
        write_preference("anonymise", True)
        resp = _named_client().get("/api/projects/1/export/quotes.csv")
        assert resp.headers["x-bristlenose-anonymised"] == "true"

    @pytest.mark.parametrize("on", [True, False])
    def test_the_html_report_says_what_it_applied(
        self, on: bool, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from starlette.requests import Request

        from bristlenose.server.routes import export as export_mod

        # CI's pytest job builds no frontend: a stub single-file export build.
        (tmp_path / "app.js").write_text("/* app */", encoding="utf-8")
        (tmp_path / "app.css").write_text("/* css */", encoding="utf-8")
        monkeypatch.setattr(export_mod, "_EXPORT_STATIC_DIR", tmp_path)
        write_preference("anonymise", not on)
        req = Request({"type": "http", "app": _named_client().app, "headers": [],
                       "method": "GET", "path": "/", "query_string": b""})
        resp = export_mod.export_report(1, req, anonymise=on, locale="")
        assert resp.headers["x-bristlenose-anonymised"] == ("true" if on else "false")
        assert (b"Zelda" in resp.body) is not on

    def test_an_older_mac_push_never_undoes_a_newer_one(self, monkeypatch) -> None:
        client = _named_client()
        monkeypatch.setenv("_BRISTLENOSE_HOSTED_BY_DESKTOP", "1")
        assert client.put(
            "/api/preferences", json={"anonymise": True, "revision": 7}
        ).status_code == 200
        late = client.put("/api/preferences", json={"anonymise": False, "revision": 6})
        assert late.status_code == 409
        assert resolve_anonymise() is True
        assert set(_csv_names(client)) == {""}
        assert client.put(
            "/api/preferences", json={"anonymise": False, "revision": 8}
        ).json()["anonymise"] is False

    # Rule G (plan after the review of 6e3f88e74): the Mac keys an ack on the serve's
    # instance and the push's revision, so the echo must carry both, and a sync's
    # re-push of the current revision must be taken, not refused.
    def test_the_echo_says_which_push_this_serve_holds_and_which_serve_it_is(
        self, monkeypatch
    ) -> None:
        client = _named_client()
        monkeypatch.setenv("_BRISTLENOSE_HOSTED_BY_DESKTOP", "1")
        instance = client.app.state.mcp_instance_id
        put = client.put("/api/preferences", json={"anonymise": True, "revision": 7})
        assert put.json() == {
            "anonymise": True, "hosted": True, "revision": 7, "instance": instance,
        }
        got = client.get("/api/preferences").json()
        assert (got["revision"], got["instance"]) == (7, instance)

    def test_a_re_push_of_the_same_revision_is_taken(self, monkeypatch) -> None:
        client = _named_client()
        monkeypatch.setenv("_BRISTLENOSE_HOSTED_BY_DESKTOP", "1")
        assert client.put(
            "/api/preferences", json={"anonymise": True, "revision": 7}
        ).status_code == 200
        again = client.put("/api/preferences", json={"anonymise": True, "revision": 7})
        assert again.status_code == 200
        assert again.json()["revision"] == 7

    def test_the_same_revision_with_another_value_is_refused(self, monkeypatch) -> None:
        client = _named_client()
        monkeypatch.setenv("_BRISTLENOSE_HOSTED_BY_DESKTOP", "1")
        client.put("/api/preferences", json={"anonymise": True, "revision": 7})
        other = client.put("/api/preferences", json={"anonymise": False, "revision": 7})
        assert other.status_code == 409
        assert resolve_anonymise() is True


def _contention_probe(monkeypatch, thread_name: str):  # type: ignore[no-untyped-def]
    """An event set only when ``thread_name`` asks for the preferences lock and finds
    it already held, by the kernel: the barrier that proves the second writer reached
    the contested point. A writer that took no flock (or a process-local lock in its
    place) never sets it."""
    import fcntl
    import threading

    real = fcntl.flock
    contended = threading.Event()

    def probe(fd, op):  # type: ignore[no-untyped-def]
        if (
            threading.current_thread().name == thread_name
            and op & fcntl.LOCK_EX
            and not op & fcntl.LOCK_NB
        ):
            try:
                return real(fd, op | fcntl.LOCK_NB)
            except BlockingIOError:
                contended.set()
        return real(fd, op)

    monkeypatch.setattr(fcntl, "flock", probe)
    return contended


class TestAdversarialFixes:
    def test_a_file_in_another_encoding_is_damaged_not_a_crash(self) -> None:
        preferences_path().parent.mkdir(parents=True, exist_ok=True)
        preferences_path().write_bytes(b'{"anonymise": false, "note": "caf\xe9"}')
        assert resolve_anonymise() is True
        client = _named_client()
        assert client.get("/api/projects/1/export/quotes.csv").status_code == 200
        assert client.put("/api/preferences", json={"anonymise": False}).status_code == 409

    def test_a_boolean_version_is_damaged(self) -> None:
        # bool is an int in Python: {"version": true} passed the version check.
        _write_raw('{"version": true, "anonymise": false}')
        assert read_preferences() is None
        assert resolve_anonymise() is True

    def test_a_failed_seed_keeps_this_process_withholding_names(self, monkeypatch) -> None:
        """A flagged study whose seed can't be written must not start sharing names."""
        from bristlenose import preferences

        def refuse(*_a, **_k):
            raise OSError("read-only config directory")

        monkeypatch.setattr(preferences, "_write", refuse)
        assert seed_anonymise_if_absent(project_flag=True) is False
        assert resolve_anonymise() is True
        assert set(_csv_names(_named_client())) == {""}

    def test_a_failed_seed_yields_to_a_later_stored_choice(self, monkeypatch) -> None:
        from bristlenose import preferences

        def refuse(*_a, **_k):
            raise OSError("read-only config directory")

        with monkeypatch.context() as m:
            m.setattr(preferences, "_write", refuse)
            seed_anonymise_if_absent(project_flag=True)
        write_preference("anonymise", False)
        assert resolve_anonymise() is False

    def test_two_writers_never_lose_each_others_keys(self, monkeypatch) -> None:
        """The read-modify-write is exclusive: a second writer waits for the first."""
        import sys
        import threading

        from bristlenose import preferences

        if sys.platform == "win32":
            pytest.skip("no flock on Windows; the writer runs unlocked there, with a warning")
        real_load = preferences._load
        first_read = threading.Event()
        release = threading.Event()

        def paused_load():
            data = real_load()
            if threading.current_thread().name == "first":
                first_read.set()
                assert release.wait(10)
            return data

        monkeypatch.setattr(preferences, "_load", paused_load)
        first = threading.Thread(
            target=write_preference, args=("anonymise", True), name="first", daemon=True
        )
        second = threading.Thread(
            target=write_preference, args=("other", 1), name="second", daemon=True
        )
        contended = _contention_probe(monkeypatch, "second")
        try:
            first.start()
            assert first_read.wait(10), "the first writer never reached its read"
            second.start()
            blocked = contended.wait(5)
        finally:
            # Whatever failed above, nothing is left waiting on the release.
            release.set()
            first.join(10)
            if second.ident is not None:
                second.join(10)
        assert not first.is_alive() and not second.is_alive(), "a writer never finished"
        assert blocked, "the second writer never waited on the first's lock"
        assert read_preferences() == {"version": 1, "anonymise": True, "other": 1}

    def test_a_seed_never_lands_on_a_choice_stored_while_it_looked(self, monkeypatch) -> None:
        """Serve A sees nothing stored; serve B stores Off; A's seed must not then
        write On over it (Codex review of 8b8e9c17f, 19 Dec 2026)."""
        import sys
        import threading

        from bristlenose import preferences

        if sys.platform == "win32":
            pytest.skip("no flock on Windows; the writer runs unlocked there, with a warning")
        real_load = preferences._load
        b_read = threading.Event()
        release = threading.Event()

        def paused_load():
            data = real_load()
            if threading.current_thread().name == "b":
                b_read.set()
                assert release.wait(10)
            return data

        monkeypatch.setattr(preferences, "_load", paused_load)
        seeded: list[bool] = []
        # A has already looked and seen nothing stored when B starts its write.
        assert "anonymise" not in (real_load() or {})
        b = threading.Thread(
            target=write_preference, args=("anonymise", False), name="b", daemon=True
        )
        a = threading.Thread(
            target=lambda: seeded.append(seed_anonymise_if_absent(project_flag=True)),
            name="a", daemon=True,
        )
        contended = _contention_probe(monkeypatch, "a")
        try:
            b.start()
            assert b_read.wait(10), "the writer never reached its read"
            a.start()
            waited = contended.wait(5)
        finally:
            release.set()
            b.join(10)
            if a.ident is not None:
                a.join(10)
        assert not a.is_alive() and not b.is_alive(), "a thread never finished"
        assert waited, "the seed never waited on the writer's lock"
        assert seeded == [False]
        assert read_preferences()["anonymise"] is False
        assert resolve_anonymise() is False

    def test_another_process_holding_the_lock_makes_a_writer_wait(self, monkeypatch) -> None:
        """Two serves are two processes: the lock is the kernel's, not this process's."""
        import select
        import subprocess
        import sys
        import threading

        if sys.platform == "win32":
            pytest.skip("no flock on Windows; the writer runs unlocked there, with a warning")
        child_code = (
            "import sys\n"
            "from bristlenose import preferences as p\n"
            "path = p.preferences_path()\n"
            "path.parent.mkdir(parents=True, exist_ok=True)\n"
            "with p._exclusive(path.parent):\n"
            "    print('held', flush=True)\n"
            "    sys.stdin.readline()\n"
            "    p._write_locked(path, 'child', 1, False)\n"
        )
        child = subprocess.Popen(
            [sys.executable, "-c", child_code],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8",
        )
        writer = threading.Thread(
            target=write_preference, args=("anonymise", True), name="parent", daemon=True
        )
        try:
            assert child.stdout is not None and child.stdin is not None
            # Bounded: a child stuck before it prints fails the test, never hangs it.
            ready, _, _ = select.select([child.stdout], [], [], 20)
            assert ready, "the child never took the lock"
            assert child.stdout.readline().strip() == "held"
            contended = _contention_probe(monkeypatch, "parent")
            writer.start()
            blocked = contended.wait(5)
        finally:
            # Let the child go, then make sure it and the writer are gone.
            try:
                if child.stdin is not None and child.poll() is None:
                    child.stdin.write("\n")
                    child.stdin.flush()
            except OSError:
                pass
            try:
                child.wait(20)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait(10)
            if writer.ident is not None:
                writer.join(10)
        assert child.returncode == 0, "the child failed"
        assert not writer.is_alive(), "the writer never finished"
        assert blocked, "the writer did not wait for another process's lock"
        assert read_preferences() == {"version": 1, "child": 1, "anonymise": True}

    def test_the_lock_file_is_owner_only_and_registered_under_config(self) -> None:
        import sys

        from bristlenose.preferences import LOCK_NAME

        write_preference("anonymise", True)
        if sys.platform != "win32":
            mode = (preferences_path().parent / LOCK_NAME).stat().st_mode & 0o777
            assert mode == 0o600
        register = json.loads(
            (Path(preferences.__file__).parent / "data" / "persisted-files.json").read_text(
                encoding="utf-8"
            )
        )
        # The study lock's ".*.lock" would match the name by itself: pin the owner,
        # by pattern as well as by spelling, so a wildcard entry in the same root
        # can't claim it either.
        from fnmatch import fnmatchcase

        owners = [
            e for e in register["entries"]
            if e["root"] == "config" and any(fnmatchcase(LOCK_NAME, p) for p in e["paths"])
        ]
        assert [(e["id"], e["root"]) for e in owners] == [("user-preferences-lock", "config")]

    def test_no_flock_warns_once_per_process(self, monkeypatch, caplog) -> None:
        import builtins
        import logging

        real_import = builtins.__import__

        def no_fcntl(name, *args, **kwargs):  # type: ignore[no-untyped-def]
            if name == "fcntl":
                raise ImportError("no fcntl here")
            return real_import(name, *args, **kwargs)

        monkeypatch.setattr(builtins, "__import__", no_fcntl)
        monkeypatch.setattr(preferences, "_warned_unlocked", False)
        with caplog.at_level(logging.WARNING, logger="bristlenose.preferences"):
            write_preference("anonymise", True)
            write_preference("anonymise", False)
        assert [r.message for r in caplog.records].count("preferences_unlocked reason=no_flock") == 1
        assert read_preferences()["anonymise"] is False

    def test_a_deeply_nested_file_is_damaged_not_a_crash(self) -> None:
        _write_raw("[" * 100000)
        assert resolve_anonymise() is True

    def test_the_cli_refuses_a_switch_its_environment_would_override(self, monkeypatch) -> None:
        monkeypatch.setenv("BRISTLENOSE_MCP_ANONYMISE", "0")
        client = _named_client()
        assert client.put("/api/preferences", json={"anonymise": True}).status_code == 409
        assert client.put(
            "/api/projects/1/agent-settings", json={"anonymise": True}
        ).status_code == 409
        assert not preferences_path().exists()
