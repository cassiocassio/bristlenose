"""Tests for hardware detection and caching."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path
from unittest.mock import patch

import pytest

from bristlenose.utils.hardware import (
    _CACHE_TTL_SECONDS,
    AcceleratorType,
    HardwareInfo,
    _load_hardware_cache,
    _save_hardware_cache,
    detect_hardware,
)

# ---------------------------------------------------------------------------
# HardwareInfo unit tests
# ---------------------------------------------------------------------------


class TestHardwareInfo:
    def test_recommended_backend_apple_mlx(self):
        info = HardwareInfo(
            accelerator=AcceleratorType.APPLE_SILICON, mlx_available=True
        )
        assert info.recommended_whisper_backend == "mlx"

    def test_recommended_backend_apple_no_mlx(self):
        info = HardwareInfo(
            accelerator=AcceleratorType.APPLE_SILICON, mlx_available=False
        )
        assert info.recommended_whisper_backend == "faster-whisper"

    def test_recommended_backend_cuda(self):
        info = HardwareInfo(accelerator=AcceleratorType.CUDA, cuda_available=True)
        assert info.recommended_whisper_backend == "faster-whisper"

    def test_recommended_model_large(self):
        info = HardwareInfo(accelerator=AcceleratorType.CPU, memory_gb=64.0)
        assert info.recommended_whisper_model == "large-v3"

    def test_recommended_model_medium(self):
        info = HardwareInfo(accelerator=AcceleratorType.CPU, memory_gb=8.0)
        assert info.recommended_whisper_model == "medium"

    def test_recommended_model_small(self):
        info = HardwareInfo(accelerator=AcceleratorType.CPU, memory_gb=4.0)
        assert info.recommended_whisper_model == "small"

    def test_recommended_model_no_memory(self):
        info = HardwareInfo(accelerator=AcceleratorType.CPU)
        assert info.recommended_whisper_model == "small"

    def test_label_apple_mlx(self):
        info = HardwareInfo(
            accelerator=AcceleratorType.APPLE_SILICON,
            chip_name="Apple M2 Max",
            mlx_available=True,
        )
        assert info.label == "Apple M2 Max · MLX"

    def test_label_cpu(self):
        # No chip name: the header said "cpu · CPU" (seen on Windows and Linux).
        info = HardwareInfo(accelerator=AcceleratorType.CPU)
        assert info.label == "CPU"

    def test_label_named_chip_on_cpu(self):
        info = HardwareInfo(accelerator=AcceleratorType.CPU, chip_name="Intel Xeon 8488C")
        assert info.label == "Intel Xeon 8488C · CPU"

    def test_summary(self):
        info = HardwareInfo(
            accelerator=AcceleratorType.APPLE_SILICON,
            chip_name="Apple M2 Max",
            memory_gb=32.0,
            mlx_available=True,
        )
        s = info.summary()
        assert "Apple M2 Max" in s
        assert "32GB" in s


# ---------------------------------------------------------------------------
# Cache tests
# ---------------------------------------------------------------------------


class TestHardwareCache:
    def test_save_and_load(self, tmp_path: Path):
        cache_file = tmp_path / ".hardware-cache.json"
        with (
            patch("bristlenose.utils.hardware._CACHE_DIR", tmp_path),
            patch("bristlenose.utils.hardware._CACHE_FILE", cache_file),
        ):
            _save_hardware_cache("Apple M2 Max", 38, 32.0)
            result = _load_hardware_cache()

        assert result is not None
        assert result["chip_name"] == "Apple M2 Max"
        assert result["gpu_cores"] == 38
        assert result["memory_gb"] == 32.0

    def test_load_returns_none_when_no_cache(self, tmp_path: Path):
        cache_file = tmp_path / ".hardware-cache.json"
        with (
            patch("bristlenose.utils.hardware._CACHE_DIR", tmp_path),
            patch("bristlenose.utils.hardware._CACHE_FILE", cache_file),
        ):
            assert _load_hardware_cache() is None

    def test_load_returns_none_when_expired(self, tmp_path: Path):
        cache_file = tmp_path / ".hardware-cache.json"
        expired_data = {
            "chip_name": "Apple M2",
            "gpu_cores": 10,
            "memory_gb": 16.0,
            "timestamp": time.time() - _CACHE_TTL_SECONDS - 1,
        }
        cache_file.write_text(json.dumps(expired_data), encoding="utf-8")
        with (
            patch("bristlenose.utils.hardware._CACHE_DIR", tmp_path),
            patch("bristlenose.utils.hardware._CACHE_FILE", cache_file),
        ):
            assert _load_hardware_cache() is None

    def test_load_returns_data_when_fresh(self, tmp_path: Path):
        cache_file = tmp_path / ".hardware-cache.json"
        fresh_data = {
            "chip_name": "Apple M2",
            "gpu_cores": 10,
            "memory_gb": 16.0,
            "timestamp": time.time(),
        }
        cache_file.write_text(json.dumps(fresh_data), encoding="utf-8")
        with (
            patch("bristlenose.utils.hardware._CACHE_DIR", tmp_path),
            patch("bristlenose.utils.hardware._CACHE_FILE", cache_file),
        ):
            result = _load_hardware_cache()
            assert result is not None
            assert result["chip_name"] == "Apple M2"

    def test_load_returns_none_on_corrupt_json(self, tmp_path: Path):
        cache_file = tmp_path / ".hardware-cache.json"
        cache_file.write_text("not json{{{", encoding="utf-8")
        with (
            patch("bristlenose.utils.hardware._CACHE_DIR", tmp_path),
            patch("bristlenose.utils.hardware._CACHE_FILE", cache_file),
        ):
            assert _load_hardware_cache() is None

    def test_save_creates_directory(self, tmp_path: Path):
        nested = tmp_path / "a" / "b"
        cache_file = nested / ".hardware-cache.json"
        with (
            patch("bristlenose.utils.hardware._CACHE_DIR", nested),
            patch("bristlenose.utils.hardware._CACHE_FILE", cache_file),
        ):
            _save_hardware_cache("Apple M1", 8, 16.0)
        assert cache_file.exists()


# ---------------------------------------------------------------------------
# detect_hardware integration (all subprocesses mocked)
# ---------------------------------------------------------------------------


class TestDetectHardware:
    def test_cpu_fallback(self):
        """Non-Apple, non-CUDA → CPU fallback."""
        with (
            patch("bristlenose.utils.hardware._is_apple_silicon", return_value=False),
            patch("bristlenose.utils.hardware._check_cuda_available", return_value=False),
            patch("bristlenose.utils.hardware._get_system_memory_gb", return_value=16.0),
        ):
            info = detect_hardware()
        assert info.accelerator == AcceleratorType.CPU
        assert info.memory_gb == 16.0

    def test_apple_silicon_uses_cache(self, tmp_path: Path):
        """When cache is fresh, detect_hardware skips subprocess calls."""
        cache_file = tmp_path / ".hardware-cache.json"
        cache_data = {
            "chip_name": "Apple M3 Pro",
            "gpu_cores": 18,
            "memory_gb": 36.0,
            "timestamp": time.time(),
        }
        cache_file.write_text(json.dumps(cache_data), encoding="utf-8")

        with (
            patch("bristlenose.utils.hardware._CACHE_DIR", tmp_path),
            patch("bristlenose.utils.hardware._CACHE_FILE", cache_file),
            patch("bristlenose.utils.hardware._is_apple_silicon", return_value=True),
            patch("bristlenose.utils.hardware._check_mlx_available", return_value=False),
            patch("bristlenose.utils.hardware._get_apple_chip_name") as mock_chip,
            patch("bristlenose.utils.hardware._get_apple_gpu_cores") as mock_gpu,
            patch("bristlenose.utils.hardware._get_system_memory_gb") as mock_mem,
        ):
            info = detect_hardware()

        # subprocess helpers should NOT have been called
        mock_chip.assert_not_called()
        mock_gpu.assert_not_called()
        mock_mem.assert_not_called()

        assert info.chip_name == "Apple M3 Pro"
        assert info.gpu_cores == 18
        assert info.memory_gb == 36.0

    def test_apple_silicon_populates_cache(self, tmp_path: Path):
        """When no cache exists, detect_hardware writes one."""
        cache_file = tmp_path / ".hardware-cache.json"

        with (
            patch("bristlenose.utils.hardware._CACHE_DIR", tmp_path),
            patch("bristlenose.utils.hardware._CACHE_FILE", cache_file),
            patch("bristlenose.utils.hardware._is_apple_silicon", return_value=True),
            patch("bristlenose.utils.hardware._get_apple_chip_name", return_value="Apple M2"),
            patch("bristlenose.utils.hardware._get_apple_gpu_cores", return_value=10),
            patch("bristlenose.utils.hardware._get_system_memory_gb", return_value=16.0),
            patch("bristlenose.utils.hardware._check_mlx_available", return_value=False),
        ):
            info = detect_hardware()

        assert info.chip_name == "Apple M2"
        assert cache_file.exists()
        saved = json.loads(cache_file.read_text(encoding="utf-8"))
        assert saved["chip_name"] == "Apple M2"
        assert saved["gpu_cores"] == 10
        assert saved["memory_gb"] == 16.0


class TestModuleInstalled:
    """`module_installed` answers from the import system without importing.

    Importing mlx creates the Metal device; where that fails the process dies on a
    native abort no `except` catches (clean macOS 15 guest, 30 Oct 2026).
    """

    def test_finds_an_installed_module_without_importing_it(self) -> None:
        import sys

        from bristlenose.utils.hardware import module_installed

        sys.modules.pop("json.tool", None)
        assert module_installed("json.tool") is True
        assert "json.tool" not in sys.modules

    def test_missing_module_is_false(self) -> None:
        from bristlenose.utils.hardware import module_installed

        assert module_installed("definitely_not_a_module_xyz") is False

    def test_check_mlx_available_does_not_import_mlx(self) -> None:
        import builtins
        from unittest.mock import patch

        from bristlenose.utils.hardware import _check_mlx_available

        real_import = builtins.__import__

        def guard(name: str, *args: object, **kwargs: object) -> object:
            if name.split(".")[0] in {"mlx", "mlx_whisper"}:
                raise AssertionError(f"imported {name}")
            return real_import(name, *args, **kwargs)  # type: ignore[arg-type]

        with patch("builtins.__import__", side_effect=guard):
            assert isinstance(_check_mlx_available(), bool)


class TestProbeMlxStarts:
    """The question "can MLX start" goes to a child: where it cannot, the process dies on a
    native abort that no except can catch (macOS 15 guest, 30 Oct 2026)."""

    @staticmethod
    def _run(returncode: int = 0, stderr: str = "", raises: Exception | None = None):
        import subprocess
        from unittest.mock import patch

        from bristlenose.utils.hardware import probe_mlx_starts

        def fake(cmd, **kwargs):
            if raises is not None:
                raise raises
            return subprocess.CompletedProcess(cmd, returncode, stdout="", stderr=stderr)

        with patch("bristlenose.utils.hardware.subprocess.run", side_effect=fake) as run:
            return probe_mlx_starts(timeout=5), run

    def test_a_clean_exit_is_a_yes(self) -> None:
        probe, run = self._run(0)
        assert probe.ok
        assert run.call_args.args[0][-2:] == ["doctor", "--mlx-probe"]

    def test_death_by_signal_is_a_no_that_names_the_signal(self) -> None:
        probe, _ = self._run(-5)  # SIGTRAP: Metal device creation aborted
        assert not probe.ok
        assert "signal 5" in probe.detail

    def test_a_python_error_is_a_no_with_its_last_line(self) -> None:
        probe, _ = self._run(1, stderr="Traceback...\nRuntimeError: no Metal device\n")
        assert not probe.ok
        assert probe.detail == "RuntimeError: no Metal device"

    def test_a_timeout_is_inconclusive_not_a_no(self) -> None:
        """A cold first launch took 25 s to start the sidecar at all: slow is not broken."""
        import subprocess

        probe, _ = self._run(raises=subprocess.TimeoutExpired("x", 5))
        assert probe.ok

    def test_a_probe_that_cannot_launch_is_inconclusive(self) -> None:
        probe, _ = self._run(raises=OSError("exec format error"))
        assert probe.ok

    def test_the_frozen_sidecar_reruns_itself_and_anything_else_runs_the_module(
        self, monkeypatch
    ) -> None:
        import sys

        from bristlenose.utils.hardware import _self_command

        monkeypatch.setattr(sys, "frozen", True, raising=False)
        assert _self_command() == [sys.executable]
        monkeypatch.delattr(sys, "frozen", raising=False)
        assert _self_command() == [sys.executable, "-m", "bristlenose"]

    @staticmethod
    def _probe_with_stub_mlx(tmp_path: Path, core_py: str) -> subprocess.CompletedProcess[str]:
        """Run `doctor --mlx-probe` in a child whose `mlx.core` is the stub given.

        A stub on PYTHONPATH shadows any real mlx, so this runs the same on a Linux CI
        box and on the Mac: the flag's wiring is under test, not Metal.
        """
        pkg = tmp_path / "mlx"
        pkg.mkdir()
        (pkg / "__init__.py").write_text("", encoding="utf-8")
        (pkg / "core.py").write_text(core_py, encoding="utf-8")
        env = {**os.environ, "PYTHONPATH": str(tmp_path)}
        # UTF-8 as `probe_mlx_starts` reads it: the child's Rich traceback is UTF-8, and
        # Windows would otherwise decode it as cp1252 and fail in the reader thread.
        return subprocess.run(
            [sys.executable, "-m", "bristlenose", "doctor", "--mlx-probe"],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=120, env=env,
        )

    def test_the_probe_flag_imports_mlx_core_runs_one_op_and_answers(self, tmp_path: Path) -> None:
        """`doctor --mlx-probe` exists, imports mlx.core, evaluates one op and prints its line."""
        done = self._probe_with_stub_mlx(
            tmp_path, "def arange(n):\n    return n\n\ndef eval(*args):\n    pass\n"
        )
        assert done.returncode == 0, done.stderr
        assert "@mlx-probe ok" in done.stdout

    @pytest.mark.skipif(
        sys.platform == "win32",
        reason="no SIGKILL on Windows: the stub would die of an AttributeError, not a signal",
    )
    def test_the_probe_flag_dies_with_mlx_rather_than_answering(self, tmp_path: Path) -> None:
        """Where MLX cannot start the child dies: no ok line, killed by a signal.

        The stub dies by SIGKILL, not `os.abort()`: SIGABRT makes macOS raise a "Python quit
        unexpectedly" Problem Report dialog on every run of the suite. SIGKILL is the same
        shape for the parent (killed by a signal, no output) and files no crash report.
        """
        done = self._probe_with_stub_mlx(
            tmp_path,
            "import os, signal\n\ndef arange(n):\n    return n\n\n"
            "def eval(*args):\n    os.kill(os.getpid(), signal.SIGKILL)\n",
        )
        assert done.returncode < 0, (done.returncode, done.stderr)
        assert "@mlx-probe ok" not in done.stdout


# ---------------------------------------------------------------------------
# CUDA is used only when the libraries ctranslate2 loads are there
# (docs/design-windows-linux-hardware-testing.md §5)
# ---------------------------------------------------------------------------


class TestCudaNeedsItsLibraries:
    """ctranslate2 counts an NVIDIA GPU whenever a driver is present; cuBLAS (and,
    before ctranslate2 4.7, cuDNN) come only with NVIDIA's toolkits. A laptop with
    the driver alone was sent to CUDA and would fail its first transcription."""

    def _gpu(self, monkeypatch, count: int, version: str = "4.9.0"):
        import types

        from bristlenose.utils import hardware

        fake = types.ModuleType("ctranslate2")
        fake.get_cuda_device_count = lambda: count  # type: ignore[attr-defined]
        fake.__version__ = version  # type: ignore[attr-defined]
        monkeypatch.setitem(sys.modules, "ctranslate2", fake)
        monkeypatch.setattr(sys, "platform", "linux")
        monkeypatch.setattr(sys, "frozen", False, raising=False)
        return hardware

    def test_a_counted_gpu_without_cublas_is_not_used(self, monkeypatch) -> None:
        hardware = self._gpu(monkeypatch, 1)
        monkeypatch.setattr(hardware, "_library_loads", lambda name, *rest: False)
        assert hardware._check_cuda_available() is False
        assert hardware.cuda_libraries_missing() == ["libcublas.so.12", "libcublasLt.so.12"]

    def test_a_counted_gpu_with_cublas_is_used(self, monkeypatch) -> None:
        hardware = self._gpu(monkeypatch, 1)
        monkeypatch.setattr(hardware, "_library_loads", lambda name, *rest: True)
        assert hardware._check_cuda_available() is True

    def test_no_gpu_loads_nothing(self, monkeypatch) -> None:
        hardware = self._gpu(monkeypatch, 0)

        def boom(name: str, *rest: object) -> bool:
            raise AssertionError(f"probed {name} with no GPU")

        monkeypatch.setattr(hardware, "_library_loads", boom)
        assert hardware._check_cuda_available() is False

    def test_an_older_ctranslate2_also_needs_cudnn(self, monkeypatch) -> None:
        """4.5 and 4.6 load cuDNN 9: a toolkit without it must not pass."""
        hardware = self._gpu(monkeypatch, 1, version="4.6.0")
        present = {"libcublas.so.12", "libcublasLt.so.12"}
        monkeypatch.setattr(hardware, "_library_loads", lambda name, *rest: name in present)
        assert hardware._check_cuda_available() is False
        assert hardware.cuda_libraries_missing() == ["libcudnn_ops.so.9", "libcudnn_cnn.so.9"]

    def test_the_libraries_follow_the_ctranslate2_version(self) -> None:
        """Read from the 4.0.0-4.9.0 wheels on 19 Nov 2026."""
        from bristlenose.utils.hardware import cuda_libraries_for

        cublas = ("cublas64_12.dll", "cublasLt64_12.dll")
        assert cuda_libraries_for("4.4.0", "win32") == cublas + (
            "cudnn_ops_infer64_8.dll", "cudnn_cnn_infer64_8.dll")
        assert cuda_libraries_for("4.5.0", "win32") == cublas + ("cudnn_ops64_9.dll", "cudnn_cnn64_9.dll")
        assert cuda_libraries_for("4.6.0", "win32") == cublas + ("cudnn_ops64_9.dll", "cudnn_cnn64_9.dll")
        assert cuda_libraries_for("4.7.0", "win32") == cublas
        assert cuda_libraries_for("4.9.0", "linux") == ("libcublas.so.12", "libcublasLt.so.12")
        assert cuda_libraries_for("", "linux") == ("libcublas.so.12", "libcublasLt.so.12")
        assert cuda_libraries_for("4.9.0", "darwin") == ()

    def test_windows_finds_a_dll_on_path_and_ignores_the_current_folder(
        self, monkeypatch, tmp_path: Path,
    ) -> None:
        """Windows' loader searches PATH; Python's ctypes default does not, so a
        CUDA Toolkit install would have been missed. The current folder is left
        out so a DLL planted beside recordings never counts."""
        from bristlenose.utils import hardware

        monkeypatch.setattr(sys, "platform", "win32")
        monkeypatch.delenv("SystemRoot", raising=False)
        here = tmp_path / "recordings"
        here.mkdir()
        (here / "cublas64_12.dll").write_bytes(b"")
        monkeypatch.chdir(here)
        monkeypatch.setenv("PATH", "")
        assert hardware._library_loads("cublas64_12.dll") is False

        toolkit = tmp_path / "CUDA" / "v12.6" / "bin"
        toolkit.mkdir(parents=True)
        (toolkit / "cublas64_12.dll").write_bytes(b"")
        monkeypatch.setenv("PATH", str(toolkit))
        assert hardware._library_loads("cublas64_12.dll") is True

    def test_windows_counts_a_dll_in_the_ctranslate2_folder(self, monkeypatch, tmp_path: Path) -> None:
        """ctranslate2 preloads every DLL in its own folder."""
        from bristlenose.utils import hardware

        monkeypatch.setattr(sys, "platform", "win32")
        monkeypatch.delenv("SystemRoot", raising=False)
        monkeypatch.setenv("PATH", "")
        (tmp_path / "cublasLt64_12.dll").write_bytes(b"")
        assert hardware._library_loads("cublasLt64_12.dll", ct2_dir=tmp_path) is True
        assert hardware._library_loads("cublasLt64_12.dll", ct2_dir=None) is False

    def test_linux_looks_where_dlopen_would_without_loading(self, monkeypatch, tmp_path: Path) -> None:
        """Loading cuBLAS to answer the question mapped about 150 MB into every
        process that asked, a long-lived serve included (measured 19 Nov 2026).
        The check looks for the file where dlopen would: ctranslate2's own
        library folder, LD_LIBRARY_PATH, the loader cache."""
        import ctypes

        from bristlenose.utils import hardware

        def never(*a: object, **k: object) -> object:
            raise AssertionError("the check loaded a library")

        monkeypatch.setattr(ctypes, "CDLL", never)
        monkeypatch.setattr(sys, "platform", "linux")
        monkeypatch.setenv("LD_LIBRARY_PATH", "")
        assert hardware._library_loads("libcublas.so.12", None, set()) is False

        pip_wheel = tmp_path / "nvidia" / "cublas" / "lib"
        pip_wheel.mkdir(parents=True)
        (pip_wheel / "libcublas.so.12").write_bytes(b"")
        assert hardware._library_loads("libcublas.so.12", None, set()) is False  # not on a path
        # Relative to the working folder: LD_LIBRARY_PATH is colon-separated, and on
        # the Windows CI cell an absolute tmp path starts with a drive letter and colon.
        monkeypatch.chdir(tmp_path)
        monkeypatch.setenv("LD_LIBRARY_PATH", "/nowhere:nvidia/cublas/lib")
        assert hardware._library_loads("libcublas.so.12", None, set()) is True

        monkeypatch.setenv("LD_LIBRARY_PATH", "")
        assert hardware._library_loads("libcublas.so.12", None, {"libcublas.so.12"}) is True

        site = tmp_path / "site-packages"
        (site / "ctranslate2.libs").mkdir(parents=True)
        (site / "ctranslate2.libs" / "libcublasLt.so.12").write_bytes(b"")
        assert hardware._library_loads("libcublasLt.so.12", site / "ctranslate2", set()) is True

    def test_the_loader_cache_is_read_from_ldconfig(self, monkeypatch, tmp_path: Path) -> None:
        import subprocess as sp

        from bristlenose.utils import hardware

        ldconfig = tmp_path / "ldconfig"
        ldconfig.write_bytes(b"")
        monkeypatch.setattr(hardware, "_LDCONFIG_PATHS", (str(ldconfig),))

        listing = (
            "3 libs found in cache `/etc/ld.so.cache'\n"
            "\tlibcublas.so.12 (libc6,x86-64) => /usr/local/cuda/lib64/libcublas.so.12\n"
            "\tlibc.so.6 (libc6,x86-64) => /lib/x86_64-linux-gnu/libc.so.6\n"
        )
        monkeypatch.setattr(sp, "run", lambda *a, **k: sp.CompletedProcess(a, 0, stdout=listing))
        assert hardware._ld_cache_names() == {"libcublas.so.12", "libc.so.6"}

    def test_the_probe_never_raises(self, monkeypatch) -> None:
        """A ctranslate2 without a usable __file__ or __version__ (a mock, a
        namespace package) must answer, not raise: detect_hardware runs in the
        header, preflight and the timing key."""
        from unittest.mock import MagicMock

        from bristlenose.utils import hardware

        monkeypatch.setitem(sys.modules, "ctranslate2", MagicMock())
        monkeypatch.setattr(sys, "platform", "win32")
        monkeypatch.setenv("PATH", "")
        assert isinstance(hardware.cuda_libraries_missing(), list)

    def test_the_setting_decides_what_is_used(self, monkeypatch) -> None:
        import types

        monkeypatch.setattr(sys, "platform", "linux")

        from bristlenose.utils.hardware import effective_accelerator

        cuda_hw = HardwareInfo(accelerator=AcceleratorType.CUDA, cuda_available=True)
        cpu_hw = HardwareInfo(accelerator=AcceleratorType.CPU)
        apple_hw = HardwareInfo(accelerator=AcceleratorType.APPLE_SILICON, mlx_available=True)

        def setting(value: str) -> object:
            return types.SimpleNamespace(whisper_device=value)

        assert effective_accelerator(cuda_hw, setting("auto")) is AcceleratorType.CUDA
        assert effective_accelerator(cuda_hw, setting("cpu")) is AcceleratorType.CPU
        assert effective_accelerator(cpu_hw, setting("cuda")) is AcceleratorType.CUDA
        assert effective_accelerator(cpu_hw, setting("gpu")) is AcceleratorType.CPU
        assert effective_accelerator(apple_hw, setting("cuda")) is AcceleratorType.APPLE_SILICON
        # An Intel Mac (or faster-whisper on Apple silicon) has no CUDA to force.
        monkeypatch.setattr(sys, "platform", "darwin")
        assert effective_accelerator(cpu_hw, setting("cuda")) is AcceleratorType.CPU

    def test_the_names_match_the_installed_ctranslate2(self) -> None:
        """Read from the installed library, not remembered: a ctranslate2 that moves
        to CUDA 13, or loads cuDNN where the table says it does not, fails here rather
        than on a user's GPU. Runs on every platform, each reading its own build:
        libctranslate2 .so on Linux, ctranslate2.dll on Windows, the .dylib on a Mac
        (a CPU-only build, which must mention no CUDA library at all). ctranslate2 is
        a core dependency, so its absence is a failure here, not a skip."""
        import platform
        import re

        import ctranslate2

        from bristlenose.utils.hardware import cuda_libraries_for

        package = Path(ctranslate2.__file__).parent
        binaries = [
            *sorted((package.parent / "ctranslate2.libs").glob("libctranslate2*.so*")),
            *sorted((package / ".dylibs").glob("libctranslate2*.dylib")),
            *[dll for dll in (package / "ctranslate2.dll",) if dll.is_file()],
        ]
        assert len(binaries) == 1, f"expected one libctranslate2 beside {package}: {binaries}"
        data = binaries[0].read_bytes()
        expected = cuda_libraries_for(ctranslate2.__version__, sys.platform)
        majors = set(re.findall(rb"cublas(?:64_(\d+)\.dll|\.so\.(\d+))", data))
        majors_seen = {m for pair in majors for m in pair if m}
        if not majors_seen:
            # A CPU-only build: macOS, or a non-x86 Linux wheel. Nothing to load.
            assert sys.platform == "darwin" or platform.machine() not in ("x86_64", "AMD64"), (
                f"{binaries[0].name} names no cuBLAS on a platform whose wheel has CUDA")
            assert b"cudnn" not in data.lower()
            return
        assert majors_seen == {b"12"}, majors_seen
        assert any("cublas" in name and "12" in name for name in expected), expected
        loads_cudnn = b"cudnn" in data.lower()
        assert loads_cudnn == any("cudnn" in name for name in expected), (
            ctranslate2.__version__, loads_cudnn, expected)
