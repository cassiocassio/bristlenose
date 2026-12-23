"""Dependency health checks and pre-flight validation.

Pure check logic — no UI, no Rich formatting. Each check function returns a
CheckResult. The CLI layer (cli.py) handles display.
"""

from __future__ import annotations

import json
import logging
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import TYPE_CHECKING, Any

from bristlenose.i18n import FALLBACK_ONLY_LOCALES
from bristlenose.utils.bundled_binary import bundled_binary_path
from bristlenose.utils.text import count_noun
from bristlenose.utils.tls import https_context

if TYPE_CHECKING:
    from bristlenose.config import BristlenoseSettings

logger = logging.getLogger(__name__)


class CheckStatus(str, Enum):
    OK = "ok"
    WARN = "warn"
    FAIL = "fail"
    SKIP = "--"


@dataclass
class CheckResult:
    """Result of a single health check."""

    status: CheckStatus
    label: str
    detail: str = ""
    fix_key: str = ""


@dataclass
class DoctorReport:
    """Aggregate result of all checks."""

    results: list[CheckResult] = field(default_factory=list)

    @property
    def has_failures(self) -> bool:
        return any(r.status == CheckStatus.FAIL for r in self.results)

    @property
    def has_warnings(self) -> bool:
        return any(r.status == CheckStatus.WARN for r in self.results)

    @property
    def failures(self) -> list[CheckResult]:
        return [r for r in self.results if r.status == CheckStatus.FAIL]

    @property
    def warnings(self) -> list[CheckResult]:
        return [r for r in self.results if r.status == CheckStatus.WARN]

    @property
    def notes(self) -> list[CheckResult]:
        return [r for r in self.results if r.status == CheckStatus.SKIP]


# ---------------------------------------------------------------------------
# Individual checks
# ---------------------------------------------------------------------------


def check_ffmpeg() -> CheckResult:
    """Check whether FFmpeg is reachable (PATH, env var, or bundled)."""
    path = bundled_binary_path("ffmpeg")
    if path is None:
        return CheckResult(
            status=CheckStatus.FAIL,
            label="FFmpeg",
            detail="not found",
            fix_key="ffmpeg_missing",
        )

    # Try to get version. A binary that is there but will not run (a broken
    # library after an update, a bad architecture) is a failure, not an OK
    # row with its path; only a slow first run (Gatekeeper, a virus scan) is
    # forgiven, because the next call is fast (N198).
    version = ""
    try:
        result = subprocess.run(
            [path, "-version"],
            capture_output=True,
            text=True, encoding="utf-8", errors="replace",
            timeout=5,
        )
    except subprocess.TimeoutExpired:
        result = None
    except OSError as exc:
        return CheckResult(
            status=CheckStatus.FAIL,
            label="FFmpeg",
            detail=f"found, but it will not run ({_first_line(str(exc)) or 'could not start'})",
            fix_key="ffmpeg_will_not_run",
        )
    if result is not None:
        if result.returncode != 0:
            reason = _first_line(result.stderr or "") or f"exit code {result.returncode}"
            return CheckResult(
                status=CheckStatus.FAIL,
                label="FFmpeg",
                detail=f"found, but it will not run ({reason})",
                fix_key="ffmpeg_will_not_run",
            )
        first_line = result.stdout.split("\n")[0]
        # "ffmpeg version 6.1.1 Copyright ..." → "6.1.1"
        parts = first_line.split()
        if len(parts) >= 3:
            version = parts[2]

    detail = f"{version} ({path})" if version else path
    return CheckResult(status=CheckStatus.OK, label="FFmpeg", detail=detail)


def _first_line(text: str) -> str:
    """The first non-empty line of *text*, stripped."""
    for line in text.splitlines():
        if line.strip():
            return line.strip()
    return ""


def check_ffprobe() -> CheckResult:
    """Check whether ffprobe is reachable.

    A warning, never a failure: only video needs it (the audio-stream probe),
    and ingest tolerates its absence, so an audio-only study runs without it.
    """
    path = bundled_binary_path("ffprobe")
    if path is None:
        return CheckResult(
            status=CheckStatus.WARN,
            label="FFprobe",
            detail="not found (video files need it)",
            fix_key="ffprobe_missing",
        )
    # Run it, as check_ffmpeg does: a present ffprobe that aborts on a missing
    # library showed ✓ here, and the next video run stopped at stage 2 (an
    # Intel Mac after a Homebrew update, 28 Nov 2026). Still a warning, for
    # the same reason a missing one is. A slow first run is forgiven.
    try:
        result = subprocess.run(
            [path, "-version"],
            capture_output=True,
            text=True, encoding="utf-8", errors="replace",
            timeout=5,
        )
    except subprocess.TimeoutExpired:
        result = None
    except OSError as exc:
        return CheckResult(
            status=CheckStatus.WARN,
            label="FFprobe",
            detail=f"found, but it will not run ({_first_line(str(exc)) or 'could not start'})",
            fix_key="ffmpeg_will_not_run",
        )
    if result is not None and result.returncode != 0:
        reason = _first_line(result.stderr or "") or f"exit code {result.returncode}"
        return CheckResult(
            status=CheckStatus.WARN,
            label="FFprobe",
            detail=f"found, but it will not run ({reason})",
            fix_key="ffmpeg_will_not_run",
        )
    return CheckResult(status=CheckStatus.OK, label="FFprobe", detail=path)


def windows_cpp_runtime_missing() -> bool:
    """True on Windows when the Microsoft Visual C++ runtime is nowhere the engines look.

    ctranslate2, spaCy's thinc and the voice pass are C++ and need
    ``msvcp140.dll``. A clean Windows 11 has none (the VirtualBox walk,
    28 Nov 2026), and uv's Python and python.org's bring only the C runtime, so
    the engines fail with "Could not find module ... (or one of its
    dependencies)". Windows looks in System32 and beside the base ``python.exe``,
    and in ``sys.prefix`` once ``bristlenose/__init__.py`` has named it.
    The frozen winget build carries its own copy.
    """
    import os

    if sys.platform != "win32" or getattr(sys, "frozen", False):
        return False
    system32 = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"
    # sys.prefix too: bristlenose/__init__.py names it to Windows when the
    # runtime's DLLs are there (msvc-runtime in the environment).
    folders = (system32, Path(sys.base_prefix), Path(sys.prefix))
    return not any((folder / "msvcp140.dll").exists() for folder in folders)


def _engine_load_failure(detail: str) -> CheckResult:
    """The transcription engine would not load: name the runtime when that is why."""
    if windows_cpp_runtime_missing():
        return CheckResult(
            status=CheckStatus.FAIL,
            label="Transcription",
            detail="faster-whisper cannot load: the Microsoft Visual C++ runtime is not installed",
            fix_key="msvc_runtime_missing",
        )
    return CheckResult(
        status=CheckStatus.FAIL,
        label="Transcription",
        detail=detail,
        fix_key="backend_import_fail",
    )


def check_backend(settings: BristlenoseSettings | None = None) -> CheckResult:
    """Check whether a transcription backend is importable.

    Apple Silicon ships with mlx-whisper (native, Metal/ANE, smaller
    bundle); other platforms ship with faster-whisper + ctranslate2.
    Either is a complete backend — s05_transcribe.py auto-selects MLX
    on Apple Silicon and falls back to faster-whisper elsewhere.
    """
    import platform as _platform

    is_apple_silicon = (
        _platform.system() == "Darwin" and _platform.machine() == "arm64"
    )

    # Apple Silicon: MLX alone is sufficient. The sandboxed sidecar bundle
    # excludes faster-whisper / ctranslate2 by design (see
    # docs/design-modularity.md), so probing them here would falsely fail.
    if is_apple_silicon:
        # Installed, not imported: importing mlx creates the Metal device, and a
        # Mac where that fails dies on a native abort that no `except` catches,
        # here, in `run`'s preflight, before any stage can say what happened.
        # Stage 5 imports it when it transcribes (see utils.hardware.module_installed).
        from bristlenose.utils.hardware import module_installed

        if not module_installed("mlx_whisper"):
            # If faster-whisper isn't there either (sandboxed sidecar),
            # surface MLX as the missing dep so the fix-key points at
            # the right install path.
            if not module_installed("faster_whisper"):
                return CheckResult(
                    status=CheckStatus.FAIL,
                    label="Transcription",
                    detail="mlx-whisper not installed",
                    fix_key="mlx_not_installed",
                )
        else:
            from importlib.metadata import PackageNotFoundError, version

            # Installed is not started: ask a child process, because where MLX cannot
            # start the failure is a native abort that would end this one.
            from bristlenose.utils.hardware import probe_mlx_starts

            started = probe_mlx_starts()
            if not started.ok:
                return CheckResult(
                    status=CheckStatus.FAIL,
                    label="Transcription",
                    detail=f"mlx-whisper is installed but MLX cannot start on this Mac ({started.detail})",
                    fix_key="mlx_cannot_start",
                )
            try:
                mlx_version = version("mlx-whisper")
            except PackageNotFoundError:
                mlx_version = ""
            detail = (
                f"mlx-whisper {mlx_version} (MLX)"
                if mlx_version
                else "mlx-whisper (MLX)"
            )
            return CheckResult(
                status=CheckStatus.OK, label="Transcription", detail=detail
            )

    try:
        import faster_whisper  # noqa: F401
    except ImportError:
        return _engine_load_failure("faster-whisper not installed")
    except Exception as exc:
        return _engine_load_failure(f"faster-whisper failed to load: {exc}")

    # ctranslate2 version and GPU info
    ct2_version = ""
    accel = "CPU"
    try:
        import ctranslate2

        ct2_version = getattr(ctranslate2, "__version__", "")
        # The question transcription asks, not a bare GPU count: ctranslate2
        # counts an NVIDIA GPU whenever a driver is present, but transcription
        # uses it only when the CUDA libraries load (and never in the frozen
        # Windows build), so a count alone said "CUDA" for a CPU run.
        from bristlenose.utils.hardware import _check_cuda_available, requested_whisper_device

        cuda_ok = _check_cuda_available()
        if cuda_ok:
            accel = "CUDA"
        # BRISTLENOSE_WHISPER_DEVICE overrides the check for the run, so it does here.
        chosen = requested_whisper_device(settings) if settings is not None else "auto"
        if chosen == "cuda" and sys.platform == "darwin":
            chosen = "auto"  # no CUDA on a Mac: the stage runs on the CPU (effective_whisper_device)
        if chosen == "cuda":
            accel = "CUDA, as set"
        elif chosen == "cpu":
            accel = "CPU, as set"
    except ImportError:
        return CheckResult(
            status=CheckStatus.FAIL,
            label="Transcription",
            detail="ctranslate2 not installed",
            fix_key="backend_import_fail",
        )
    except Exception as exc:
        return CheckResult(
            status=CheckStatus.FAIL,
            label="Transcription",
            detail=str(exc),
            fix_key="backend_import_fail",
        )

    fw_version = ""
    try:
        import faster_whisper as _fw

        fw_version = getattr(_fw, "__version__", "")
    except Exception:
        pass

    # Check for MLX on Apple Silicon
    import platform as _platform

    has_mlx = False
    is_apple_silicon = (
        _platform.system() == "Darwin" and _platform.machine() == "arm64"
    )
    if is_apple_silicon:
        from bristlenose.utils.hardware import module_installed

        if module_installed("mlx_whisper"):
            has_mlx = True
            accel = "MLX"

    parts = []
    if fw_version:
        parts.append(f"faster-whisper {fw_version}")
    else:
        parts.append("faster-whisper")
    if ct2_version:
        parts.append(f"ctranslate2 {ct2_version}")
    parts.append(f"({accel})")

    detail = ", ".join(parts[:-1]) + f" {parts[-1]}" if len(parts) > 1 else parts[0]

    # Warn if Apple Silicon without MLX
    if is_apple_silicon and not has_mlx:
        return CheckResult(
            status=CheckStatus.WARN,
            label="Transcription",
            detail=f"{detail.rstrip(')')}, Apple Silicon, CPU mode)",
            fix_key="mlx_not_installed",
        )

    # A GPU forced with BRISTLENOSE_WHISPER_DEVICE=cuda that cannot work. With no GPU,
    # or in the CPU-only Windows build, the run is certain to fail: say so before it
    # starts. With a GPU whose libraries the check could not find, only warn: the
    # setting exists for a setup the check misjudges.
    if accel == "CUDA, as set" and not cuda_ok:
        import sys as _sys

        from bristlenose.utils.hardware import cuda_libraries_missing

        try:
            gpus = int(ctranslate2.get_cuda_device_count())
        except Exception:  # noqa: BLE001 - no answer is no GPU
            gpus = 0
        if _sys.platform == "win32" and getattr(_sys, "frozen", False):
            status, why = CheckStatus.FAIL, "the Windows installer build has no CUDA libraries"
        elif gpus <= 0:
            status, why = CheckStatus.FAIL, "no NVIDIA GPU was found"
        else:
            missing = cuda_libraries_missing()
            status = CheckStatus.WARN
            why = f"{', '.join(missing) if missing else 'the CUDA runtime'} not found"
        return CheckResult(
            status=status,
            label="Transcription",
            detail=f"{detail.rstrip(')')}: {why})",
            fix_key="cuda_forced_unavailable",
        )

    # Warn if NVIDIA GPU detected but CUDA not available
    if accel == "CPU":
        from bristlenose.utils.safe_which import safe_which

        nvidia_detected = safe_which("nvidia-smi") is not None
        if nvidia_detected:
            import sys as _sys

            from bristlenose.utils.hardware import cuda_libraries_missing

            if _sys.platform == "win32" and getattr(_sys, "frozen", False):
                why = "the Windows installer build has no CUDA libraries"
            else:
                missing = cuda_libraries_missing()
                why = (
                    f"{', '.join(missing)} not found" if missing
                    else "CUDA runtime not available"
                )
            return CheckResult(
                status=CheckStatus.WARN,
                label="Transcription",
                detail=(
                    f"{detail.rstrip(')')}, NVIDIA GPU detected "
                    f"but {why} — using CPU)"
                ),
                fix_key="cuda_not_available",
            )

    return CheckResult(status=CheckStatus.OK, label="Transcription", detail=detail)


def check_whisper_model(settings: BristlenoseSettings) -> CheckResult:
    """Check whether the configured Whisper model is already cached."""
    import os

    from bristlenose.preflight.whisper import (
        _active_backend,
        _resolve_repo_id,
        cache_state,
        download_size_human,
        host_dir_bytes,
        local_model_dir,
        unknown_model_message,
    )

    model_name = settings.whisper_model

    # A model the app delivered outside the Hugging Face cache, complete.
    if (host_dir := local_model_dir(settings)) is not None:
        host_bytes = host_dir_bytes(host_dir)
        return CheckResult(
            status=CheckStatus.OK,
            label="Whisper model",
            detail=f"{model_name} delivered by the app ({host_bytes / (1024**3):.1f} GB)",
        )

    # Check bundled model directory first (desktop app sets BRISTLENOSE_WHISPER_MODEL_DIR)
    model_dir = os.environ.get("BRISTLENOSE_WHISPER_MODEL_DIR")
    # On the MLX path a bare directory proves nothing (the run needs config + weights,
    # which `local_model_dir` already checked above), so only other backends trust it.
    if model_dir and _active_backend(settings) != "mlx":
        candidate = os.path.join(model_dir, model_name)
        # faster-whisper loads a CTranslate2 directory, which always has model.bin: an MLX-format
        # directory (config.json + weights.safetensors, as the Mac app delivers) is not usable here,
        # and the run ignores it, so doctor must not call it present.
        if os.path.isdir(candidate) and os.path.isfile(os.path.join(candidate, "model.bin")):
            # Count total size of the bundled model directory
            total_bytes = sum(
                os.path.getsize(os.path.join(dirpath, f))
                for dirpath, _dirnames, filenames in os.walk(candidate)
                for f in filenames
            )
            size_gb = total_bytes / (1024**3)
            return CheckResult(
                status=CheckStatus.OK,
                label="Whisper model",
                detail=f"{model_name} bundled ({size_gb:.1f} GB)",
            )

    # A typo would otherwise read as "not cached", and fail later as a Hub 401.
    if (refusal := unknown_model_message(settings)) is not None:
        return CheckResult(status=CheckStatus.WARN, label="Whisper model", detail=refusal)

    # The one repo this machine's backend will open — the same resolution the
    # Whisper preflight and stage 5 use. Another backend's copy being cached
    # does not spare the download, so it does not count.
    repo_id = _resolve_repo_id(settings)

    # The preflight's own probe decides "cached", so doctor and the run agree.
    # `scan_cache_dir` lists a repo as soon as its config.json has landed, so
    # on its own it called an interrupted download cached while the run went
    # on to fetch it again (docs/design-apple-first-transcription.md §3 D).
    # It is still the cheapest way to the size on disk.
    try:
        state = cache_state(repo_id)
    except Exception:  # noqa: BLE001 — a probe failure reads as not cached
        logging.getLogger(__name__).warning("Whisper cache probe failed", exc_info=True)
        state = "missing"
    try:
        from huggingface_hub import scan_cache_dir

        cache_info = scan_cache_dir()
        cached_repos = {r.repo_id: r for r in cache_info.repos}

        if state == "cached" and repo_id in cached_repos:
            size_gb = cached_repos[repo_id].size_on_disk / (1024**3)
            return CheckResult(
                status=CheckStatus.OK,
                label="Whisper model",
                detail=f"{model_name} cached ({size_gb:.1f} GB)",
            )
    except ImportError:
        pass
    except Exception:
        pass
    if state == "cached":
        # On disk by the run's own probe, even when the scan cannot size it.
        return CheckResult(status=CheckStatus.OK, label="Whisper model", detail=f"{model_name} cached")

    if state == "partial":
        return CheckResult(
            status=CheckStatus.SKIP,
            label="Whisper model",
            detail=f"{model_name} partly downloaded (starts again from the beginning on the next run)",
        )

    # Model not cached — this is informational, not a failure
    return CheckResult(
        status=CheckStatus.SKIP,
        label="Whisper model",
        detail=(
            f"{model_name} not cached ({size} download on first run)"
            if (size := download_size_human(repo_id))
            else f"{model_name} not cached (downloads on first run)"
        ),
    )


def check_voice(settings: BristlenoseSettings) -> CheckResult:
    """The optional voice pass in speaker identification (stages/s05b_voice.py).

    Informational: without it, speakers are told apart from the text alone, so
    nothing here is a FAIL. A WARN only when an explicit override is broken, or
    when a build that ships the extra (the Mac app, the snap) is missing it.
    Also in ``run_local_checks`` (the Mac Health window) since the sidecar
    ships the extra; that window shows these strings raw, in English.
    """
    import os
    import sys

    from bristlenose.config import hosted_by_desktop
    from bristlenose.stages.s05b_voice import (
        VOICE_MODEL_ENV,
        cached_voice_model,
        load_voice_model,
        voice_install_hint,
        voice_runtime_available,
    )

    label = "Voice pass"
    # In the Mac app (the Health window) there is no terminal: say what will
    # happen, never which command to type. The frozen Windows build runs in a
    # terminal, so it gets the commands.
    frozen = bool(getattr(sys, "frozen", False))
    no_terminal = (frozen and sys.platform == "darwin") or hosted_by_desktop()
    # Every frozen build (Mac app, Windows installer) and the snap ship the
    # extra, so its absence there is a broken build, not an optional install.
    ships_extras = frozen or bool(os.environ.get("SNAP"))
    if not settings.voice_pass:
        return CheckResult(status=CheckStatus.SKIP, label=label,
                           detail="switched off (BRISTLENOSE_VOICE_PASS)")
    if not voice_runtime_available():
        if ships_extras:
            return CheckResult(status=CheckStatus.WARN, label=label,
                               detail="voice runtime missing from this build; speakers are "
                                      "told apart from the text alone")
        return CheckResult(
            status=CheckStatus.SKIP, label=label,
            detail=f"optional, not installed: {voice_install_hint()} "
                   "to tell speakers apart by voice",
        )
    override = os.environ.get(VOICE_MODEL_ENV)
    found = cached_voice_model()
    if found is not None:
        # Present is not loadable: load it the way a run will (~0.1 s), so an
        # onnxruntime that cannot open a session, or a model with metadata the
        # front end refuses, is a WARN here rather than "cached" and then a
        # text-only run.
        reason = load_voice_model(found)
        if reason:
            return CheckResult(status=CheckStatus.WARN, label=label,
                               detail=f"{reason}; speakers are told apart from the text alone")
    if override:
        # Runs never download when the override is set, so say what they will do.
        if found is not None:
            return CheckResult(status=CheckStatus.OK, label=label,
                               detail=f"model from {VOICE_MODEL_ENV} (not hash-checked)")
        return CheckResult(status=CheckStatus.WARN, label=label,
                           detail=f"{VOICE_MODEL_ENV} names a file that does not exist; "
                                  "the voice pass will be skipped")
    if found is not None:
        return CheckResult(status=CheckStatus.OK, label=label, detail="model cached (40 MB)")
    if no_terminal:
        return CheckResult(status=CheckStatus.SKIP, label=label,
                           detail="model downloads on first analysis (40 MB)")
    if settings.no_fetch:
        return CheckResult(status=CheckStatus.SKIP, label=label,
                           # One line at the CLI's 80 columns: a longer detail wraps
                           # to column 0, under the icons (snap, 23 Dec 2026).
                           detail="model not cached (no-fetch): `bristlenose doctor --fetch`")
    return CheckResult(
        status=CheckStatus.SKIP, label=label,
        detail="first run downloads 40 MB, or `bristlenose doctor --fetch`",
    )


def check_api_key(settings: BristlenoseSettings) -> CheckResult:
    """Check whether an API key is configured for the selected LLM provider."""
    from bristlenose.credentials import get_credential_source, get_credential_store_label

    _store_label = get_credential_store_label()
    provider = settings.llm_provider

    if provider == "anthropic":
        key = settings.anthropic_api_key
        if not key:
            return CheckResult(
                status=CheckStatus.FAIL,
                label="API key",
                detail="No Claude API key",
                fix_key="api_key_missing_anthropic",
            )
        masked = f"sk-ant-...{key[-3:]}" if len(key) > 10 else "(set)"
        source = get_credential_source("anthropic")
        source_label = f" ({_store_label})" if source == "keychain" else ""
        # Validate key with a cheap API call
        valid, err = _validate_anthropic_key(key)
        if valid is False:
            return CheckResult(
                status=CheckStatus.FAIL,
                label="API key",
                detail=f"Claude key rejected ({err})",
                fix_key="api_key_invalid_anthropic",
            )
        if valid is None:
            # Couldn't validate (network issue) — key is present, warn
            return CheckResult(
                status=CheckStatus.OK,
                label="API key",
                detail=f"Claude ({masked}){source_label} (could not validate: {err})",
            )
        return CheckResult(
            status=CheckStatus.OK,
            label="API key",
            detail=f"Claude ({masked}){source_label}",
        )

    if provider == "openai":
        key = settings.openai_api_key
        if not key:
            return CheckResult(
                status=CheckStatus.FAIL,
                label="API key",
                detail="No ChatGPT API key",
                fix_key="api_key_missing_openai",
            )
        masked = f"sk-...{key[-3:]}" if len(key) > 10 else "(set)"
        source = get_credential_source("openai")
        source_label = f" ({_store_label})" if source == "keychain" else ""
        valid, err = _validate_openai_key(key)
        if valid is False:
            return CheckResult(
                status=CheckStatus.FAIL,
                label="API key",
                detail=f"ChatGPT key rejected ({err})",
                fix_key="api_key_invalid_openai",
            )
        if valid is None:
            return CheckResult(
                status=CheckStatus.OK,
                label="API key",
                detail=f"ChatGPT ({masked}){source_label} (could not validate: {err})",
            )
        return CheckResult(
            status=CheckStatus.OK,
            label="API key",
            detail=f"ChatGPT ({masked}){source_label}",
        )

    if provider == "azure":
        endpoint = settings.azure_endpoint
        key = settings.azure_api_key
        deployment = settings.azure_deployment

        if not endpoint:
            return CheckResult(
                status=CheckStatus.FAIL,
                label="API key",
                detail="No Azure OpenAI endpoint",
                fix_key="api_key_missing_azure",
            )
        if not key:
            return CheckResult(
                status=CheckStatus.FAIL,
                label="API key",
                detail="No Azure OpenAI API key",
                fix_key="api_key_missing_azure",
            )
        if not deployment:
            return CheckResult(
                status=CheckStatus.FAIL,
                label="API key",
                detail="No Azure OpenAI deployment name",
                fix_key="api_key_missing_azure",
            )

        masked = f"...{key[-3:]}" if len(key) > 10 else "(set)"
        source = get_credential_source("azure")
        source_label = f" ({_store_label})" if source == "keychain" else ""

        from bristlenose.llm.client import request_params

        valid, err = _validate_azure_key(
            endpoint, key, deployment, settings.azure_api_version,
            params=request_params(
                "azure", deployment, settings.llm_max_tokens, settings.llm_temperature
            ),
        )
        if valid is False:
            return CheckResult(
                status=CheckStatus.FAIL,
                label="API key",
                detail=f"Azure OpenAI rejected ({err})",
                # A refused request, or a 404 that is not DeploymentNotFound, is no
                # credential fault: the provider's words in the detail are the fix, and
                # "check your key" would mislead.
                fix_key="" if err.startswith((_AZURE_REFUSED, _AZURE_NOT_FOUND)) else "api_key_invalid_azure",
            )
        if valid is None:
            return CheckResult(
                status=CheckStatus.OK,
                label="API key",
                detail=f"Azure OpenAI ({masked}){source_label} (could not validate: {err})",
            )
        return CheckResult(
            status=CheckStatus.OK,
            label="API key",
            detail=f"Azure OpenAI ({masked}){source_label}",
        )

    if provider == "google":
        key = settings.google_api_key
        if not key:
            return CheckResult(
                status=CheckStatus.FAIL,
                label="API key",
                detail="No Gemini API key",
                fix_key="api_key_missing_google",
            )
        masked = f"AIza...{key[-3:]}" if len(key) > 10 else "(set)"
        source = get_credential_source("google")
        source_label = f" ({_store_label})" if source == "keychain" else ""
        valid, err = _validate_google_key(key)
        if valid is False:
            return CheckResult(
                status=CheckStatus.FAIL,
                label="API key",
                detail=f"Gemini key rejected ({err})",
                fix_key="api_key_invalid_google",
            )
        if valid is None:
            return CheckResult(
                status=CheckStatus.OK,
                label="API key",
                detail=f"Gemini ({masked}){source_label} (could not validate: {err})",
            )
        return CheckResult(
            status=CheckStatus.OK,
            label="API key",
            detail=f"Gemini ({masked}){source_label}",
        )

    if provider == "local":
        # Local provider doesn't need an API key, but needs Ollama running
        return check_local_provider(settings)

    if provider == "anyllm":
        return check_anyllm_key(settings)

    return CheckResult(
        status=CheckStatus.FAIL,
        label="API key",
        detail=f"Unknown LLM provider: {provider}",
        fix_key="api_key_missing_anthropic",
    )


def check_anyllm_key(settings: BristlenoseSettings) -> CheckResult:
    """The API key row for a provider reached through any-llm.

    Offline: ``anyllm.readiness`` checks the model, the add-on and that a key is
    there. Whether the provider accepts it is the run's preflight's question,
    which sends the run's own request (docs/design-any-llm.md §5.3a).
    """
    from bristlenose.llm import anyllm

    ready = anyllm.readiness(settings)
    if not ready.ready:
        lines = anyllm.explain(ready)
        return CheckResult(
            status=CheckStatus.FAIL,
            label="API key",
            detail=lines[0] if lines else f"any-llm: {ready.status}",
            fix_key="anyllm_not_ready",
        )
    key = anyllm.active_key(settings)
    masked = f"…{key[-3:]}" if len(key) >= 3 else "set"
    return CheckResult(
        status=CheckStatus.OK,
        label="API key",
        detail=f"{anyllm.display_name(ready.inner)} ({masked}) ({ready.key_source or 'environment'})",
    )


def _anyllm_present() -> bool:
    from bristlenose.llm import anyllm

    return anyllm.install_state() is None


def check_anyllm() -> CheckResult:
    """The any-llm row: installed or not, its version, and what it can reach.

    Credit as much as check: it names the library every run through it uses.
    """
    from bristlenose.llm import anyllm

    state = anyllm.install_state()
    if state == "not-installed":
        return CheckResult(
            status=CheckStatus.SKIP,
            label="any-llm",
            detail=f"optional, not installed: {anyllm.install_hint()}",
        )
    if state is not None:
        return CheckResult(
            status=CheckStatus.FAIL, label="any-llm",
            detail=f"installed but won't load: {state}",
        )
    import importlib.util

    reachable = ["openrouter", "deepseek"]  # ride on the openai SDK we ship
    if importlib.util.find_spec("mistralai") is not None:
        reachable.insert(0, "mistral")
    version = anyllm.installed_version()
    detail = f"{version} · " + ", ".join(anyllm.display_name(p) for p in reachable)
    drift = _anyllm_environment_drift(version)
    if drift:
        return CheckResult(
            status=CheckStatus.WARN, label="any-llm", detail=f"{detail} · {drift}",
        )
    return CheckResult(status=CheckStatus.OK, label="any-llm", detail=detail)


def _anyllm_environment_drift(version: str | None) -> str:
    """What a shared environment did to either side, or ``""`` (review finding 14).

    any-llm moves about three releases a week (and 1.27.1 to 1.43.0 capped ``anthropic<1``), so a
    later ``pip install`` in the same environment can quietly swap either library for one
    this code was not written against. Said here, in the row that names the version.
    """
    from importlib.metadata import PackageNotFoundError
    from importlib.metadata import version as installed

    from bristlenose.llm import anyllm

    notes: list[str] = []
    if version and version != anyllm.SUPPORTED_VERSION:
        notes.append(
            f"written for {anyllm.SUPPORTED_VERSION}; reinstall with "
            f"{anyllm.install_hint()}"
        )
    try:
        major = int(installed("anthropic").split(".")[0])
    except (PackageNotFoundError, ValueError, AttributeError):
        major = None  # absent, or a damaged install whose version cannot be read
    if major is not None and major < 1:
        notes.append("the Claude library (anthropic) is older than 1.0, which Bristlenose needs")
    return "; ".join(notes)


def check_local_provider(settings: BristlenoseSettings) -> CheckResult:
    """Check whether Ollama is running and has a suitable model."""
    from bristlenose.ollama import validate_local_endpoint

    url = settings.local_url
    model = settings.local_model

    valid, err = validate_local_endpoint(url, model)

    if valid is True:
        return CheckResult(
            status=CheckStatus.OK,
            label="LLM provider",
            detail=f"Local ({model} via Ollama)",
        )
    if valid is False:
        return CheckResult(
            status=CheckStatus.FAIL,
            label="LLM provider",
            detail=err,
            fix_key="ollama_model_missing",
        )
    # valid is None — couldn't connect
    # Determine appropriate fix based on error message
    if "not installed" in err:
        fix_key = "ollama_not_installed"
    else:
        fix_key = "ollama_not_running"
    return CheckResult(
        status=CheckStatus.FAIL,
        label="LLM provider",
        detail=err,
        fix_key=fix_key,
    )


def check_network(settings: BristlenoseSettings) -> CheckResult:
    """Quick HTTPS connectivity check to the API endpoint."""
    import urllib.error
    import urllib.request

    provider = settings.llm_provider

    # Local provider doesn't need network connectivity to cloud APIs
    if provider == "local":
        return CheckResult(
            status=CheckStatus.SKIP,
            label="Network",
            detail="local provider (no cloud API needed)",
        )
    # any-llm's providers don't all name a host to probe (Mistral's class has
    # none in 1.27); the run's preflight sends a real request instead.
    if provider == "anyllm":
        return CheckResult(
            status=CheckStatus.SKIP,
            label="Network",
            detail="checked by the run's preflight",
        )

    if provider == "anthropic":
        url = "https://api.anthropic.com"
        host = "api.anthropic.com"
    elif provider == "openai":
        url = "https://api.openai.com"
        host = "api.openai.com"
    elif provider == "azure":
        endpoint = settings.azure_endpoint
        if not endpoint:
            return CheckResult(
                status=CheckStatus.SKIP,
                label="Network",
                detail="azure endpoint not configured",
            )
        # urllib.request.Request raises on a URL with no scheme, outside the
        # try below — every run's preflight died with a traceback.
        if not endpoint.lower().startswith(("https://", "http://")):
            return CheckResult(
                status=CheckStatus.FAIL,
                label="Network",
                detail=f"Azure endpoint must start with https:// ({endpoint})",
                fix_key="api_key_invalid_azure",
            )
        url = endpoint.rstrip("/")
        host = url.replace("https://", "").replace("http://", "").split("/")[0]
    elif provider == "google":
        url = "https://generativelanguage.googleapis.com"
        host = "generativelanguage.googleapis.com"
    else:
        url = "https://api.anthropic.com"
        host = "api.anthropic.com"

    import time

    req = urllib.request.Request(url, method="HEAD")
    # Two attempts: a first-ever TLS handshake can outlast the timeout on a
    # cold machine (measured on a fresh Windows 11 VM under x64 emulation,
    # 5 Oct 2026: "Can't reach" then "reachable (167ms)" on the rerun).
    for _attempt in range(2):
        start = time.monotonic()
        try:
            with urllib.request.urlopen(req, timeout=5, context=https_context()):
                pass
        except urllib.error.HTTPError:
            pass  # Any HTTP response (even 404) means the host is reachable.
        except Exception:  # URLError, a timeout, TLS: try once more
            continue
        elapsed_ms = int((time.monotonic() - start) * 1000)
        return CheckResult(
            status=CheckStatus.OK,
            label="Network",
            detail=f"{host} reachable ({elapsed_ms}ms)",
        )
    return CheckResult(
        status=CheckStatus.FAIL,
        label="Network",
        detail=f"Can't reach {host}",
        fix_key="network_unreachable",
    )


def check_pii(settings: BristlenoseSettings) -> CheckResult:
    """Check PII redaction dependencies are installed and working.

    Catches ``Exception`` (not just ``ImportError``) because spacy's
    pydantic v1 dependency raises ``ConfigError`` on Python 3.14+.
    """
    if not settings.pii_enabled:
        return CheckResult(
            status=CheckStatus.SKIP,
            label="PII redaction",
            detail="off (use --redact-pii to enable)",
        )

    # Check presidio
    try:
        import presidio_analyzer  # noqa: F401
    except Exception:
        return CheckResult(
            status=CheckStatus.FAIL,
            label="PII redaction",
            detail="presidio-analyzer not installed",
            fix_key="presidio_missing",
        )

    presidio_version = ""
    try:
        import importlib.metadata

        presidio_version = importlib.metadata.version("presidio-analyzer")
    except Exception:
        pass

    # Check spaCy model
    try:
        import spacy

        from bristlenose.stages.s07_pii_removal import (
            PII_MODEL_DIR_ENV,
            SPACY_MODEL,
            resolve_spacy_model,
        )

        model = resolve_spacy_model()
        # A path is either the operator's override or our own user-cache fetch;
        # they fail for different reasons and are fixed differently.
        import os

        from_override = bool(os.environ.get(PII_MODEL_DIR_ENV, "").strip())
    except ValueError as exc:
        # The override names something that is not a loadable model directory.
        # Caught BEFORE the bare `except Exception` below, which used to
        # swallow this and report "spaCy not compatible (Python 3.14+)" — a
        # wrong diagnosis in the one tool whose whole job is diagnosis, and the
        # message a .dmg or TestFlight user would get, since the path route is
        # the ONLY route on those machines. The resolver's own text names the
        # variable, the path, and the two files it wants.
        return CheckResult(
            status=CheckStatus.FAIL,
            label="PII redaction",
            detail=str(exc).split(". ")[0],
            fix_key="pii_model_dir_invalid",
        )

    try:
        nlp = spacy.load(model)
    except ImportError:
        return CheckResult(
            status=CheckStatus.FAIL,
            label="PII redaction",
            detail="spaCy not installed",
            fix_key="spacy_model_missing",
        )
    except OSError:
        # Distinguish the two deliveries. A path-delivered model that passed the
        # liveness check (meta.json + config.cfg both present) and *still* fails
        # to load is a corrupt or truncated pack — an interrupted download, most
        # likely. Saying "en_core_web_lg not found" there is technically true and
        # useless: the user set a path, and the fix is to re-fetch that pack, not
        # to install a package.
        if model != SPACY_MODEL and from_override:
            return CheckResult(
                status=CheckStatus.FAIL,
                label="PII redaction",
                detail=f"model at {model} is present but unreadable — re-fetch it",
                fix_key="pii_model_dir_invalid",
            )
        if model != SPACY_MODEL:
            return CheckResult(
                status=CheckStatus.FAIL,
                label="PII redaction",
                detail=f"downloaded model at {model} is unreadable — delete it to fetch again",
                fix_key="spacy_model_missing",
            )
        from bristlenose.utils.package_install import _is_frozen_sidecar

        if not _is_frozen_sidecar() and not settings.no_fetch:
            # Not a failure: stage 7 fetches it on the first --redact-pii run —
            # `spacy download` on pip and Homebrew, the user cache on the snap
            # and the RPM. A FAIL here refused that run at preflight, so the
            # fetch it describes was unreachable through `run`. The frozen
            # sidecar and the Windows installer cannot fetch, and --no-fetch
            # forbids it; those still fail here, before transcription, rather
            # than in stage 7 after it.
            return CheckResult(
                status=CheckStatus.WARN,
                label="PII redaction",
                detail=f"{SPACY_MODEL} not downloaded yet (~400 MB on the first "
                "--redact-pii run)",
            )
        return CheckResult(
            status=CheckStatus.FAIL,
            label="PII redaction",
            detail=f"spaCy model {SPACY_MODEL} not found",
            fix_key="spacy_model_missing",
        )
    except Exception as exc:
        # This arm used to assert "spaCy not compatible (Python 3.14+)" for
        # *any* failure — a specific cause it had never checked. A corrupt or
        # truncated pack raises `ValueError [E054]`, so a user on 3.12 with a
        # half-downloaded model was told to worry about their Python version.
        # Claim the incompatibility only when actually running that Python.
        import re
        import sys as _sys

        if _sys.version_info >= (3, 14):
            detail = "spaCy not compatible (Python 3.14+)"
            fix = "spacy_model_missing"
        else:
            # The E-code, not `str(exc)`: it is the searchable part, and spaCy
            # interpolates looked-up content into some messages (E064/E085) —
            # the same reason stage 7's Cause is built from structured fields.
            code = re.search(r"\[E\d+\]", str(exc))
            marker = code.group(0) if code else type(exc).__name__
            if model != SPACY_MODEL:
                detail = f"model at {model} could not be loaded ({marker})"
                fix = "pii_model_dir_invalid" if from_override else "spacy_model_missing"
            else:
                detail = f"spaCy could not load {SPACY_MODEL} ({marker})"
                fix = "spacy_model_missing"
        return CheckResult(
            status=CheckStatus.FAIL,
            label="PII redaction",
            detail=detail,
            fix_key=fix,
        )

    # Reuse the model loaded above — this used to `spacy.load()` a second time,
    # which on the lg model is 425 MB read twice for a version string.
    spacy_model_version = ""
    try:
        spacy_model_version = nlp.meta.get("version", "")
    except Exception:
        pass

    parts = []
    if presidio_version:
        parts.append(f"presidio {presidio_version}")
    else:
        parts.append("presidio")
    if spacy_model_version:
        parts.append(f"spaCy {SPACY_MODEL} {spacy_model_version}")
    else:
        parts.append(f"spaCy {SPACY_MODEL}")

    return CheckResult(
        status=CheckStatus.OK,
        label="PII redaction",
        detail=", ".join(parts),
    )


def check_disk_space(settings: BristlenoseSettings) -> CheckResult:
    """Check available disk space in the output directory."""
    output_path = settings.output_dir
    # Use parent if output dir doesn't exist yet
    check_path = output_path if output_path.exists() else output_path.parent
    if not check_path.exists():
        check_path = output_path.parent
        while not check_path.exists() and check_path != check_path.parent:
            check_path = check_path.parent

    try:
        usage = shutil.disk_usage(check_path)
        free_gb = usage.free / (1024**3)

        if free_gb < 2.0:
            free_mb = int(usage.free / (1024**2))
            return CheckResult(
                status=CheckStatus.WARN,
                label="Disk space",
                detail=f"{free_mb} MB free",
                fix_key="low_disk_space",
            )
        return CheckResult(
            status=CheckStatus.OK,
            label="Disk space",
            detail=f"{free_gb:.0f} GB free",
        )
    except OSError:
        return CheckResult(
            status=CheckStatus.OK,
            label="Disk space",
            detail="(could not check)",
        )


_SERVE_DEP_PACKAGES = (
    "fastapi",
    "uvicorn",
    "sqlalchemy",
    "sqladmin",
    "alembic",
    "openpyxl",
)


def check_serve_deps() -> CheckResult:
    """Check whether the serve-mode packages are installed.

    `bristlenose serve` (and any embedded WKWebView in the desktop app) needs
    FastAPI/Uvicorn/SQLAlchemy/SQLAdmin/Alembic/openpyxl. These were the
    `serve` extra until 5 Oct 2026 and are core dependencies now, so a gap
    means a damaged install — or an older one made without the extra. Some
    packaging channels (e.g. the brew formula's pip step pre-A1) silently
    skipped extras, leaving doctor reporting "All clear" while serve was
    broken. Failing hard here surfaces the gap before the user hits a
    confusing serve-time crash.
    """
    import importlib.util

    missing = [
        name for name in _SERVE_DEP_PACKAGES if importlib.util.find_spec(name) is None
    ]
    if missing:
        return CheckResult(
            status=CheckStatus.FAIL,
            label="Serve mode",
            detail=f"missing: {', '.join(missing)}",
            fix_key="serve_deps_missing",
        )
    return CheckResult(
        status=CheckStatus.OK,
        label="Serve mode",
        detail=f"{len(_SERVE_DEP_PACKAGES)} deps installed",
    )


def check_auth_token_env() -> CheckResult:
    """Warn when _BRISTLENOSE_AUTH_TOKEN is set in the shell env.

    The serve-mode auth token can be pinned by the environment (see
    bristlenose/server/app.py). That path exists for CI test fixtures and
    uvicorn --reload continuity, but it also means an env var inherited from
    a dotfile or a previous terminal session silently makes `bristlenose serve`
    use a known/pinned token instead of a fresh random one. This check surfaces
    that so users aren't confused.
    """
    import os

    if os.environ.get("_BRISTLENOSE_AUTH_TOKEN"):
        return CheckResult(
            status=CheckStatus.WARN,
            label="Auth token",
            detail=(
                "_BRISTLENOSE_AUTH_TOKEN set in shell env — "
                "serve will use pinned token, not random"
            ),
            fix_key="auth_token_env_set",
        )
    return CheckResult(
        status=CheckStatus.OK,
        label="Auth token",
        detail="random (generated at serve startup)",
    )


# Homebrew tap identifiers. The formula is the tap plus the formula name; both
# are valid trust grants (`brew trust --formula …` / `brew trust <tap>`).
_BREW_TAP = "cassiocassio/bristlenose"
_BREW_FORMULA = f"{_BREW_TAP}/bristlenose"


def _is_brew_formula_install() -> bool:
    """True only when running from the Homebrew formula's keg.

    Deliberately stricter than ``doctor_fixes.detect_install_method()``, which
    returns "brew" whenever ``sys.executable`` sits under a Homebrew prefix.
    That's right for phrasing a fix message, but too loose to gate this check:
    ``pip install bristlenose`` into a Homebrew *Python* also matches, and
    telling that user to `brew trust` a formula they never installed is a
    false positive. The formula builds its venv at
    ``<prefix>/Cellar/bristlenose/<version>/libexec``, so require the keg path.
    """
    parts = Path(sys.prefix).parts
    return "Cellar" in parts and "bristlenose" in parts


def check_brew_tap_trust() -> CheckResult:
    """Warn when the Homebrew formula is installed but the tap isn't trusted.

    Homebrew 6.0 requires non-official taps to be explicitly trusted before
    their Ruby is evaluated, and the gate is ARGV-based: a tap is allowed only
    when its name appears in the command the user typed. So
    `brew install cassiocassio/bristlenose/bristlenose` still works, but a bare
    `brew upgrade` never names us, skips the formula, and prints a warning
    rather than an error. The practical result is an install that goes stale
    indefinitely with no failure the user would notice — which is exactly the
    kind of thing doctor exists to surface.

    Trust state is read via `brew trust --json=v1` rather than by parsing
    ``trust.json`` directly: the store path varies (``$XDG_CONFIG_HOME`` vs
    ``~/.homebrew``) and its on-disk keys ("trustedformulae") differ from the
    normalised JSON output ("formulae"). Shelling out also keeps us honest
    about the ARGV rule — our own argv here never names the formula, so an
    implicitly-allowed invocation can't produce a false OK.

    See docs/design-homebrew-packaging.md for the full failure mode.
    """
    if not _is_brew_formula_install():
        return CheckResult(
            status=CheckStatus.SKIP,
            label="Homebrew",
            detail="not a Homebrew formula install",
        )

    brew = shutil.which("brew")
    if brew is None:
        return CheckResult(
            status=CheckStatus.SKIP,
            label="Homebrew",
            detail="brew not on PATH",
        )

    try:
        proc = subprocess.run(
            [brew, "trust", "--json=v1"],
            capture_output=True,
            text=True, encoding="utf-8", errors="replace",
            timeout=15,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        logger.debug("brew trust probe failed: %s", exc)
        return CheckResult(
            status=CheckStatus.SKIP,
            label="Homebrew",
            detail="could not read trust state",
        )

    if proc.returncode != 0:
        # Homebrew < 6.0 has no `brew trust` subcommand, so tap trust doesn't
        # apply and there is nothing to warn about.
        logger.debug("brew trust exited %s: %s", proc.returncode, proc.stderr.strip())
        return CheckResult(
            status=CheckStatus.SKIP,
            label="Homebrew",
            detail="tap trust not supported (Homebrew < 6.0)",
        )

    try:
        store = json.loads(proc.stdout)
    except ValueError as exc:
        logger.debug("brew trust returned unparseable JSON: %s", exc)
        return CheckResult(
            status=CheckStatus.SKIP,
            label="Homebrew",
            detail="could not read trust state",
        )

    formulae = store.get("formulae") or []
    taps = store.get("taps") or []
    if _BREW_FORMULA in formulae or _BREW_TAP in taps:
        return CheckResult(
            status=CheckStatus.OK,
            label="Homebrew",
            detail="tap trusted — brew upgrade will keep Bristlenose current",
        )

    return CheckResult(
        status=CheckStatus.WARN,
        label="Homebrew",
        detail="tap not trusted — brew upgrade silently skips Bristlenose",
        fix_key="brew_tap_untrusted",
    )


# ---------------------------------------------------------------------------
# Aggregators
# ---------------------------------------------------------------------------

# Which checks each command needs
_COMMAND_CHECKS: dict[str, list[str]] = {
    "run": [
        "ffmpeg", "ffprobe", "backend", "whisper_model", "api_key", "network", "pii",
        "disk_space", "serve_deps",
    ],
    "run_skip_tx": ["api_key", "network", "pii", "disk_space", "serve_deps"],
    "transcribe-only": ["ffmpeg", "ffprobe", "backend", "whisper_model", "disk_space"],
    # NOT "pii": check_pii probes presidio + a loadable spaCy model, and
    # `analyze` starts at stage 8 and touches neither. Adding it (12 Sep 2026)
    # newly refused a legitimate `analyze <out>/transcripts-cooked` on any
    # machine without the 400 MB model — redact on one Mac, analyse on
    # another. The refusal preflight *should* surface is a directory
    # predicate, not a dependency probe, and it lives in run_analysis_only.
    "analyze": ["api_key", "network", "disk_space", "serve_deps"],
    "serve": ["serve_deps"],
    "render": [],  # no pre-flight needed
}


# ---------------------------------------------------------------------------
# Bundle integrity checks (P2 from c3-bundle-completeness plan)
#
# These check that runtime data files the bundle depends on are actually
# present at the paths the code will look for them. Runs equivalently against
# the source tree (pip install -e .) and against a PyInstaller bundle
# (bristlenose.__file__ resolves correctly in both).
#
# Purpose: catch the BUG-3/4/5 class (data file in source, missing from
# bundle) at build time via `bristlenose doctor --self-test`. Run as step 7a
# of desktop/scripts/build-all.sh — after build-sidecar.sh, before archive.
# ---------------------------------------------------------------------------


def _package_root() -> Path:

    import bristlenose
    return Path(bristlenose.__file__).parent


def _check_data_dir(
    label: str,
    rel_path: str,
    *,
    min_size: int = 1,
    required_names: list[str] | None = None,
) -> CheckResult:
    """Generic runtime-data-dir check.

    - rel_path is relative to the bristlenose/ package root.
    - min_size is the smallest acceptable non-empty file size.
    - required_names, if given, is a list of basenames that must exist.
    """
    dir_path = _package_root() / rel_path
    if not dir_path.is_dir():
        return CheckResult(
            status=CheckStatus.FAIL,
            label=label,
            detail=f"missing directory: {dir_path}",
            fix_key="bundle_dir_missing",
        )

    files = [p for p in dir_path.iterdir() if p.is_file() and not p.name.startswith(".")]
    if not files:
        return CheckResult(
            status=CheckStatus.FAIL,
            label=label,
            detail=f"directory exists but is empty: {dir_path}",
            fix_key="bundle_dir_empty",
        )

    too_small = [p for p in files if p.stat().st_size < min_size]
    if too_small:
        names = ", ".join(sorted(p.name for p in too_small[:3]))
        return CheckResult(
            status=CheckStatus.FAIL,
            label=label,
            detail=f"files below min_size={min_size}: {names}",
            fix_key="bundle_file_truncated",
        )

    if required_names:
        present = {p.name for p in files}
        missing = [n for n in required_names if n not in present]
        if missing:
            return CheckResult(
                status=CheckStatus.FAIL,
                label=label,
                detail=f"missing required files: {', '.join(missing)}",
                fix_key="bundle_file_missing",
            )

    return CheckResult(
        status=CheckStatus.OK,
        label=label,
        detail=f"{count_noun(len(files), 'file')} in {rel_path}",
    )


def check_bundle_react_spa() -> CheckResult:
    """React SPA — the single most important bundled asset."""

    index = _package_root() / "server" / "static" / "index.html"
    if not index.is_file():
        return CheckResult(
            status=CheckStatus.FAIL,
            label="Bundle: React SPA",
            detail=f"index.html missing at {index} (BUG-3 class)",
            fix_key="bundle_react_missing",
        )
    size = index.stat().st_size
    if size < 512:
        return CheckResult(
            status=CheckStatus.FAIL,
            label="Bundle: React SPA",
            detail=(
                f"index.html suspiciously small ({count_noun(size, 'byte')})"
                f" — Vite build may have failed"
            ),
            fix_key="bundle_react_truncated",
        )
    assets = _package_root() / "server" / "static" / "assets"
    if not assets.is_dir() or not any(assets.iterdir()):
        return CheckResult(
            status=CheckStatus.FAIL,
            label="Bundle: React SPA",
            detail=f"assets/ missing or empty at {assets}",
            fix_key="bundle_react_assets_missing",
        )
    return CheckResult(
        status=CheckStatus.OK,
        label="Bundle: React SPA",
        detail=f"index.html ({count_noun(size, 'byte')}) + assets/",
    )


def check_bundle_codebooks() -> CheckResult:
    """Codebook YAML frameworks (garrett, morville, norman, plato, uxr, etc.)."""
    return _check_data_dir(
        "Bundle: codebooks",
        "server/codebook",
        min_size=100,
        required_names=["garrett.yaml", "norman.yaml", "plato.yaml"],
    )


def check_bundle_prompts() -> CheckResult:
    """LLM prompt templates (autocode, quote-extraction, thematic-grouping, etc.)."""
    return _check_data_dir(
        "Bundle: LLM prompts",
        "llm/prompts",
        min_size=500,
        required_names=[
            "autocode.md",
            "quote-extraction.md",
            "thematic-grouping.md",
            "topic-segmentation.md",
        ],
    )


def check_bundle_locales() -> CheckResult:
    """i18n locale files — full locales carry common.json, forks carry overrides.

    Two assertions, because the tree holds two kinds of locale. A **full**
    locale ships every namespace, so a missing ``common.json`` means the tree
    arrived and its files did not. A **thin override fork**
    (``FALLBACK_ONLY_LOCALES``) ships only what it overrides and inherits the
    rest, so an absent namespace there is the design; it still has to have
    shipped *something*.

    The partial-drop class is ``33c9f6ae``'s stated purpose for this check
    ("spec entry present, but PyInstaller silently dropped files") and is worth
    keeping — but note the incidents behind it, BUG-3/4/5, were **whole
    directory** losses, and that commit's negative test removed a bundled
    *prompt*, proving the prompts check rather than this loop. So nobody can
    name a partial drop this loop has caught. Don't defend it on evidence that
    does not exist; defend it on the strip/SIGBUS precedent, where a file
    arrived at exactly the right size with zeros inside.

    Requiring ``common.json`` of all 22 codes was the older form, and it failed
    on 22 Sep 2026 against a correct tree. ``zh-Hant-HK`` was enrolled in the
    full-locale set on 30 Jun (``c5df6193``) — three days before the thin-fork
    classification existed at all (``b6ae8951``, which swept the tests, the
    guide and ``check-locales.py``, but not this file). Its ``common.json``
    held three ``help`` overrides; the help modal was retired eleven days later,
    so from 10 Jul this check asserted nothing real about that locale and passed
    anyway, for ten weeks, until the dead overrides were finally deleted.

    The docstring above used to say "(7 languages)". It was right at birth
    ("6 languages"), maintained once for Czech (``51027028``), then abandoned
    while the set grew to 22 — which is worse than never maintained, because a
    number somebody updated once reads as a number somebody keeps.
    """

    locales_root = _package_root() / "locales"
    if not locales_root.is_dir():
        return CheckResult(
            status=CheckStatus.FAIL,
            label="Bundle: locales",
            detail=f"missing: {locales_root}",
            fix_key="bundle_dir_missing",
        )
    expected = {"en", "es", "ca", "fr", "de", "ja", "ko", "cs", "it", "pl", "ru", "uk", "da", "sv", "nb", "tr", "nl", "fi", "pt-BR", "pt-PT", "zh-Hant", "zh-Hant-HK"}
    present = {p.name for p in locales_root.iterdir() if p.is_dir()}
    missing = expected - present
    if missing:
        return CheckResult(
            status=CheckStatus.FAIL,
            label="Bundle: locales",
            detail=f"missing language dirs: {', '.join(sorted(missing))}",
            fix_key="bundle_locales_missing",
        )
    # A full locale ships every namespace, so common.json missing or truncated
    # means the tree arrived and its files did not.
    full_locales = expected - FALLBACK_ONLY_LOCALES
    for lang in sorted(full_locales):
        common = locales_root / lang / "common.json"
        if not common.is_file() or common.stat().st_size < 100:
            return CheckResult(
                status=CheckStatus.FAIL,
                label="Bundle: locales",
                detail=f"{lang}/common.json missing or truncated",
                fix_key="bundle_locales_missing",
            )
    # A fork names no required namespace — that is the whole point of it — but
    # an empty directory is still a drop. No size floor here: a legitimate fork
    # can be a single short override (a minimal one is 38 bytes, against the
    # 100-byte floor above), so a floor would fail a correct tree for the second
    # time in this function's life.
    for lang in sorted(expected & FALLBACK_ONLY_LOCALES):
        if not any(p.stat().st_size for p in (locales_root / lang).glob("*.json")):
            return CheckResult(
                status=CheckStatus.FAIL,
                label="Bundle: locales",
                detail=f"{lang}/ shipped no override files",
                fix_key="bundle_locales_missing",
            )
    return CheckResult(
        status=CheckStatus.OK,
        label="Bundle: locales",
        detail=(
            f"{len(present)} languages, {len(full_locales)} with common.json, "
            f"{len(expected & FALLBACK_ONLY_LOCALES)} override fork"
        ),
    )


def check_bundle_theme() -> CheckResult:
    """Theme CSS + JS (atoms, molecules, organisms, templates)."""

    theme = _package_root() / "theme"
    if not theme.is_dir():
        return CheckResult(
            status=CheckStatus.FAIL,
            label="Bundle: theme",
            detail=f"missing: {theme}",
            fix_key="bundle_dir_missing",
        )
    expected_subdirs = {"atoms", "molecules", "organisms", "templates"}
    present = {p.name for p in theme.iterdir() if p.is_dir()}
    missing = expected_subdirs - present
    if missing:
        return CheckResult(
            status=CheckStatus.FAIL,
            label="Bundle: theme",
            detail=f"missing subdirs: {', '.join(sorted(missing))}",
            fix_key="bundle_theme_missing",
        )
    return CheckResult(
        status=CheckStatus.OK,
        label="Bundle: theme",
        detail=f"{len(present)} subdirs",
    )


def check_bundle_alembic() -> CheckResult:
    """Alembic migrations (server DB init)."""

    versions = _package_root() / "server" / "alembic" / "versions"
    if not versions.is_dir():
        return CheckResult(
            status=CheckStatus.FAIL,
            label="Bundle: Alembic",
            detail=f"versions dir missing: {versions}",
            fix_key="bundle_dir_missing",
        )
    version_files = list(versions.glob("*.py"))
    # __init__.py not required but often present; migrations end in .py
    non_init = [p for p in version_files if p.name != "__init__.py"]
    if not non_init:
        return CheckResult(
            status=CheckStatus.FAIL,
            label="Bundle: Alembic",
            detail="no migration files found (.py)",
            fix_key="bundle_alembic_missing",
        )
    return CheckResult(
        status=CheckStatus.OK,
        label="Bundle: Alembic",
        detail=f"{len(non_init)} migration(s)",
    )


def check_bundle_admin_panel() -> CheckResult:
    """SQLAdmin's Jinja2 templates + static assets (third-party package data).

    SQLAdmin's ``Admin(...)`` constructor builds ``PackageLoader("sqladmin",
    "templates")`` (and a nested ``templates/sqladmin`` loader) at
    construction time. PyInstaller's modulegraph only walks ``import``
    statements, so a bare ``sqladmin`` hiddenimport bundles the *module code*
    into the PYZ but leaves its ``templates/`` and ``statics/`` data dirs
    behind — and then ``PackageLoader`` dies with ``ValueError: PackageLoader
    could not find a 'templates' directory in the 'sqladmin' package`` the
    instant ``/admin`` is mounted (``serve --dev`` or ``_BRISTLENOSE_ADMIN_PANEL
    =1`` on a desktop beta). The spec now fixes this via ``collect_all(
    "sqladmin")``; this check is the build-time gate that keeps it fixed by
    reproducing the exact failing operation. Unit tests can't catch the class
    (they run against ``pip install -e .`` where the data lives at its real
    path) — only a check that runs *inside the bundle* (build-all.sh step 2a).
    """
    try:
        import sqladmin  # noqa: F401  (import must succeed = module bundled)
        from jinja2 import PackageLoader
    except ImportError as exc:
        return CheckResult(
            status=CheckStatus.FAIL,
            label="Bundle: admin panel",
            detail=f"sqladmin/jinja2 not importable: {exc}",
            fix_key="bundle_dir_missing",
        )

    # The exact loaders SQLAdmin's init_templating_engine() constructs. Each
    # raises ValueError if its data dir isn't present in the bundle.
    for pkg, path in (("sqladmin", "templates"), ("sqladmin", "templates/sqladmin")):
        try:
            PackageLoader(pkg, path)
        except ValueError as exc:
            return CheckResult(
                status=CheckStatus.FAIL,
                label="Bundle: admin panel",
                detail=(
                    f"PackageLoader({pkg!r}, {path!r}) failed — sqladmin data "
                    f"dirs not bundled (add collect_all('sqladmin') to the spec): {exc}"
                ),
                fix_key="bundle_dir_missing",
            )

    statics = Path(sqladmin.__file__).parent / "statics"
    if not statics.is_dir():
        return CheckResult(
            status=CheckStatus.FAIL,
            label="Bundle: admin panel",
            detail=f"sqladmin statics/ missing at {statics}",
            fix_key="bundle_dir_missing",
        )

    return CheckResult(
        status=CheckStatus.OK,
        label="Bundle: admin panel",
        detail="sqladmin templates + statics present",
    )


def check_bundle_budoux() -> CheckResult:
    """BudouX's phrase models (third-party package data) and the board's break rules.

    Another instance of the ``collect_all`` rule: BudouX opens its models and
    ``skip_nodes.json`` package-relative, so a bundle missing them imports
    cleanly and fails the first Japanese or Chinese board
    (``board_layout._phrase_parser``). The break rules (``data/break_rules.json``)
    load when ``board_layout`` is imported, which the serve does at start.
    """
    try:
        from bristlenose import board_layout

        for model in ("ja", "zh-hans", "zh-hant"):
            board_layout._phrase_parser(model).parse("テスト")
        langs = len(board_layout.BREAK_RULES)
    except Exception as exc:
        return CheckResult(
            status=CheckStatus.FAIL,
            label="Bundle: board break rules",
            detail=(
                "BudouX models or data/break_rules.json missing "
                f"(keep collect_all('budoux') in the spec): {exc}"
            ),
            fix_key="bundle_dir_missing",
        )
    return CheckResult(
        status=CheckStatus.OK,
        label="Bundle: board break rules",
        detail=f"BudouX ja / zh-hans / zh-hant parse; break rules for {langs} languages",
    )


def check_bundle_presidio() -> CheckResult:
    """Presidio builds its recogniser registry from its own YAML (third-party package data).

    PII redaction failed in every Mac app build until 1 Dec 2026 with
    ``FileNotFoundError``: Presidio opens ``conf/default_recognizers.yaml`` as
    ``Path(__file__).parent / "../conf"`` from ``recognizer_registry/``, and the
    frozen bundle had neither the YAML nor that directory on disk (the code
    lives in the PYZ). This builds the same registry ``AnalyzerEngine`` builds,
    without the spaCy weights, which are not bundled (they arrive after install).

    presidio is a core dependency, so its absence outside the app bundle means a
    hand-pruned environment; that is reported, not failed. In the bundle it fails.
    """
    import importlib.util
    import sys

    label = "Bundle: PII recognisers"
    if importlib.util.find_spec("presidio_analyzer") is None:
        if getattr(sys, "frozen", False):
            return CheckResult(
                status=CheckStatus.FAIL, label=label,
                detail="presidio_analyzer missing from the bundle (keep it in the spec)",
                fix_key="bundle_dir_missing",
            )
        return CheckResult(status=CheckStatus.OK, label=label,
                           detail="presidio_analyzer not installed (a core dependency; reinstall bristlenose)")
    try:
        from presidio_analyzer.recognizer_registry import RecognizerRegistryProvider

        registry = RecognizerRegistryProvider().create_recognizer_registry()
        count = len(list(registry.recognizers))
    except Exception as exc:  # FileNotFoundError when conf/ is not on disk
        return CheckResult(
            status=CheckStatus.FAIL, label=label,
            detail=(
                "Presidio's recogniser config will not load (keep presidio_analyzer's "
                f"conf/ and its package directories on disk in the spec): {exc}"
            ),
            fix_key="bundle_dir_missing",
        )
    if count == 0:
        return CheckResult(status=CheckStatus.FAIL, label=label,
                           detail="Presidio built an empty recogniser registry",
                           fix_key="bundle_dir_missing")
    return CheckResult(status=CheckStatus.OK, label=label,
                       detail=f"Presidio registry builds from its YAML ({count} recognisers)")


def check_bundle_mcp() -> CheckResult:
    """MCP server + its lazily-loaded schema data (third-party package data).

    Fifth instance of the ``collect_all`` rule (mlx, mlx_whisper, sqladmin,
    jsonschema_specifications): ``jsonschema_specifications`` ships its JSON
    metaschemas as package data loaded lazily, package-relative — so a
    bundle missing them imports cleanly, mounts /mcp, advertises
    ``mcp.mounted: true``, and then fails the researcher's first agent
    ``tools/call`` with a sanitised internal error. This gate reproduces the
    lazy load at build time (build-all step 2a) so a spec regression fails
    the build, not the first agent conversation. Skips (OK) when the mcp
    extra is genuinely absent — that is a legal build, honestly advertised.
    """
    try:
        import mcp  # noqa: F401
    except ImportError:
        return CheckResult(
            status=CheckStatus.OK,
            label="Bundle: mcp",
            detail="mcp extra not installed (no /mcp endpoint — legal build)",
        )
    try:
        import mcp.server.mcpserver  # noqa: F401
        from jsonschema_specifications import REGISTRY

        # Force the lazy package-data load the first tools/call would hit.
        REGISTRY.contents("https://json-schema.org/draft/2020-12/schema")
    except Exception as exc:
        return CheckResult(
            status=CheckStatus.FAIL,
            label="Bundle: mcp",
            detail=(
                "mcp present but broken — schema data or submodule missing "
                f"(keep collect_all('mcp'/'jsonschema*') in the spec): {exc}"
            ),
            fix_key="bundle_dir_missing",
        )
    return CheckResult(
        status=CheckStatus.OK,
        label="Bundle: mcp",
        detail="mcp server importable, schema registry loads",
    )


#: A 67-byte ONNX graph (opset 13, IR 7): y = Identity(x), x float[1]. Lets the
#: self-test open a real onnxruntime session without bundling the voice model.
_ORT_IDENTITY_MODEL = (
    "CAcSADo3ChAKAXgSAXkiCElkZW50aXR5EgFnWg8KAXgSCgoICAESBAoCCAFiDwoBeRIKCggIARIECgIIAUIECgAQDQ=="
)


def _transcription_probe(ffmpeg: str | None) -> str | None:
    """Run the engine rather than look at it; return what failed, or None.

    Presence proved nothing about the failures that have happened: a
    quarantined or truncated ffmpeg.exe, or a PyAV that imports but cannot
    decode (av 19, Sep 2026). So run the bundled FFmpeg, and decode a generated
    half-second WAV through faster-whisper's own decoder (PyAV), which is the
    path a researcher's first recording takes.
    """
    import os
    import tempfile
    import wave

    if ffmpeg:
        try:
            proc = subprocess.run([ffmpeg, "-version"], capture_output=True, timeout=60)
        except (OSError, subprocess.TimeoutExpired) as exc:
            return f"{ffmpeg} -version did not run: {exc}"
        if proc.returncode != 0:
            return f"{ffmpeg} -version exited {proc.returncode}"
    try:
        from faster_whisper.audio import decode_audio

        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "probe.wav")
            with wave.open(path, "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(16000)
                w.writeframes(b"\x00\x00" * 8000)
            samples = decode_audio(path)
    except Exception as exc:  # PyAV raises its own error types
        return f"audio decoding failed: {exc}"
    if len(samples) == 0:
        return "audio decoding returned no samples"
    return None


def check_bundle_transcription() -> CheckResult:
    """The Windows build's transcription engine: ctranslate2, faster-whisper, FFmpeg.

    The Mac bundle transcribes with MLX and excludes all three, so the other
    bundle checks never looked. In the Windows installer build
    (packaging/windows/bristlenose-win.spec) no PyInstaller hook collects
    ctranslate2's DLLs or faster-whisper's VAD model, so a spec slip would pass
    every other check and fail at a researcher's first recording. This
    reproduces the operations that would fail: import ctranslate2 (its
    ``__init__`` loads every DLL in its folder), find the VAD model, and in the
    frozen build insist FFmpeg resolves to the bundled ``tools\\`` copy.
    """
    import os
    import sys

    label = "Bundle: transcription"
    if sys.platform != "win32":
        return CheckResult(status=CheckStatus.SKIP, label=label,
                           detail="the Windows build's engine (this build transcribes otherwise)")
    try:
        import ctranslate2
        import faster_whisper
    except Exception as exc:  # a DLL that will not load raises OSError, not ImportError
        return CheckResult(status=CheckStatus.FAIL, label=label,
                           detail=f"ctranslate2/faster-whisper will not load: {exc}",
                           fix_key="bundle_dir_missing")
    vad = os.path.join(os.path.dirname(faster_whisper.__file__), "assets", "silero_vad_v6.onnx")
    if not os.path.isfile(vad):
        return CheckResult(status=CheckStatus.FAIL, label=label,
                           detail=f"faster-whisper's VAD model is missing ({vad})",
                           fix_key="bundle_dir_missing")
    ffmpeg = None
    if getattr(sys, "frozen", False):
        from bristlenose.utils.bundled_binary import bundled_binary_path

        tools = os.path.join(os.path.dirname(sys.executable), "tools")
        for name in ("ffmpeg", "ffprobe"):
            found = bundled_binary_path(name) or ""
            if os.path.dirname(found).lower() != tools.lower():
                return CheckResult(status=CheckStatus.FAIL, label=label,
                                   detail=f"{name} resolves to {found or 'nothing'}, "
                                          f"not the bundled copy in {tools}",
                                   fix_key="bundle_dir_missing")
            if name == "ffmpeg":
                ffmpeg = found
    problem = _transcription_probe(ffmpeg)
    if problem:
        return CheckResult(status=CheckStatus.FAIL, label=label, detail=problem,
                           fix_key="bundle_dir_missing")
    return CheckResult(status=CheckStatus.OK, label=label,
                       detail=f"ctranslate2 {ctranslate2.__version__}, VAD model, "
                              f"FFmpeg runs, audio decodes")


def check_bundle_voice() -> CheckResult:
    """The voice pass's native runtime: onnxruntime and kaldi-native-fbank.

    Both are native code, so presence is not enough: this opens a real
    onnxruntime session (on a 67-byte Identity graph, since the voice model is
    not bundled) and computes one filterbank with the pass's own options
    (``s05b_voice.fbank_options``), so a spec that dropped a library — the
    sidecar drops onnxruntime's C library on purpose, and kaldi-native-fbank's
    core dylib is reached by @rpath in the bundle — fails here, at build time, instead of every Mac session silently falling back to
    text-only speaker splitting ("voice pass failed"). The model is not bundled
    (it is fetched on first use), so none is loaded here.

    In a frozen bundle the runtime is expected, since build-sidecar.sh installs
    the ``voice`` extra, and so it is in the snap (snapcraft.yaml installs
    ``.[serve,voice]``); elsewhere its absence is a legal install.
    """
    import os
    import sys

    from bristlenose.stages.s05b_voice import voice_runtime_available
    from bristlenose.utils.onnxruntime_import import import_onnxruntime

    label = "Bundle: voice"
    # Presence by find_spec, loadability by import: a package that is there
    # but will not load (a missing dylib, an ABI mismatch) fails everywhere,
    # instead of reading as "not installed" outside the bundle.
    if not voice_runtime_available():
        if getattr(sys, "frozen", False):
            return CheckResult(
                status=CheckStatus.FAIL, label=label,
                detail="voice runtime (onnxruntime, kaldi_native_fbank) missing from the "
                       "bundle (keep both in the spec and the voice extra in build-sidecar.sh)",
                fix_key="bundle_dir_missing",
            )
        if os.environ.get("SNAP"):
            return CheckResult(
                status=CheckStatus.FAIL, label=label,
                detail="voice runtime (onnxruntime, kaldi_native_fbank) missing from the snap "
                       "(keep the voice extra in snap/snapcraft.yaml's python-packages)",
                fix_key="bundle_dir_missing",
            )
        return CheckResult(status=CheckStatus.OK, label=label,
                           detail="voice extra not installed (legal outside the app bundle)")
    try:
        import kaldi_native_fbank as knf
        onnxruntime = import_onnxruntime()
    except Exception as exc:  # ImportError, or OSError from a missing dylib
        return CheckResult(
            status=CheckStatus.FAIL, label=label,
            detail=f"voice runtime is installed but will not load: {exc}",
            fix_key="bundle_dir_missing",
        )
    try:
        import base64

        import numpy as np

        from bristlenose.stages.s05b_voice import fbank_options

        # Thread counts set, as the voice pass and Silero set theirs: a default
        # pool pins its threads, and the strict snap refuses that with three
        # "pthread_setaffinity_np failed" errors on stderr.
        opts = onnxruntime.SessionOptions()
        opts.intra_op_num_threads = 1
        opts.inter_op_num_threads = 1
        session = onnxruntime.InferenceSession(
            base64.b64decode(_ORT_IDENTITY_MODEL), opts, providers=["CPUExecutionProvider"])
        (out,) = session.run(["y"], {"x": np.array([2.5], dtype=np.float32)})
        if float(out[0]) != 2.5:
            raise RuntimeError(f"onnxruntime session returned {out!r} for an identity graph")
        fbank = knf.OnlineFbank(fbank_options())
        fbank.accept_waveform(16000, [0.0] * 8000)
        fbank.input_finished()
        if fbank.num_frames_ready == 0:
            raise RuntimeError("kaldi_native_fbank produced no frames from 0.5 s of audio")
    except Exception as exc:
        return CheckResult(
            status=CheckStatus.FAIL, label=label,
            detail=f"voice runtime loads but does not work: {exc}",
            fix_key="bundle_dir_missing",
        )
    return CheckResult(status=CheckStatus.OK, label=label,
                       detail=f"onnxruntime {onnxruntime.__version__} and kaldi-native-fbank "
                              f"{getattr(knf, '__version__', '?')} load")


def run_bundle_integrity() -> DoctorReport:
    """Run only the bundle-integrity checks.

    Used by ``bristlenose doctor --self-test``, which is invoked from
    desktop/scripts/ensure-sidecar.sh step 3a — **pre-sign, the only window in
    which it can run** — to catch BUG-3/4/5-class bugs at build time rather
    than at first user-facing runtime.

    This docstring said "build-all.sh step 7a" until 27 Aug 2026, which is
    worse than merely wrong: sign-sidecar.sh applies com.apple.security
    .app-sandbox unconditionally, and a sandbox-signed binary aborts in
    _libsecinit_appsandbox when exec'd standalone (exit 133). A post-sign
    invocation cannot succeed. build-all.sh used to attempt exactly that and
    skip on the entitlement — so the only gate on "PyInstaller dropped a datas
    entry" was dead on every build from 14 Jul 2026. Following the old
    docstring reintroduces that.
    """
    return DoctorReport(results=[
        check_bundle_react_spa(),
        check_bundle_codebooks(),
        check_bundle_prompts(),
        check_bundle_locales(),
        check_bundle_theme(),
        check_bundle_alembic(),
        check_bundle_admin_panel(),
        check_bundle_mcp(),
        check_bundle_budoux(),
        check_bundle_presidio(),
        check_bundle_voice(),
        check_bundle_transcription(),
    ])


def run_all(settings: BristlenoseSettings) -> DoctorReport:
    """Run all checks (used by explicit `bristlenose doctor`).

    ``check_brew_tap_trust`` is deliberately not in ``run_local_checks``: that
    feeds the desktop app's Health window, which only ever runs from the
    bundled sidecar, so the check would always report SKIP there.
    """
    return DoctorReport(results=[
        check_ffmpeg(),
        check_ffprobe(),
        check_backend(settings),
        check_whisper_model(settings),
        check_api_key(settings),
        check_network(settings),
        check_pii(settings),
        check_voice(settings),
        # Only for people who use it: a SKIP row with an install command on
        # every doctor would be noise for everyone who never asked.
        *(
            [check_anyllm()]
            if getattr(settings, "llm_provider", "") == "anyllm" or _anyllm_present()
            else []
        ),
        check_disk_space(settings),
        check_serve_deps(),
        check_auth_token_env(),
        # Only on a Homebrew formula install: a snap, pip or pipx user (and a
        # pip install into Homebrew's Python, which makes no keg) would read a
        # row about a package manager they never used (snap, 23 Dec 2026).
        *([check_brew_tap_trust()] if _is_brew_formula_install() else []),
    ])


def run_local_checks(settings: BristlenoseSettings) -> DoctorReport:
    """Run only the checks that stay on the local machine.

    Used by the serve-mode ``GET /api/doctor`` endpoint (the desktop app's
    native Health window). Excludes the network-bearing checks that ``run_all``
    performs — API-key validation (``check_api_key``), endpoint reachability
    (``check_network``), and the Ollama HTTP probe (reached via
    ``check_api_key`` for the local provider) — so the request returns promptly
    without blocking on a remote round-trip. Those belong in a future async
    pass; see ``bristlenose/server/routes/doctor.py``.
    """
    return DoctorReport(results=[
        check_ffmpeg(),
        check_backend(settings),
        check_whisper_model(settings),
        check_pii(settings),
        check_voice(settings),
        check_disk_space(settings),
        check_serve_deps(),
        check_auth_token_env(),
    ])


def run_preflight(
    settings: BristlenoseSettings,
    command: str,
    *,
    skip_transcription: bool = False,
) -> DoctorReport:
    """Run only the checks relevant to a specific command."""
    if command == "run" and skip_transcription:
        check_names = _COMMAND_CHECKS["run_skip_tx"]
    else:
        check_names = _COMMAND_CHECKS.get(command, [])

    if not check_names:
        return DoctorReport()

    _check_fns: dict[str, object] = {
        "ffmpeg": lambda: check_ffmpeg(),
        "ffprobe": lambda: check_ffprobe(),
        "backend": lambda: check_backend(settings),
        "whisper_model": lambda: check_whisper_model(settings),
        "api_key": lambda: check_api_key(settings),
        "network": lambda: check_network(settings),
        "pii": lambda: check_pii(settings),
        "disk_space": lambda: check_disk_space(settings),
        "serve_deps": lambda: check_serve_deps(),
    }

    results = []
    for name in check_names:
        fn = _check_fns.get(name)
        if fn is not None:
            results.append(fn())  # type: ignore[operator]

    return DoctorReport(results=results)


# ---------------------------------------------------------------------------
# API key validation helpers (cheap calls)
# ---------------------------------------------------------------------------

# Every provider's keys are drawn from these characters. Anything else — a
# trailing newline from `echo key > .env`, a pasted space — cannot be sent in
# a header or a URL, and urllib's complaint about it quotes the key verbatim.
_KEY_CHARS = frozenset(
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_."
)
_UNSENDABLE_KEY = (
    "the key contains a space, line break or other character an API key "
    "never has — paste it again"
)


def _key_is_sendable(key: str) -> bool:
    return all(ch in _KEY_CHARS for ch in key)


def _without_key(text: str, key: str) -> str:
    """An error message with the key taken out. The doctor table is printed
    on every run, so a message carrying the key puts it in scrollback and in
    any captured log."""
    for fragment in {key, key.strip()}:
        if len(fragment) >= 8:
            text = text.replace(fragment, "<key>")
    return text



def _validate_anthropic_key(key: str) -> tuple[bool | None, str]:
    """Validate an Anthropic API key with a cheap API call.

    Returns (True, "") if valid, (False, error) if rejected,
    (None, error) if we couldn't check (network issue).
    """
    import urllib.error
    import urllib.request

    if not _key_is_sendable(key):
        return (False, _UNSENDABLE_KEY)

    try:
        # GET /v1/models — a model-agnostic key check (mirrors the OpenAI
        # validator below).  Avoids POST /v1/messages with a hardcoded model
        # id, which 404s for *everyone* the moment that model is retired —
        # `claude-sonnet-4-20250514` did exactly that, misreported as a key
        # that "could not validate" on every run despite being perfectly good.
        req = urllib.request.Request(
            "https://api.anthropic.com/v1/models",
            method="GET",
            headers={
                "x-api-key": key,
                "anthropic-version": "2023-06-01",
            },
        )
        with urllib.request.urlopen(req, timeout=10, context=https_context()):
            pass
        return (True, "")
    except urllib.error.HTTPError as exc:
        if exc.code == 401:
            return (False, "401 Unauthorized")
        if exc.code == 403:
            return (False, "403 Forbidden")
        # 429/500/503/529 — key is valid, API is just busy/erroring
        if exc.code in (429, 500, 503, 529):
            return (True, "")
        return (None, f"HTTP {exc.code}")
    except urllib.error.URLError as exc:
        return (None, _without_key(str(exc.reason), key))
    except Exception as exc:
        return (None, _without_key(str(exc), key))


def _validate_openai_key(key: str) -> tuple[bool | None, str]:
    """Validate an OpenAI API key with a cheap API call.

    Returns (True, "") if valid, (False, error) if rejected,
    (None, error) if we couldn't check (network issue).
    """
    import urllib.error
    import urllib.request

    if not _key_is_sendable(key):
        return (False, _UNSENDABLE_KEY)

    try:
        req = urllib.request.Request(
            "https://api.openai.com/v1/models",
            method="GET",
            headers={"Authorization": f"Bearer {key}"},
        )
        with urllib.request.urlopen(req, timeout=10, context=https_context()):
            pass
        return (True, "")
    except urllib.error.HTTPError as exc:
        if exc.code == 401:
            return (False, "401 Unauthorized")
        if exc.code in (429, 500, 503):
            return (True, "")
        return (None, f"HTTP {exc.code}")
    except urllib.error.URLError as exc:
        return (None, _without_key(str(exc.reason), key))
    except Exception as exc:
        return (None, _without_key(str(exc), key))


def _validate_azure_key(
    endpoint: str,
    key: str,
    deployment: str,
    api_version: str,
    *,
    params: dict[str, Any] | None = None,
) -> tuple[bool | None, str]:
    """Validate Azure OpenAI credentials with the run's own request.

    The one paid call this check makes carries the parameters every pipeline
    call carries (``request_params``, as the run's preflight sends them), with
    the preflight's inert prompt. Until 20 Oct 2026 it sent ``max_tokens: 1``
    and counted a 400 as a good key, so doctor went green over a deployment
    that refuses the run's request. ``params`` defaults to the settings'
    defaults for a direct call.

    Returns (True, "") if valid, (False, error) if rejected — a refused request
    as ``"HTTP 400: <the provider's words>"`` — (None, error) if we couldn't
    check (network issue).
    """
    import urllib.error
    import urllib.request

    from bristlenose.preflight.api_key import _VALIDATION_PROMPT, _params_for

    class _NoRedirect(urllib.request.HTTPRedirectHandler):
        """Refuse to follow a redirect, so a 3xx surfaces as an ``HTTPError``."""

        def redirect_request(self, *args: Any, **kwargs: Any) -> None:
            return None

    if not _key_is_sendable(key):
        return (False, _UNSENDABLE_KEY)
    params = _params_for("azure", deployment, params)

    from bristlenose.llm.client import (
        azure_output_ceiling,
        learned_azure_ceiling,
        remember_azure_ceiling,
    )

    url = (
        f"{endpoint.rstrip('/')}/openai/deployments/{deployment}"
        f"/chat/completions?api-version={api_version}"
    )
    # A ceiling the run (or an earlier check) already learned for this deployment.
    learned = learned_azure_ceiling(endpoint, deployment)
    if learned and isinstance(params.get("max_tokens"), int) and learned < params["max_tokens"]:
        params = {**params, "max_tokens": learned}
    # At most two attempts: the second only after Azure refused the output cap and named
    # the ceiling (a gpt-4.1-mini deployment answered 400 to the 64000 default, 12 Nov 2026).
    for attempt in (1, 2):
        try:
            req = urllib.request.Request(
                url,
                method="POST",
                headers={
                    "api-key": key,
                    "Content-Type": "application/json",
                },
                data=json.dumps({
                    "messages": [{"role": "user", "content": _VALIDATION_PROMPT}],
                    **params,
                }).encode(),
            )
            # No redirects: urllib would repeat the POST as a GET of wherever it is
            # sent and a 200 from a sign-in page would read as a good key. A 3xx
            # raises HTTPError here and is "could not validate" below.
            opener = urllib.request.build_opener(
                _NoRedirect, urllib.request.HTTPSHandler(context=https_context())
            )
            with opener.open(req, timeout=10):
                pass
            return (True, "")
        except urllib.error.HTTPError as exc:
            if exc.code == 401:
                return (False, "401 Unauthorized")
            if exc.code == 403:
                return (False, "403 Forbidden")
            if exc.code == 404:
                # Only Azure's DeploymentNotFound means the deployment name. A portal or
                # classic URL pasted as the endpoint, an http:// endpoint and any wrong
                # path answer a generic 404 "Resource not found" (measured 19 Nov 2026);
                # calling those a missing deployment sent researchers to a name that was
                # right. They are said in Azure's words, as a refused 400 is.
                code, message = _azure_error_code_and_message(exc)
                if code == "DeploymentNotFound":
                    return (False, f"Deployment '{deployment}' not found")
                if message:
                    return (False, _without_key(f"{_AZURE_NOT_FOUND}: {message}", key))
                return (False, _AZURE_NOT_FOUND)
            if exc.code == 400:
                # The run's own request, refused: an output cap above the model's
                # ceiling, a parameter the deployment's model does not take. The run
                # would fail on it, so it is not a good key. Said in the provider's
                # words, as the preflight says it, unless the refusal names a lower
                # output ceiling: then retry once at it, as the run does.
                refusal, message = _azure_refusal_parts(exc)
                requested = params.get("max_tokens")
                ceiling = (
                    azure_output_ceiling(message, requested if isinstance(requested, int) else 0)
                    if attempt == 1 else None
                )
                if ceiling is not None:
                    remember_azure_ceiling(endpoint, deployment, ceiling)
                    params = {**params, "max_tokens": ceiling}
                    continue
                return (False, _without_key(refusal, key))
            return (None, f"HTTP {exc.code}")
        except urllib.error.URLError as exc:
            return (None, _without_key(str(exc.reason), key))
        except Exception as exc:
            return (None, _without_key(str(exc), key))
    return (None, "")  # unreachable: the second attempt always returns


_AZURE_REFUSED = "HTTP 400"
_AZURE_NOT_FOUND = "HTTP 404"


def _azure_error_code_and_message(exc: Any) -> tuple[str | None, str | None]:
    """Azure's ``error.code`` and ``error.message`` from an error body, read once; ``None``
    for either when the body is unreadable or the field is not a string."""
    try:
        error = json.loads(exc.read().decode("utf-8", "replace"))["error"]
    except Exception:
        logger.debug("Azure error with no readable body", exc_info=True)
        return (None, None)
    code = error.get("code") if isinstance(error, dict) else None
    message = error.get("message") if isinstance(error, dict) else None
    return (
        code if isinstance(code, str) else None,
        message if isinstance(message, str) else None,
    )


def _azure_refusal_parts(exc: Any) -> tuple[str, str | None]:
    """(``"HTTP 400: <message>"`` or ``"HTTP 400"``, the bare message or None), read once
    from an Azure error body."""
    try:
        body = json.loads(exc.read().decode("utf-8", "replace"))
        message = body["error"]["message"]
    except Exception:
        logger.debug("Azure 400 with no readable error message", exc_info=True)
        return (_AZURE_REFUSED, None)
    if not isinstance(message, str):
        return (_AZURE_REFUSED, None)
    return (f"{_AZURE_REFUSED}: {message}", message)


def _azure_refusal(exc: Any) -> str:
    """``"HTTP 400: <message>"`` from an Azure error body, or ``"HTTP 400"``."""
    return _azure_refusal_parts(exc)[0]


def _validate_google_key(key: str) -> tuple[bool | None, str]:
    """Validate a Google Gemini API key with a cheap API call.

    Returns (True, "") if valid, (False, error) if rejected,
    (None, error) if we couldn't check (network issue).
    """
    import urllib.error
    import urllib.request

    if not _key_is_sendable(key):
        return (False, _UNSENDABLE_KEY)

    try:
        # List models endpoint — lightweight, no generation needed.
        url = f"https://generativelanguage.googleapis.com/v1beta/models?key={key}"
        req = urllib.request.Request(url, method="GET")
        with urllib.request.urlopen(req, timeout=10, context=https_context()):
            pass
        return (True, "")
    except urllib.error.HTTPError as exc:
        if exc.code == 401:
            return (False, "401 Unauthorized")
        if exc.code == 403:
            return (False, "403 Forbidden")
        if exc.code == 400:
            # Google rejects a bad key with 400 INVALID_ARGUMENT (reason
            # API_KEY_INVALID), NOT 401 — a garbage key must not validate.
            try:
                body = exc.read().decode("utf-8", "replace")
            except Exception:
                body = ""
            if "API_KEY_INVALID" in body or "API key not valid" in body:
                return (False, "invalid API key")
            return (None, "HTTP 400")
        if exc.code in (429, 500, 503):
            return (True, "")
        return (None, f"HTTP {exc.code}")
    except urllib.error.URLError as exc:
        return (None, _without_key(str(exc.reason), key))
    except Exception as exc:
        return (None, _without_key(str(exc), key))
