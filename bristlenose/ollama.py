"""Ollama detection and model management.

Provides functions to check if Ollama is running, find suitable models,
and pull models on demand.
"""

from __future__ import annotations

import logging
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from bristlenose.utils.safe_which import safe_which

logger = logging.getLogger(__name__)

# Interim model picker: fix, don't grow. Model choice belongs to the
# per-stage resolver that is not built yet (docs/design-pluggable-llm-routing.md §Interim model pickers) —
# fix a wrong ID or tag here, but add no tiers, ladders or new picking.
#
# Models known to work well with structured output, in preference order.
# Based on Ollama's structured output documentation.
#
# Gemma 4 E4B is the default since 28 Nov 2026 (owner's decision): Llama 3.2 3B,
# the default before, did not produce a usable report on a real study
# (experiments/ollama-quality/). E4B is about a 9.5 GB download on Apple silicon
# (Ollama's MLX build) and 6.6 GB elsewhere, and used 10-12 GB at a 32k context.
PREFERRED_MODELS = [
    "gemma4:e4b",  # Default; the prefix match also finds any other gemma4 tag
    "llama3.1:8b",  # Larger, better quality
    "mistral:7b",  # Good alternative
    "qwen2.5:7b",  # Good multilingual support
]

DEFAULT_MODEL = "gemma4:e4b"
OLLAMA_API_URL = "http://localhost:11434"
INSTALL_SCRIPT_URL = "https://ollama.com/install.sh"

# The exact package from the community source, as for FFmpeg in doctor_fixes:
# a bare `winget install Ollama` also asks the msstore source. The agreement
# flags are not a second consent — cli.py has already asked "Install Ollama
# now?" — they stop winget asking the same question again, as HOMEBREW_NO_ASK
# does for brew. The manifest (Ollama.Ollama) is a user-scope Inno installer
# with x64 and arm64 entries, so no elevation and no Arm special case.
WINGET_INSTALL_CMD = [
    "winget", "install", "--id", "Ollama.Ollama", "-e", "--source", "winget",
    "--accept-package-agreements", "--accept-source-agreements",
]


def _windows_install_dir() -> Path | None:
    """Ollama's per-user install folder on Windows, if LOCALAPPDATA is set.

    ``%LOCALAPPDATA%\\Programs\\Ollama`` — Ollama's Windows doc and the
    installer's ``DefaultDirName={localappdata}\\Programs\\Ollama``. The
    installer adds it to the *user* PATH, which this process does not see
    until a new terminal, so a fresh install is found here instead.
    """
    local = os.environ.get("LOCALAPPDATA")
    return Path(local) / "Programs" / "Ollama" if local else None


def ollama_executable() -> str | None:
    """Absolute path to the ``ollama`` CLI, or None.

    Windows: the install folder first, then absolute PATH entries — never the
    current directory (``utils.safe_which``). Elsewhere: ``which``, which
    searches PATH only.
    """
    import platform
    import shutil

    if platform.system() == "Windows":
        folder = _windows_install_dir()
        if folder is not None and (folder / "ollama.exe").is_file():
            return str(folder / "ollama.exe")
        return safe_which("ollama")
    return shutil.which("ollama")


def _ollama_argv0() -> str:
    """The command to run ollama with.

    Off Windows a bare name is safe — exec searches PATH, not the cwd. On
    Windows CreateProcess searches the current directory first, so with no
    resolved path there is nothing safe to run: raise as a missing binary.
    """
    import platform

    found = ollama_executable()
    if found is not None:
        return found
    if platform.system() == "Windows":
        raise FileNotFoundError("ollama")
    return "ollama"


def _windows_tray_app() -> Path | None:
    """The Ollama tray app (``ollama app.exe``), which runs the server."""
    folder = _windows_install_dir()
    if folder is not None and (folder / "ollama app.exe").is_file():
        return folder / "ollama app.exe"
    return None


@dataclass
class OllamaStatus:
    """Result of checking Ollama availability."""

    is_running: bool
    has_suitable_model: bool
    recommended_model: str | None
    available_models: list[str]
    message: str


def check_ollama() -> OllamaStatus:
    """Check if Ollama is running and has a suitable model.

    Returns:
        OllamaStatus with availability information.
    """
    import urllib.error
    import urllib.request

    try:
        # Check Ollama is running by hitting the tags endpoint
        req = urllib.request.Request(f"{OLLAMA_API_URL}/api/tags", method="GET")
        with urllib.request.urlopen(req, timeout=2) as resp:
            import json

            data = json.loads(resp.read().decode())
            models = data.get("models", [])
            available = [m.get("name", "") for m in models]

            # Look for suitable models in priority order
            for preferred in PREFERRED_MODELS:
                # Check for exact match or prefix match (gemma4:e4b matches gemma4:26b)
                for model in available:
                    if model == preferred or model.startswith(preferred.split(":")[0] + ":"):
                        return OllamaStatus(
                            is_running=True,
                            has_suitable_model=True,
                            recommended_model=model,
                            available_models=available,
                            message=f"Found {model}",
                        )

            # Check for any llama/mistral/qwen model
            suitable = [
                m
                for m in available
                if any(m.startswith(p) for p in ["llama", "mistral", "qwen"])
            ]
            if suitable:
                return OllamaStatus(
                    is_running=True,
                    has_suitable_model=True,
                    recommended_model=suitable[0],
                    available_models=available,
                    message=f"Found {suitable[0]}",
                )

            # Ollama is running but no suitable model
            return OllamaStatus(
                is_running=True,
                has_suitable_model=False,
                recommended_model=None,
                available_models=available,
                message="No suitable model found",
            )

    except urllib.error.URLError:
        return OllamaStatus(
            is_running=False,
            has_suitable_model=False,
            recommended_model=None,
            available_models=[],
            message="Ollama not running",
        )
    except Exception as e:
        logger.debug("Error checking Ollama: %s", e)
        return OllamaStatus(
            is_running=False,
            has_suitable_model=False,
            recommended_model=None,
            available_models=[],
            message=f"Error: {e}",
        )


def list_models(timeout: float = 2.0) -> list[str]:
    """Return the names of locally-installed Ollama models via `ollama list`.

    Single source of truth for parsing `ollama list` output: takes the first
    column (the model NAME) of each row, skipping the header. The pipeline-view
    host probe (`bristlenose/pipeline_view/host.py`) delegates here so model
    inventory has one parser.

    Raises `subprocess.TimeoutExpired` / `FileNotFoundError` / `OSError` on
    failure (binary missing, hung process); callers decide whether to treat
    those as an empty inventory. Returns `[]` for a clean run with no models or
    a non-zero exit.
    """
    result = subprocess.run(
        [_ollama_argv0(), "list"],
        capture_output=True,
        text=True, encoding="utf-8",
        errors="replace",  # a wedged binary's non-UTF-8 bytes must not raise
        timeout=timeout,
    )
    if result.returncode != 0:
        return []
    models: list[str] = []
    for line in result.stdout.splitlines()[1:]:  # skip the NAME/ID/SIZE header
        stripped = line.strip()
        if not stripped:
            continue
        name = stripped.split()[0]
        if name:
            models.append(name)
    return models


def is_ollama_installed() -> bool:
    """Check if the ollama command is on PATH (or in Windows' install folder)."""
    return ollama_executable() is not None


def get_ollama_install_method() -> str | None:
    """Detect how Ollama was installed on this system.

    Returns one of: "brew", "app", "snap", "systemd", "windows-app", or None.

    Detection strategy:
    - macOS: Check if Ollama.app exists (app install) or if brew formula installed
    - Linux: Check for snap or systemd service
    - Fallback: None (assume manual/curl install)
    """
    import platform
    import shutil
    import subprocess

    system = platform.system()

    if system == "Darwin":
        # Check for Homebrew formula first (more specific)
        if shutil.which("brew") is not None:
            try:
                result = subprocess.run(
                    ["brew", "list", "ollama"],
                    capture_output=True,
                    timeout=5,
                )
                if result.returncode == 0:
                    return "brew"
            except (subprocess.TimeoutExpired, FileNotFoundError):
                pass

        # Check for Ollama.app (standard macOS install)
        if Path("/Applications/Ollama.app").exists():
            return "app"

        return None

    if system == "Linux":
        # Check for snap install
        if shutil.which("snap") is not None:
            try:
                result = subprocess.run(
                    ["snap", "list", "ollama"],
                    capture_output=True,
                    timeout=5,
                )
                if result.returncode == 0:
                    return "snap"
            except (subprocess.TimeoutExpired, FileNotFoundError):
                pass

        # Check for systemd service (curl install creates this)
        try:
            result = subprocess.run(
                ["systemctl", "list-unit-files", "ollama.service"],
                capture_output=True,
                timeout=5,
            )
            if b"ollama.service" in result.stdout:
                return "systemd"
        except (subprocess.TimeoutExpired, FileNotFoundError):
            pass

        return None

    if system == "Windows":
        # The installer (winget or OllamaSetup.exe) ships the tray app
        if _windows_tray_app() is not None:
            return "windows-app"
        return None

    return None


def get_install_method() -> str | None:
    """Determine the best method to install Ollama on this system.

    Returns one of: "brew", "snap", "curl", "winget", or None if no method
    available.

    Priority:
    - macOS: brew if available, else curl
    - Linux: snap if available (cleaner updates), else curl
    - Windows: winget if available, else None (download page)
    """
    import platform
    import shutil

    system = platform.system()

    if system == "Windows":
        # winget ships with Windows 11 and current Windows 10 (App Installer);
        # Windows Server and LTSC may lack it, and they get the download page
        if safe_which("winget") is not None:
            return "winget"
        return None

    if system == "Darwin":
        # macOS: prefer Homebrew (common among CLI users), fallback to curl
        if shutil.which("brew") is not None:
            return "brew"
        if shutil.which("curl") is not None:
            return "curl"
        return None

    if system == "Linux":
        # Linux: prefer snap (cleaner updates, sandboxed), fallback to curl
        if shutil.which("snap") is not None:
            return "snap"
        if shutil.which("curl") is not None:
            return "curl"
        return None

    return None


def install_ollama(method: str | None = None) -> bool:
    """Install Ollama using the specified or auto-detected method.

    Args:
        method: One of "brew", "snap", "curl", "winget", or None to auto-detect.

    Returns:
        True if installation succeeded, False otherwise.

    Raises:
        HostedInstallRefusedError: inside the Mac app (App Store guideline 2.5.2).
    """
    from bristlenose.utils.package_install import refuse_install_when_hosted

    refuse_install_when_hosted("Ollama")

    if method is None:
        method = get_install_method()

    if method is None:
        logger.debug("No suitable install method found")
        return False

    try:
        if method == "brew":
            # cli.py already asked "Install Ollama now?" — suppress Homebrew
            # 6.0's ask mode so the user isn't asked to confirm the same
            # decision twice (ollama's plan pulls in mlx-c, which is enough to
            # trigger the prompt). No-op on Homebrew < 6.0.
            result = subprocess.run(
                ["brew", "install", "ollama"],
                stdout=sys.stdout,
                stderr=sys.stderr,
                env={**os.environ, "HOMEBREW_NO_ASK": "1"},
            )
            return result.returncode == 0

        if method == "snap":
            result = subprocess.run(
                ["sudo", "snap", "install", "ollama"],
                stdout=sys.stdout,
                stderr=sys.stderr,
            )
            return result.returncode == 0

        if method == "curl":
            # Download, check, then run — not `curl … | sh`. Without pipefail
            # (which dash, Ubuntu's sh, has lacked) the pipe exits with sh's
            # status, and sh runs an empty script cleanly, so a failed
            # download was reported as "Ollama installed".
            script = subprocess.run(
                ["curl", "-fsSL", INSTALL_SCRIPT_URL],
                capture_output=True,
                timeout=120,
            )
            if script.returncode != 0 or not script.stdout.strip():
                sys.stderr.write(script.stderr.decode("utf-8", "replace"))
                return False
            result = subprocess.run(
                ["sh"],
                input=script.stdout,
                stdout=sys.stdout,
                stderr=sys.stderr,
            )
            return result.returncode == 0

        if method == "winget":
            # Resolved, never the bare name: CreateProcess would look in the
            # current directory first (utils.safe_which). Output goes straight
            # to the terminal (winget draws its own progress), so there is no
            # text-mode decode to name.
            winget = safe_which("winget")
            if winget is None:
                return False
            result = subprocess.run(
                [winget, *WINGET_INSTALL_CMD[1:]],
                stdout=sys.stdout,
                stderr=sys.stderr,
            )
            return result.returncode == 0

    except Exception as e:
        logger.debug("Error installing Ollama via %s: %s", method, e)

    return False


def get_start_command() -> tuple[list[str], str]:
    """Get the appropriate command to start Ollama based on install method.

    Returns:
        (command_list, human_readable_string) tuple.
        command_list is for subprocess; human_readable_string is for display.
    """
    install_method = get_ollama_install_method()

    if install_method == "brew":
        return (["brew", "services", "start", "ollama"], "brew services start ollama")
    if install_method == "app":
        return (["open", "-a", "Ollama"], "open -a Ollama")
    if install_method == "snap":
        return (["snap", "run", "ollama", "serve"], "snap run ollama serve")
    if install_method == "systemd":
        return (["systemctl", "start", "ollama"], "sudo systemctl start ollama")
    tray = _windows_tray_app() if install_method == "windows-app" else None
    if tray is not None:
        return ([str(tray)], "open Ollama from the Start menu")

    # Fallback: generic ollama serve (resolved, so a fresh Windows install
    # works before the new user PATH reaches this process). On Windows with
    # nothing resolved, argv0 stays the bare name for display only;
    # start_ollama_serve refuses to run it.
    return ([ollama_executable() or "ollama", "serve"], "ollama serve")


def start_ollama_serve() -> bool:
    """Start Ollama server in the background.

    Detects how Ollama was installed and uses the appropriate start method:
    - brew: `brew services start ollama`
    - app (macOS): `open -a Ollama`
    - snap: `snap run ollama serve`
    - systemd: `systemctl start ollama`
    - Windows: the tray app (`ollama app.exe`), which runs the server
    - other: `ollama serve`

    Returns True without running anything when the server is already up. On
    Windows the installer launches the tray app itself as it finishes, without
    waiting, so after a winget install the server may be on its way up: it is
    given a few seconds before a second copy is launched.

    Returns:
        True if started successfully, False otherwise.
    """
    import platform
    import time

    if check_ollama().is_running:
        return True
    if platform.system() == "Windows":
        for _ in range(5):
            time.sleep(1)
            if check_ollama().is_running:
                return True

    cmd, _display = get_start_command()

    try:
        # Special handling for different start methods
        if cmd[0] == "open":
            # macOS app: open -a returns immediately
            subprocess.Popen(
                cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        elif cmd[0] == "brew":
            # brew services: runs as a launchctl service
            result = subprocess.run(
                cmd,
                capture_output=True,
                timeout=30,
            )
            if result.returncode != 0:
                logger.debug("brew services start failed: %s", result.stderr.decode())
                return False
        elif cmd[0] == "systemctl":
            # systemd: may need sudo, runs as system service
            result = subprocess.run(
                cmd,
                capture_output=True,
                timeout=30,
            )
            if result.returncode != 0:
                # Try with sudo
                result = subprocess.run(
                    ["sudo"] + cmd,
                    capture_output=True,
                    timeout=30,
                )
                if result.returncode != 0:
                    logger.debug("systemctl start failed: %s", result.stderr.decode())
                    return False
        else:
            # Generic ollama serve: run in background. A bare name on Windows
            # would be found in the current directory first.
            if platform.system() == "Windows" and not os.path.isabs(cmd[0]):
                logger.debug("Ollama not found; not running a bare name on Windows")
                return False
            subprocess.Popen(
                cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )

        # Give it a moment to start. The Windows tray app starts the server
        # itself, a step further away, so it gets longer.
        windows = platform.system() == "Windows"
        for _ in range(10 if windows else 1):
            time.sleep(1 if windows else 2)
            if check_ollama().is_running:
                return True
        return False
    except subprocess.TimeoutExpired:
        logger.debug("Timeout starting Ollama")
        return False
    except Exception as e:
        logger.debug("Error starting Ollama: %s", e)
        return False


def pull_model(model: str = DEFAULT_MODEL) -> bool:
    """Pull a model from the Ollama registry.

    Shows progress to the user via Ollama's own output.

    Returns:
        True if successful, False otherwise.
    """
    try:
        result = subprocess.run(
            [_ollama_argv0(), "pull", model],
            stdout=sys.stdout,  # Show Ollama's progress bar
            stderr=sys.stderr,
        )
        return result.returncode == 0
    except FileNotFoundError:
        return False
    except Exception as e:
        logger.debug("Error pulling model: %s", e)
        return False


def ollama_has_model(name: str, installed: list[str]) -> bool:
    """Whether Ollama would load ``name``, given the names it lists as installed.

    Ollama's own rule: a tag is its own name even when two tags share
    weights, and a bare name means ``:latest``. So ``llama3.2:3b`` installed
    does NOT make ``llama3.2`` loadable — measured against a real Ollama (11
    Oct 2026, ``/api/show`` 404s). Every "is it installed?" answer goes
    through here, so doctor, ``configure local`` and the run agree.
    """
    if name in installed:
        return True
    return ":" not in name and f"{name}:latest" in installed


def ollama_root(url: str) -> str:
    """Ollama's own API root for a ``local_url``: the URL without its ``/v1``.

    ``local_url`` names the OpenAI-compatible endpoint (``…:11434/v1``); the
    native API (``/api/tags``, ``/api/chat``) sits at the root. The Mac app's
    ``LLMValidator.swift`` strips the same suffix.
    """
    base = url.rstrip("/")
    return base[:-3] if base.endswith("/v1") else base


def validate_local_endpoint(url: str, model: str) -> tuple[bool | None, str]:
    """Validate that a local endpoint is reachable and has the specified model.

    Returns:
        (True, "") if valid,
        (False, error) if endpoint is reachable but model not found,
        (None, error) if endpoint is unreachable.
    """
    import json
    import urllib.error
    import urllib.request

    base_url = ollama_root(url)

    try:
        req = urllib.request.Request(f"{base_url}/api/tags", method="GET")
        with urllib.request.urlopen(req, timeout=5) as resp:
            data = json.loads(resp.read().decode())
            models = data.get("models", [])
            available = [m.get("name", "") for m in models]

            if ollama_has_model(model, available):
                return (True, "")
            return (False, f"Model '{model}' not found. Run: ollama pull {model}")

    except urllib.error.URLError:
        # Inside the Mac app the sidecar cannot see where Ollama is installed
        # (the App Sandbox, a minimal PATH), so "not installed" would be a claim
        # it cannot make: all it knows is that nothing answered (N200).
        if os.environ.get("_BRISTLENOSE_HOSTED_BY_DESKTOP") == "1":
            return (None, "Ollama isn't running")
        # Check if Ollama is installed to give a more specific message
        if is_ollama_installed():
            return (None, "Ollama is installed but not running")
        return (None, "Ollama is not installed")
    except Exception as e:
        return (None, str(e))
