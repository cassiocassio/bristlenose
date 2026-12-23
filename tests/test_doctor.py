"""Tests for bristlenose doctor — health checks, fix messages, and CLI wiring.

Includes a comprehensive test grid covering all combinations of:
- OS: macOS (Darwin), Linux, Windows
- Architecture: arm64 (Apple Silicon / ARM Linux), x86_64 (Intel), AMD64
- Install method: snap, brew (/opt/homebrew/ and /usr/local/Cellar/), pip
- GPU: Apple Silicon ± MLX, NVIDIA ± CUDA, CPU-only
- Fix messages: every fix_key × every install method × every OS
"""

from __future__ import annotations

import builtins
import json
import os
import sys
from contextlib import ExitStack
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

# Import version for sentinel tests
from bristlenose import __version__
from bristlenose.config import BristlenoseSettings
from bristlenose.doctor import (
    CheckResult,
    CheckStatus,
    DoctorReport,
    check_api_key,
    check_auth_token_env,
    check_backend,
    check_brew_tap_trust,
    check_bundle_admin_panel,
    check_disk_space,
    check_ffmpeg,
    check_network,
    check_pii,
    check_serve_deps,
    check_whisper_model,
    run_all,
    run_bundle_integrity,
    run_preflight,
)
from bristlenose.doctor_fixes import (
    INSTALL_MARKER,
    detect_install_method,
    get_fix,
    get_mlx_install_command,
    install_mlx,
    verify_mlx_installed,
)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _settings(**overrides: object) -> BristlenoseSettings:
    """Create a BristlenoseSettings with safe defaults for testing."""
    defaults: dict[str, object] = {
        "anthropic_api_key": "sk-ant-test-key-12345678",
        "llm_provider": "anthropic",
        "whisper_model": "large-v3-turbo",
        "pii_enabled": False,
        "output_dir": Path("/tmp/bristlenose-test-output"),
    }
    defaults.update(overrides)
    return BristlenoseSettings(**defaults)  # type: ignore[arg-type]


def _import_blocker(blocked_module: str):
    """Create an __import__ side effect that blocks a specific module."""
    real_import = (
        __builtins__.__import__  # type: ignore[union-attr]
        if hasattr(__builtins__, "__import__")
        else __import__
    )

    def _blocker(name: str, *args: object, **kwargs: object) -> object:
        if name == blocked_module:
            raise ImportError(f"Mocked: {name} not installed")
        return real_import(name, *args, **kwargs)

    return _blocker


def _no_snap_env() -> dict[str, str]:
    """Return current env with SNAP removed."""
    env = os.environ.copy()
    env.pop("SNAP", None)
    return env


# ---------------------------------------------------------------------------
# CheckResult and DoctorReport
# ---------------------------------------------------------------------------


class TestCheckResult:
    def test_ok_result(self) -> None:
        r = CheckResult(status=CheckStatus.OK, label="Test", detail="all good")
        assert r.status == CheckStatus.OK
        assert r.label == "Test"
        assert r.detail == "all good"
        assert r.fix_key == ""

    def test_fail_result_with_fix_key(self) -> None:
        r = CheckResult(
            status=CheckStatus.FAIL,
            label="FFmpeg",
            detail="not found",
            fix_key="ffmpeg_missing",
        )
        assert r.status == CheckStatus.FAIL
        assert r.fix_key == "ffmpeg_missing"


class TestDoctorReport:
    def test_empty_report(self) -> None:
        report = DoctorReport()
        assert not report.has_failures
        assert not report.has_warnings
        assert report.failures == []
        assert report.warnings == []

    def test_report_with_failures(self) -> None:
        report = DoctorReport(results=[
            CheckResult(status=CheckStatus.OK, label="A"),
            CheckResult(status=CheckStatus.FAIL, label="B", fix_key="b_fail"),
            CheckResult(status=CheckStatus.WARN, label="C", fix_key="c_warn"),
        ])
        assert report.has_failures
        assert report.has_warnings
        assert len(report.failures) == 1
        assert report.failures[0].label == "B"
        assert len(report.warnings) == 1
        assert report.warnings[0].label == "C"

    def test_report_notes(self) -> None:
        report = DoctorReport(results=[
            CheckResult(status=CheckStatus.SKIP, label="PII", detail="off"),
            CheckResult(status=CheckStatus.OK, label="FFmpeg"),
        ])
        assert len(report.notes) == 1
        assert report.notes[0].label == "PII"


@pytest.mark.usefixtures("which_is_shutil_which")
class TestCheckFfprobe:
    """N198: ffprobe is only for video, so its absence warns and never fails."""

    def test_missing_is_a_warning_not_a_failure(self) -> None:
        from bristlenose.doctor import check_ffprobe

        with patch("bristlenose.doctor.shutil.which", return_value=None):
            result = check_ffprobe()
        assert result.status == CheckStatus.WARN
        assert result.detail == "not found (video files need it)"
        assert result.fix_key == "ffprobe_missing"

    def test_found_is_ok(self) -> None:
        from bristlenose.doctor import check_ffprobe

        ran = MagicMock(returncode=0, stdout="ffprobe version 8.1", stderr="")
        with patch("bristlenose.doctor.shutil.which", return_value="/usr/bin/ffprobe"), \
                patch("bristlenose.doctor.subprocess.run", return_value=ran):
            result = check_ffprobe()
        assert result.status == CheckStatus.OK

    def test_found_but_aborting_warns_with_the_reason(self) -> None:
        """An Intel Mac after a Homebrew update (28 Nov 2026): ffprobe was there,
        aborted on a missing library, and this row said ✓."""
        from bristlenose.doctor import check_ffprobe

        ran = MagicMock(
            returncode=-6, stdout="",
            stderr="dyld: Library not loaded: /usr/local/opt/x265/lib/libx265.176.dylib\n",
        )
        with patch("bristlenose.doctor.shutil.which", return_value="/usr/local/bin/ffprobe"), \
                patch("bristlenose.doctor.subprocess.run", return_value=ran):
            result = check_ffprobe()
        assert result.status == CheckStatus.WARN
        assert "will not run" in result.detail and "libx265" in result.detail
        assert result.fix_key == "ffmpeg_will_not_run"

    def test_a_missing_ffprobe_does_not_stop_a_run(self) -> None:
        from bristlenose.doctor import check_ffprobe

        with patch("bristlenose.doctor.shutil.which", return_value=None):
            report = DoctorReport(results=[check_ffprobe()])
        assert not report.has_failures

    def test_both_fixes_have_text(self) -> None:
        from bristlenose.doctor_fixes import get_fix

        assert "reinstall it" in get_fix("ffmpeg_will_not_run", "brew").lower()
        assert "ffprobe" in get_fix("ffprobe_missing", "pip")


# ---------------------------------------------------------------------------
# check_ffmpeg — platform grid
# ---------------------------------------------------------------------------


@pytest.mark.usefixtures("which_is_shutil_which")
class TestCheckFfmpeg:
    def test_ffmpeg_found(self) -> None:
        with patch("bristlenose.doctor.shutil.which", return_value="/usr/bin/ffmpeg"):
            with patch("bristlenose.doctor.subprocess.run") as mock_run:
                mock_run.return_value = MagicMock(
                    returncode=0,
                    stdout="ffmpeg version 6.1.1 Copyright (c) 2000-2023\n",
                )
                result = check_ffmpeg()
        assert result.status == CheckStatus.OK
        assert "6.1.1" in result.detail
        assert "/usr/bin/ffmpeg" in result.detail

    def test_ffmpeg_not_found(self) -> None:
        with patch("bristlenose.doctor.shutil.which", return_value=None):
            result = check_ffmpeg()
        assert result.status == CheckStatus.FAIL
        assert result.fix_key == "ffmpeg_missing"

    def test_ffmpeg_that_cannot_start_fails(self) -> None:
        """N198: found on PATH but cannot be started (a bad architecture, a
        missing library): a failure naming the cause, never an OK row."""
        with patch("bristlenose.doctor.shutil.which", return_value="/usr/bin/ffmpeg"):
            with patch(
                "bristlenose.doctor.subprocess.run", side_effect=OSError("Exec format error")
            ):
                result = check_ffmpeg()
        assert result.status == CheckStatus.FAIL
        assert result.fix_key == "ffmpeg_will_not_run"
        assert "found, but it will not run (Exec format error)" in result.detail

    def test_ffmpeg_that_exits_non_zero_fails_with_its_own_error(self) -> None:
        with patch("bristlenose.doctor.shutil.which", return_value="/usr/bin/ffmpeg"):
            with patch("bristlenose.doctor.subprocess.run") as mock_run:
                mock_run.return_value = MagicMock(
                    returncode=127,
                    stdout="",
                    stderr="\ndyld: Library not loaded: libx264.dylib\n  Referenced from ffmpeg\n",
                )
                result = check_ffmpeg()
        assert result.status == CheckStatus.FAIL
        assert result.fix_key == "ffmpeg_will_not_run"
        assert "(dyld: Library not loaded: libx264.dylib)" in result.detail

    def test_ffmpeg_that_exits_non_zero_silently_says_the_exit_code(self) -> None:
        with patch("bristlenose.doctor.shutil.which", return_value="/usr/bin/ffmpeg"):
            with patch("bristlenose.doctor.subprocess.run") as mock_run:
                mock_run.return_value = MagicMock(returncode=1, stdout="", stderr="")
                result = check_ffmpeg()
        assert result.status == CheckStatus.FAIL
        assert "(exit code 1)" in result.detail

    def test_a_slow_first_run_is_not_a_failure(self) -> None:
        """A 5 s timeout is a Gatekeeper or virus-scan first run, not a broken
        binary: it stays OK."""
        import subprocess

        with patch("bristlenose.doctor.shutil.which", return_value="/usr/bin/ffmpeg"):
            with patch(
                "bristlenose.doctor.subprocess.run",
                side_effect=subprocess.TimeoutExpired("ffmpeg", 5),
            ):
                result = check_ffmpeg()
        assert result.status == CheckStatus.OK
        assert "/usr/bin/ffmpeg" in result.detail

    @pytest.mark.parametrize("ffmpeg_path", [
        "/usr/bin/ffmpeg",                             # Linux system
        "/opt/homebrew/bin/ffmpeg",                    # macOS Homebrew arm64
        "/usr/local/bin/ffmpeg",                       # macOS Homebrew Intel
        "/snap/bristlenose/current/usr/bin/ffmpeg",    # snap
        "C:\\ffmpeg\\bin\\ffmpeg.exe",                 # Windows
    ])
    def test_ffmpeg_paths(self, ffmpeg_path: str) -> None:
        """FFmpeg found at various platform-specific paths."""
        with patch("bristlenose.doctor.shutil.which", return_value=ffmpeg_path):
            with patch("bristlenose.doctor.subprocess.run") as mock_run:
                mock_run.return_value = MagicMock(
                    returncode=0,
                    stdout="ffmpeg version 7.0 Copyright\n",
                )
                result = check_ffmpeg()
        assert result.status == CheckStatus.OK
        assert ffmpeg_path in result.detail


# ---------------------------------------------------------------------------
# check_backend — hardware/GPU grid
# ---------------------------------------------------------------------------


class TestCheckBackend:

    @pytest.fixture(autouse=True)
    def _mlx_starts(self):
        """The child-process probe is its own subject (tests/test_hardware.py); here it
        would start a real process on a real GPU, which these cases are not about."""
        from bristlenose.utils.hardware import MlxProbe

        with patch("bristlenose.utils.hardware.probe_mlx_starts", return_value=MlxProbe(ok=True)):
            yield
    def test_backend_graceful_on_this_machine(self) -> None:
        """check_backend never raises — returns a valid CheckResult regardless."""
        with patch("platform.system", return_value="Linux"):
            with patch("platform.machine", return_value="x86_64"):
                with patch("shutil.which", return_value=None):
                    result = check_backend()

        assert result.status in (CheckStatus.OK, CheckStatus.WARN, CheckStatus.FAIL)
        assert result.label == "Transcription"

    def test_backend_missing_faster_whisper(self) -> None:
        # Pin to Linux so MLX-on-Apple-Silicon doesn't satisfy the check.
        saved = sys.modules.pop("faster_whisper", None)
        try:
            with (
                patch("platform.system", return_value="Linux"),
                patch("platform.machine", return_value="x86_64"),
                patch("builtins.__import__", side_effect=_import_blocker("faster_whisper")),
            ):
                result = check_backend()
        finally:
            if saved is not None:
                sys.modules["faster_whisper"] = saved
        assert result.status == CheckStatus.FAIL
        assert result.fix_key == "backend_import_fail"

    def test_apple_silicon_with_mlx(self) -> None:
        """macOS arm64 with MLX installed → OK, shows MLX accelerator."""
        with (
            patch("bristlenose.utils.hardware.module_installed", return_value=True),
            patch("platform.system", return_value="Darwin"),
            patch("platform.machine", return_value="arm64"),
            patch("shutil.which", return_value=None),
        ):
            result = check_backend()
        assert result.status == CheckStatus.OK
        assert "(MLX)" in result.detail

    def test_apple_silicon_without_mlx(self) -> None:
        """macOS arm64 without MLX → WARN with mlx_not_installed fix."""
        mock_fw = MagicMock(__version__="1.2.1")
        mock_ct2 = MagicMock(__version__="4.6.3")
        mock_ct2.get_cuda_device_count.return_value = 0

        with (
            patch.dict(sys.modules, {"faster_whisper": mock_fw, "ctranslate2": mock_ct2}),
            patch(
                "bristlenose.utils.hardware.module_installed",
                side_effect=lambda name: name != "mlx_whisper",
            ),
            patch("platform.system", return_value="Darwin"),
            patch("platform.machine", return_value="arm64"),
            patch("shutil.which", return_value=None),
        ):
            result = check_backend()
        assert result.status == CheckStatus.WARN
        assert result.fix_key == "mlx_not_installed"
        assert "Apple Silicon" in result.detail

    def test_installed_but_cannot_start_is_a_failure_with_the_reason(self) -> None:
        """MLX present on disk, Metal absent: doctor must say so, in words, before a run
        dies on a native abort that classifies as nothing."""
        from bristlenose.utils.hardware import MlxProbe

        with (
            patch("bristlenose.utils.hardware.module_installed", return_value=True),
            patch(
                "bristlenose.utils.hardware.probe_mlx_starts",
                return_value=MlxProbe(ok=False, detail="the probe was stopped by signal 5"),
            ),
            patch("platform.system", return_value="Darwin"),
            patch("platform.machine", return_value="arm64"),
            patch("shutil.which", return_value=None),
        ):
            result = check_backend()
        assert result.status == CheckStatus.FAIL
        assert result.fix_key == "mlx_cannot_start"
        assert "cannot start" in result.detail and "signal 5" in result.detail

    def test_the_message_is_one_the_mac_app_classifies_as_a_speech_model_failure(self) -> None:
        """categoriseFailure lowercases the output tail and matches the whisper pattern; read
        that pattern from PipelineRunner.swift so the two cannot drift apart."""
        import re
        from pathlib import Path

        from bristlenose.utils.hardware import MlxProbe

        swift = (
            Path(__file__).resolve().parent.parent
            / "desktop" / "Bristlenose" / "Bristlenose" / "PipelineRunner.swift"
        ).read_text(encoding="utf-8")
        m = re.search(r'matches\(tail, #"([^"]*mlx cannot start[^"]*)"#\) \{\s*return \.whisper', swift) \
            or re.search(r'if matches\(tail, #"([^"]*faster_whisper[^"]*)"#\)', swift)
        assert m, "the .whisper classifier in PipelineRunner.swift moved; update this test"
        with (
            patch("bristlenose.utils.hardware.module_installed", return_value=True),
            patch(
                "bristlenose.utils.hardware.probe_mlx_starts",
                return_value=MlxProbe(ok=False, detail="the probe was stopped by signal 5"),
            ),
            patch("platform.system", return_value="Darwin"),
            patch("platform.machine", return_value="arm64"),
            patch("shutil.which", return_value=None),
        ):
            detail = check_backend().detail
        assert re.search(m.group(1), detail.lower())

    def test_not_installed_is_not_probed(self) -> None:
        """No MLX, no child process: the probe is for an install that might not start."""
        mock_fw = MagicMock(__version__="1.2.1")
        mock_ct2 = MagicMock(__version__="4.6.3")
        mock_ct2.get_cuda_device_count.return_value = 0
        with (
            patch.dict(sys.modules, {"faster_whisper": mock_fw, "ctranslate2": mock_ct2}),
            patch(
                "bristlenose.utils.hardware.module_installed",
                side_effect=lambda name: name != "mlx_whisper",
            ),
            patch("bristlenose.utils.hardware.probe_mlx_starts") as probe,
            patch("platform.system", return_value="Darwin"),
            patch("platform.machine", return_value="arm64"),
            patch("shutil.which", return_value=None),
        ):
            check_backend()
        probe.assert_not_called()

    def test_apple_silicon_never_imports_mlx(self) -> None:
        """The check asks whether MLX is installed; it must not import it.

        Importing mlx creates the Metal device, and where that fails the process
        dies on a native abort that no `except` catches (clean macOS 15 guest,
        30 Oct 2026): the preflight of every `run` would die with it.
        """
        real_import = builtins.__import__

        def guard(name: str, *args: Any, **kwargs: Any) -> Any:
            if name.split(".")[0] in {"mlx", "mlx_whisper"}:
                raise AssertionError(f"check_backend imported {name}")
            return real_import(name, *args, **kwargs)

        with (
            patch("bristlenose.utils.hardware.module_installed", return_value=True),
            patch("platform.system", return_value="Darwin"),
            patch("platform.machine", return_value="arm64"),
            patch("shutil.which", return_value=None),
            patch("builtins.__import__", side_effect=guard),
        ):
            result = check_backend()
        assert result.status == CheckStatus.OK

    def test_nvidia_gpu_with_cuda(self) -> None:
        """Linux x86_64 with NVIDIA GPU and the CUDA libraries → OK."""
        mock_fw = MagicMock(__version__="1.2.1")
        mock_ct2 = MagicMock(__version__="4.6.3")
        mock_ct2.get_cuda_device_count.return_value = 1

        with (
            patch.dict(sys.modules, {
                "faster_whisper": mock_fw,
                "ctranslate2": mock_ct2,
            }),
            patch("platform.system", return_value="Linux"),
            patch("platform.machine", return_value="x86_64"),
            patch("shutil.which", return_value=None),
            patch("bristlenose.utils.hardware.cuda_libraries_missing", return_value=[]),
        ):
            result = check_backend()
        assert result.status == CheckStatus.OK
        assert "CUDA" in result.detail

    @pytest.mark.usefixtures("which_is_shutil_which")
    def test_nvidia_gpu_without_cuda_runtime(self) -> None:
        """Linux x86_64 with nvidia-smi but no CUDA runtime → WARN."""
        mock_fw = MagicMock(__version__="1.2.1")
        mock_ct2 = MagicMock(__version__="4.6.3")
        mock_ct2.get_cuda_device_count.return_value = 0

        with (
            patch.dict(sys.modules, {
                "faster_whisper": mock_fw,
                "ctranslate2": mock_ct2,
            }),
            patch("platform.system", return_value="Linux"),
            patch("platform.machine", return_value="x86_64"),
            # nvidia-smi found → NVIDIA GPU present
            patch("shutil.which", return_value="/usr/bin/nvidia-smi"),
        ):
            result = check_backend()
        assert result.status == CheckStatus.WARN
        assert result.fix_key == "cuda_not_available"
        assert "NVIDIA GPU detected" in result.detail

    @pytest.mark.usefixtures("which_is_shutil_which")
    def test_nvidia_gpu_without_cublas(self) -> None:
        """A driver without cuBLAS: ctranslate2 counts the GPU, transcription
        cannot use it. doctor said "(CUDA)" here until 19 Nov 2026."""
        mock_fw = MagicMock(__version__="1.2.1")
        mock_ct2 = MagicMock(__version__="4.9.0")
        mock_ct2.get_cuda_device_count.return_value = 1

        with (
            patch.dict(sys.modules, {
                "faster_whisper": mock_fw,
                "ctranslate2": mock_ct2,
            }),
            patch("platform.system", return_value="Linux"),
            patch("platform.machine", return_value="x86_64"),
            patch("shutil.which", return_value="/usr/bin/nvidia-smi"),
            patch(
                "bristlenose.utils.hardware.cuda_libraries_missing",
                return_value=["libcublas.so.12"],
            ),
        ):
            result = check_backend()
        assert result.status == CheckStatus.WARN
        assert result.fix_key == "cuda_not_available"
        assert "libcublas.so.12 not found" in result.detail
        assert "(CUDA)" not in result.detail

    @pytest.mark.usefixtures("which_is_shutil_which")
    def test_a_windows_gpu_check_never_raises(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """On the Windows runner, the library check read a mocked ctranslate2's
        __file__ and raised out of check_backend (found in review, 19 Nov 2026)."""
        mock_fw = MagicMock(__version__="1.2.1")
        mock_ct2 = MagicMock(__version__="4.9.0")
        mock_ct2.get_cuda_device_count.return_value = 1
        monkeypatch.setattr(sys, "platform", "win32")
        monkeypatch.setattr(sys, "frozen", False, raising=False)
        monkeypatch.setenv("PATH", "")

        with (
            patch.dict(sys.modules, {
                "faster_whisper": mock_fw,
                "ctranslate2": mock_ct2,
            }),
            patch("platform.system", return_value="Windows"),
            patch("platform.machine", return_value="AMD64"),
            patch("shutil.which", return_value="C:\\Windows\\System32\\nvidia-smi.exe"),
        ):
            result = check_backend()
        assert result.status == CheckStatus.WARN
        assert "cublas64_12.dll" in result.detail

    @pytest.mark.parametrize(("chosen", "shown"), [("cpu", "(CPU, as set)"), ("cuda", "(CUDA, as set)")])
    @pytest.mark.usefixtures("which_is_shutil_which")
    def test_the_device_setting_is_what_doctor_reports(
        self, chosen: str, shown: str, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """BRISTLENOSE_WHISPER_DEVICE decides the run, so doctor reports it, and a
        chosen device on a working GPU draws no warning."""
        import types

        monkeypatch.setattr(sys, "platform", "linux")

        mock_fw = MagicMock(__version__="1.2.1")
        mock_ct2 = MagicMock(__version__="4.9.0")
        mock_ct2.get_cuda_device_count.return_value = 1
        settings = types.SimpleNamespace(whisper_device=chosen)

        with (
            patch.dict(sys.modules, {
                "faster_whisper": mock_fw,
                "ctranslate2": mock_ct2,
            }),
            patch("platform.system", return_value="Linux"),
            patch("platform.machine", return_value="x86_64"),
            patch("shutil.which", return_value="/usr/bin/nvidia-smi"),
            patch("bristlenose.utils.hardware.cuda_libraries_missing", return_value=[]),
        ):
            result = check_backend(settings)  # type: ignore[arg-type]
        assert result.status == CheckStatus.OK
        assert shown in result.detail

    @pytest.mark.parametrize(
        ("gpus", "missing", "status"),
        [(0, [], CheckStatus.FAIL), (1, ["libcublas.so.12"], CheckStatus.WARN)],
    )
    @pytest.mark.usefixtures("which_is_shutil_which")
    def test_a_forced_gpu_that_cannot_work_is_flagged(
        self, gpus: int, missing: list[str], status: CheckStatus, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """BRISTLENOSE_WHISPER_DEVICE=cuda with no GPU got a green tick and a run
        that would fail. With no GPU that is certain (FAIL); with a GPU whose
        libraries the check cannot find it is only a warning, because the
        setting exists for a setup the check misjudges."""
        import types

        monkeypatch.setattr(sys, "platform", "linux")
        mock_fw = MagicMock(__version__="1.2.1")
        mock_ct2 = MagicMock(__version__="4.9.0")
        mock_ct2.get_cuda_device_count.return_value = gpus
        settings = types.SimpleNamespace(whisper_device="cuda")

        with (
            patch.dict(sys.modules, {
                "faster_whisper": mock_fw,
                "ctranslate2": mock_ct2,
            }),
            patch("platform.system", return_value="Linux"),
            patch("platform.machine", return_value="x86_64"),
            patch("shutil.which", return_value=None),
            patch("bristlenose.utils.hardware.cuda_libraries_missing", return_value=missing),
        ):
            result = check_backend(settings)  # type: ignore[arg-type]
        assert result.status == status
        assert result.fix_key == "cuda_forced_unavailable"
        assert get_fix("cuda_forced_unavailable", "pip").startswith("BRISTLENOSE_WHISPER_DEVICE is set to cuda")

    @pytest.mark.usefixtures("which_is_shutil_which")
    def test_a_forced_gpu_on_a_mac_does_not_block_the_run(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """On a Mac, cuda is ignored and the run uses the CPU, so a .env shared with a
        Linux GPU box must not fail doctor (and with it the run's preflight)."""
        import types

        monkeypatch.setattr(sys, "platform", "darwin")
        mock_fw = MagicMock(__version__="1.2.1")
        mock_ct2 = MagicMock(__version__="4.9.0")
        mock_ct2.get_cuda_device_count.return_value = 0
        with (
            patch.dict(sys.modules, {"faster_whisper": mock_fw, "ctranslate2": mock_ct2}),
            patch("platform.system", return_value="Darwin"),
            patch("platform.machine", return_value="x86_64"),
            patch("shutil.which", return_value=None),
        ):
            result = check_backend(types.SimpleNamespace(whisper_device="cuda"))  # type: ignore[arg-type]
        assert result.status == CheckStatus.OK
        assert "(CPU)" in result.detail

    @pytest.mark.usefixtures("which_is_shutil_which")
    def test_the_winget_build_with_an_nvidia_gpu_says_cpu(
        self, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """The frozen Windows build is CPU-only by design; doctor counted the GPU
        anyway and said "(CUDA)" for a run that would use the CPU."""
        mock_fw = MagicMock(__version__="1.2.1")
        mock_ct2 = MagicMock(__version__="4.8.2")
        mock_ct2.get_cuda_device_count.return_value = 1
        monkeypatch.setattr(sys, "platform", "win32")
        monkeypatch.setattr(sys, "frozen", True, raising=False)

        with (
            patch.dict(sys.modules, {
                "faster_whisper": mock_fw,
                "ctranslate2": mock_ct2,
            }),
            patch("platform.system", return_value="Windows"),
            patch("platform.machine", return_value="AMD64"),
            patch("shutil.which", return_value="C:\\Windows\\System32\\nvidia-smi.exe"),
        ):
            result = check_backend()
        assert result.status == CheckStatus.WARN
        assert "(CUDA)" not in result.detail
        assert "Windows installer build has no CUDA libraries" in result.detail

    def test_linux_cpu_only(self) -> None:
        """Linux x86_64, no GPU at all → OK with CPU."""
        mock_fw = MagicMock(__version__="1.2.1")
        mock_ct2 = MagicMock(__version__="4.6.3")
        mock_ct2.get_cuda_device_count.return_value = 0

        with (
            patch.dict(sys.modules, {
                "faster_whisper": mock_fw,
                "ctranslate2": mock_ct2,
            }),
            patch("platform.system", return_value="Linux"),
            patch("platform.machine", return_value="x86_64"),
            patch("shutil.which", return_value=None),
        ):
            result = check_backend()
        assert result.status == CheckStatus.OK
        assert "CPU" in result.detail

    def test_linux_arm64_cpu_only(self) -> None:
        """Linux arm64 (e.g. RPi, Graviton), no GPU → OK with CPU."""
        mock_fw = MagicMock(__version__="1.2.1")
        mock_ct2 = MagicMock(__version__="4.6.3")
        mock_ct2.get_cuda_device_count.return_value = 0

        with (
            patch.dict(sys.modules, {
                "faster_whisper": mock_fw,
                "ctranslate2": mock_ct2,
            }),
            patch("platform.system", return_value="Linux"),
            patch("platform.machine", return_value="aarch64"),
            patch("shutil.which", return_value=None),
        ):
            result = check_backend()
        assert result.status == CheckStatus.OK
        assert "CPU" in result.detail

    def test_macos_intel_cpu_only(self) -> None:
        """macOS x86_64 (Intel Mac), no MLX path → OK with CPU."""
        mock_fw = MagicMock(__version__="1.2.1")
        mock_ct2 = MagicMock(__version__="4.6.3")
        mock_ct2.get_cuda_device_count.return_value = 0

        with (
            patch.dict(sys.modules, {
                "faster_whisper": mock_fw,
                "ctranslate2": mock_ct2,
            }),
            patch("platform.system", return_value="Darwin"),
            patch("platform.machine", return_value="x86_64"),
            patch("shutil.which", return_value=None),
        ):
            result = check_backend()
        # Intel Mac: not arm64, so Apple Silicon check doesn't trigger
        assert result.status == CheckStatus.OK
        assert "CPU" in result.detail

    def test_windows_cpu_only(self) -> None:
        """Windows x86_64, CPU only → OK."""
        mock_fw = MagicMock(__version__="1.2.1")
        mock_ct2 = MagicMock(__version__="4.6.3")
        mock_ct2.get_cuda_device_count.return_value = 0

        with (
            patch.dict(sys.modules, {
                "faster_whisper": mock_fw,
                "ctranslate2": mock_ct2,
            }),
            patch("platform.system", return_value="Windows"),
            patch("platform.machine", return_value="AMD64"),
            patch("shutil.which", return_value=None),
        ):
            result = check_backend()
        assert result.status == CheckStatus.OK
        assert "CPU" in result.detail

    def test_ctranslate2_import_error(self) -> None:
        """ctranslate2 fails to import → FAIL."""
        mock_fw = MagicMock(__version__="1.2.1")

        saved_ct2 = sys.modules.pop("ctranslate2", None)
        try:
            with (
                patch.dict(sys.modules, {"faster_whisper": mock_fw}),
                patch("platform.system", return_value="Linux"),
                patch("platform.machine", return_value="x86_64"),
                patch("builtins.__import__", side_effect=_import_blocker("ctranslate2")),
            ):
                result = check_backend()
        finally:
            if saved_ct2 is not None:
                sys.modules["ctranslate2"] = saved_ct2
        assert result.status == CheckStatus.FAIL
        assert result.fix_key == "backend_import_fail"


# ---------------------------------------------------------------------------
# check_whisper_model
# ---------------------------------------------------------------------------


class TestCheckWhisperModel:
    @pytest.fixture(autouse=True)
    def _no_real_hardware_probe(self):
        """``check_whisper_model`` resolves the backend through ``detect_hardware``,
        which imports ``mlx_whisper`` on Apple Silicon. Several tests here swap
        ``sys.modules`` with ``patch.dict``; a native module first imported inside
        that swap is dropped when it is undone, and re-importing it later in the
        same process aborts the interpreter (mlx's extension initialises twice).
        Stub the probe for every test in the class, as the newer tests already do.
        """
        with patch("bristlenose.utils.hardware.detect_hardware"):
            yield

    def test_model_cached(self) -> None:
        settings = _settings(whisper_model="large-v3-turbo")

        mock_repo = MagicMock()
        mock_repo.repo_id = "Systran/faster-whisper-large-v3-turbo"
        mock_repo.size_on_disk = 1_600_000_000

        mock_cache = MagicMock()
        mock_cache.repos = [mock_repo]

        with patch.dict(sys.modules, {"huggingface_hub": MagicMock()}):
            result = check_whisper_model(settings)

        # May or may not find the model — just verify valid result
        assert result.status in (CheckStatus.OK, CheckStatus.SKIP)
        assert "large-v3-turbo" in result.detail

    def test_model_not_cached(self) -> None:
        settings = _settings(whisper_model="tiny")
        with patch.dict(sys.modules, {"huggingface_hub": None}):
            result = check_whisper_model(settings)
        assert result.status == CheckStatus.SKIP
        assert "tiny" in result.detail
        assert "not cached" in result.detail

    @pytest.mark.parametrize(
        ("backend", "model", "size"),
        [
            ("faster-whisper", "small", "~490 MB"),
            ("faster-whisper", "large-v3", "~3.1 GB"),
            ("mlx", "tiny", "~74 MB"),
            ("mlx", "large-v3-turbo", "~1.6 GB"),
        ],
    )
    def test_not_cached_names_the_models_own_size(
        self, backend: str, model: str, size: str
    ) -> None:
        """Was ``~1.5 GB`` for every model (4 Oct 2026: ``small`` is ~490 MB)."""
        settings = _settings(whisper_model=model)
        with (
            patch.dict(sys.modules, {"huggingface_hub": None}),
            patch("bristlenose.utils.hardware.detect_hardware"),
            patch("bristlenose.stages.s05_transcribe._resolve_backend", return_value=backend),
        ):
            result = check_whisper_model(settings)
        assert result.detail == f"{model} not cached ({size} download on first run)"

    def test_typo_warns_instead_of_reading_as_not_cached(self) -> None:
        settings = _settings(whisper_model="smal")
        with (
            patch("bristlenose.utils.hardware.detect_hardware"),
            patch(
                "bristlenose.stages.s05_transcribe._resolve_backend",
                return_value="faster-whisper",
            ),
        ):
            result = check_whisper_model(settings)
        assert result.status == CheckStatus.WARN
        assert "There is no Whisper model called `smal`. Did you mean `small`?" in result.detail

    @pytest.mark.parametrize("model", ["tiny", "base", "small", "medium", "large-v3", "large-v3-turbo"])
    def test_model_names(self, model: str) -> None:
        """All supported model names produce valid results."""
        settings = _settings(whisper_model=model)
        with patch.dict(sys.modules, {"huggingface_hub": None}):
            result = check_whisper_model(settings)
        assert result.status in (CheckStatus.OK, CheckStatus.SKIP)
        assert model in result.detail


# ---------------------------------------------------------------------------
# check_api_key
# ---------------------------------------------------------------------------


class TestCheckApiKey:
    @pytest.mark.parametrize(
        ("provider", "product", "validator"),
        [
            ("anthropic", "Claude", "_validate_anthropic_key"),
            ("openai", "ChatGPT", "_validate_openai_key"),
            ("google", "Gemini", "_validate_google_key"),
        ],
    )
    @pytest.mark.parametrize(
        "verdict", [None, (True, ""), (False, "401 Unauthorized"), (None, "timeout")]
    )
    def test_the_row_names_the_product_not_the_company(
        self, provider: str, product: str, validator: str, verdict: tuple | None
    ) -> None:
        """House rule: researchers know Claude and ChatGPT, not Anthropic and OpenAI.

        Seen on the 0.50.1 snap (23 Dec 2026): "No Anthropic API key".
        """
        key = "sk-ant-api03-abcdefghijklmnop" if verdict else ""
        settings = _settings(llm_provider=provider, **{f"{provider}_api_key": key})
        with patch(f"bristlenose.doctor.{validator}", return_value=verdict or (True, "")):
            result = check_api_key(settings)
        assert product in result.detail, result.detail
        for company in ("Anthropic", "OpenAI", "Google"):
            assert company not in result.detail, result.detail

    def test_every_missing_key_row_is_one_the_mac_app_reads_as_not_set_up(self) -> None:
        """categoriseFailure matches the missing-key rows by their words; read that
        pattern from PipelineRunner.swift, so renaming a row (as 0.51.0 did, from the
        company to the product name) cannot quietly turn "not set up" into "unknown"."""
        import re

        swift = (
            Path(__file__).resolve().parent.parent
            / "desktop" / "Bristlenose" / "Bristlenose" / "PipelineRunner.swift"
        ).read_text(encoding="utf-8")
        m = re.search(
            r'matches\(\s*tail,\s*#"([^"]*api key[^"]*)"#\s*\)\s*\{\s*return \.providerNotSetUp',
            swift,
        )
        assert m, "the .providerNotSetUp classifier in PipelineRunner.swift moved; update this test"
        missing = [
            check_api_key(_settings(llm_provider=p, **{f"{p}_api_key": ""}))
            for p in ("anthropic", "openai", "google")
        ] + [
            check_api_key(_settings(llm_provider="azure", azure_endpoint="", azure_api_key="")),
            check_api_key(_settings(
                llm_provider="azure", azure_endpoint="https://x.openai.azure.com",
                azure_api_key="",
            )),
            check_api_key(_settings(
                llm_provider="azure", azure_endpoint="https://x.openai.azure.com",
                azure_api_key="k" * 20, azure_deployment="",
            )),
        ]
        for result in missing:
            assert result.status == CheckStatus.FAIL, result
            assert re.search(m.group(1), result.detail.lower()), result.detail
        # The any-llm row (check_anyllm_key's detail is explain()'s first line).
        from bristlenose.llm import anyllm

        for inner, env in (("mistral", "MISTRAL_API_KEY"), ("openrouter", "OPENROUTER_API_KEY")):
            row = anyllm.explain(anyllm.Readiness(status="no-key", inner=inner, env_var=env))[0]
            assert re.search(m.group(1), row.lower()), row

    def test_anthropic_key_present(self) -> None:
        settings = _settings(
            llm_provider="anthropic",
            anthropic_api_key="sk-ant-api03-abcdefghijklmnop",
        )
        with patch("bristlenose.doctor._validate_anthropic_key", return_value=(True, "")):
            result = check_api_key(settings)
        assert result.status == CheckStatus.OK
        assert "Claude" in result.detail

    def test_anthropic_key_missing(self) -> None:
        settings = _settings(llm_provider="anthropic", anthropic_api_key="")
        result = check_api_key(settings)
        assert result.status == CheckStatus.FAIL
        assert result.fix_key == "api_key_missing_anthropic"

    def test_anthropic_key_invalid(self) -> None:
        settings = _settings(
            llm_provider="anthropic",
            anthropic_api_key="sk-ant-bad-key-12345",
        )
        with patch(
            "bristlenose.doctor._validate_anthropic_key",
            return_value=(False, "401 Unauthorized"),
        ):
            result = check_api_key(settings)
        assert result.status == CheckStatus.FAIL
        assert result.fix_key == "api_key_invalid_anthropic"
        assert "rejected" in result.detail

    def test_anthropic_key_validation_network_error(self) -> None:
        """Network error during validation → still OK (key is present)."""
        settings = _settings(
            llm_provider="anthropic",
            anthropic_api_key="sk-ant-api03-abcdefghijklmnop",
        )
        with patch(
            "bristlenose.doctor._validate_anthropic_key",
            return_value=(None, "Connection refused"),
        ):
            result = check_api_key(settings)
        assert result.status == CheckStatus.OK
        assert "could not validate" in result.detail

    def test_openai_key_present(self) -> None:
        settings = _settings(
            llm_provider="openai",
            openai_api_key="sk-openai-test-key-abcdef",
        )
        with patch("bristlenose.doctor._validate_openai_key", return_value=(True, "")):
            result = check_api_key(settings)
        assert result.status == CheckStatus.OK
        assert "ChatGPT" in result.detail

    def test_openai_key_missing(self) -> None:
        settings = _settings(llm_provider="openai", openai_api_key="")
        result = check_api_key(settings)
        assert result.status == CheckStatus.FAIL
        assert result.fix_key == "api_key_missing_openai"

    def test_openai_key_invalid(self) -> None:
        settings = _settings(
            llm_provider="openai",
            openai_api_key="sk-bad-key-xyz",
        )
        with patch(
            "bristlenose.doctor._validate_openai_key",
            return_value=(False, "401 Unauthorized"),
        ):
            result = check_api_key(settings)
        assert result.status == CheckStatus.FAIL
        assert result.fix_key == "api_key_invalid_openai"

    def test_openai_key_validation_network_error(self) -> None:
        settings = _settings(
            llm_provider="openai",
            openai_api_key="sk-openai-test-key-abcdef",
        )
        with patch(
            "bristlenose.doctor._validate_openai_key",
            return_value=(None, "timeout"),
        ):
            result = check_api_key(settings)
        assert result.status == CheckStatus.OK
        assert "could not validate" in result.detail

    def test_unknown_provider(self) -> None:
        settings = _settings(llm_provider="gemini", anthropic_api_key="")
        result = check_api_key(settings)
        assert result.status == CheckStatus.FAIL

    def test_anthropic_key_masking_short_key(self) -> None:
        """Short keys still produce a masked display."""
        settings = _settings(
            llm_provider="anthropic",
            anthropic_api_key="short",
        )
        with patch("bristlenose.doctor._validate_anthropic_key", return_value=(True, "")):
            result = check_api_key(settings)
        assert result.status == CheckStatus.OK
        assert "(set)" in result.detail

    def test_anthropic_key_masking_long_key(self) -> None:
        """Long keys show sk-ant-...xxx."""
        settings = _settings(
            llm_provider="anthropic",
            anthropic_api_key="sk-ant-api03-abcdefghijklmnopqrstuvwxyz",
        )
        with patch("bristlenose.doctor._validate_anthropic_key", return_value=(True, "")):
            result = check_api_key(settings)
        assert result.status == CheckStatus.OK
        assert "sk-ant-..." in result.detail


# ---------------------------------------------------------------------------
# Key validators never put the key in their error text
# ---------------------------------------------------------------------------

_SECRET = "sk-ant-api03-SECRETVALUE0123456789abcdef"


def _validators():
    from bristlenose.doctor import (
        _validate_anthropic_key,
        _validate_azure_key,
        _validate_google_key,
        _validate_openai_key,
    )

    return [
        pytest.param(_validate_anthropic_key, id="anthropic"),
        pytest.param(_validate_openai_key, id="openai"),
        pytest.param(_validate_google_key, id="google"),
        pytest.param(
            lambda key: _validate_azure_key(
                "https://x.openai.azure.com", key, "dep", "2024-02-01"),
            id="azure",
        ),
    ]


class TestKeyValidatorsNeverEchoTheKey:
    """The doctor table is printed on every run, so an error carrying the key
    puts a secret in scrollback and captured logs. A key with a line break
    made urllib raise "Invalid header value b'<key>\\n'" verbatim."""

    @pytest.mark.parametrize("validate", _validators())
    @pytest.mark.parametrize("key", [
        _SECRET + "\n", _SECRET + "\r\n", " " + _SECRET, "sk-ant-AAAA\nBBBBBBBB",
        "sk-ant-AAAA BBBBBBBB",
    ])
    def test_unsendable_key_is_rejected_without_a_request(self, validate, key) -> None:
        with patch("urllib.request.urlopen") as urlopen, patch(
            "urllib.request.OpenerDirector.open"
        ) as opener_open:
            valid, err = validate(key)
        urlopen.assert_not_called()
        opener_open.assert_not_called()
        assert valid is False
        assert key.strip() not in err
        assert "SECRET" not in err and "AAAA" not in err

    @pytest.mark.parametrize("validate", _validators())
    def test_unexpected_error_text_is_scrubbed(self, validate) -> None:
        err_text = f"Invalid header value b'{_SECRET}' at /v1?key={_SECRET}"
        with patch("urllib.request.urlopen", side_effect=ValueError(err_text)), patch(
            "urllib.request.OpenerDirector.open", side_effect=ValueError(err_text)
        ):
            valid, err = validate(_SECRET)
        assert valid is None
        assert _SECRET not in err


# ---------------------------------------------------------------------------
# check_network
# ---------------------------------------------------------------------------


class TestCheckNetwork:
    def test_network_reachable_anthropic(self) -> None:
        settings = _settings(llm_provider="anthropic")
        with patch("urllib.request.urlopen"):
            result = check_network(settings)
        assert result.status == CheckStatus.OK
        assert "api.anthropic.com" in result.detail

    def test_network_unreachable(self) -> None:
        import urllib.error

        settings = _settings(llm_provider="anthropic")
        with patch(
            "urllib.request.urlopen",
            side_effect=urllib.error.URLError("Connection refused"),
        ):
            result = check_network(settings)
        assert result.status == CheckStatus.FAIL
        assert result.fix_key == "network_unreachable"

    @pytest.mark.parametrize("endpoint", [
        "myres.openai.azure.com", "myres.openai.azure.com/", "//myres.openai.azure.com",
    ])
    def test_azure_endpoint_without_scheme_fails_with_advice(self, endpoint) -> None:
        """Was an uncaught ValueError from urllib.request.Request — a traceback
        out of every run's preflight for a one-word configuration slip."""
        settings = _settings(llm_provider="azure", azure_endpoint=endpoint)
        with patch("urllib.request.urlopen") as urlopen:
            result = check_network(settings)
        urlopen.assert_not_called()
        assert result.status == CheckStatus.FAIL
        assert "https://" in result.detail
        assert result.fix_key == "api_key_invalid_azure"

    def test_azure_endpoint_with_scheme_is_checked(self) -> None:
        settings = _settings(
            llm_provider="azure", azure_endpoint="https://myres.openai.azure.com/")
        with patch("urllib.request.urlopen"):
            result = check_network(settings)
        assert result.status == CheckStatus.OK
        assert "myres.openai.azure.com" in result.detail

    def test_network_reachable_openai(self) -> None:
        settings = _settings(llm_provider="openai")
        with patch("urllib.request.urlopen"):
            result = check_network(settings)
        assert result.status == CheckStatus.OK
        assert "api.openai.com" in result.detail

    def test_network_timeout(self) -> None:
        """Timeout is treated as unreachable."""
        import urllib.error

        settings = _settings(llm_provider="anthropic")
        with patch(
            "urllib.request.urlopen",
            side_effect=urllib.error.URLError("timed out"),
        ):
            result = check_network(settings)
        assert result.status == CheckStatus.FAIL

    def test_network_one_slow_first_handshake_is_not_unreachable(self) -> None:
        """A cold first TLS handshake outlasted the timeout; the rerun was fine."""
        import urllib.error

        settings = _settings(llm_provider="anthropic")
        with patch(
            "urllib.request.urlopen",
            side_effect=[urllib.error.URLError("timed out"), MagicMock()],
        ) as urlopen:
            result = check_network(settings)
        assert result.status == CheckStatus.OK
        assert urlopen.call_count == 2

    def test_install_specs_are_double_quoted(self) -> None:
        """cmd.exe passes single quotes through literally; double quotes work in
        cmd, PowerShell, bash and zsh (which would otherwise glob the brackets)."""
        import re

        import bristlenose

        pkg = Path(bristlenose.__file__).parent
        offenders = [
            f"{p.relative_to(pkg)}:{n}"
            for p in pkg.rglob("*.py")
            for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1)
            if re.search(r"install '[\w-]+\\?\[", line)
        ]
        assert offenders == []

    def test_network_unknown_provider_defaults_to_anthropic(self) -> None:
        """Unknown provider still checks something (defaults to anthropic)."""
        settings = _settings(llm_provider="gemini")
        with patch("urllib.request.urlopen"):
            result = check_network(settings)
        assert result.status == CheckStatus.OK
        assert "api.anthropic.com" in result.detail

    # -- HTTP error responses still mean the host is reachable ---------------

    def test_network_http_404_is_reachable(self) -> None:
        """Root URL returns 404 — host is reachable (the actual bug)."""
        import urllib.error

        settings = _settings(llm_provider="anthropic")
        err = urllib.error.HTTPError(
            url="https://api.anthropic.com",
            code=404,
            msg="Not Found",
            hdrs=None,  # type: ignore[arg-type]
            fp=None,
        )
        with patch("urllib.request.urlopen", side_effect=err):
            result = check_network(settings)
        assert result.status == CheckStatus.OK
        assert "api.anthropic.com" in result.detail
        assert "ms)" in result.detail

    def test_network_http_403_is_reachable(self) -> None:
        """403 Forbidden (e.g. unauthenticated HEAD) — still reachable."""
        import urllib.error

        settings = _settings(llm_provider="openai")
        err = urllib.error.HTTPError(
            url="https://api.openai.com",
            code=403,
            msg="Forbidden",
            hdrs=None,  # type: ignore[arg-type]
            fp=None,
        )
        with patch("urllib.request.urlopen", side_effect=err):
            result = check_network(settings)
        assert result.status == CheckStatus.OK
        assert "api.openai.com" in result.detail

    def test_network_http_500_is_reachable(self) -> None:
        """500 Internal Server Error — server is broken but reachable."""
        import urllib.error

        settings = _settings(llm_provider="anthropic")
        err = urllib.error.HTTPError(
            url="https://api.anthropic.com",
            code=500,
            msg="Internal Server Error",
            hdrs=None,  # type: ignore[arg-type]
            fp=None,
        )
        with patch("urllib.request.urlopen", side_effect=err):
            result = check_network(settings)
        assert result.status == CheckStatus.OK
        assert "api.anthropic.com" in result.detail

    def test_network_http_301_is_reachable(self) -> None:
        """301 redirect raised as HTTPError — still reachable."""
        import urllib.error

        settings = _settings(llm_provider="anthropic")
        err = urllib.error.HTTPError(
            url="https://api.anthropic.com",
            code=301,
            msg="Moved Permanently",
            hdrs=None,  # type: ignore[arg-type]
            fp=None,
        )
        with patch("urllib.request.urlopen", side_effect=err):
            result = check_network(settings)
        assert result.status == CheckStatus.OK

    # -- True network failures -----------------------------------------------

    def test_network_ssl_error_is_failure(self) -> None:
        """SSL certificate error — can't trust the connection, report FAIL."""
        import ssl
        import urllib.error

        settings = _settings(llm_provider="anthropic")
        ssl_err = ssl.SSLCertVerificationError(1, "certificate verify failed")
        err = urllib.error.URLError(ssl_err)
        with patch("urllib.request.urlopen", side_effect=err):
            result = check_network(settings)
        assert result.status == CheckStatus.FAIL
        assert result.fix_key == "network_unreachable"

    def test_network_dns_failure(self) -> None:
        """DNS resolution failure — host doesn't resolve."""
        import socket
        import urllib.error

        settings = _settings(llm_provider="anthropic")
        dns_err = socket.gaierror(8, "nodename nor servname provided")
        err = urllib.error.URLError(dns_err)
        with patch("urllib.request.urlopen", side_effect=err):
            result = check_network(settings)
        assert result.status == CheckStatus.FAIL
        assert result.fix_key == "network_unreachable"

    def test_network_connection_refused(self) -> None:
        """Connection refused — port not open."""
        import urllib.error

        settings = _settings(llm_provider="anthropic")
        err = urllib.error.URLError(ConnectionRefusedError("Connection refused"))
        with patch("urllib.request.urlopen", side_effect=err):
            result = check_network(settings)
        assert result.status == CheckStatus.FAIL
        assert result.fix_key == "network_unreachable"

    def test_network_generic_oserror_is_failure(self) -> None:
        """Unexpected OSError falls through to the catch-all except."""
        settings = _settings(llm_provider="anthropic")
        with patch("urllib.request.urlopen", side_effect=OSError("broken")):
            result = check_network(settings)
        assert result.status == CheckStatus.FAIL
        assert result.fix_key == "network_unreachable"

    def test_network_http_error_reports_elapsed_time(self) -> None:
        """HTTPError path still computes a plausible elapsed time."""
        import urllib.error

        settings = _settings(llm_provider="anthropic")
        err = urllib.error.HTTPError(
            url="https://api.anthropic.com",
            code=404,
            msg="Not Found",
            hdrs=None,  # type: ignore[arg-type]
            fp=None,
        )
        with patch("urllib.request.urlopen", side_effect=err):
            result = check_network(settings)
        assert result.status == CheckStatus.OK
        # Extract ms value — should be a non-negative integer.
        # Detail format: "api.anthropic.com reachable (Xms)"
        import re

        m = re.search(r"\((\d+)ms\)", result.detail)
        assert m is not None, f"Expected elapsed time in detail: {result.detail}"
        assert int(m.group(1)) >= 0

    def test_network_http_error_openai_provider(self) -> None:
        """HTTPError on OpenAI endpoint — correct host in detail."""
        import urllib.error

        settings = _settings(llm_provider="openai")
        err = urllib.error.HTTPError(
            url="https://api.openai.com",
            code=404,
            msg="Not Found",
            hdrs=None,  # type: ignore[arg-type]
            fp=None,
        )
        with patch("urllib.request.urlopen", side_effect=err):
            result = check_network(settings)
        assert result.status == CheckStatus.OK
        assert "api.openai.com" in result.detail

    def test_network_http_error_unknown_provider(self) -> None:
        """HTTPError with unknown provider — falls back to anthropic host."""
        import urllib.error

        settings = _settings(llm_provider="gemini")
        err = urllib.error.HTTPError(
            url="https://api.anthropic.com",
            code=404,
            msg="Not Found",
            hdrs=None,  # type: ignore[arg-type]
            fp=None,
        )
        with patch("urllib.request.urlopen", side_effect=err):
            result = check_network(settings)
        assert result.status == CheckStatus.OK
        assert "api.anthropic.com" in result.detail


# ---------------------------------------------------------------------------
# check_pii
# ---------------------------------------------------------------------------


class TestCheckPii:
    def test_pii_skip_when_disabled(self) -> None:
        """PII check skipped when pii_enabled=False (the default)."""
        settings = _settings()
        result = check_pii(settings)
        assert result.status == CheckStatus.SKIP
        assert "--redact-pii" in result.detail

    def test_pii_all_present(self) -> None:
        settings = _settings(pii_enabled=True)
        mock_spacy = MagicMock()
        mock_nlp = MagicMock()
        mock_nlp.meta = {"version": "3.8.0"}
        mock_spacy.load.return_value = mock_nlp

        with patch.dict(sys.modules, {
            "presidio_analyzer": MagicMock(),
            "spacy": mock_spacy,
        }):
            with patch("importlib.metadata.version", return_value="2.2.360"):
                result = check_pii(settings)

        assert result.status == CheckStatus.OK
        assert "presidio" in result.detail
        assert "spaCy" in result.detail

    @staticmethod
    def _absent_model_result(settings, method: str = "pip"):
        mock_spacy = MagicMock()
        mock_spacy.load.side_effect = OSError("model not found")
        with patch.dict(sys.modules, {"presidio_analyzer": MagicMock(), "spacy": mock_spacy}), \
                patch("importlib.metadata.version", return_value="2.2.360"), \
                patch("bristlenose.doctor_fixes.detect_install_method", return_value=method):
            return check_pii(settings)

    @pytest.mark.parametrize("method", ["pip", "brew", "snap", "rpm"])
    def test_pii_model_absent_warns_where_the_run_can_fetch_it(
        self, method: str, tmp_path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """This FAILed, so `run --redact-pii` was refused at preflight and the
        stage-7 fetch it promised was unreachable through `run` — on every
        channel, not only the snap and the RPM (reproduced there on 0.36.0)."""
        monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
        monkeypatch.delenv("_BRISTLENOSE_HOSTED_BY_DESKTOP", raising=False)
        result = self._absent_model_result(_settings(pii_enabled=True), method)
        assert result.status == CheckStatus.WARN
        assert "first --redact-pii run" in result.detail

    def test_pii_model_absent_fails_under_no_fetch(
        self, tmp_path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """--no-fetch would make stage 7 refuse after transcription; say so first."""
        monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
        result = self._absent_model_result(_settings(pii_enabled=True, no_fetch=True))
        assert result.status == CheckStatus.FAIL
        assert result.fix_key == "spacy_model_missing"

    def test_pii_model_absent_fails_in_the_frozen_sidecar(
        self, tmp_path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The desktop sidecar and the Windows installer cannot fetch at all."""
        monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
        monkeypatch.setattr(sys, "frozen", True, raising=False)
        result = self._absent_model_result(_settings(pii_enabled=True))
        assert result.status == CheckStatus.FAIL
        assert result.fix_key == "spacy_model_missing"

    def test_pii_damaged_user_cache_is_not_blamed_on_the_override(
        self, tmp_path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A cached copy that fails to load is ours to re-fetch; telling the user
        to fix BRISTLENOSE_PII_MODEL_DIR, which they never set, would mislead."""
        monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
        monkeypatch.delenv("BRISTLENOSE_PII_MODEL_DIR", raising=False)
        cached = tmp_path / "bristlenose" / "models" / "en_core_web_lg-3.8.0"
        cached.mkdir(parents=True)
        (cached / "meta.json").write_text("{}", encoding="utf-8")
        (cached / "config.cfg").write_text("", encoding="utf-8")
        settings = _settings(pii_enabled=True)
        mock_spacy = MagicMock()
        mock_spacy.load.side_effect = OSError("[E050] damaged")
        with patch.dict(sys.modules, {"presidio_analyzer": MagicMock(), "spacy": mock_spacy}), \
                patch("importlib.metadata.version", return_value="2.2.360"):
            result = check_pii(settings)
        assert result.status == CheckStatus.FAIL
        assert result.fix_key == "spacy_model_missing"
        assert "delete it" in result.detail

    def test_pii_presidio_missing(self) -> None:
        """presidio not installed → FAIL."""
        settings = _settings(pii_enabled=True)
        saved = sys.modules.pop("presidio_analyzer", None)
        try:
            with patch(
                "builtins.__import__",
                side_effect=_import_blocker("presidio_analyzer"),
            ):
                result = check_pii(settings)
        finally:
            if saved is not None:
                sys.modules["presidio_analyzer"] = saved
        assert result.status == CheckStatus.FAIL

    def test_pii_spacy_not_installed(self) -> None:
        """spaCy itself not installed → FAIL."""
        settings = _settings(pii_enabled=True)
        mock_spacy = MagicMock()
        # spacy.load raises ImportError (spacy installed but broken)
        mock_spacy.load.side_effect = ImportError("no module")

        with patch.dict(sys.modules, {
            "presidio_analyzer": MagicMock(),
            "spacy": mock_spacy,
        }):
            with patch("importlib.metadata.version", return_value="2.2.360"):
                # ImportError from spacy.load is caught differently than OSError
                # The function catches OSError for model missing
                # ImportError would mean spacy itself is broken
                result = check_pii(settings)
        # spacy.load raising ImportError — this isn't caught by the OSError handler
        # so it should propagate through. Let's verify the function handles it.
        assert result.status == CheckStatus.FAIL


# ---------------------------------------------------------------------------
# check_disk_space
# ---------------------------------------------------------------------------


class TestCheckDiskSpace:
    def test_plenty_of_space(self) -> None:
        settings = _settings(output_dir=Path("/tmp"))
        result = check_disk_space(settings)
        assert result.status == CheckStatus.OK
        assert "GB free" in result.detail

    def test_low_space(self) -> None:
        settings = _settings(output_dir=Path("/tmp"))
        mock_usage = MagicMock()
        mock_usage.free = 500 * 1024 * 1024  # 500 MB
        with patch("bristlenose.doctor.shutil.disk_usage", return_value=mock_usage):
            result = check_disk_space(settings)
        assert result.status == CheckStatus.WARN
        assert result.fix_key == "low_disk_space"
        assert "MB free" in result.detail

    def test_output_dir_not_yet_created(self) -> None:
        """Output dir doesn't exist yet — checks parent."""
        settings = _settings(output_dir=Path("/tmp/bristlenose-new-dir/output"))
        mock_usage = MagicMock()
        mock_usage.free = 50 * 1024**3  # 50 GB
        with patch("bristlenose.doctor.shutil.disk_usage", return_value=mock_usage):
            result = check_disk_space(settings)
        assert result.status == CheckStatus.OK

    def test_borderline_space(self) -> None:
        """Exactly 2 GB → OK (threshold is < 2.0)."""
        settings = _settings(output_dir=Path("/tmp"))
        mock_usage = MagicMock()
        mock_usage.free = 2 * 1024**3  # exactly 2 GB
        with patch("bristlenose.doctor.shutil.disk_usage", return_value=mock_usage):
            result = check_disk_space(settings)
        assert result.status == CheckStatus.OK

    def test_just_under_threshold(self) -> None:
        """1.99 GB → WARN."""
        settings = _settings(output_dir=Path("/tmp"))
        mock_usage = MagicMock()
        mock_usage.free = int(1.99 * 1024**3)
        with patch("bristlenose.doctor.shutil.disk_usage", return_value=mock_usage):
            result = check_disk_space(settings)
        assert result.status == CheckStatus.WARN


# ---------------------------------------------------------------------------
# check_auth_token_env — env-var presence
# ---------------------------------------------------------------------------


class TestCheckServeDeps:
    """Hard error when `[serve]` extras are missing."""

    def test_all_present(self) -> None:
        """If find_spec returns a non-None value for every package, OK."""
        with patch(
            "importlib.util.find_spec",
            return_value=MagicMock(),
        ):
            result = check_serve_deps()
        assert result.status == CheckStatus.OK
        assert result.fix_key == ""
        assert "6 deps installed" in result.detail

    def test_all_missing(self) -> None:
        """If find_spec returns None for every package, FAIL with all names listed."""
        with patch(
            "importlib.util.find_spec",
            return_value=None,
        ):
            result = check_serve_deps()
        assert result.status == CheckStatus.FAIL
        assert result.fix_key == "serve_deps_missing"
        for name in ("fastapi", "uvicorn", "sqlalchemy", "sqladmin", "alembic", "openpyxl"):
            assert name in result.detail

    def test_partial_missing(self) -> None:
        """If some packages are missing, FAIL listing only the missing ones."""

        def fake_find_spec(name: str) -> object:
            return None if name in {"sqladmin", "openpyxl"} else MagicMock()

        with patch(
            "importlib.util.find_spec",
            side_effect=fake_find_spec,
        ):
            result = check_serve_deps()
        assert result.status == CheckStatus.FAIL
        assert result.fix_key == "serve_deps_missing"
        assert "sqladmin" in result.detail
        assert "openpyxl" in result.detail
        # Present deps should not appear in the missing list
        assert "fastapi" not in result.detail
        assert "uvicorn" not in result.detail


class TestCheckBrewTapTrust:
    """Homebrew 6.0 tap trust — see docs/design-homebrew-packaging.md.

    Everything is mocked: CI's macOS runners have a real `brew` on PATH, so an
    unmocked check would shell out and report on the runner's trust store.
    """

    KEG = "/opt/homebrew/Cellar/bristlenose/0.23.0/libexec"
    TRUSTED_FORMULA = '{"taps": [], "formulae": ["cassiocassio/bristlenose/bristlenose"]}'
    TRUSTED_TAP = '{"taps": ["cassiocassio/bristlenose"], "formulae": []}'
    TRUSTED_NOTHING = '{"taps": [], "formulae": [], "casks": [], "commands": []}'

    @staticmethod
    def _check(
        prefix: str,
        *,
        which: str | None = "/opt/homebrew/bin/brew",
        returncode: int = 0,
        stdout: str = "",
    ) -> CheckResult:
        proc = MagicMock(returncode=returncode, stdout=stdout, stderr="")
        with (
            patch("sys.prefix", prefix),
            patch("bristlenose.doctor.shutil.which", return_value=which),
            patch("bristlenose.doctor.subprocess.run", return_value=proc) as run,
        ):
            result = check_brew_tap_trust()
        # A non-Homebrew install must not shell out at all.
        if "Cellar" not in prefix:
            run.assert_not_called()
        return result

    def test_pipx_install_skips(self) -> None:
        """A pipx install is not a Homebrew keg — nothing to say."""
        result = self._check("/Users/someone/.local/pipx/venvs/bristlenose")
        assert result.status == CheckStatus.SKIP
        assert result.fix_key == ""

    def test_pip_into_homebrew_python_skips(self) -> None:
        """The false-positive guard.

        `pip install bristlenose` using a Homebrew-installed Python puts
        sys.prefix under /opt/homebrew but creates no keg. detect_install_method()
        calls that "brew"; this check must not, or we would tell the user to
        trust a formula they never installed.
        """
        result = self._check("/opt/homebrew")
        assert result.status == CheckStatus.SKIP
        assert result.fix_key == ""

    def test_untrusted_keg_warns(self) -> None:
        """The case that actually costs users: installed, but upgrades skip it."""
        result = self._check(self.KEG, stdout=self.TRUSTED_NOTHING)
        assert result.status == CheckStatus.WARN
        assert result.fix_key == "brew_tap_untrusted"
        assert "upgrade" in result.detail

    def test_formula_trust_is_enough(self) -> None:
        result = self._check(self.KEG, stdout=self.TRUSTED_FORMULA)
        assert result.status == CheckStatus.OK
        assert result.fix_key == ""

    def test_tap_trust_is_enough(self) -> None:
        """Whole-tap trust also covers the formula — don't nag someone who has it."""
        result = self._check(self.KEG, stdout=self.TRUSTED_TAP)
        assert result.status == CheckStatus.OK
        assert result.fix_key == ""

    def test_homebrew_older_than_6_skips(self) -> None:
        """No `brew trust` subcommand means tap trust doesn't exist yet."""
        result = self._check(self.KEG, returncode=1, stdout="")
        assert result.status == CheckStatus.SKIP
        assert result.fix_key == ""

    def test_unparseable_json_skips(self) -> None:
        """Never fail loudly on an unexpected brew output shape."""
        result = self._check(self.KEG, stdout="not json")
        assert result.status == CheckStatus.SKIP
        assert result.fix_key == ""

    def test_brew_missing_from_path_skips(self) -> None:
        result = self._check(self.KEG, which=None)
        assert result.status == CheckStatus.SKIP
        assert result.fix_key == ""

    def test_fix_message_carries_the_command(self) -> None:
        fix = get_fix("brew_tap_untrusted", "brew")
        assert "brew trust --formula cassiocassio/bristlenose/bristlenose" in fix


class TestCheckAuthTokenEnv:
    def test_env_var_unset(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """No env var → OK, no warning."""
        monkeypatch.delenv("_BRISTLENOSE_AUTH_TOKEN", raising=False)
        result = check_auth_token_env()
        assert result.status == CheckStatus.OK
        assert result.fix_key == ""
        assert "random" in result.detail

    def test_env_var_set(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Env var present → WARN with fix_key."""
        monkeypatch.setenv("_BRISTLENOSE_AUTH_TOKEN", "some-value")
        result = check_auth_token_env()
        assert result.status == CheckStatus.WARN
        assert result.fix_key == "auth_token_env_set"
        assert "_BRISTLENOSE_AUTH_TOKEN" in result.detail

    def test_env_var_empty_string(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Empty string counts as unset (os.environ.get returns "" which is falsy)."""
        monkeypatch.setenv("_BRISTLENOSE_AUTH_TOKEN", "")
        result = check_auth_token_env()
        assert result.status == CheckStatus.OK


# ---------------------------------------------------------------------------
# run_all and run_preflight
# ---------------------------------------------------------------------------


class TestRunAll:
    def test_run_all_returns_every_check(self, monkeypatch: pytest.MonkeyPatch) -> None:
        settings = _settings()
        # check_auth_token_env reads os.environ directly; pin it OK for this test.
        monkeypatch.delenv("_BRISTLENOSE_AUTH_TOKEN", raising=False)
        with (
            patch("bristlenose.doctor.check_ffmpeg") as m1,
            patch("bristlenose.doctor.check_backend") as m2,
            patch("bristlenose.doctor.check_whisper_model") as m3,
            patch("bristlenose.doctor.check_api_key") as m4,
            patch("bristlenose.doctor.check_network") as m5,
            patch("bristlenose.doctor.check_pii") as m6,
            patch("bristlenose.doctor.check_disk_space") as m7,
            patch("bristlenose.doctor.check_serve_deps") as m8,
            # Mocked rather than left live: unmocked it would shell out to a
            # real `brew` on CI's macOS runners.
            patch("bristlenose.doctor.check_brew_tap_trust") as m9,
            patch("bristlenose.doctor.check_voice") as m10,
            patch("bristlenose.doctor.check_anyllm") as m11,
            patch("bristlenose.doctor.check_ffprobe") as m12,
            # The any-llm row shows only where it is installed or chosen.
            patch("bristlenose.doctor._anyllm_present", return_value=True),
            # The Homebrew row shows only on a Homebrew formula install.
            patch("bristlenose.doctor._is_brew_formula_install", return_value=True),
        ):
            for m in (m1, m2, m3, m4, m5, m6, m7, m8, m9, m10, m11, m12):
                m.return_value = CheckResult(status=CheckStatus.OK, label="test")
            report = run_all(settings)

        assert len(report.results) == 13
        assert not report.has_failures

    @pytest.mark.parametrize(
        ("prefix", "shown"),
        [
            ("/snap/bristlenose/x1", False),                         # the snap
            ("/home/someone/.local/pipx/venvs/bristlenose", False),  # pipx
            ("/opt/homebrew", False),                    # pip into Homebrew's Python
            ("/opt/homebrew/Cellar/bristlenose/0.50.1/libexec", True),
            ("/home/linuxbrew/.linuxbrew/Cellar/bristlenose/0.50.1/libexec", True),
        ],
    )
    def test_homebrew_row_only_on_a_formula_install(
        self, monkeypatch: pytest.MonkeyPatch, prefix: str, shown: bool
    ) -> None:
        """A snap or pip user is never told about a package manager they never used.

        Seen on the 0.50.1 snap on Ubuntu (23 Dec 2026): the last row read
        "Homebrew  not a Homebrew formula install".
        """
        ok = CheckResult(status=CheckStatus.OK, label="test")
        others = [
            "check_ffmpeg", "check_ffprobe", "check_backend", "check_whisper_model",
            "check_api_key", "check_network", "check_pii", "check_voice",
            "check_disk_space", "check_serve_deps", "check_auth_token_env",
        ]
        proc = MagicMock(returncode=0, stdout='{"taps": ["cassiocassio/bristlenose"]}', stderr="")
        with ExitStack() as stack:
            for name in others:
                stack.enter_context(patch(f"bristlenose.doctor.{name}", return_value=ok))
            stack.enter_context(patch("bristlenose.doctor._anyllm_present", return_value=False))
            stack.enter_context(patch("sys.prefix", prefix))
            stack.enter_context(
                patch("bristlenose.doctor.shutil.which", return_value="/opt/homebrew/bin/brew"))
            run = stack.enter_context(
                patch("bristlenose.doctor.subprocess.run", return_value=proc))
            report = run_all(_settings())

        labels = [r.label for r in report.results]
        assert ("Homebrew" in labels) is shown, labels
        if not shown:
            run.assert_not_called()


class TestRunPreflight:
    def test_render_has_no_checks(self) -> None:
        settings = _settings()
        report = run_preflight(settings, "render")
        assert len(report.results) == 0

    def test_run_has_all_checks(self) -> None:
        settings = _settings()
        with (
            patch("bristlenose.doctor.check_ffmpeg") as m1,
            patch("bristlenose.doctor.check_backend") as m2,
            patch("bristlenose.doctor.check_whisper_model") as m3,
            patch("bristlenose.doctor.check_api_key") as m4,
            patch("bristlenose.doctor.check_network") as m5,
            patch("bristlenose.doctor.check_pii") as m6,
            patch("bristlenose.doctor.check_disk_space") as m7,
            patch("bristlenose.doctor.check_serve_deps") as m8,
            patch("bristlenose.doctor.check_ffprobe") as m9,
        ):
            for m in (m1, m2, m3, m4, m5, m6, m7, m8, m9):
                m.return_value = CheckResult(status=CheckStatus.OK, label="test")
            report = run_preflight(settings, "run")

        assert len(report.results) == 9

    def test_transcribe_only_skips_api_and_network(self) -> None:
        settings = _settings()
        with (
            patch("bristlenose.doctor.check_ffmpeg") as m1,
            patch("bristlenose.doctor.check_backend") as m2,
            patch("bristlenose.doctor.check_whisper_model") as m3,
            patch("bristlenose.doctor.check_disk_space") as m4,
            patch("bristlenose.doctor.check_ffprobe") as m5,
        ):
            for m in (m1, m2, m3, m4, m5):
                m.return_value = CheckResult(status=CheckStatus.OK, label="test")
            report = run_preflight(settings, "transcribe-only")

        assert len(report.results) == 5

    def test_analyze_checks_api_network_disk(self) -> None:
        """Deliberately NOT `pii`. check_pii probes presidio and a loadable
        spaCy model; `analyze` starts at stage 8 and touches neither, so adding
        it refused a legitimate `analyze <out>/transcripts-cooked` on any
        machine without the 400 MB model."""
        settings = _settings()
        with (
            patch("bristlenose.doctor.check_api_key") as m1,
            patch("bristlenose.doctor.check_network") as m2,
            patch("bristlenose.doctor.check_disk_space") as m3,
            patch("bristlenose.doctor.check_serve_deps") as m4,
        ):
            for m in (m1, m2, m3, m4):
                m.return_value = CheckResult(status=CheckStatus.OK, label="test")
            report = run_preflight(settings, "analyze")

        assert len(report.results) == 4

    def test_run_skip_tx_omits_transcription_checks(self) -> None:
        settings = _settings()
        with (
            patch("bristlenose.doctor.check_api_key") as m1,
            patch("bristlenose.doctor.check_network") as m2,
            patch("bristlenose.doctor.check_pii") as m3,
            patch("bristlenose.doctor.check_disk_space") as m4,
            patch("bristlenose.doctor.check_serve_deps") as m5,
        ):
            for m in (m1, m2, m3, m4, m5):
                m.return_value = CheckResult(status=CheckStatus.OK, label="test")
            report = run_preflight(settings, "run", skip_transcription=True)

        assert len(report.results) == 5

    def test_serve_refuses_when_serve_deps_fail(self) -> None:
        """`serve` lists only serve_deps, and the gate must be able to fail.

        It was listed in five command tuples and registered in none of them,
        so ``run_preflight`` skipped it silently: `serve` checked nothing, and
        the three counts above were pinning that.
        """
        settings = _settings()
        fail = CheckResult(status=CheckStatus.FAIL, label="Serve mode", detail="missing: fastapi")
        with patch("bristlenose.doctor.check_serve_deps", return_value=fail):
            report = run_preflight(settings, "serve")

        assert [r.label for r in report.results] == ["Serve mode"]
        assert report.has_failures

    def test_every_listed_check_runs(self) -> None:
        """A name in a command's list with no runner is a check that cannot
        fail. Count results per command against the list itself, so adding a
        name without registering it goes red here."""
        from bristlenose import doctor

        ok = CheckResult(status=CheckStatus.OK, label="test")
        names = sorted({n for checks in doctor._COMMAND_CHECKS.values() for n in checks})
        with ExitStack() as stack:
            for name in names:
                stack.enter_context(patch(f"bristlenose.doctor.check_{name}", return_value=ok))
            for command, checks in doctor._COMMAND_CHECKS.items():
                report = run_preflight(_settings(), command)
                assert len(report.results) == len(checks), command

    def test_unknown_command_has_no_checks(self) -> None:
        """Unknown command name → empty preflight (safe default)."""
        settings = _settings()
        report = run_preflight(settings, "nonexistent-command")
        assert len(report.results) == 0


# ---------------------------------------------------------------------------
# detect_install_method — full grid
# ---------------------------------------------------------------------------


class TestDetectInstallMethod:
    """Test all realistic combinations of OS × arch × install method."""

    # -- Snap --

    def test_snap_linux_amd64(self) -> None:
        with patch.dict(os.environ, {"SNAP": "/snap/bristlenose/42"}):
            assert detect_install_method() == "snap"

    def test_snap_linux_arm64(self) -> None:
        with patch.dict(os.environ, {"SNAP": "/snap/bristlenose/42"}):
            assert detect_install_method() == "snap"

    def test_snap_takes_priority_over_brew_path(self) -> None:
        """If both SNAP and brew path are present, snap wins."""
        with (
            patch.dict(os.environ, {"SNAP": "/snap/bristlenose/42"}),
            patch("bristlenose.doctor_fixes.sys.executable", "/opt/homebrew/bin/python3"),
        ):
            assert detect_install_method() == "snap"

    # -- RPM (Fedora / Copr) --
    #
    # The RPM's venv lives at /usr/lib64/bristlenose, which no path heuristic
    # tells apart from any other venv — so the spec drops a marker file and
    # detection reads it. Guessing "pip" here is actively harmful: the pip fix
    # messages tell a Fedora user to `pip install`, which lands a second
    # bristlenose in ~/.local/bin that shadows the packaged one on PATH.

    def test_rpm_marker_in_prefix(self, tmp_path: Path) -> None:
        (tmp_path / INSTALL_MARKER).write_text("rpm\n", encoding="utf-8")
        with (
            patch.dict(os.environ, _no_snap_env(), clear=True),
            patch("bristlenose.doctor_fixes.sys.prefix", str(tmp_path)),
        ):
            assert detect_install_method() == "rpm"

    def test_snap_takes_priority_over_rpm_marker(self, tmp_path: Path) -> None:
        """A marker cannot override $SNAP — the env var is the stronger signal."""
        (tmp_path / INSTALL_MARKER).write_text("rpm\n", encoding="utf-8")
        with (
            patch.dict(os.environ, {"SNAP": "/snap/bristlenose/42"}),
            patch("bristlenose.doctor_fixes.sys.prefix", str(tmp_path)),
        ):
            assert detect_install_method() == "snap"

    def test_unrecognised_marker_value_is_ignored(self, tmp_path: Path) -> None:
        """A typo in some future spec must not invent an unhandled method.

        Every fix function branches on known strings and falls through to the
        pip text otherwise, so an unknown value would silently behave as pip
        anyway — but returning it would leak a bogus method into the doctor
        table and into anything that reports the install method.
        """
        (tmp_path / INSTALL_MARKER).write_text("dpkg", encoding="utf-8")
        with (
            patch.dict(os.environ, _no_snap_env(), clear=True),
            patch("bristlenose.doctor_fixes.sys.prefix", str(tmp_path)),
        ):
            assert detect_install_method() == "pip"

    def test_no_marker_still_reads_as_pip(self, tmp_path: Path) -> None:
        """The marker is additive — an ordinary venv is unaffected."""
        with (
            patch.dict(os.environ, _no_snap_env(), clear=True),
            patch("bristlenose.doctor_fixes.sys.prefix", str(tmp_path)),
            patch("bristlenose.doctor_fixes.sys.executable", str(tmp_path / "bin/python")),
        ):
            assert detect_install_method() == "pip"

    def test_packaged_fixes_never_suggest_pip(self) -> None:
        """Generalised from the rpm case, because that is why the gap existed.

        The invariant was only ever asserted for `rpm`, so
        `_fix_presidio_missing` shipped with rpm and brew arms and no snap
        arm — a snap user with a broken presidio was told to `pipx inject`
        into a strictly-confined install. presidio is a core dependency, so
        it is *inside* the snap and a miss is a packaging defect.
        """
        for method, manager in (("rpm", "dnf"), ("snap", "snap")):
            for key in (
                "ffmpeg_missing",
                "backend_import_fail",
                "spacy_model_missing",
                "presidio_missing",
                "serve_deps_missing",
            ):
                text = get_fix(key, install_method=method)
                assert text, f"{key} returned no fix text for {method}"
                assert "pip install" not in text, f"{key}/{method} suggests pip:\n{text}"
                assert "pipx" not in text, f"{key}/{method} suggests pipx:\n{text}"
                if key == "spacy_model_missing":
                    # Not a packaging defect: neither package carries the model,
                    # so there is nothing for the package manager to repair.
                    continue
                assert manager in text, f"{key}/{method} offers no {manager} command:\n{text}"

    def test_rpm_fixes_never_suggest_pip(self) -> None:
        """The whole point of the arm: no RPM fix may hand out a pip command.

        `pip install` on Fedora either refuses with EXTERNALLY-MANAGED or
        installs a shadowing copy — so every method-branching fix has to have
        an rpm answer, not fall through to the pip text.
        """
        method_aware = [
            "ffmpeg_missing",
            "backend_import_fail",
            "spacy_model_missing",
            "presidio_missing",
            "serve_deps_missing",
        ]
        for key in method_aware:
            text = get_fix(key, install_method="rpm")
            assert text, f"{key} returned no fix text for rpm"
            assert "pip install" not in text, f"{key} tells an RPM user to run pip:\n{text}"
            assert "pipx" not in text, f"{key} tells an RPM user to run pipx:\n{text}"
            if key == "spacy_model_missing":
                continue  # the RPM never carries the model; dnf cannot repair it
            assert "dnf" in text, f"{key} gives an RPM user no dnf command:\n{text}"

    # -- Homebrew --

    def test_brew_macos_apple_silicon(self) -> None:
        """macOS arm64 Homebrew → /opt/homebrew/."""
        with (
            patch.dict(os.environ, _no_snap_env(), clear=True),
            patch(
                "bristlenose.doctor_fixes.sys.executable",
                "/opt/homebrew/Cellar/bristlenose/0.5.0/libexec/bin/python3",
            ),
        ):
            assert detect_install_method() == "brew"

    def test_brew_macos_intel(self) -> None:
        """macOS x86_64 Homebrew → /usr/local/Cellar/."""
        with (
            patch.dict(os.environ, _no_snap_env(), clear=True),
            patch(
                "bristlenose.doctor_fixes.sys.executable",
                "/usr/local/Cellar/bristlenose/0.5.0/libexec/bin/python3",
            ),
        ):
            assert detect_install_method() == "brew"

    def test_brew_linuxbrew(self) -> None:
        """Linuxbrew uses /home/linuxbrew/.linuxbrew — NOT detected as brew.

        Linuxbrew doesn't use /opt/homebrew/ or /usr/local/Cellar/ paths,
        so it falls through to pip. This is expected — Linuxbrew is rare and
        the pip instructions work fine.
        """
        with (
            patch.dict(os.environ, _no_snap_env(), clear=True),
            patch(
                "bristlenose.doctor_fixes.sys.executable",
                "/home/linuxbrew/.linuxbrew/bin/python3",
            ),
        ):
            assert detect_install_method() == "pip"

    # -- Pip / pipx / uv --

    def test_pip_linux_system_python(self) -> None:
        with (
            patch.dict(os.environ, _no_snap_env(), clear=True),
            patch("bristlenose.doctor_fixes.sys.executable", "/usr/bin/python3"),
        ):
            assert detect_install_method() == "pip"

    def test_pip_linux_venv(self) -> None:
        with (
            patch.dict(os.environ, _no_snap_env(), clear=True),
            patch(
                "bristlenose.doctor_fixes.sys.executable",
                "/home/user/.local/share/pipx/venvs/bristlenose/bin/python3",
            ),
        ):
            assert detect_install_method() == "pip"

    def test_pip_macos_system_python(self) -> None:
        with (
            patch.dict(os.environ, _no_snap_env(), clear=True),
            patch(
                "bristlenose.doctor_fixes.sys.executable",
                "/Library/Frameworks/Python.framework/Versions/3.12/bin/python3",
            ),
        ):
            assert detect_install_method() == "pip"

    def test_pip_windows(self) -> None:
        with (
            patch.dict(os.environ, _no_snap_env(), clear=True),
            patch(
                "bristlenose.doctor_fixes.sys.executable",
                "C:\\Users\\user\\AppData\\Local\\Programs\\Python\\Python312\\python.exe",
            ),
        ):
            assert detect_install_method() == "pip"

    def test_pip_uv_managed(self) -> None:
        with (
            patch.dict(os.environ, _no_snap_env(), clear=True),
            patch(
                "bristlenose.doctor_fixes.sys.executable",
                "/home/user/.local/share/uv/tools/bristlenose/bin/python3",
            ),
        ):
            assert detect_install_method() == "pip"


# ---------------------------------------------------------------------------
# get_fix — full grid: every fix_key × every install method × relevant OS
# ---------------------------------------------------------------------------


class TestGetFixGrid:
    """Exhaustive test of fix messages across the full matrix.

    Grid dimensions:
    - 12 fix_keys
    - 3 install methods (snap, brew, pip)
    - OS variants for pip (Linux, Darwin, Windows)
    """

    # -- ffmpeg_missing: varies by method AND by OS (for pip) --

    def test_ffmpeg_missing_snap(self) -> None:
        fix = get_fix("ffmpeg_missing", "snap")
        assert "bug in the snap" in fix
        assert "snap refresh" in fix
        assert "github.com" in fix

    def test_ffmpeg_missing_brew(self) -> None:
        fix = get_fix("ffmpeg_missing", "brew")
        assert "brew install ffmpeg" in fix
        # brew message should NOT contain apt/dnf/pacman
        assert "apt" not in fix

    def test_ffmpeg_missing_pip_linux(self) -> None:
        with patch("bristlenose.doctor_fixes.platform.system", return_value="Linux"):
            fix = get_fix("ffmpeg_missing", "pip")
        assert "sudo apt install ffmpeg" in fix
        assert "sudo dnf install ffmpeg" in fix
        assert "sudo pacman -S ffmpeg" in fix

    def test_ffmpeg_missing_pip_macos(self) -> None:
        with patch("bristlenose.doctor_fixes.platform.system", return_value="Darwin"):
            fix = get_fix("ffmpeg_missing", "pip")
        assert "brew install ffmpeg" in fix
        # macOS pip: no apt/dnf
        assert "apt" not in fix

    def test_ffmpeg_missing_pip_windows(self) -> None:
        with patch("bristlenose.doctor_fixes.platform.system", return_value="Windows"):
            fix = get_fix("ffmpeg_missing", "pip")
        assert "ffmpeg.org/download" in fix
        # Windows: no apt/dnf/brew
        assert "apt" not in fix
        assert "brew" not in fix

    # -- backend_import_fail: snap vs everything else --

    def test_backend_import_fail_snap(self) -> None:
        fix = get_fix("backend_import_fail", "snap")
        assert "bug in the snap" in fix
        assert "snap refresh" in fix

    def test_backend_import_fail_brew(self) -> None:
        fix = get_fix("backend_import_fail", "brew")
        assert "pip install --upgrade" in fix
        assert "ctranslate2" in fix
        assert "faster-whisper" in fix

    def test_backend_import_fail_pip(self) -> None:
        fix = get_fix("backend_import_fail", "pip")
        assert "pipx inject bristlenose" in fix
        assert "ctranslate2" in fix

    # -- api_key_missing_anthropic: same for all methods --

    @pytest.mark.parametrize("method", ["snap", "brew", "pip"])
    def test_api_key_missing_anthropic(self, method: str) -> None:
        fix = get_fix("api_key_missing_anthropic", method)
        assert "bristlenose configure claude" in fix
        assert "platform.claude.com" in fix
        assert "--llm chatgpt" in fix  # alternative suggestion

    # -- api_key_missing_openai: same for all methods --

    @pytest.mark.parametrize("method", ["snap", "brew", "pip"])
    def test_api_key_missing_openai(self, method: str) -> None:
        fix = get_fix("api_key_missing_openai", method)
        assert "bristlenose configure chatgpt" in fix
        assert "platform.openai.com" in fix

    # -- api_key_invalid_anthropic: same for all methods --

    @pytest.mark.parametrize("method", ["snap", "brew", "pip"])
    def test_api_key_invalid_anthropic(self, method: str) -> None:
        fix = get_fix("api_key_invalid_anthropic", method)
        assert "platform.claude.com" in fix

    # -- api_key_invalid_openai: same for all methods --

    @pytest.mark.parametrize("method", ["snap", "brew", "pip"])
    def test_api_key_invalid_openai(self, method: str) -> None:
        fix = get_fix("api_key_invalid_openai", method)
        assert "platform.openai.com" in fix

    # -- network_unreachable: same for all methods --

    @pytest.mark.parametrize("method", ["snap", "brew", "pip"])
    def test_network_unreachable(self, method: str) -> None:
        fix = get_fix("network_unreachable", method)
        assert "HTTPS_PROXY" in fix

    # -- spacy_model_missing: varies by method --

    @pytest.mark.parametrize("method", ["snap", "rpm"])
    def test_spacy_model_missing_linux_package(
        self, method: str, tmp_path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Neither package carries en_core_web_lg; stage 7 fetches it into the
        user cache. The 0.36.0 texts said "bug in the package" and sent the user
        to refresh or reinstall, which cannot help — reproduced on both."""
        monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
        fix = get_fix("spacy_model_missing", method)
        assert "on the first --redact-pii run" in fix
        assert str(tmp_path) in fix
        assert "refresh" not in fix and "reinstall" not in fix

    def test_spacy_model_missing_brew(self) -> None:
        fix = get_fix("spacy_model_missing", "brew")
        assert "brew --prefix" in fix
        assert "spacy download en_core_web_lg" in fix

    def test_spacy_model_missing_pip(self) -> None:
        fix = get_fix("spacy_model_missing", "pip")
        assert "python3 -m spacy download en_core_web_lg" in fix
        assert "brew" not in fix

    # -- presidio_missing: same for all methods --

    @pytest.mark.parametrize("method", ["snap", "brew", "pip"])
    def test_presidio_missing(self, method: str) -> None:
        fix = get_fix("presidio_missing", method)
        assert "presidio-analyzer" in fix

    # -- mlx_not_installed: varies by method --

    def test_mlx_not_installed_brew(self) -> None:
        fix = get_fix("mlx_not_installed", "brew")
        assert "brew --prefix" in fix
        assert "mlx mlx-whisper" in fix

    def test_mlx_not_installed_pip(self) -> None:
        fix = get_fix("mlx_not_installed", "pip")
        assert "pipx inject bristlenose" in fix
        assert "mlx mlx-whisper" in fix
        assert "brew --prefix" not in fix  # no brew-specific path

    def test_mlx_not_installed_snap(self) -> None:
        """Snap is Linux-only, MLX is macOS-only — message still works."""
        fix = get_fix("mlx_not_installed", "snap")
        # Falls through to non-brew path
        assert "mlx mlx-whisper" in fix

    # -- cuda_not_available: same for all methods --

    @pytest.mark.parametrize("method", ["snap", "brew", "pip"])
    def test_cuda_not_available(self, method: str, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(sys, "platform", "linux")
        fix = get_fix("cuda_not_available", method)
        assert "CUDA" in fix
        assert "LD_LIBRARY_PATH" in fix
        assert "BRISTLENOSE_WHISPER_DEVICE=cuda" in fix

    def test_cuda_not_available_on_windows(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """A Windows user was told to `export LD_LIBRARY_PATH` (until 19 Nov 2026)."""
        monkeypatch.setattr(sys, "platform", "win32")
        fix = get_fix("cuda_not_available", "pip")
        assert "cublas64_12.dll" in fix and "PATH" in fix
        assert "LD_LIBRARY_PATH" not in fix and "export" not in fix

    def test_cuda_not_available_in_the_winget_build(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """The installer's build is CPU-only by design: say so, and send nobody to
        install a CUDA Toolkit the build cannot use."""
        monkeypatch.setattr(sys, "platform", "win32")
        fix = get_fix("cuda_not_available", "winget")
        assert "CPU" in fix
        assert "Toolkit" not in fix and "LD_LIBRARY_PATH" not in fix

    # -- low_disk_space: same for all methods --

    @pytest.mark.parametrize("method", ["snap", "brew", "pip"])
    def test_low_disk_space(self, method: str) -> None:
        fix = get_fix("low_disk_space", method)
        assert "tiny" in fix
        assert "small" in fix

    # -- auth_token_env_set: same for all methods --

    @pytest.mark.parametrize("method", ["snap", "brew", "pip"])
    def test_auth_token_env_set(self, method: str, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(sys, "platform", "linux")
        fix = get_fix("auth_token_env_set", method)
        assert "_BRISTLENOSE_AUTH_TOKEN" in fix
        assert "unset _BRISTLENOSE_AUTH_TOKEN" in fix

    def test_auth_token_env_set_on_windows(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Windows has no `unset`: PowerShell's own commands, for this window and
        for a value set permanently."""
        monkeypatch.setattr(sys, "platform", "win32")
        fix = get_fix("auth_token_env_set", "pip")
        assert "Remove-Item Env:_BRISTLENOSE_AUTH_TOKEN" in fix
        assert "SetEnvironmentVariable" in fix
        assert "unset " not in fix

    # -- serve_deps_missing: varies by method, pip branch also varies on pipx --

    def test_serve_deps_missing_snap(self) -> None:
        fix = get_fix("serve_deps_missing", "snap")
        assert "bug in the snap" in fix
        assert "snap refresh" in fix

    def test_serve_deps_missing_brew(self) -> None:
        fix = get_fix("serve_deps_missing", "brew")
        # Must be the fully-qualified name: since Homebrew 6.0 a short name
        # resolving to an untrusted tap is refused outright, which would fail
        # for exactly the users reading this message.
        assert "brew upgrade cassiocassio/bristlenose/bristlenose" in fix
        assert "brew upgrade bristlenose" not in fix
        assert "pip install" not in fix  # brew users don't pip

    def test_serve_deps_missing_pip(self) -> None:
        """Plain pip / venv path → `pip install --upgrade bristlenose`."""
        with patch("bristlenose.doctor_fixes.sys.prefix", "/usr/local"):
            fix = get_fix("serve_deps_missing", "pip")
        assert "pip install --upgrade bristlenose" in fix
        # The serve packages are core now: no `[serve]` spec to ask for.
        assert "[serve]" not in fix

    def test_serve_deps_missing_pipx(self) -> None:
        """pipx venv detected via sys.prefix → `pipx reinstall bristlenose`."""
        with patch(
            "bristlenose.doctor_fixes.sys.prefix",
            "/home/user/.local/share/pipx/venvs/bristlenose",
        ):
            fix = get_fix("serve_deps_missing", "pip")
        assert "pipx reinstall bristlenose" in fix
        assert "[serve]" not in fix

    @pytest.mark.parametrize(
        "prefix",
        [
            "/home/user/.local/share/uv/tools/bristlenose",
            "C:\\Users\\user\\AppData\\Roaming\\uv\\tools\\bristlenose",
        ],
    )
    def test_serve_deps_missing_uv_tool(self, prefix: str) -> None:
        """uv tool venv detected via sys.prefix → `uv tool install --reinstall`."""
        with patch("bristlenose.doctor_fixes.sys.prefix", prefix):
            fix = get_fix("serve_deps_missing", "pip")
        assert "uv tool install --reinstall bristlenose" in fix
        assert "[serve]" not in fix

    # -- unknown key --

    @pytest.mark.parametrize("method", ["snap", "brew", "pip"])
    def test_unknown_fix_key(self, method: str) -> None:
        fix = get_fix("nonexistent_key", method)
        assert fix == ""


# ---------------------------------------------------------------------------
# CLI sentinel logic
# ---------------------------------------------------------------------------


class TestSentinelLogic:
    def test_should_auto_doctor_no_sentinel(self, tmp_path: Path) -> None:
        from bristlenose.cli import _should_auto_doctor

        sentinel = tmp_path / ".doctor-ran"
        with patch("bristlenose.cli._doctor_sentinel_file", return_value=sentinel):
            assert _should_auto_doctor() is True

    def test_should_auto_doctor_version_match(self, tmp_path: Path) -> None:
        from bristlenose.cli import _should_auto_doctor

        sentinel = tmp_path / ".doctor-ran"
        sentinel.write_text(__version__, encoding="utf-8")
        with patch("bristlenose.cli._doctor_sentinel_file", return_value=sentinel):
            assert _should_auto_doctor() is False

    def test_should_auto_doctor_version_mismatch(self, tmp_path: Path) -> None:
        from bristlenose.cli import _should_auto_doctor

        sentinel = tmp_path / ".doctor-ran"
        sentinel.write_text("0.0.0", encoding="utf-8")
        with patch("bristlenose.cli._doctor_sentinel_file", return_value=sentinel):
            assert _should_auto_doctor() is True

    def test_write_doctor_sentinel(self, tmp_path: Path) -> None:
        from bristlenose.cli import _write_doctor_sentinel

        sentinel = tmp_path / ".doctor-ran"
        with patch("bristlenose.cli._doctor_sentinel_file", return_value=sentinel):
            _write_doctor_sentinel()
        assert sentinel.read_text(encoding="utf-8") == __version__

    def test_sentinel_dir_respects_snap_user_common(self) -> None:
        from bristlenose.cli import _doctor_sentinel_dir

        with patch.dict(os.environ, {"SNAP_USER_COMMON": "/home/user/snap/bristlenose/common"}):
            result = _doctor_sentinel_dir()
        assert result == Path("/home/user/snap/bristlenose/common")

    def test_sentinel_dir_default(self) -> None:
        from bristlenose.cli import _doctor_sentinel_dir

        env = os.environ.copy()
        env.pop("SNAP_USER_COMMON", None)
        # The suite redirects the constant (conftest); the default is what it is built from.
        real = Path("~/.config/bristlenose").expanduser()
        with patch.dict(os.environ, env, clear=True), patch(
            "bristlenose.cli._DOCTOR_SENTINEL_DIR", real
        ):
            result = _doctor_sentinel_dir()
        assert Path(result).parts[-2:] == (".config", "bristlenose")

    def test_write_sentinel_creates_parent_dir(self, tmp_path: Path) -> None:
        """Sentinel write creates parent dirs if they don't exist."""
        from bristlenose.cli import _write_doctor_sentinel

        sentinel = tmp_path / "nested" / "dir" / ".doctor-ran"
        with patch("bristlenose.cli._doctor_sentinel_file", return_value=sentinel):
            _write_doctor_sentinel()
        assert sentinel.exists()
        assert sentinel.read_text(encoding="utf-8") == __version__


# ---------------------------------------------------------------------------
# MLX auto-install helpers
# ---------------------------------------------------------------------------


class TestMlxInstallHelpers:
    def test_get_mlx_install_command_shape(self) -> None:
        cmd, display = get_mlx_install_command()
        assert cmd[0] == sys.executable
        assert "-m" in cmd and "pip" in cmd
        assert "mlx" in cmd and "mlx-whisper" in cmd
        assert "mlx" in display and "mlx-whisper" in display

    def test_install_mlx_success(self) -> None:
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = MagicMock(returncode=0)
            assert install_mlx() is True

    def test_install_mlx_failure(self) -> None:
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = MagicMock(returncode=1)
            assert install_mlx() is False

    def test_install_mlx_exception(self) -> None:
        with patch("subprocess.run", side_effect=OSError("boom")):
            assert install_mlx() is False

    def test_verify_mlx_installed_success(self) -> None:
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = MagicMock(returncode=0)
            assert verify_mlx_installed() is True

    def test_verify_mlx_installed_failure(self) -> None:
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = MagicMock(returncode=1)
            assert verify_mlx_installed() is False

    def test_verify_mlx_installed_timeout(self) -> None:
        import subprocess as sp

        with patch(
            "subprocess.run",
            side_effect=sp.TimeoutExpired(cmd=["x"], timeout=30),
        ):
            assert verify_mlx_installed() is False


# ---------------------------------------------------------------------------
# MLX auto-install interactive prompt
# ---------------------------------------------------------------------------


class TestMaybeOfferMlxInstall:
    """Tests for _maybe_offer_mlx_install in cli.py."""

    @staticmethod
    def _report_with_mlx_warn() -> DoctorReport:
        return DoctorReport(
            results=[
                CheckResult(
                    label="Transcription",
                    status=CheckStatus.WARN,
                    detail="faster-whisper (CPU)",
                    fix_key="mlx_not_installed",
                ),
            ]
        )

    @staticmethod
    def _report_without_mlx_warn() -> DoctorReport:
        return DoctorReport(
            results=[
                CheckResult(
                    label="FFmpeg",
                    status=CheckStatus.OK,
                    detail="ok",
                ),
            ]
        )

    def test_no_warning_returns_false(self) -> None:
        from bristlenose.cli import _maybe_offer_mlx_install

        assert _maybe_offer_mlx_install(self._report_without_mlx_warn()) is False

    def test_non_interactive_returns_false(self) -> None:
        from bristlenose.cli import _maybe_offer_mlx_install

        with patch("sys.stdout") as mock_stdout:
            mock_stdout.isatty.return_value = False
            assert _maybe_offer_mlx_install(self._report_with_mlx_warn()) is False

    def test_user_declines(self) -> None:
        from bristlenose.cli import _maybe_offer_mlx_install

        with (
            patch("sys.stdout") as mock_stdout,
            patch("builtins.input", return_value="n"),
        ):
            mock_stdout.isatty.return_value = True
            result = _maybe_offer_mlx_install(self._report_with_mlx_warn())
        assert result is True

    def test_user_accepts_success(self) -> None:
        from bristlenose.cli import _maybe_offer_mlx_install

        with (
            patch("sys.stdout") as mock_stdout,
            patch("builtins.input", return_value=""),
            patch("bristlenose.doctor_fixes.install_mlx", return_value=True),
            patch("bristlenose.doctor_fixes.verify_mlx_installed", return_value=True),
        ):
            mock_stdout.isatty.return_value = True
            result = _maybe_offer_mlx_install(self._report_with_mlx_warn())
        assert result is True

    def test_user_accepts_install_fails(self) -> None:
        from bristlenose.cli import _maybe_offer_mlx_install

        with (
            patch("sys.stdout") as mock_stdout,
            patch("builtins.input", return_value=""),
            patch("bristlenose.doctor_fixes.install_mlx", return_value=False),
            patch("bristlenose.doctor_fixes.verify_mlx_installed", return_value=False),
        ):
            mock_stdout.isatty.return_value = True
            result = _maybe_offer_mlx_install(self._report_with_mlx_warn())
        assert result is True

    def test_eof_returns_true(self) -> None:
        from bristlenose.cli import _maybe_offer_mlx_install

        with (
            patch("sys.stdout") as mock_stdout,
            patch("builtins.input", side_effect=EOFError),
        ):
            mock_stdout.isatty.return_value = True
            result = _maybe_offer_mlx_install(self._report_with_mlx_warn())
        assert result is True


class TestValidateAnthropicKey:
    """The key validator must be model-agnostic.

    Regression: it POSTed /v1/messages with a hardcoded model id, which 404s
    once that model is retired (``claude-sonnet-4-20250514`` did), reporting a
    perfectly valid key as "could not validate: HTTP 404" on every run.
    """

    def test_valid_key_probes_models_endpoint_with_get(self) -> None:
        from bristlenose.doctor import _validate_anthropic_key

        captured: dict[str, str] = {}

        def fake_urlopen(req, timeout=10, context=None):  # noqa: ANN001, ARG001
            captured["url"] = req.full_url
            captured["method"] = req.get_method()
            return MagicMock()  # context-manager-capable

        with patch("urllib.request.urlopen", side_effect=fake_urlopen):
            ok, err = _validate_anthropic_key("sk-ant-test")

        assert ok is True and err == ""
        assert captured["url"] == "https://api.anthropic.com/v1/models"
        assert captured["method"] == "GET"

    def test_invalid_key_401_is_rejected(self) -> None:
        import urllib.error

        from bristlenose.doctor import _validate_anthropic_key

        exc = urllib.error.HTTPError("u", 401, "Unauthorized", {}, None)  # type: ignore[arg-type]
        with patch("urllib.request.urlopen", side_effect=exc):
            ok, msg = _validate_anthropic_key("bad")
        assert ok is False and "401" in msg


class TestValidateAzureKeySendsTheRunsRequest:
    """Doctor's Azure check is a paid chat completion, as the run's preflight
    is. It sent ``max_tokens: 1`` and no temperature, and counted a 400 as a
    good key, so it went green over a deployment that refuses the run's own
    request (R104's shape, one surface over). It now sends the run's
    parameters from ``request_params``, in the one call it already made."""

    _AZURE = {
        "llm_provider": "azure",
        "azure_api_key": "test-key",
        "azure_endpoint": "https://example.openai.azure.com/",
        "azure_deployment": "my-deployment",
        "llm_max_tokens": 32000,
        "llm_temperature": 0.3,
    }

    def test_the_call_carries_the_runs_parameters(self) -> None:
        import json

        from bristlenose.llm.client import request_params

        captured: list[dict] = []

        def fake_urlopen(req, timeout=10, context=None):  # noqa: ANN001, ARG001
            captured.append(json.loads(req.data))
            return MagicMock()

        settings = _settings(**self._AZURE)
        with patch("urllib.request.OpenerDirector.open", side_effect=fake_urlopen):
            result = check_api_key(settings)

        assert result.status == CheckStatus.OK
        assert len(captured) == 1  # one paid call, as before
        body = captured[0]
        expected = request_params("azure", "my-deployment", 32000, 0.3)
        assert {k: body[k] for k in expected} == expected

    def test_a_refused_request_is_not_a_good_key(self) -> None:
        import io
        import urllib.error

        message = "Unsupported parameter: 'max_tokens' is not supported with this model."
        body = json.dumps({"error": {"code": "unsupported_parameter", "message": message}})
        exc = urllib.error.HTTPError(
            "u", 400, "Bad Request", {}, io.BytesIO(body.encode()),  # type: ignore[arg-type]
        )
        with patch("urllib.request.OpenerDirector.open", side_effect=exc):
            result = check_api_key(_settings(**self._AZURE))
        assert result.status == CheckStatus.FAIL
        assert message in result.detail
        # No credentials fix: the key, endpoint and deployment are all fine.
        assert result.fix_key == ""


class TestBundleAdminPanelGuard:
    """Build-time guard for sqladmin's third-party template/static data.

    Regression lock for the 14 Jul 2026 crash: the desktop beta mounts /admin
    (``_BRISTLENOSE_ADMIN_PANEL=1``), whose ``Admin(...)`` builds
    ``PackageLoader("sqladmin", "templates")``. PyInstaller bundled the module
    code but not the ``templates/``/``statics/`` data dirs, so the loader raised
    ``ValueError`` and the sidecar died at ~0.2s. Fixed via ``collect_all(
    "sqladmin")`` in the spec; this guard (run by ``doctor --self-test`` inside
    the bundle) keeps it fixed.
    """

    def test_passes_when_sqladmin_data_present(self) -> None:
        # In the test env (pip install -e .) the data lives at its real path.
        r = check_bundle_admin_panel()
        assert r.status == CheckStatus.OK
        assert r.label == "Bundle: admin panel"

    def test_included_in_bundle_integrity_report(self) -> None:
        labels = [r.label for r in run_bundle_integrity().results]
        assert "Bundle: admin panel" in labels

    def test_fails_when_packageloader_cannot_find_templates(self) -> None:
        # Reproduces the bundle-without-datas scenario: PackageLoader raises
        # exactly as it does in a frozen app missing sqladmin/templates.
        def boom(pkg: str, path: str = "templates", **kw: object) -> None:
            raise ValueError(
                f"PackageLoader could not find a {path!r} directory"
                f" in the {pkg!r} package."
            )

        with patch("jinja2.PackageLoader", boom):
            r = check_bundle_admin_panel()
        assert r.status == CheckStatus.FAIL
        assert "collect_all('sqladmin')" in r.detail

    def test_fails_when_sqladmin_not_importable(self) -> None:
        import builtins

        real_import = builtins.__import__

        def no_sqladmin(name: str, *a: object, **k: object) -> object:
            if name == "sqladmin":
                raise ImportError("No module named 'sqladmin'")
            return real_import(name, *a, **k)  # type: ignore[arg-type]

        with patch("builtins.__import__", side_effect=no_sqladmin):
            r = check_bundle_admin_panel()
        assert r.status == CheckStatus.FAIL


class TestCheckPiiDiagnosesTheModelDirectory:
    """A bad `BRISTLENOSE_PII_MODEL_DIR` must be named, not misattributed.

    `resolve_spacy_model()` raises `ValueError` when the override does not name
    a loadable model directory. That used to land in `check_pii`'s bare
    `except Exception` arm and report **"spaCy not compatible (Python 3.14+)"**
    — a wrong diagnosis from the one tool whose entire job is diagnosis, and
    the message a `.dmg` or TestFlight user would get, since the path route is
    the only route on those machines (`spacy download` never runs there).
    """

    @staticmethod
    def _half_unpacked(tmp_path):
        d = tmp_path / "en_core_web_lg-3.8.0"
        d.mkdir()
        (d / "config.cfg").write_text("[nlp]", encoding="utf-8")  # meta.json missing
        return d

    @staticmethod
    def _corrupt_pack(tmp_path):
        """Both liveness files present, neither of them a real model.

        What an interrupted download leaves behind, and the premise of the
        three tests below.
        """
        d = tmp_path / "en_core_web_lg-3.8.0"
        d.mkdir()
        (d / "meta.json").write_text("{}", encoding="utf-8")
        (d / "config.cfg").write_text("[nlp]", encoding="utf-8")
        return d

    # spaCy's real answer to `_corrupt_pack`, measured on this repo's 3.12 venv
    # (spaCy 3.8) on 20 Sep 2026:
    #
    #     spacy.load(<dir with an empty meta.json>)
    #     ValueError: [E054] No valid 'lang' setting found in model meta.json.
    #
    # Pinned rather than provoked, because on Python 3.14 spaCy cannot load
    # ANYTHING — its pydantic v1 dependency raises first — so `check_pii` never
    # reaches the branch these tests are about and answers "spaCy not compatible
    # (Python 3.14+)", which is correct there and fails an assertion written for
    # 3.12. That is precisely how these two tests reddened the 3.14 matrix cell
    # from 13 Sep. The subject here is doctor's CLASSIFICATION of a load
    # failure, which is pure branching; spaCy's own behaviour is the premise,
    # and a premise belongs in a fixture. Re-measure with the snippet above if
    # spaCy's wording moves.
    _E054 = "[E054] No valid 'lang' setting found in model meta.json."

    @staticmethod
    def _load_fails(monkeypatch, exc, python=(3, 12, 0)):
        """Make the load failure and the interpreter version INPUTS.

        `check_pii` does `import sys as _sys` inside the function body, so the
        stdlib module object is what it reads at call time — patch there, not
        on the doctor module. Same house rule as `patch("platform.system")`
        elsewhere in this file.
        """
        import sys

        # Imported before the version is faked: under a fake 3.14, importing
        # Presidio reaches for `annotationlib` (3.14-only) and fails, so a test
        # run on its own read "presidio-analyzer not installed" (28 Nov 2026).
        import presidio_analyzer  # noqa: F401
        import spacy

        import bristlenose.stages.s07_pii_removal  # noqa: F401

        def _raise(*_args, **_kwargs):
            raise exc

        monkeypatch.setattr(spacy, "load", _raise)
        monkeypatch.setattr(sys, "version_info", python)

    def test_an_incomplete_pack_names_the_variable(self, tmp_path, monkeypatch) -> None:
        from bristlenose.stages.s07_pii_removal import PII_MODEL_DIR_ENV

        monkeypatch.setenv(PII_MODEL_DIR_ENV, str(self._half_unpacked(tmp_path)))
        result = check_pii(_settings(pii_enabled=True))

        assert result.status == CheckStatus.FAIL
        assert PII_MODEL_DIR_ENV in result.detail
        assert "meta.json" in result.detail
        assert "Python 3.14" not in result.detail, (
            "the incompatibility message is a misdiagnosis for a bad model dir"
        )

    def test_it_routes_to_the_env_var_fix_not_the_install_fix(
        self, tmp_path, monkeypatch
    ) -> None:
        """`spacy download` is the wrong remedy — nothing needs installing.

        The model may well be present and merely pointed at from the wrong
        level (the parent rather than the inner versioned directory).
        """
        from bristlenose.stages.s07_pii_removal import PII_MODEL_DIR_ENV

        monkeypatch.setenv(PII_MODEL_DIR_ENV, str(self._half_unpacked(tmp_path)))
        result = check_pii(_settings(pii_enabled=True))
        assert result.fix_key == "pii_model_dir_invalid"

    def test_the_fix_text_exists_and_does_not_tell_them_to_download(self) -> None:
        from bristlenose.doctor_fixes import get_fix

        text = get_fix("pii_model_dir_invalid", "pip")
        assert text, "fix_key is registered nowhere — doctor would show nothing"
        assert "BRISTLENOSE_PII_MODEL_DIR" in text
        assert "spacy download" not in text

    def test_a_corrupt_pack_is_not_blamed_on_the_python_version(
        self, tmp_path, monkeypatch
    ) -> None:
        """The bare `except Exception` asserted a cause it never checked.

        A pack that passes the liveness check (both files present) but is
        truncated or corrupt raises `ValueError [E054]` out of spaCy. That is
        the likeliest real-world failure of an on-demand download, and every
        user hitting it on Python 3.12 was told to worry about 3.14.
        """
        from bristlenose.stages.s07_pii_removal import PII_MODEL_DIR_ENV

        d = self._corrupt_pack(tmp_path)
        monkeypatch.setenv(PII_MODEL_DIR_ENV, str(d))
        self._load_fails(monkeypatch, ValueError(self._E054))

        result = check_pii(_settings(pii_enabled=True))

        assert result.status == CheckStatus.FAIL
        assert "3.14" not in result.detail, (
            f"blamed the Python version on 3.12: {result.detail}"
        )
        assert str(d) in result.detail, "the path the user set is the useful part"
        assert result.fix_key == "pii_model_dir_invalid"

    def test_on_314_the_incompatibility_is_what_it_says(
        self, tmp_path, monkeypatch
    ) -> None:
        """The other arm of the same branch, which nothing asserted.

        The first version of the test above silenced its own claim on 3.14
        with an `if sys.version_info < (3, 14)` guard, so the incompatibility
        message — the thing a real 3.14 user sees — was proved by nothing. A
        guard that skips an assertion is coverage given up quietly.
        """
        from bristlenose.stages.s07_pii_removal import PII_MODEL_DIR_ENV

        monkeypatch.setenv(PII_MODEL_DIR_ENV, str(self._corrupt_pack(tmp_path)))
        self._load_fails(monkeypatch, ValueError(self._E054), python=(3, 14, 0))

        result = check_pii(_settings(pii_enabled=True))

        assert result.status == CheckStatus.FAIL
        assert "3.14" in result.detail
        assert "[E054]" not in result.detail, (
            "on 3.14 the pack is not the story — spaCy cannot load anything"
        )

    def test_the_searchable_error_code_survives_but_not_the_whole_message(
        self, tmp_path, monkeypatch
    ) -> None:
        """`[E054]` is what a user can search for; `str(exc)` is not safe to dump.

        spaCy interpolates looked-up content into some messages (E064/E085) —
        the same reason stage 7 builds its `Cause` from structured fields rather
        than the exception text.
        """
        from bristlenose.stages.s07_pii_removal import PII_MODEL_DIR_ENV

        monkeypatch.setenv(PII_MODEL_DIR_ENV, str(self._corrupt_pack(tmp_path)))
        self._load_fails(monkeypatch, ValueError(self._E054))

        detail = check_pii(_settings(pii_enabled=True)).detail
        assert "[E054]" in detail
        assert "meta.json" not in detail, (
            "the whole spaCy message was interpolated — only the code should be"
        )



def test_doctor_table_prints_an_install_spec_whole(monkeypatch) -> None:
    """Rich read ``[voice]`` as a style tag: the table printed ``bristlenose`` alone.

    Found on a Windows 11 VM (5 Oct 2026); it was on every platform. A reader
    who copied the line installed the package without the extra.
    """
    import io

    from rich.console import Console

    import bristlenose.cli as cli
    from bristlenose.doctor import CheckResult, CheckStatus, DoctorReport

    buf = io.StringIO()
    monkeypatch.setattr(cli, "console", Console(file=buf, width=200, color_system=None))
    cli._format_doctor_table(DoctorReport(results=[CheckResult(
        status=CheckStatus.SKIP, label="Voice pass",
        detail='optional, not installed: pip install "bristlenose[voice]"',
    )]))
    assert '"bristlenose[voice]"' in buf.getvalue()


@pytest.mark.parametrize(("platform", "version", "prefix", "hint"), [
    ("darwin", (3, 12), ("home", "u", ".local", "pipx", "venvs", "bristlenose"),
     'pipx install --force "bristlenose[voice]"'),
    ("win32", (3, 13), ("C:\\", "Users", "u", "pipx", "venvs", "bristlenose"),
     'pipx install --force "bristlenose[voice]"'),
    ("linux", (3, 14), ("home", "u", ".venv"), 'pip install "bristlenose[voice]"'),
    ("win32", (3, 13), ("C:\\", "Users", "u", "AppData", "Roaming", "uv", "tools", "bristlenose"),
     'uv tool install --force "bristlenose[voice]"'),
    ("darwin", (3, 13), ("home", "u", ".local", "share", "uv", "tools", "bristlenose"),
     'uv tool install --force "bristlenose[voice]"'),
    ("win32", (3, 14), ("C:\\", "Users", "u", "pipx", "venvs", "bristlenose"), "not available"),
])
def test_voice_hint_names_a_command_that_can_work_here(monkeypatch, platform, version, prefix, hint) -> None:
    """A pipx user told to `pip install` adds the extra to some other Python;
    and on Windows with Python 3.14 kaldi-native-fbank has no wheel, so every
    command fails (seen on the Windows VM, 5 Oct 2026) — the hint says so."""
    import sys

    from bristlenose.stages.s05b_voice import voice_install_hint

    monkeypatch.setattr(sys, "platform", platform)
    monkeypatch.setattr(sys, "version_info", version)
    from bristlenose.utils import install_channel

    monkeypatch.setattr(sys, "prefix", str(Path(*prefix)))
    monkeypatch.setattr(install_channel, "installed_extras", list)
    assert voice_install_hint().startswith(hint)


class TestBundlePresidio:
    """Presidio's recogniser YAML must load in the bundle (`check_bundle_presidio`).

    The frozen sidecar lacked it until 1 Dec 2026, and PII redaction failed in every
    Mac build with FileNotFoundError.
    """

    def test_passes_in_an_installed_env(self) -> None:
        pytest.importorskip("presidio_analyzer")
        from bristlenose.doctor import check_bundle_presidio

        r = check_bundle_presidio()
        assert r.status == CheckStatus.OK and "recognisers" in r.detail

    def test_is_in_the_bundle_integrity_report(self) -> None:
        assert "Bundle: PII recognisers" in [r.label for r in run_bundle_integrity().results]

    def test_fails_when_the_conf_yaml_is_missing(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The shipped failure, reproduced: Presidio's code with no conf/ beside it.

        Presidio finds its YAML from ``Path(__file__).parent / "../conf"`` at call time, so
        each loaded module's ``__file__`` is pointed at the same place under an empty
        tmp_path: the frozen bundle's situation (code in the PYZ, nothing on disk).

        Nothing is re-imported. An earlier version imported a copy of the package with
        conf/ deleted, and presidio-analyzer 2.2.366 registers a spaCy factory at import
        time, so the second import failed with spaCy's E004 before any YAML was opened
        (CI, 1 Dec 2026). The check still said FAIL, for the wrong reason; the cause
        assertion below is what caught it.
        """
        presidio = pytest.importorskip("presidio_analyzer")
        import presidio_analyzer.recognizer_registry  # noqa: F401  (the loader, loaded)

        from bristlenose.doctor import check_bundle_presidio

        site = Path(presidio.__file__).parent.parent
        for name, module in list(sys.modules.items()):
            if name.split(".")[0] != "presidio_analyzer":
                continue
            real = getattr(module, "__file__", None)
            if real is None:
                continue
            monkeypatch.setattr(module, "__file__", str(tmp_path / Path(real).relative_to(site)))
        r = check_bundle_presidio()
        assert r.status == CheckStatus.FAIL
        # The failure is about reading from where Presidio was pointed, not some other
        # error. The bare directory name, because the detail carries a repr'd path,
        # whose backslashes double on Windows.
        assert tmp_path.name in r.detail, r.detail

    def test_missing_presidio_fails_only_in_a_frozen_bundle(self) -> None:
        from bristlenose.doctor import check_bundle_presidio

        with patch("importlib.util.find_spec", return_value=None):
            assert check_bundle_presidio().status == CheckStatus.OK
            with patch.object(sys, "frozen", True, create=True):
                assert check_bundle_presidio().status == CheckStatus.FAIL


class TestBundleBudoux:
    """BudouX's models are package data the spec must collect (`check_bundle_budoux`)."""

    def test_passes_in_an_installed_env(self) -> None:
        from bristlenose.doctor import check_bundle_budoux

        r = check_bundle_budoux()
        assert r.status == CheckStatus.OK and "break rules" in r.label

    def test_is_in_the_bundle_integrity_report(self) -> None:
        assert "Bundle: board break rules" in [r.label for r in run_bundle_integrity().results]

    def test_fails_when_a_model_will_not_load(self) -> None:
        from bristlenose import board_layout
        from bristlenose.doctor import check_bundle_budoux

        board_layout._phrase_parser.cache_clear()

        def missing(model: str) -> object:
            raise FileNotFoundError(f"budoux/models/{model}.json")

        with patch.object(board_layout, "_phrase_parser", missing):
            r = check_bundle_budoux()
        assert r.status == CheckStatus.FAIL and "collect_all('budoux')" in r.detail
