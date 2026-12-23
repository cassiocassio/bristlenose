"""Windows portability, tested from any platform.

The run path once named ``os.O_NOFOLLOW`` directly. Windows has no such
attribute, so the first event write of every run raised ``AttributeError``
there. These tests remove the attribute the way Windows lacks it and drive real
call sites, and a source gate stops a sixth site from naming it again.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

import bristlenose

_PKG = Path(bristlenose.__file__).parent


@pytest.fixture
def no_nofollow(monkeypatch: pytest.MonkeyPatch) -> None:
    """The ``os`` module as Windows has it: no ``O_NOFOLLOW``."""
    monkeypatch.delattr(os, "O_NOFOLLOW", raising=False)


def test_no_module_names_o_nofollow_directly() -> None:
    """Only ``open_private`` may reach for the flag, and only via ``getattr``."""
    offenders = [
        f"{path.relative_to(_PKG)}:{n}"
        for path in _PKG.rglob("*.py")
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
        if re.search(r"\bos\.O_NOFOLLOW\b", line)
    ]
    assert offenders == [], f"use utils.fs.open_private instead: {offenders}"


def test_pid_file_writes_without_o_nofollow(
    no_nofollow: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from bristlenose.run_lifecycle import _read_pid_file, _write_pid_file

    monkeypatch.setattr("bristlenose.run_lifecycle.machine_id", lambda: "this-machine")
    monkeypatch.setattr("bristlenose.run_lifecycle.friendly_machine_name", lambda: None)
    _write_pid_file(tmp_path, "run-1", "start")
    assert _read_pid_file(tmp_path) == {
        "pid": os.getpid(), "start_time": "start", "run_id": "run-1",
        "machine_id": "this-machine",
    }


def test_shoal_feed_writes_without_o_nofollow(no_nofollow: None, tmp_path: Path) -> None:
    from bristlenose.shoal_feed import _write

    path = tmp_path / ".bristlenose" / "feed.jsonl"
    _write(path, line='{"a": 1}')
    _write(path, line='{"b": 2}')
    # Bytes, not text: a text-mode open on Windows would write \r\n here.
    assert path.read_bytes() == b'{"a": 1}\n{"b": 2}\n'


def test_backup_append_without_o_nofollow(no_nofollow: None, tmp_path: Path) -> None:
    from bristlenose.utils.output_backup import _append_onto

    src, dest = tmp_path / "src.jsonl", tmp_path / "dest.jsonl"
    src.write_bytes(b"two\n")
    dest.write_bytes(b"one\n")
    assert _append_onto(src, dest)
    assert dest.read_bytes() == b"one\ntwo\n"


def test_open_private_is_owner_only(tmp_path: Path) -> None:
    from bristlenose.utils.fs import open_private

    path = tmp_path / "f"
    os.close(open_private(path, os.O_WRONLY | os.O_CREAT))
    if os.name == "posix":
        assert path.stat().st_mode & 0o777 == 0o600


@pytest.mark.usefixtures("o_nofollow")
def test_open_private_still_refuses_a_symlink(tmp_path: Path) -> None:
    from bristlenose.utils.fs import open_private

    target = tmp_path / "elsewhere"
    target.write_text("x", encoding="utf-8")
    link = tmp_path / "link"
    link.symlink_to(target)
    with pytest.raises(OSError):
        open_private(link, os.O_WRONLY | os.O_APPEND)


def test_manifest_rewrites_over_itself(tmp_path: Path) -> None:
    """Every stage rewrites the manifest; the second write must not fail.

    It was ``tmp.rename(path)``, which overwrites on POSIX and raises
    FileExistsError on Windows, so a Windows run died at its second stage. The
    first Windows CI run found it (5 Oct 2026); ``transcribe`` writes no
    manifest, so the smoke run could not.
    """
    from bristlenose.manifest import PipelineManifest, load_manifest, write_manifest

    def manifest(updated: str) -> PipelineManifest:
        return PipelineManifest(
            project_name="p", pipeline_version="0", created_at="t0", updated_at=updated,
        )

    write_manifest(manifest("t1"), tmp_path)
    write_manifest(manifest("t2"), tmp_path)
    loaded = load_manifest(tmp_path)
    assert loaded is not None and loaded.updated_at == "t2"


def test_start_time_tracks_a_live_process() -> None:
    """A live run reads as live, and a finished one as gone — on every platform.

    ``_ps_start_time`` reads libproc on macOS, ``ps`` on Linux and
    ``GetProcessTimes`` on Windows, so the windows-latest CI job is where the
    Windows reader meets a real process. Without one, every live run read as
    dead there, and a second run on the same folder was not refused. No skip:
    each platform proves its own reader.
    """
    from bristlenose.run_lifecycle import _is_alive_owned, _ps_start_time

    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        first = _ps_start_time(child.pid)
        assert first, "no start time for a running process"
        assert _ps_start_time(child.pid) == first, "start time is not stable"
        assert _is_alive_owned({"pid": child.pid, "start_time": first})
        assert not _is_alive_owned({"pid": child.pid, "start_time": "0.0"})
    finally:
        child.kill()
        child.wait()
    # On Windows, Popen still holds a handle, so OpenProcess succeeds; the
    # exit-code check is what has to say "gone".
    assert _ps_start_time(child.pid) is None
    assert _ps_start_time(os.getpid()), "this process has no start time"


class TestWindowsFixText:
    """Doctor advice a Windows user can actually type."""

    @pytest.fixture(autouse=True)
    def _windows(self, monkeypatch: pytest.MonkeyPatch) -> None:
        import platform
        import sys

        monkeypatch.setattr(sys, "platform", "win32")
        monkeypatch.setattr(platform, "system", lambda: "Windows")

    def test_cuda_and_auth_token_hints_have_no_posix_shell(self) -> None:
        from bristlenose.doctor_fixes import get_fix

        cuda = get_fix("cuda_not_available", "pip")
        assert "LD_LIBRARY_PATH" not in cuda and "export " not in cuda
        assert "PATH" in cuda and "new terminal" in cuda
        token = get_fix("auth_token_env_set", "pip")
        assert "unset " not in token and ".zshrc" not in token
        assert "Remove-Item Env:_BRISTLENOSE_AUTH_TOKEN" in token

    def test_ffmpeg_offers_winget(self) -> None:
        from bristlenose.doctor_fixes import get_fix

        text = get_fix("ffmpeg_missing", "pip")
        assert "winget install --id Gyan.FFmpeg -e --source winget" in text
        assert "new terminal" in text

    def test_a_broken_ffmpeg_is_reinstalled_with_winget_not_brew(self) -> None:
        from bristlenose.doctor_fixes import get_fix

        text = get_fix("ffmpeg_will_not_run", "pip")
        assert "winget install --id Gyan.FFmpeg" in text
        assert "brew" not in text and "apt" not in text
        assert "new terminal" in text

    def test_azure_and_proxy_use_setx_not_export(self) -> None:
        from bristlenose.doctor_fixes import get_fix

        for key in ("api_key_missing_azure", "network_unreachable"):
            text = get_fix(key, "pip")
            assert "setx " in text, key
            assert "export " not in text, key
            assert "new terminal" in text, key  # setx does not reach the open window

    def test_key_hint_names_the_real_file(self) -> None:
        from bristlenose.credentials import user_config_env_path
        from bristlenose.doctor_fixes import _credential_store_hint

        assert str(user_config_env_path()) in _credential_store_hint()


@pytest.fixture
def cp1252_locale(monkeypatch: pytest.MonkeyPatch) -> None:
    """Text-mode subprocess output decoded the way Windows decodes it.

    ``subprocess`` with ``text=True`` and no ``encoding`` decodes with the
    locale encoding, which is cp1252 on a Western Windows install, while
    ffmpeg and ffprobe write UTF-8 there.
    """
    import locale

    # 3.11+ asks _text_encoding, which answers utf-8 whenever UTF-8 mode is
    # on — and a C locale turns it on, so patching locale alone proves nothing
    # on a CI shell. 3.10 asks locale directly.
    monkeypatch.setattr(subprocess, "_text_encoding", lambda: "cp1252", raising=False)
    monkeypatch.setattr(locale, "getpreferredencoding", lambda do_setlocale=True: "cp1252")


def test_a_kanji_filename_probes_under_a_windows_codepage(
    cp1252_locale: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """ffprobe echoes the filename in its JSON; 会 and 録 do not decode as cp1252.

    Decoded with the locale encoding, ``subprocess.run`` raised
    ``UnicodeDecodeError`` out of ``probe_media`` — the ingest probe — for a
    recording named in Japanese or Chinese. The real call runs, with ffprobe's
    bytes supplied by a Python child, so the decoding under test is the one
    ``probe_media`` asks for.
    """
    import json

    import bristlenose.utils.audio as audio

    name = "会議の録音.wav"
    payload = json.dumps(
        {"format": {"filename": name, "duration": "12.5"}, "streams": []}, ensure_ascii=False,
    ).encode("utf-8")
    real_run = subprocess.run

    def ffprobe(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        child = [sys.executable, "-c", f"import sys; sys.stdout.buffer.write({payload!r})"]
        return real_run(child, **kwargs)  # type: ignore[call-overload,no-any-return]

    monkeypatch.setattr(audio.subprocess, "run", ffprobe)
    # The probe resolves its binary first, and on Windows a PATH without ffprobe raises before the
    # faked run is ever reached (CI, 7 Nov 2026: "ffprobe not found"): this test is about decoding,
    # so it must not need ffprobe installed.
    monkeypatch.setattr(audio, "binary_command", lambda binary: binary)
    (tmp_path / name).write_bytes(b"")
    duration, _ = audio.probe_media(tmp_path / name)
    assert duration == 12.5


def test_every_text_subprocess_names_its_encoding() -> None:
    """``text=True`` alone decodes with the locale codepage, cp1252 on Windows."""
    import ast

    offenders = []
    for path in _PKG.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.Call):
                continue
            kwargs = {k.arg: k.value for k in node.keywords}
            text = any(
                isinstance(kwargs.get(k), ast.Constant) and kwargs[k].value is True  # type: ignore[union-attr]
                for k in ("text", "universal_newlines")
            )
            if text and "encoding" not in kwargs:
                offenders.append(f"{path.relative_to(_PKG)}:{node.lineno}")
    assert offenders == [], f"add encoding='utf-8' to: {offenders}"


def test_llm_log_trims_without_fchmod(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Windows has no ``os.fchmod``; the trim at each run's end called it.

    The log grows across runs, so a project's first runs were fine and every
    run after it passed 1,000 calls raised at the terminus, after the report
    was written. That the rewrite stays owner-only is
    test_llm_telemetry's test_trim_to_cap_rewrite_is_owner_only.
    """
    from bristlenose.llm.telemetry import trim_to_cap

    monkeypatch.delattr(os, "fchmod", raising=False)
    path = tmp_path / "llm-calls.jsonl"
    path.write_bytes(b"".join(b"%d\n" % i for i in range(5)))
    assert trim_to_cap(path, cap=2) == 2
    assert path.read_bytes() == b"3\n4\n"
    assert [p.name for p in tmp_path.iterdir()] == ["llm-calls.jsonl"]


def _text_io_without_encoding(source: str) -> list[int]:
    """Lines of ``open``/``read_text``/``write_text`` calls that leave the encoding to the locale.

    Ruff's PLW1514 is preview-only, and even with preview on it flags only a
    receiver it can type as a ``Path``: none of the 174 in ``tests/`` on 24 Oct
    2026, which are mostly ``tmp_path / "x"``.
    """
    import ast

    lines = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Call) or any(k.arg == "encoding" for k in node.keywords):
            continue
        func = node.func
        name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", None)
        if name in ("read_text", "write_text"):
            # The encoding is also the first positional of read_text, the second of write_text.
            if len(node.args) <= (name == "write_text"):
                lines.append(node.lineno)
        elif name == "open" and not (
            isinstance(func, ast.Attribute) and getattr(func.value, "id", "") in ("os", "webbrowser")
        ):
            mode_at = 0 if isinstance(func, ast.Attribute) else 1
            mode = next((k.value for k in node.keywords if k.arg == "mode"), None)
            if mode is None and len(node.args) > mode_at:
                mode = node.args[mode_at]
            text = mode is None or (isinstance(mode, ast.Constant) and "b" not in str(mode.value))
            if text and (node.args or isinstance(func, ast.Attribute)):
                lines.append(node.lineno)
    return lines


def test_every_text_file_read_and_write_names_its_encoding() -> None:
    """``open``/``read_text``/``write_text`` default to the locale codepage too.

    On Windows that is cp1252: a transcript, a quote or a participant name
    outside it raises on write and mis-reads on load. Binary modes are exempt.
    The tests are gated too: written on a Mac, five of them reddened the
    windows-latest job at 0.43.0 on a ``▸`` or an arrow (24 Oct 2026).
    """
    offenders = [
        f"{path.relative_to(root.parent).as_posix()}:{n}"
        for root in (_PKG, Path(__file__).parent)
        for path in root.rglob("*.py")
        for n in _text_io_without_encoding(path.read_text(encoding="utf-8"))
    ]
    assert offenders == [], f"add encoding='utf-8' to: {offenders}"


def test_the_encoding_gate_can_fail() -> None:
    flagged = 'p.read_text()\np.write_text(s)\nopen(f)\nopen(f, "w")\np.open()\np.open("a")\n'
    assert _text_io_without_encoding(flagged) == [1, 2, 3, 4, 5, 6]
    clean = (
        'p.read_text(encoding="utf-8")\np.read_text("utf-8")\np.write_text(s, "utf-8")\n'
        'open(f, "rb")\np.open("wb")\nos.open(f, 0)\nwebbrowser.open(u)\n'
    )
    assert _text_io_without_encoding(clean) == []


def test_redirected_output_in_a_codepage_prints_rather_than_crashes(tmp_path: Path) -> None:
    """``bristlenose doctor > out.txt`` on Windows: stdout is cp1252, which has no ``✓``.

    Found on a Windows 11 VM (5 Oct 2026): every command that printed a tick
    raised UnicodeEncodeError before any output when redirected or piped; then,
    replaced with ``?``, a saved log could not tell a pass from a fail. The
    child's stdout is forced to cp1252, which reproduces it on any OS, and
    ``pipeline`` is a real command that prints ticks, crosses and dots without a
    project. Its own "untested" marker is a literal ``?``, so once those are
    removed no ``?`` may remain: no symbol may collapse into one.

    This used to compare the ``?`` count with a second, UTF-8 run. The command
    lists this machine's Ollama models through a 0.3 s port probe and a 2 s
    ``ollama list``, so under a loaded suite the two runs could list different
    models and the counts differed with nothing collapsed (28 Nov 2026).
    """
    def run(encoding: str) -> subprocess.CompletedProcess[bytes]:
        env = {**os.environ, "PYTHONIOENCODING": encoding, "HOME": str(tmp_path),
               "USERPROFILE": str(tmp_path), "NO_COLOR": "1"}
        env.pop("PYTHONUTF8", None)
        return subprocess.run(
            [sys.executable, "-m", "bristlenose", "pipeline"],
            capture_output=True, env=env, timeout=120,
        )

    narrow = run("cp1252")
    assert narrow.returncode == 0, narrow.stderr.decode("cp1252", "replace")[-600:]
    assert b"UnicodeEncodeError" not in narrow.stderr
    text = narrow.stdout.decode("cp1252")
    assert "+" in text, "the pass glyph did not become +"
    assert "?" not in re.sub(r"\?\s+untested", "", text), text



def test_a_config_file_key_store_is_not_called_secure(monkeypatch: pytest.MonkeyPatch) -> None:
    """Windows has no Keychain or Secret Service; the key goes to a plain .env.

    First-run guidance said "stores it securely (config file)" there, a claim
    the store does not earn. The Keychain wording is unchanged.
    """
    import io

    from rich.console import Console

    import bristlenose.cli as cli

    for label, secure in (("config file", False), ("Keychain", True)):
        buf = io.StringIO()
        monkeypatch.setattr(cli, "console", Console(file=buf, width=200, color_system=None))
        monkeypatch.setattr("bristlenose.credentials.get_credential_store_label", lambda label=label: label)
        cli._print_provider_guidance()
        assert (f"stores it securely ({label})" in buf.getvalue()) is secure, label
        assert f"stores it ({label})" in buf.getvalue() or secure, label


_KEG = "/opt/homebrew/Cellar/bristlenose/0.50.1/libexec"
_VENV = "C:\\Users\\someone\\pipx\\venvs\\bristlenose"


@pytest.mark.parametrize(
    ("platform", "prefix", "shown"),
    [
        ("win32", _VENV, False),
        ("darwin", "/Users/someone/.local/pipx/venvs/bristlenose", False),
        ("linux", "/snap/bristlenose/x1", False),
        ("darwin", _KEG, True),
        ("linux", "/home/linuxbrew/.linuxbrew/Cellar/bristlenose/0.50.1/libexec", True),
    ],
)
def test_doctor_shows_the_homebrew_row_only_on_a_homebrew_install(
    monkeypatch: pytest.MonkeyPatch, platform: str, prefix: str, shown: bool,
) -> None:
    """A Windows doctor printed "Homebrew  not a Homebrew formula install", and
    so did the Ubuntu snap (23 Dec 2026). The gate reads only ``sys.prefix``: the
    platform is set to show that no OS brings the row back on its own."""
    import bristlenose.doctor as doctor

    for name in [n for n in dir(doctor) if n.startswith("check_")]:
        monkeypatch.setattr(
            doctor, name,
            lambda *a, _n=name, **k: doctor.CheckResult(status=doctor.CheckStatus.OK, label=_n),
        )
    monkeypatch.setattr(sys, "platform", platform)
    monkeypatch.setattr(sys, "prefix", prefix)
    labels = [r.label for r in doctor.run_all(settings=None).results]  # type: ignore[arg-type]
    assert ("check_brew_tap_trust" in labels) is shown


def test_urllib_trust_survives_an_empty_system_store(monkeypatch: pytest.MonkeyPatch) -> None:
    """A fresh Windows store lacks Google Trust Services until curl or a browser
    fetches it; api.anthropic.com and api.openai.com chain to it.

    Measured on a new Windows Server 2025 box (5 Oct 2026): doctor called the
    network down and ``configure`` could not validate a key, because urllib read
    the store as it stood. The store is emptied here, the way that box had it.
    """
    import ssl

    from bristlenose.utils.tls import https_context

    monkeypatch.setattr(ssl.SSLContext, "load_default_certs", lambda self, purpose=None: None)
    monkeypatch.setattr(ssl.SSLContext, "set_default_verify_paths", lambda self: None)
    assert ssl.create_default_context().get_ca_certs() == [], "the store was not emptied"
    subjects = [
        dict(part[0] for part in cert["subject"]).get("organizationName", "")
        for cert in https_context().get_ca_certs()
    ]
    assert "Google Trust Services LLC" in subjects


def test_every_urlopen_brings_its_own_trust() -> None:
    """Every https ``urlopen`` passes ``context=https_context()``.

    Ollama's two calls are plain http to localhost and need no trust.
    """
    import ast

    offenders = []
    for path in _PKG.rglob("*.py"):
        if path.name == "ollama.py":
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "urlopen"
                and not any(k.arg == "context" for k in node.keywords)
            ):
                offenders.append(f"{path.relative_to(_PKG)}:{node.lineno}")
    assert offenders == [], f"pass context=https_context() to: {offenders}"


# A hint that tells the reader to type `export NAME=...` is wrong in PowerShell and cmd.
# The one place that renders "set an environment variable" for the reader's own shell is
# doctor_fixes._set_env_line (setx on Windows, export elsewhere, plus the new-terminal
# note), and `cli.py` used to print `export` lines of its own (audit, 19 Nov 2026).
# A variable name here always has an underscore (BRISTLENOSE_X, HTTPS_PROXY), which keeps
# the English words "export"/"unset" in prose from matching. `\Z` catches an f-string
# whose constant part ends at the name (`f"export BRISTLENOSE_{var}={key}"`).
_POSIX_SHELL_LINE = re.compile(
    r"\bexport\s+[A-Z0-9]*_[A-Z0-9_]*(?:=|\Z)|\bsetx\s+[A-Z0-9]*_\S*|\bunset\s+[A-Z0-9]*_[A-Z0-9_]+"
)

# Known POSIX-only advice, listed by exact (file, matched text) so a new one cannot hide
# behind a filename. Each is a Linux/macOS-only fix that has no Windows twin yet:
# CUDA's LD_LIBRARY_PATH (Linux) and the shell-profile auth-token hint.
_KNOWN_POSIX_ONLY: set[tuple[str, str]] = {
    ("doctor_fixes.py", "export LD_LIBRARY_PATH="),
    ("doctor_fixes.py", "unset _BRISTLENOSE_AUTH_TOKEN"),
}


def _posix_shell_lines(source: str) -> list[tuple[int, str]]:
    import ast

    hits = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            for m in _POSIX_SHELL_LINE.finditer(node.value):
                hits.append((node.lineno, m.group(0)))
    return hits


def test_no_hint_prints_a_posix_only_shell_line() -> None:
    offenders = []
    for path in _PKG.rglob("*.py"):
        rel = path.relative_to(_PKG).as_posix()
        for lineno, matched in _posix_shell_lines(path.read_text(encoding="utf-8")):
            if (rel, matched) not in _KNOWN_POSIX_ONLY:
                offenders.append(f"{rel}:{lineno}: {matched!r}")
    assert offenders == [], (
        "a user-facing hint types a POSIX-only shell line; build it with "
        f"doctor_fixes._set_env_line, or name it in _KNOWN_POSIX_ONLY: {offenders}"
    )


def test_the_shell_line_gate_can_fail() -> None:
    assert _posix_shell_lines('print("  export BRISTLENOSE_FOO=bar")')
    assert _posix_shell_lines('x = "unset _BRISTLENOSE_AUTH_TOKEN"')
    assert not _posix_shell_lines('x = f"  export {var}={value}"')  # the renderer's own template


def test_a_saved_key_path_reads_whole_on_windows(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """`configure` printed "Saved to ~/.config\\bristlenose\\.env" on Windows:
    a `~` cmd.exe cannot expand, glued to backslashes."""
    from bristlenose.utils.fs import display_path

    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    path = tmp_path / ".config" / "bristlenose" / ".env"
    monkeypatch.setattr(sys, "platform", "win32")
    assert display_path(path) == str(path)
    monkeypatch.setattr(sys, "platform", "darwin")
    assert display_path(path) == "~/.config/bristlenose/.env"


def test_the_model_download_banner_names_the_cache_whole_on_windows(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The whisper banner printed ``~\\.cache\\huggingface\\hub`` on Windows: a `~` cmd.exe
    cannot expand, glued to backslashes (the same bug `configure` had on 5 Oct 2026)."""
    from bristlenose.preflight import whisper

    cache = tmp_path / ".cache" / "huggingface" / "hub"
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(whisper, "_hf_cache_root", lambda: cache)
    monkeypatch.setattr(sys, "platform", "win32")
    assert whisper._cache_root_display() == str(cache)
    monkeypatch.setattr(sys, "platform", "darwin")
    assert whisper._cache_root_display() == "~/.cache/huggingface/hub"


def test_the_frozen_windows_build_never_claims_cuda(monkeypatch: pytest.MonkeyPatch) -> None:
    """The bundle ships no cuBLAS/cuDNN, but ctranslate2 counts any NVIDIA GPU.

    Choosing CUDA there fails on the first transcription with a missing DLL, on
    exactly the laptops no test box has (review of docs/design-winget.md).
    """
    import types

    from bristlenose.utils import hardware

    fake = types.ModuleType("ctranslate2")
    fake.get_cuda_device_count = lambda: 1  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "ctranslate2", fake)
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(hardware, "cuda_libraries_missing", list)
    assert hardware._check_cuda_available() is False
    monkeypatch.setattr(sys, "frozen", False)
    assert hardware._check_cuda_available() is True


def test_the_frozen_windows_build_finds_its_own_ffmpeg_first(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """FFmpeg ships in tools\\ beside bristlenose.exe, off the user's PATH, and
    must win over an FFmpeg the user installed (which PATH would find)."""
    from bristlenose.utils import bundled_binary

    app = tmp_path / "Bristlenose"
    (app / "tools").mkdir(parents=True)
    (app / "tools" / "ffmpeg.exe").write_bytes(b"")
    (app / "tools" / "ffprobe.exe").write_bytes(b"")
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(app / "bristlenose.exe"))
    monkeypatch.delenv("BRISTLENOSE_FFMPEG", raising=False)
    monkeypatch.delenv("BRISTLENOSE_FFPROBE", raising=False)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "ffmpeg.exe").write_bytes(b"")
    monkeypatch.setenv("PATH", str(elsewhere))

    assert bundled_binary.bundled_binary_path("ffmpeg") == str(app / "tools" / "ffmpeg.exe")
    assert bundled_binary.bundled_binaries_dir() == app / "tools"
    monkeypatch.setattr(sys, "frozen", False)
    assert bundled_binary.bundled_binary_path("ffmpeg") == str(elsewhere / "ffmpeg.exe")


def test_a_damaged_frozen_build_runs_no_one_elses_ffmpeg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """With tools\ffmpeg.exe gone (antivirus quarantine), the frozen build must
    say FFmpeg is missing, not run one off PATH: Windows' which() searches the
    current directory first, so that could be a file in the project folder."""
    from bristlenose.utils import bundled_binary

    app = tmp_path / "Bristlenose"
    app.mkdir()  # no tools\ at all
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(app / "bristlenose.exe"))
    monkeypatch.delenv("BRISTLENOSE_FFMPEG", raising=False)
    monkeypatch.setattr("shutil.which", lambda name: f"C:/project/{name}.exe")

    assert bundled_binary.bundled_binary_path("ffmpeg") is None
    (app / "tools").mkdir()
    assert bundled_binary.bundled_binary_path("ffmpeg") is None


def test_the_windows_installer_build_says_winget_not_pip(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """build.ps1 writes _internal\\.install-method = winget (sys.prefix in a
    PyInstaller onedir build). Without it every fix told the user to pip install."""
    from bristlenose import doctor_fixes

    (tmp_path / doctor_fixes.INSTALL_MARKER).write_text("winget", encoding="utf-8")
    monkeypatch.setattr(sys, "prefix", str(tmp_path))
    assert doctor_fixes.detect_install_method() == "winget"
    for key in ("ffmpeg_missing", "backend_import_fail", "serve_deps_missing"):
        text = doctor_fixes.get_fix(key)
        assert "winget install --force --id Bristlenose.Bristlenose" in text, key
        assert "pip" not in text, key
    for key in ("spacy_model_missing", "presidio_missing"):
        assert "not available in the Windows installer build" in doctor_fixes.get_fix(key), key


def test_the_frozen_windows_build_refuses_pii_in_its_own_words(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The Mac wording ("add it to the PyInstaller datas list") is a build note."""
    from bristlenose.utils.package_install import FrozenSidecarError, ensure_spacy_model

    # spaCy (and thinc's torch) before the platform is faked: torch's import
    # reaches for ctypes.WinDLL under "win32" and dies. Green in the full suite,
    # where an earlier test imports torch first; red on its own.
    pytest.importorskip("spacy")
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    with pytest.raises(FrozenSidecarError, match="Windows installer build"):
        ensure_spacy_model("en_core_web_not_a_real_model")


@pytest.mark.parametrize(("platform", "expect"), [
    ("win32", "bristlenose doctor --fetch"),       # a terminal: give the command
    ("darwin", "downloads on first analysis"),     # the Mac app's Health window
])
def test_doctor_voice_row_in_a_frozen_build(
    monkeypatch: pytest.MonkeyPatch, platform: str, expect: str,
) -> None:
    """Doctor treated every frozen build as the Mac app, which has no terminal."""
    import types

    import bristlenose.stages.s05b_voice as voice
    from bristlenose.doctor import check_voice

    monkeypatch.setattr(sys, "platform", platform)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.delenv("_BRISTLENOSE_HOSTED_BY_DESKTOP", raising=False)
    monkeypatch.delenv(voice.VOICE_MODEL_ENV, raising=False)
    monkeypatch.setattr(voice, "voice_runtime_available", lambda: True)
    monkeypatch.setattr(voice, "cached_voice_model", lambda: None)
    result = check_voice(types.SimpleNamespace(voice_pass=True, no_fetch=False))  # type: ignore[arg-type]
    assert expect in result.detail


class TestBundleTranscriptionSelfTest:
    """doctor --self-test's check on the Windows build's own engine.

    No PyInstaller hook collects ctranslate2's DLLs or faster-whisper's VAD
    model, so a spec slip would pass every other bundle check and fail at a
    researcher's first recording.
    """

    def _bundle(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, vad: bool = True) -> Path:
        import types

        fw_dir = tmp_path / "faster_whisper"
        (fw_dir / "assets").mkdir(parents=True)
        if vad:
            (fw_dir / "assets" / "silero_vad_v6.onnx").write_bytes(b"onnx")
        fw = types.ModuleType("faster_whisper")
        fw.__file__ = str(fw_dir / "__init__.py")
        ct2 = types.ModuleType("ctranslate2")
        ct2.__version__ = "4.8.2"  # type: ignore[attr-defined]
        monkeypatch.setitem(sys.modules, "faster_whisper", fw)
        monkeypatch.setitem(sys.modules, "ctranslate2", ct2)
        app = tmp_path / "Bristlenose"
        (app / "tools").mkdir(parents=True)
        for name in ("ffmpeg.exe", "ffprobe.exe"):
            (app / "tools" / name).write_bytes(b"")
        monkeypatch.setattr(sys, "platform", "win32")
        monkeypatch.setattr(sys, "frozen", True, raising=False)
        monkeypatch.setattr(sys, "executable", str(app / "bristlenose.exe"))
        monkeypatch.delenv("BRISTLENOSE_FFMPEG", raising=False)
        monkeypatch.delenv("BRISTLENOSE_FFPROBE", raising=False)
        from bristlenose import doctor

        monkeypatch.setattr(doctor, "_transcription_probe", lambda ffmpeg: None)
        return app

    def test_a_whole_bundle_passes(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        from bristlenose.doctor import CheckStatus, check_bundle_transcription

        self._bundle(tmp_path, monkeypatch)
        assert check_bundle_transcription().status == CheckStatus.OK

    def test_a_missing_vad_model_fails(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        from bristlenose.doctor import CheckStatus, check_bundle_transcription

        self._bundle(tmp_path, monkeypatch, vad=False)
        result = check_bundle_transcription()
        assert result.status == CheckStatus.FAIL and "VAD" in result.detail

    def test_ffmpeg_from_elsewhere_fails(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        from bristlenose.doctor import CheckStatus, check_bundle_transcription

        app = self._bundle(tmp_path, monkeypatch)
        (app / "tools" / "ffmpeg.exe").unlink()
        monkeypatch.setattr("shutil.which", lambda name: f"C:/elsewhere/{name}.exe")
        result = check_bundle_transcription()
        assert result.status == CheckStatus.FAIL and "ffmpeg" in result.detail

    def test_skips_off_windows(self, monkeypatch: pytest.MonkeyPatch) -> None:
        from bristlenose.doctor import CheckStatus, check_bundle_transcription

        monkeypatch.setattr(sys, "platform", "darwin")
        assert check_bundle_transcription().status == CheckStatus.SKIP

    def test_an_engine_that_will_not_run_fails(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Present but broken (a quarantined ffmpeg.exe, a PyAV that cannot
        decode) must fail, which presence checks alone could not see."""
        from bristlenose import doctor

        app = self._bundle(tmp_path, monkeypatch)
        seen: list[str | None] = []

        def probe(ffmpeg: str | None) -> str | None:
            seen.append(ffmpeg)
            return "audio decoding failed: boom"

        monkeypatch.setattr(doctor, "_transcription_probe", probe)
        result = doctor.check_bundle_transcription()
        assert result.status == doctor.CheckStatus.FAIL and "boom" in result.detail
        assert seen == [str(app / "tools" / "ffmpeg.exe")]

    def test_the_probe_reports_an_ffmpeg_that_exits_non_zero(self) -> None:
        from bristlenose.doctor import _transcription_probe

        # Python rejects "-version" (exit 2): any executable that fails will do.
        problem = _transcription_probe(sys.executable)
        assert problem is not None and "-version exited" in problem

    def test_the_probe_decodes_real_audio(self) -> None:
        pytest.importorskip("faster_whisper")
        from bristlenose.doctor import _transcription_probe

        assert _transcription_probe(None) is None
