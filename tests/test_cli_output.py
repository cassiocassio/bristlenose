"""Tests for CLI output formatting helpers and hardware label."""

from __future__ import annotations

import os
import socket
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from bristlenose.cli import (
    _COMMANDS,
    _find_open_port,
    _maybe_inject_run,
    _print_pipeline_summary,
    _report_entry_url,
)
from bristlenose.pipeline import _format_duration
from bristlenose.utils.hardware import AcceleratorType, HardwareInfo

# ---------------------------------------------------------------------------
# _maybe_inject_run (default command)
# ---------------------------------------------------------------------------


class TestMaybeInjectRun:
    def test_injects_run_for_directory(self, tmp_path: Path) -> None:
        """A bare directory argument gets 'run' injected."""
        test_dir = tmp_path / "interviews"
        test_dir.mkdir()
        with patch.object(sys, "argv", ["bristlenose", str(test_dir)]):
            _maybe_inject_run()
            assert sys.argv == ["bristlenose", "run", str(test_dir)]

    def test_no_injection_for_known_command(self, tmp_path: Path) -> None:
        """Known commands are not treated as directories."""
        # Even if a directory named 'doctor' exists, the command takes precedence
        (tmp_path / "doctor").mkdir()
        with patch.object(sys, "argv", ["bristlenose", "doctor"]):
            _maybe_inject_run()
            assert sys.argv == ["bristlenose", "doctor"]

    def test_no_injection_for_flags(self) -> None:
        """Flags like --version are passed through."""
        with patch.object(sys, "argv", ["bristlenose", "--version"]):
            _maybe_inject_run()
            assert sys.argv == ["bristlenose", "--version"]

    def test_no_injection_for_nonexistent_path(self) -> None:
        """Non-existent paths are passed through (let Typer handle the error)."""
        with patch.object(sys, "argv", ["bristlenose", "nonexistent-folder"]):
            _maybe_inject_run()
            assert sys.argv == ["bristlenose", "nonexistent-folder"]

    def test_no_injection_with_no_args(self) -> None:
        """No arguments means show help — don't inject anything."""
        with patch.object(sys, "argv", ["bristlenose"]):
            _maybe_inject_run()
            assert sys.argv == ["bristlenose"]

    def test_all_commands_in_set(self) -> None:
        """Sanity check: all expected commands are in _COMMANDS."""
        expected = {"run", "transcribe", "analyze", "analyse", "render", "doctor", "help", "configure", "use", "serve", "status", "codebooks", "pipeline", "delete-session"}
        assert _COMMANDS == expected

# ---------------------------------------------------------------------------
# _format_duration
# ---------------------------------------------------------------------------


class TestReportEntryURL:
    @pytest.mark.parametrize(
        ("platform", "opens"),
        [("darwin", True), ("win32", True), ("linux", False), ("freebsd14", False)],
    )
    def test_scheduled_browser_opens_only_on_macos_and_windows(
        self, monkeypatch, platform: str, opens: bool
    ) -> None:
        # The report link carries the token: on Linux and the other Unixes the browser's argv is
        # readable by every local user, so the sink itself refuses there (owner, 23 Dec 2026).
        import threading
        import webbrowser

        from bristlenose import cli

        opened = []
        class ImmediateThread:
            def __init__(self, *, target, daemon):
                self.target = target

            def start(self):
                self.target()

        monkeypatch.setattr(cli.sys, "platform", platform)
        monkeypatch.setattr(threading, "Thread", ImmediateThread)
        monkeypatch.setattr(webbrowser, "open", opened.append)
        cli._schedule_browser_open("http://127.0.0.1/report/?t=secret", delay_sec=0)
        assert opened == (["http://127.0.0.1/report/?t=secret"] if opens else [])

    def test_the_report_opens_only_through_the_guarded_opener(self) -> None:
        """Every webbrowser.open in cli.py that could take the report link sits in
        _schedule_browser_open, which refuses on Linux. serve --dev had its own thread
        until 23 Dec 2026, held off on Linux by one flag no test exercised."""
        import ast

        from bristlenose import cli

        tree = ast.parse(Path(cli.__file__).read_text(encoding="utf-8"))
        callers = set()
        for fn in tree.body:
            if isinstance(fn, ast.FunctionDef) and any(
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "open"
                and isinstance(node.func.value, ast.Name)
                and node.func.value.id == "webbrowser"
                for node in ast.walk(fn)
            ):
                callers.add(fn.name)
        # _setup_local_provider opens ollama.com, never a report link.
        assert callers == {"_schedule_browser_open", "_setup_local_provider"}, callers

    def test_cli_url_carries_the_server_token(self, monkeypatch) -> None:
        monkeypatch.delenv("_BRISTLENOSE_HOSTED_BY_DESKTOP", raising=False)
        monkeypatch.delenv("_BRISTLENOSE_AUTH_TOKEN", raising=False)
        url = _report_entry_url(18181)
        assert url.startswith("http://127.0.0.1:18181/report/?t=")
        assert url.endswith(os.environ["_BRISTLENOSE_AUTH_TOKEN"])

    def test_desktop_and_dev_urls_remain_bare(self, monkeypatch) -> None:
        monkeypatch.setenv("_BRISTLENOSE_AUTH_TOKEN", "test-token")
        monkeypatch.setenv("_BRISTLENOSE_HOSTED_BY_DESKTOP", "1")
        assert _report_entry_url(18181) == "http://127.0.0.1:18181/report/"
        monkeypatch.delenv("_BRISTLENOSE_HOSTED_BY_DESKTOP")
        assert _report_entry_url(18181, dev=True) == "http://127.0.0.1:18181/report/"

    def test_inherited_token_is_encoded_and_empty_override_is_replaced(self, monkeypatch) -> None:
        from urllib.parse import parse_qs, urlsplit

        monkeypatch.delenv("_BRISTLENOSE_HOSTED_BY_DESKTOP", raising=False)
        monkeypatch.setenv("_BRISTLENOSE_AUTH_TOKEN", "a&é")
        assert parse_qs(urlsplit(_report_entry_url(18181)).query) == {"t": ["a&é"]}
        monkeypatch.setenv("_BRISTLENOSE_AUTH_TOKEN", "")
        url = _report_entry_url(18181)
        assert parse_qs(urlsplit(url).query)["t"] == [os.environ["_BRISTLENOSE_AUTH_TOKEN"]]
        assert os.environ["_BRISTLENOSE_AUTH_TOKEN"]


class TestFormatDuration:
    def test_sub_second(self) -> None:
        assert _format_duration(0.1) == "0.1s"

    def test_seconds(self) -> None:
        assert _format_duration(42.7) == "42.7s"

    def test_exactly_one_minute(self) -> None:
        assert _format_duration(60) == "1m 00s"

    def test_minutes_and_seconds(self) -> None:
        assert _format_duration(125) == "2m 05s"

    def test_large_duration(self) -> None:
        assert _format_duration(3599) == "59m 59s"

    def test_zero(self) -> None:
        assert _format_duration(0.0) == "0.0s"

    def test_just_under_one_minute(self) -> None:
        assert _format_duration(59.9) == "59.9s"


# ---------------------------------------------------------------------------
# HardwareInfo.label
# ---------------------------------------------------------------------------


class TestHardwareLabel:
    def test_apple_silicon_mlx(self) -> None:
        hw = HardwareInfo(
            accelerator=AcceleratorType.APPLE_SILICON,
            chip_name="Apple M2 Max",
            mlx_available=True,
        )
        assert hw.label == "Apple M2 Max · MLX"

    def test_apple_silicon_no_mlx(self) -> None:
        hw = HardwareInfo(
            accelerator=AcceleratorType.APPLE_SILICON,
            chip_name="Apple M1",
            mlx_available=False,
        )
        assert hw.label == "Apple M1 · CPU"

    def test_cuda(self) -> None:
        hw = HardwareInfo(
            accelerator=AcceleratorType.CUDA,
            chip_name="NVIDIA RTX 4090",
            cuda_available=True,
        )
        assert hw.label == "NVIDIA RTX 4090 · CUDA"

    def test_cpu_fallback(self) -> None:
        hw = HardwareInfo(accelerator=AcceleratorType.CPU)
        assert hw.label == "CPU"

    def test_cuda_no_chip_name(self) -> None:
        hw = HardwareInfo(
            accelerator=AcceleratorType.CUDA,
            cuda_available=True,
        )
        assert hw.label == "CUDA"

    def test_apple_silicon_no_chip_name(self) -> None:
        hw = HardwareInfo(
            accelerator=AcceleratorType.APPLE_SILICON,
            mlx_available=True,
        )
        assert hw.label == "apple_silicon · MLX"


# ---------------------------------------------------------------------------
# _find_open_port
# ---------------------------------------------------------------------------


class TestFindOpenPort:
    def test_returns_first_available(self) -> None:
        """Should return a port in the expected range."""
        port = _find_open_port(start=18150, attempts=5)
        assert 18150 <= port <= 18154

    def test_skips_busy_port(self) -> None:
        """Should skip a port that's already bound."""
        # Bind a port to make it unavailable
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("127.0.0.1", 18200))
            s.listen(1)
            port = _find_open_port(start=18200, attempts=5)
            assert port == 18201

    def test_raises_when_all_taken(self) -> None:
        """Should raise RuntimeError when all ports are taken."""
        sockets = []
        try:
            for p in range(18300, 18303):
                s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                s.bind(("127.0.0.1", p))
                s.listen(1)
                sockets.append(s)
            import pytest

            with pytest.raises(RuntimeError, match="No available port"):
                _find_open_port(start=18300, attempts=3)
        finally:
            for s in sockets:
                s.close()


# ---------------------------------------------------------------------------
# _print_pipeline_summary (serve_url, relative paths, doctor hint)
# ---------------------------------------------------------------------------


def _make_result(
    *,
    total_quotes: int = 10,
    llm_calls: int = 5,
    elapsed_seconds: float = 18.6,
    report_path: Path | None = None,
    pipeline_error: str = "",
    pipeline_error_link: str = "",
    pipeline_warning: str = "",
) -> SimpleNamespace:
    return SimpleNamespace(
        participants=["p1", "p2"],
        people=None,
        screen_clusters=["s1"],
        theme_groups=["t1"],
        total_quotes=total_quotes,
        llm_calls=llm_calls,
        llm_input_tokens=1000,
        llm_output_tokens=500,
        llm_model="test-model",
        llm_provider="anthropic",
        elapsed_seconds=elapsed_seconds,
        report_path=report_path,
        pipeline_error=pipeline_error,
        pipeline_error_link=pipeline_error_link,
        pipeline_warning=pipeline_warning,
    )


def _summary_text(result: SimpleNamespace) -> str:
    from io import StringIO

    from rich.console import Console

    buf = StringIO()
    with patch("bristlenose.cli.console", Console(file=buf, width=200, color_system=None)):
        _print_pipeline_summary(result)
    return buf.getvalue()


class TestCutOffCallsNote:
    """The cost line counts only calls that answered; a cut-off call is named under it."""

    def test_no_note_when_nothing_was_cut_off(self) -> None:
        out = _summary_text(_make_result())
        assert "LLM: 1,000 in · 500 out" in out
        assert "Not counted" not in out

    def test_note_follows_the_cost_line(self) -> None:
        result = _make_result()
        result.llm_cancelled_calls = 2
        lines = [line.strip() for line in _summary_text(result).splitlines()]
        llm = next(i for i, line in enumerate(lines) if line.startswith("LLM:"))
        assert lines[llm + 1] == (
            "Not counted: 2 calls stopped after running too long. "
            "Your provider may still bill them."
        )

    def test_reads_the_field_the_pipeline_fills(self) -> None:
        # The printer reads it with getattr(..., 0): a renamed field prints nothing, silently.
        from bristlenose.models import PipelineResult

        assert "llm_cancelled_calls" in PipelineResult.model_fields

    def test_one_call_is_singular(self) -> None:
        result = _make_result()
        result.llm_cancelled_calls = 1
        assert (
            "Not counted: 1 call stopped after running too long. "
            "Your provider may still bill it."
        ) in _summary_text(result)


class TestPrintPipelineSummary:
    def test_serve_url_printed(self, capsys: object) -> None:
        """When serve_url is given, it appears in the output."""
        from io import StringIO

        from rich.console import Console

        buf = StringIO()
        c = Console(file=buf, force_terminal=True, width=120)
        with patch("bristlenose.cli.console", c):
            _print_pipeline_summary(
                _make_result(), serve_url="http://127.0.0.1:8150/report/"
            )
        output = buf.getvalue()
        assert "http://127.0.0.1:8150/report/" in output
        assert "Done" in output

    def test_no_serve_url_omits_report_line(self, tmp_path: Path) -> None:
        """Without serve_url, no Report: line is printed.

        Post-A3: the static HTML still exists on disk as a sealed byproduct
        of stage 12, but its path is never surfaced to the user. Failure
        paths and `--static` paths (now removed) print no Report: line.
        """
        from io import StringIO

        from rich.console import Console

        report = tmp_path / "report.html"
        report.write_text("<html></html>", encoding="utf-8")
        buf = StringIO()
        c = Console(file=buf, force_terminal=True, width=120)
        with patch("bristlenose.cli.console", c):
            _print_pipeline_summary(_make_result(report_path=report))
        output = buf.getvalue()
        assert "Report:" not in output
        assert "report.html" not in output
        assert "http://" not in output

    def test_doctor_hint_on_zero_quotes(self) -> None:
        """0 quotes with LLM calls should suggest bristlenose doctor."""
        from io import StringIO

        from rich.console import Console

        buf = StringIO()
        c = Console(file=buf, force_terminal=True, width=120)
        with patch("bristlenose.cli.console", c):
            _print_pipeline_summary(_make_result(total_quotes=0))
        output = buf.getvalue()
        assert "bristlenose doctor" in output
        assert "Finished with errors" in output

    def test_no_doctor_hint_on_success(self) -> None:
        """Successful run should not mention doctor."""
        from io import StringIO

        from rich.console import Console

        buf = StringIO()
        c = Console(file=buf, force_terminal=True, width=120)
        with patch("bristlenose.cli.console", c):
            _print_pipeline_summary(_make_result(total_quotes=10))
        output = buf.getvalue()
        assert "doctor" not in output

    def test_pipeline_error_shows_root_cause(self) -> None:
        """When pipeline_error is set, the specific reason is shown."""
        from io import StringIO

        from rich.console import Console

        buf = StringIO()
        c = Console(file=buf, force_terminal=True, width=120)
        with patch("bristlenose.cli.console", c):
            _print_pipeline_summary(
                _make_result(
                    total_quotes=0,
                    pipeline_error="API credit balance too low",
                )
            )
        output = buf.getvalue()
        assert "API credit balance too low" in output
        assert "Finished with errors" in output
        # Should NOT show the generic fallback
        assert "check API credits or logs" not in output

    def test_pipeline_error_with_billing_link(self) -> None:
        """When pipeline_error_link is set, the billing URL is shown."""
        from io import StringIO

        from rich.console import Console

        buf = StringIO()
        c = Console(file=buf, force_terminal=True, width=120)
        with patch("bristlenose.cli.console", c):
            _print_pipeline_summary(
                _make_result(
                    total_quotes=0,
                    pipeline_error="API credit balance too low",
                    pipeline_error_link="https://platform.claude.com/settings/billing",
                )
            )
        output = buf.getvalue()
        assert "Billing" in output
        assert "platform.claude.com" in output

    def test_zero_quotes_no_error_shows_generic_message(self) -> None:
        """When 0 quotes but no pipeline_error, falls back to generic message."""
        from io import StringIO

        from rich.console import Console

        buf = StringIO()
        c = Console(file=buf, force_terminal=True, width=120)
        with patch("bristlenose.cli.console", c):
            _print_pipeline_summary(_make_result(total_quotes=0))
        output = buf.getvalue()
        # Rich can wrap the sentence even with a fixed-width test console.
        assert "check API credits or logs" in " ".join(output.split())


# ---------------------------------------------------------------------------
# _print_error_step (red ✗ on failed stages)
# ---------------------------------------------------------------------------


class TestPrintErrorStep:
    def test_error_step_has_red_cross(self) -> None:
        """Error steps should show red ✗, not green ✓."""
        from io import StringIO

        from rich.console import Console

        from bristlenose.pipeline import _print_error_step

        buf = StringIO()
        c = Console(file=buf, force_terminal=True, width=80)
        with patch("bristlenose.pipeline.console", c):
            _print_error_step("Extracted 0 quotes", 8.1)
        output = buf.getvalue()
        assert "✗" in output
        assert "✓" not in output


# ---------------------------------------------------------------------------
# Doctor table FAIL icon
# ---------------------------------------------------------------------------


class TestDoctorTableIcons:
    def test_fail_uses_red_cross(self) -> None:
        """FAIL status should use red ✗, not yellow ⚠."""
        from io import StringIO

        from rich.console import Console

        from bristlenose.cli import _format_doctor_table
        from bristlenose.doctor import CheckResult, CheckStatus, DoctorReport

        report = DoctorReport(
            results=[CheckResult(status=CheckStatus.FAIL, label="API Key", detail="missing")]
        )
        buf = StringIO()
        c = Console(file=buf, force_terminal=True, width=80)
        with patch("bristlenose.cli.console", c):
            _format_doctor_table(report)
        output = buf.getvalue()
        assert "✗" in output
        # Should NOT use ⚠ for failures
        assert "⚠" not in output

    def test_warn_uses_yellow_triangle(self) -> None:
        """WARN status should use yellow ⚠."""
        from io import StringIO

        from rich.console import Console

        from bristlenose.cli import _format_doctor_table
        from bristlenose.doctor import CheckResult, CheckStatus, DoctorReport

        report = DoctorReport(
            results=[CheckResult(status=CheckStatus.WARN, label="FFmpeg", detail="old version")]
        )
        buf = StringIO()
        c = Console(file=buf, force_terminal=True, width=80)
        with patch("bristlenose.cli.console", c):
            _format_doctor_table(report)
        output = buf.getvalue()
        assert "⚠" in output


# ---------------------------------------------------------------------------
# _print_warn_step (yellow ⚠ on partially-succeeded stages)
# ---------------------------------------------------------------------------


class TestPrintWarnStep:
    def test_warn_step_has_yellow_triangle(self) -> None:
        """Partially-succeeded steps should show yellow ⚠, not ✓ or ✗."""
        from io import StringIO

        from rich.console import Console

        from bristlenose.pipeline import _print_warn_step

        buf = StringIO()
        c = Console(file=buf, force_terminal=True, width=80)
        with patch("bristlenose.pipeline.console", c):
            _print_warn_step("Extracted 5 quotes", 4.2)
        output = buf.getvalue()
        assert "⚠" in output
        assert "✓" not in output
        assert "✗" not in output
        assert "4." in output and "2s" in output


# ---------------------------------------------------------------------------
# "Done with warnings" summary state
# ---------------------------------------------------------------------------


class TestDoneWithWarnings:
    def test_partial_errors_show_done_with_warnings(self) -> None:
        """Partial success (quotes > 0 + warning) → 'Done with warnings'."""
        from io import StringIO

        from rich.console import Console

        buf = StringIO()
        c = Console(file=buf, force_terminal=True, width=120)
        with patch("bristlenose.cli.console", c):
            _print_pipeline_summary(
                _make_result(
                    total_quotes=5,
                    pipeline_warning="API credit balance too low",
                )
            )
        output = buf.getvalue()
        assert "Done with warnings" in output
        assert "API credit balance too low" in output
        # Should NOT show error state or doctor hint
        assert "Finished with errors" not in output
        assert "doctor" not in output

    def test_no_warning_shows_green_done(self) -> None:
        """Clean run (no warning, no error) → green 'Done'."""
        from io import StringIO

        from rich.console import Console

        buf = StringIO()
        c = Console(file=buf, force_terminal=True, width=120)
        with patch("bristlenose.cli.console", c):
            _print_pipeline_summary(_make_result(total_quotes=10))
        output = buf.getvalue()
        assert "Done" in output
        assert "warnings" not in output
        assert "errors" not in output


class TestSessionsAnalysedEndLine:
    """A run that lost only recordings says how much it analysed (decision #134)."""

    @staticmethod
    def _end(summary, *, warning: str = "", sessions_line: bool = True) -> str:
        from io import StringIO

        from rich.console import Console

        buf = StringIO()
        c = Console(file=buf, force_terminal=False, width=200)
        result = _make_result(total_quotes=40, pipeline_warning=warning)
        result.summary = summary
        with patch("bristlenose.cli.console", c):
            _print_pipeline_summary(result, sessions_line=sessions_line)
        return " ".join(buf.getvalue().split())

    @staticmethod
    def _summary(*categories, attempted: int = 10, quotes: tuple[int, int] | None = None):
        from bristlenose.events import (
            Cause,
            PipelineSummary,
            StageFailure,
            StageOutcome,
        )

        failed = [StageFailure(session_id=f"s{i}", cause=Cause(category=c, message="x"))
                  for i, c in enumerate(categories, start=1)]
        kw = {"transcripts": StageOutcome(
            attempted=attempted, succeeded=attempted - len(failed), failed=failed)}
        if quotes is not None:
            kw["quotes"] = StageOutcome(attempted=quotes[0], succeeded=quotes[1])
        return PipelineSummary(**kw)

    def test_lost_recordings_end_with_the_count(self) -> None:
        from bristlenose.events import CauseCategoryEnum as C

        out = self._end(self._summary(C.CLOUD_FETCH, C.UNUSABLE_INPUT, quotes=(8, 8)))
        assert "Done with warnings in 18.6s — 8 of 10 sessions analysed" in out

    def test_the_pipelines_own_warning_wins(self) -> None:
        from bristlenose.events import CauseCategoryEnum as C

        out = self._end(self._summary(C.CLOUD_FETCH, quotes=(9, 7)),
                        warning="no quotes from s4, s5")
        assert "no quotes from s4, s5" in out
        assert "sessions analysed" not in out

    def test_waiting_for_whisper_is_not_a_warning(self) -> None:
        from bristlenose.events import CauseCategoryEnum as C

        out = self._end(self._summary(C.DEFERRED, C.DEFERRED, quotes=(8, 8)))
        assert "warnings" not in out
        assert "Done" in out

    def test_whisper_beside_a_real_loss_still_counts(self) -> None:
        from bristlenose.events import CauseCategoryEnum as C

        out = self._end(self._summary(C.DEFERRED, C.CLOUD_FETCH, quotes=(8, 8)))
        assert "8 of 10 sessions analysed" in out

    def test_a_full_run_is_plain_done(self) -> None:
        out = self._end(self._summary(quotes=(10, 10)))
        assert "warnings" not in out

    def test_transcribe_says_nothing_about_analysis(self) -> None:
        from bristlenose.events import CauseCategoryEnum as C

        out = self._end(self._summary(C.CLOUD_FETCH), sessions_line=False)
        assert "sessions analysed" not in out
        assert "warnings" not in out

    def test_one_session_is_singular(self) -> None:
        from bristlenose.events import CauseCategoryEnum as C

        out = self._end(self._summary(C.CLOUD_FETCH, attempted=1, quotes=(0, 0)))
        assert "0 of 1 session analysed" in out

    def test_no_failure_is_plain_done_whatever_the_arithmetic(self) -> None:
        """An unchanged re-run with fewer quotes than sessions once read
        "2 of 3 sessions analysed": the line needs a failure to report."""
        out = self._end(self._summary(attempted=3, quotes=(3, 2)))
        assert "warnings" not in out

    def test_whisper_beside_a_refused_file_counts_as_the_mac_does(self) -> None:
        """One denominator on both surfaces: every bucket's failures."""
        from bristlenose.events import (
            Cause,
            CauseCategoryEnum,
            PipelineSummary,
            StageFailure,
            StageOutcome,
        )

        deferred = StageFailure(session_id="s3", cause=Cause(
            category=CauseCategoryEnum.DEFERRED, message="x"))
        refused = StageFailure(source_file="notes.pdf", cause=Cause(
            category=CauseCategoryEnum.UNUSABLE_INPUT, message="x"))
        summary = PipelineSummary(
            ingest=StageOutcome(attempted=11, succeeded=10, failed=[refused]),
            transcripts=StageOutcome(attempted=10, succeeded=9, failed=[deferred]),
            quotes=StageOutcome(attempted=9, succeeded=9))
        out = self._end(summary)
        assert "9 of 10 sessions analysed" in out

    def test_no_summary_is_plain_done(self) -> None:
        out = self._end(None)
        assert "warnings" not in out


def test_a_deferral_overflow_on_the_wire_still_ends_plain_done() -> None:
    """The count rule holds on the truncated terminus too: more than ten
    recordings waiting for Whisper is not a warning (24 Oct 2026). The CLI's own
    end line reads the untruncated in-memory summary; this pins the rule over
    the wire shape the Mac reads, so the two cannot disagree."""
    import json

    from bristlenose.cli import _partial_sessions
    from bristlenose.events import RunCompletedEvent

    contract = json.loads((Path(__file__).parent / "fixtures"
                           / "pipeline-summary-contract.json").read_text(encoding="utf-8"))
    summary = RunCompletedEvent.model_validate(
        contract["scenarios"]["run_completed_deferred_overflow"]).summary
    assert _partial_sessions(summary) == ""


def test_the_header_names_the_device_the_setting_chooses(monkeypatch) -> None:
    """With BRISTLENOSE_WHISPER_DEVICE=cpu on a CUDA machine, the header said
    "RTX 4090 · CUDA" for a CPU run."""
    from bristlenose import cli
    from bristlenose.config import BristlenoseSettings
    from bristlenose.utils import hardware

    gpu = HardwareInfo(accelerator=AcceleratorType.CUDA, chip_name="NVIDIA RTX 4090", cuda_available=True)
    monkeypatch.setattr(hardware, "detect_hardware", lambda: gpu)
    monkeypatch.setattr(sys, "platform", "linux")  # a Mac never runs CUDA
    printed: list[str] = []
    monkeypatch.setattr(cli.console, "print", lambda *a, **k: printed.append(" ".join(map(str, a))))

    cli._print_header(BristlenoseSettings(whisper_device="cpu"), show_provider=False)
    assert "CPU" in printed[0] and "CUDA" not in printed[0]
    printed.clear()
    cli._print_header(BristlenoseSettings(whisper_device="auto"), show_provider=False)
    assert "NVIDIA RTX 4090 · CUDA" in printed[0]


def test_the_run_report_link_is_printed_whole_on_a_narrow_console() -> None:
    from io import StringIO

    from rich.console import Console

    url = "http://127.0.0.1:8150/report/?t=" + "T" * 43
    buf = StringIO()
    with patch("bristlenose.cli.console", Console(file=buf, width=40, color_system=None)), \
            patch("bristlenose.cli._print_mcp_connect", lambda port: None):
        _print_pipeline_summary(_make_result(), serve_url=url)
    assert f"Report:  {url}\n" in buf.getvalue()  # whole, on one line, never cut at the width


def test_the_bearer_line_is_printed_whole_on_a_narrow_console(monkeypatch) -> None:
    pytest.importorskip("mcp")  # in the dev extra, so CI always has it
    from io import StringIO

    from rich.console import Console

    from bristlenose import cli

    token = "T" * 43
    monkeypatch.delenv("_BRISTLENOSE_HOSTED_BY_DESKTOP", raising=False)
    monkeypatch.setenv("_BRISTLENOSE_AUTH_TOKEN", token)
    buf = StringIO()
    monkeypatch.setattr(cli, "console", Console(file=buf, width=40, color_system=None))
    cli._print_mcp_connect(8150)
    assert f"Authorization: Bearer {token}" in buf.getvalue()
