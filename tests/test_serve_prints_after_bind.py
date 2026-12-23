"""`bristlenose serve` prints its Report and MCP lines only once the port is bound (N148).

On a second study while another report was still being served it printed the link and the
MCP connect block, opened the browser, and then died with "address already in use": a link
to the other study's server, announced as this one's. Owner ruling 1 Nov 2026: print after
the bind succeeds, no new words.
"""

from __future__ import annotations

import os
import re
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from typer.testing import CliRunner

from bristlenose import cli

_FIXTURE = Path(__file__).parent / "fixtures" / "smoke-test" / "input"


@pytest.fixture
def project(tmp_path: Path) -> Path:
    proj = tmp_path / "proj"
    shutil.copytree(_FIXTURE, proj)
    return proj


@pytest.fixture(autouse=True)
def _quiet_startup(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "_run_preflight", lambda *_a: None)


def test_a_busy_port_prints_no_report_line_and_opens_no_browser(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened: list[str] = []
    monkeypatch.setattr("webbrowser.open", lambda url, *a, **k: opened.append(url) or True)
    with socket.socket() as other:  # "another study's report server"
        other.bind(("127.0.0.1", 0))
        other.listen(1)
        busy = other.getsockname()[1]
        started = time.monotonic()
        result = CliRunner().invoke(cli.app, ["serve", str(project), "--port", str(busy)])
        elapsed = time.monotonic() - started
    assert result.exit_code != 0, result.output
    # No wall-clock race against a loaded runner: serve no longer has a 10 s bound to wait out
    # (5992478a8), a refused bind ends the server task and with it the run. A minute is only a
    # tripwire for a hang (Windows on 1-2 Nov and macOS 3.12 on 6 Nov both exceeded 8 s here).
    assert elapsed < 60, "a refused bind did not end the run"
    assert "Report:" not in result.output, "no link to a server that never came up"
    assert opened == [], "and no browser opened on the other study's server"


def test_the_lines_come_after_the_bind_not_before(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    events: list[str] = []
    real_print = cli.console.print

    def record(*args: Any, **kwargs: Any) -> None:
        text = " ".join(str(a) for a in args)
        if "Report:" in text:
            events.append("report-line")
        real_print(*args, **kwargs)

    class FakeServer:
        def __init__(self, config: Any) -> None:
            self.config = config
            self.started = False
            self.servers: list[Any] = []

        async def serve(self) -> None:
            import asyncio

            await asyncio.sleep(0.2)
            assert "report-line" not in events, "the Report line was printed before the bind"
            sock = SimpleNamespace(getsockname=lambda: ("127.0.0.1", self.config.port))
            self.servers = [SimpleNamespace(sockets=[sock])]
            self.started = True
            events.append("bound")
            await asyncio.sleep(0.3)

    monkeypatch.setattr(cli.console, "print", record)
    monkeypatch.setattr("uvicorn.Server", FakeServer)
    monkeypatch.setattr(cli, "_create_admitted_app", lambda *a, **k: object())
    monkeypatch.setattr(cli, "_print_mcp_connect", lambda port: events.append("mcp-block"))
    result = CliRunner().invoke(cli.app, ["serve", str(project), "--port", "8187", "--no-open"])
    assert result.exit_code == 0, result.output
    assert events == ["bound", "report-line", "mcp-block"]


def test_the_report_line_keeps_the_text_the_host_parses(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("_BRISTLENOSE_HOSTED_BY_DESKTOP", raising=False)
    monkeypatch.setenv("_BRISTLENOSE_AUTH_TOKEN", "test-token")
    class FakeServer:
        def __init__(self, config: Any) -> None:
            self.config = config
            self.started = True
            sock = SimpleNamespace(getsockname=lambda: ("127.0.0.1", config.port))
            self.servers = [SimpleNamespace(sockets=[sock])]

        async def serve(self) -> None:
            return None

    monkeypatch.setattr("uvicorn.Server", FakeServer)
    monkeypatch.setattr(cli, "_create_admitted_app", lambda *a, **k: object())
    monkeypatch.setattr(cli, "_print_mcp_connect", lambda port: None)
    result = CliRunner().invoke(cli.app, ["serve", str(project), "--port", "8186", "--no-open"])
    line = next(line for line in result.output.splitlines() if "Report:" in line)
    assert line.strip() == "Report: http://127.0.0.1:8186/report/?t=test-token"


def test_desktop_line_is_bare_and_matches_the_swift_readiness_regex(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class FakeServer:
        def __init__(self, config: Any) -> None:
            self.started = True
            self.servers = [SimpleNamespace(sockets=[SimpleNamespace(
                getsockname=lambda: ("127.0.0.1", config.port),
            )])]

        async def serve(self) -> None:
            return None

    monkeypatch.setenv("_BRISTLENOSE_HOSTED_BY_DESKTOP", "1")
    monkeypatch.setenv("_BRISTLENOSE_AUTH_TOKEN", "test-token")
    monkeypatch.setattr("uvicorn.Server", FakeServer)
    monkeypatch.setattr(cli, "_create_admitted_app", lambda *a, **k: object())
    monkeypatch.setattr(cli, "_print_mcp_connect", lambda port: None)
    monkeypatch.setattr("bristlenose.server.lifecycle.install_parent_death_watcher", lambda: None)
    result = CliRunner().invoke(cli.app, ["serve", str(project), "--port", "8186", "--no-open"])
    source = (Path(__file__).resolve().parents[1] / "desktop/Bristlenose/Bristlenose/ServeManager.swift").read_text(encoding="utf-8")
    pattern = re.search(r'pattern: #"(\^\\s\*Report:.*?)/"#', source)
    assert pattern is not None
    line = next(line for line in result.output.splitlines() if "Report:" in line)
    assert line.strip() == "Report: http://127.0.0.1:8186/report/"
    assert re.match(pattern.group(1) + "/", line)
    assert "test-token" not in result.output


def test_entry_link_is_not_written_to_project_log(project: Path) -> None:
    token = "report-link-log-test-token"
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    env = os.environ.copy()
    env["_BRISTLENOSE_AUTH_TOKEN"] = token
    env.pop("_BRISTLENOSE_HOSTED_BY_DESKTOP", None)
    process = subprocess.Popen(
        [sys.executable, "-m", "bristlenose", "serve", str(project), "--port", str(port), "--no-open", "--verbose"],
        env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    try:
        deadline = time.monotonic() + 45
        while True:
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=2):
                    break
            except (urllib.error.URLError, TimeoutError):
                assert process.poll() is None and time.monotonic() < deadline, "serve did not start"
                time.sleep(0.1)
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *args, **kwargs):
                return None

        opener = urllib.request.build_opener(NoRedirect())
        with pytest.raises(urllib.error.HTTPError) as redirect:
            opener.open(f"http://127.0.0.1:{port}/report/?t={token}", timeout=10)
        assert redirect.value.code == 303
        log = project / "bristlenose-output" / ".bristlenose" / "bristlenose.log"
        assert log.exists()
        assert token not in log.read_text(encoding="utf-8")
        events = log.parent / "pipeline-events.jsonl"
        assert events.exists()
        assert token not in events.read_text(encoding="utf-8")
    finally:
        process.terminate()
        process.wait(timeout=15)


def test_a_server_that_ends_before_it_starts_does_not_wait_out_the_bound(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # uvicorn ends a refused bind or a failed lifespan with SystemExit, which stops the wait
    # by itself; a serve() that returns without ever starting (should_exit set before
    # startup) must end the wait too, not run the 10 s bound down and then print nothing.
    class FakeServer:
        def __init__(self, config: Any) -> None:
            self.config = config
            self.started = False
            self.servers: list[Any] = []

        async def serve(self) -> None:
            return None

    monkeypatch.setattr("uvicorn.Server", FakeServer)
    monkeypatch.setattr(cli, "_create_admitted_app", lambda *a, **k: object())
    monkeypatch.setattr(cli, "_print_mcp_connect", lambda port: None)
    started = time.monotonic()
    result = CliRunner().invoke(cli.app, ["serve", str(project), "--port", "8185", "--no-open"])
    elapsed = time.monotonic() - started
    assert elapsed < 5, "the wait ran its 10 s bound down after the server had already ended"
    assert "Report:" not in result.output


def test_a_slow_start_still_prints_its_lines_once_it_is_bound(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("_BRISTLENOSE_HOSTED_BY_DESKTOP", raising=False)
    monkeypatch.setenv("_BRISTLENOSE_AUTH_TOKEN", "test-token")
    # A lifespan slower than the old 10 s bound used to leave the server running and the
    # researcher with no Report line and no browser. The wait now lasts as long as the server
    # task does, and still prints only once the port is really bound. Time runs 100x faster
    # here: the fake server takes 120 "seconds" to bind.
    import asyncio

    real_sleep = asyncio.sleep
    events: list[str] = []

    async def fast_sleep(delay: float, *a: Any, **k: Any) -> None:
        await real_sleep(delay / 100)

    class FakeServer:
        def __init__(self, config: Any) -> None:
            self.config = config
            self.started = False
            self.servers: list[Any] = []

        async def serve(self) -> None:
            await asyncio.sleep(120)
            sock = SimpleNamespace(getsockname=lambda: ("127.0.0.1", self.config.port))
            self.servers = [SimpleNamespace(sockets=[sock])]
            self.started = True
            events.append("bound")
            await asyncio.sleep(1)

    monkeypatch.setattr(asyncio, "sleep", fast_sleep)
    monkeypatch.setattr("uvicorn.Server", FakeServer)
    monkeypatch.setattr(cli, "_create_admitted_app", lambda *a, **k: object())
    monkeypatch.setattr(cli, "_print_mcp_connect", lambda port: events.append("mcp-block"))
    result = CliRunner().invoke(cli.app, ["serve", str(project), "--port", "8184", "--no-open"])
    assert result.exit_code == 0, result.output
    line = next(line for line in result.output.splitlines() if "Report:" in line)
    assert line.strip() == "Report: http://127.0.0.1:8184/report/?t=test-token"
    assert events == ["bound", "mcp-block"]


def test_the_report_link_is_printed_whole_on_a_narrow_console(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 23 Dec 2026, Ubuntu 26.04: the CLI console is at most 80 columns, and Rich cropped the
    # Report line there although it asked for no_wrap and overflow="ignore" (print crops
    # unless told not to). The copied link lost the end of its token and the report refused it.
    from rich.console import Console

    token = "T" * 43  # the length secrets.token_urlsafe(32) mints
    monkeypatch.delenv("_BRISTLENOSE_HOSTED_BY_DESKTOP", raising=False)
    monkeypatch.setenv("_BRISTLENOSE_AUTH_TOKEN", token)

    class FakeServer:
        def __init__(self, config: Any) -> None:
            self.started = True
            self.servers = [SimpleNamespace(sockets=[SimpleNamespace(
                getsockname=lambda: ("127.0.0.1", config.port),
            )])]

        async def serve(self) -> None:
            return None

    monkeypatch.setattr(cli, "console", Console(width=40, color_system=None))
    monkeypatch.setattr("uvicorn.Server", FakeServer)
    monkeypatch.setattr(cli, "_create_admitted_app", lambda *a, **k: object())
    monkeypatch.setattr(cli, "_print_mcp_connect", lambda port: None)
    result = CliRunner().invoke(cli.app, ["serve", str(project), "--port", "8186", "--no-open"])
    line = next(line for line in result.output.splitlines() if "Report:" in line)
    assert line.strip() == f"Report: http://127.0.0.1:8186/report/?t={token}"


@pytest.mark.parametrize(
    ("platform", "opens"), [("linux", False), ("freebsd14", False), ("darwin", True), ("win32", True)]
)
def test_serve_opens_the_browser_except_on_linux(
    project: Path, monkeypatch: pytest.MonkeyPatch, platform: str, opens: bool
) -> None:
    # 23 Dec 2026, Ubuntu 26.04: a launch that keeps the token out of the browser's argv had to
    # go through a file:// page, which xdg-open gave to Text Editor (and a strict snap can't
    # hand to the Firefox snap at all). Owner: on Linux serve prints the link and opens nothing.
    monkeypatch.delenv("_BRISTLENOSE_HOSTED_BY_DESKTOP", raising=False)
    opened: list[str] = []

    class FakeServer:
        def __init__(self, config: Any) -> None:
            self.started = True
            self.servers = [SimpleNamespace(sockets=[SimpleNamespace(
                getsockname=lambda: ("127.0.0.1", config.port),
            )])]

        async def serve(self) -> None:
            return None

    monkeypatch.setattr(cli.sys, "platform", platform)
    monkeypatch.setattr("uvicorn.Server", FakeServer)
    monkeypatch.setattr(cli, "_create_admitted_app", lambda *a, **k: object())
    monkeypatch.setattr(cli, "_print_mcp_connect", lambda port: None)
    monkeypatch.setattr(cli, "_schedule_browser_open", lambda url, **k: opened.append(url))
    result = CliRunner().invoke(cli.app, ["serve", str(project), "--port", "8186"])
    assert result.exit_code == 0, result.output
    assert "Report: http://127.0.0.1:8186/report/?t=" in result.output
    assert bool(opened) is opens
    if opens:
        assert opened[0].startswith("http://127.0.0.1:8186/report/?t=")  # no file:// detour
