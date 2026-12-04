"""Tests for bristlenose.preflight.whisper."""

from __future__ import annotations

import sys
from unittest.mock import MagicMock, patch

import pytest
from rich.console import Console

from bristlenose.config import BristlenoseSettings
from bristlenose.preflight.whisper import (
    _DOWNLOAD_MB,
    _FASTER_WHISPER_REPO_FOR_MODEL,
    WhisperPreflightAbortedError,
    _format_mb,
    _heavy_blob_candidates,
    _resolve_repo_id,
    cache_state,
    download_size_human,
    preflight_whisper,
    unknown_model_message,
)
from bristlenose.stages.s05_transcribe import MLX_REPO_FOR_MODEL


@pytest.fixture(autouse=True)
def _allow_preflight(monkeypatch):
    """Opt out of the global ``BRISTLENOSE_SKIP_PREFLIGHT=1`` set in
    ``tests/conftest.py`` — this file tests the preflight itself."""
    monkeypatch.delenv("BRISTLENOSE_SKIP_PREFLIGHT", raising=False)


def _settings(**kwargs) -> BristlenoseSettings:
    base = {
        "whisper_backend": "mlx",
        "whisper_model": "large-v3-turbo",
        "no_fetch": False,
    }
    base.update(kwargs)
    return BristlenoseSettings(**base)


# ---------------------------------------------------------------------------
# Repo resolution
# ---------------------------------------------------------------------------


class TestResolveRepoId:
    def test_mlx_backend_picks_mlx_community(self):
        with patch("bristlenose.utils.hardware.detect_hardware"):
            with patch(
                "bristlenose.stages.s05_transcribe._resolve_backend", return_value="mlx"
            ):
                assert (
                    _resolve_repo_id(_settings(whisper_model="large-v3-turbo"))
                    == "mlx-community/whisper-large-v3-turbo"
                )

    def test_faster_whisper_turbo_picks_the_repo_faster_whisper_opens(self):
        # Was Systran/faster-whisper-large-v3 — a different, 3 GB model that
        # stage 5 never opens, so it downloaded turbo again with no banner.
        with patch("bristlenose.utils.hardware.detect_hardware"):
            with patch(
                "bristlenose.stages.s05_transcribe._resolve_backend",
                return_value="faster-whisper",
            ):
                assert (
                    _resolve_repo_id(_settings(whisper_model="large-v3-turbo"))
                    == "mobiuslabsgmbh/faster-whisper-large-v3-turbo"
                )

    def test_unknown_model_passes_through(self):
        with patch("bristlenose.utils.hardware.detect_hardware"):
            with patch(
                "bristlenose.stages.s05_transcribe._resolve_backend", return_value="mlx"
            ):
                assert (
                    _resolve_repo_id(_settings(whisper_model="custom/repo-name"))
                    == "custom/repo-name"
                )


def _advertised_model_names() -> set[str]:
    """Every name ``--whisper-model`` advertises, plus every MLX short name.

    Read from the CLI's own help strings so a name added there without a table
    entry fails here rather than as a 401 from the Hub on a user's machine.
    """
    import re
    from pathlib import Path

    import bristlenose.cli as cli_module

    src = Path(cli_module.__file__).read_text(encoding="utf-8")
    names: set[str] = set()
    for listing in re.findall(r"Whisper model size: ([a-z0-9., -]+?)\.\s", src):
        names.update(n.strip() for n in listing.split(","))
    for listing in re.findall(r"--whisper-model\s+([a-z0-9.| -]+)\"", src):
        names.update(n.strip() for n in listing.split("|"))
    assert {"tiny", "small", "large-v3-turbo"} <= names, names  # the regexes still bite
    return names | set(MLX_REPO_FOR_MODEL)


_ADVERTISED = sorted(_advertised_model_names())


class TestEveryModelNameResolves:
    """The 4 Oct 2026 snap crash: ``-w small`` on faster-whisper fell through
    the table as the bare repo id ``small`` and the Hub answered 401."""

    @pytest.mark.parametrize("backend", ["mlx", "faster-whisper"])
    @pytest.mark.parametrize("model", _ADVERTISED)
    def test_resolves_to_a_measured_org_repo(self, model: str, backend: str):
        with patch("bristlenose.utils.hardware.detect_hardware"):
            with patch(
                "bristlenose.stages.s05_transcribe._resolve_backend",
                return_value=backend,
            ):
                repo = _resolve_repo_id(_settings(whisper_model=model))
        assert "/" in repo, f"{model!r} on {backend} fell through as {repo!r}"
        assert download_size_human(repo) is not None, f"no measured size for {repo}"

    @pytest.mark.parametrize("model", _ADVERTISED)
    def test_mlx_resolution_is_stage_5s(self, model: str):
        from bristlenose.stages.s05_transcribe import _mlx_model_name

        with patch("bristlenose.utils.hardware.detect_hardware"):
            with patch(
                "bristlenose.stages.s05_transcribe._resolve_backend", return_value="mlx"
            ):
                assert _resolve_repo_id(_settings(whisper_model=model)) == _mlx_model_name(
                    model
                )

    def test_faster_whisper_table_is_faster_whispers_own(self):
        utils = pytest.importorskip("faster_whisper.utils")
        assert _FASTER_WHISPER_REPO_FOR_MODEL == utils._MODELS

    def test_every_table_repo_has_a_size(self):
        repos = set(_FASTER_WHISPER_REPO_FOR_MODEL.values()) | set(MLX_REPO_FOR_MODEL.values())
        assert repos - set(_DOWNLOAD_MB) == set()

    def test_ct2_repos_probe_model_bin(self):
        for repo in _FASTER_WHISPER_REPO_FOR_MODEL.values():
            assert _heavy_blob_candidates(repo) == ("model.bin",), repo

    @pytest.mark.parametrize(
        ("mb", "human"),
        [(1614, "~1.6 GB"), (3091, "~3.1 GB"), (486, "~490 MB"), (78, "~78 MB")],
    )
    def test_size_formatting(self, mb: int, human: str):
        assert _format_mb(mb) == human

    def test_unmeasured_repo_has_no_size(self):
        assert download_size_human("custom/repo-name") is None


def _on_backend(backend: str):
    return patch(
        "bristlenose.stages.s05_transcribe._resolve_backend", return_value=backend
    )


class TestUnknownModelRefusal:
    """``-w smal`` used to reach the Hub as the repo id ``smal`` and die there
    with a 401 "Repository Not Found"; now the preflight refuses it by name."""

    @pytest.mark.parametrize("backend", ["mlx", "faster-whisper"])
    @pytest.mark.parametrize("model", _ADVERTISED)
    def test_every_advertised_name_is_accepted(self, model: str, backend: str):
        with patch("bristlenose.utils.hardware.detect_hardware"), _on_backend(backend):
            assert unknown_model_message(_settings(whisper_model=model)) is None

    def test_typo_is_refused_with_a_suggestion_before_any_fetch(self):
        console = Console(record=True, width=200)
        with (
            patch("bristlenose.utils.hardware.detect_hardware"),
            _on_backend("faster-whisper"),
            patch("bristlenose.utils.package_install.ensure_hf_model") as fetch,
        ):
            with pytest.raises(WhisperPreflightAbortedError) as exc:
                preflight_whisper(
                    settings=_settings(whisper_model="smal"),
                    console=console,
                    status=None,
                    allow_fetch=True,
                )
        fetch.assert_not_called()
        msg = str(exc.value)
        assert msg.startswith("There is no Whisper model called `smal`. Did you mean `small`?")
        assert "large-v3-turbo" in msg and "org/name" in msg

    def test_typo_wins_over_the_no_fetch_abort(self):
        # Otherwise the answer is "smal is not in cache", which sends the
        # researcher off to fetch a model that does not exist.
        with patch("bristlenose.utils.hardware.detect_hardware"), _on_backend("mlx"):
            with pytest.raises(WhisperPreflightAbortedError, match="no Whisper model"):
                preflight_whisper(
                    settings=_settings(whisper_model="smal"),
                    console=Console(),
                    status=None,
                    allow_fetch=False,
                )

    def test_no_close_match_offers_only_the_list(self):
        with patch("bristlenose.utils.hardware.detect_hardware"), _on_backend("mlx"):
            msg = unknown_model_message(_settings(whisper_model="zzzz"))
        assert msg is not None and "Did you mean" not in msg

    def test_names_are_per_backend(self):
        # distil-* is faster-whisper's; mlx-whisper has no conversion of it.
        settings = _settings(whisper_model="distil-large-v3")
        with patch("bristlenose.utils.hardware.detect_hardware"):
            with _on_backend("faster-whisper"):
                assert unknown_model_message(settings) is None
            with _on_backend("mlx"):
                assert unknown_model_message(settings) is not None

    def test_repo_id_passes(self):
        with patch("bristlenose.utils.hardware.detect_hardware"), _on_backend("mlx"):
            assert unknown_model_message(_settings(whisper_model="org/my-whisper")) is None

    def test_local_model_dir_passes(self, tmp_path, monkeypatch):
        (tmp_path / "my-ct2-model").mkdir()
        monkeypatch.chdir(tmp_path)
        with patch("bristlenose.utils.hardware.detect_hardware"), _on_backend("faster-whisper"):
            assert unknown_model_message(_settings(whisper_model="my-ct2-model")) is None

    def test_doctor_fetch_refuses_cleanly(self, monkeypatch):
        # Was an uncaught traceback: the --fetch path called the preflight
        # without the PreflightAbortedError handler `run` has.
        from typer.testing import CliRunner

        from bristlenose.cli import app

        monkeypatch.setenv("BRISTLENOSE_WHISPER_MODEL", "smal")
        with patch("bristlenose.utils.package_install.ensure_hf_model") as fetch:
            result = CliRunner().invoke(app, ["doctor", "--fetch"])
        fetch.assert_not_called()
        assert result.exit_code == 2, result.output
        assert "no Whisper model called `smal`" in " ".join(result.output.split())
        assert not isinstance(result.exception, WhisperPreflightAbortedError)

    def test_bundled_model_dir_passes(self, tmp_path, monkeypatch):
        # A faster-whisper model directory always has model.bin.
        (tmp_path / "house-model").mkdir()
        (tmp_path / "house-model" / "model.bin").write_bytes(b"x")
        monkeypatch.setenv("BRISTLENOSE_WHISPER_MODEL_DIR", str(tmp_path))
        with patch("bristlenose.utils.hardware.detect_hardware"), _on_backend("faster-whisper"):
            assert unknown_model_message(_settings(whisper_model="house-model")) is None

    def test_a_bare_directory_is_not_a_bundled_model_under_faster_whisper(self, tmp_path, monkeypatch):
        """The run ignores a directory without model.bin, so the name is an unknown one, not a pass."""
        (tmp_path / "house-model").mkdir()
        monkeypatch.setenv("BRISTLENOSE_WHISPER_MODEL_DIR", str(tmp_path))
        with patch("bristlenose.utils.hardware.detect_hardware"), _on_backend("faster-whisper"):
            assert unknown_model_message(_settings(whisper_model="house-model")) is not None


# ---------------------------------------------------------------------------
# Cache-state detection
# ---------------------------------------------------------------------------


class TestCacheState:
    def test_cached_when_heavy_blob_present_and_no_partials(self, monkeypatch, tmp_path):
        monkeypatch.setenv("HF_HUB_CACHE", str(tmp_path))
        # The .incomplete scan looks at the real cache dir; no partials present here.
        fake_hf = MagicMock()
        fake_hf.try_to_load_from_cache.return_value = str(
            tmp_path / "models--x" / "snapshots" / "abc" / "model.bin"
        )
        with patch.dict(sys.modules, {"huggingface_hub": fake_hf}):
            assert cache_state("Systran/faster-whisper-large-v3") == "cached"
        # Verify probe used the heavy blob, not config.json
        kwargs = fake_hf.try_to_load_from_cache.call_args.kwargs
        assert kwargs["filename"] == "model.bin"

    def test_mlx_repo_cached_via_safetensors_only(self, monkeypatch, tmp_path):
        """Real mlx-community repos ship ``weights.safetensors``, not ``weights.npz``.

        Regression: probing only weights.npz reported "missing" on fully-cached
        machines, so every run printed the download banner + a no-op 0s fetch.
        """
        monkeypatch.setenv("HF_HUB_CACHE", str(tmp_path))
        fake_hf = MagicMock()
        fake_hf.try_to_load_from_cache.side_effect = lambda repo_id, filename: (
            "/cache/weights.safetensors" if filename == "weights.safetensors" else None
        )
        with patch.dict(sys.modules, {"huggingface_hub": fake_hf}):
            assert cache_state("mlx-community/whisper-large-v3-turbo") == "cached"

    def test_mlx_repo_cached_via_legacy_npz(self, monkeypatch, tmp_path):
        """Older mlx-community conversions ship ``weights.npz`` — still counts."""
        monkeypatch.setenv("HF_HUB_CACHE", str(tmp_path))
        fake_hf = MagicMock()
        fake_hf.try_to_load_from_cache.side_effect = lambda repo_id, filename: (
            "/cache/weights.npz" if filename == "weights.npz" else None
        )
        with patch.dict(sys.modules, {"huggingface_hub": fake_hf}):
            assert cache_state("mlx-community/whisper-large-v3-turbo") == "cached"

    def test_mlx_repo_missing_when_no_weights_file(self, monkeypatch, tmp_path):
        """Neither safetensors nor npz cached (e.g. config.json-only) → missing."""
        monkeypatch.setenv("HF_HUB_CACHE", str(tmp_path))
        fake_hf = MagicMock()
        fake_hf.try_to_load_from_cache.return_value = None
        with patch.dict(sys.modules, {"huggingface_hub": fake_hf}):
            assert cache_state("mlx-community/whisper-large-v3-turbo") == "missing"
        probed = {
            c.kwargs["filename"] for c in fake_hf.try_to_load_from_cache.call_args_list
        }
        assert probed == {"weights.safetensors", "weights.npz"}

    def test_partial_when_incomplete_blobs_exist(self, monkeypatch, tmp_path):
        monkeypatch.setenv("HF_HUB_CACHE", str(tmp_path))
        blobs = tmp_path / "models--openai--whisper-large-v3-turbo" / "blobs"
        blobs.mkdir(parents=True)
        (blobs / "abc123.incomplete").write_text("partial", encoding="utf-8")
        fake_hf = MagicMock()
        fake_hf.try_to_load_from_cache.return_value = None
        with patch.dict(sys.modules, {"huggingface_hub": fake_hf}):
            assert cache_state("openai/whisper-large-v3-turbo") == "partial"

    def test_a_leftover_partial_of_a_finished_blob_is_not_partial(self, monkeypatch, tmp_path):
        """Measured 14 Oct 2026 with hf_xet: Ctrl+C left ``<sha>.dba8ab64.incomplete``,
        the next run downloaded afresh into ``<sha>.891eb77f.incomplete`` and
        finished as ``<sha>``, and the first partial stayed behind for good. Every
        later run then printed the download banner and "Resuming download" for a
        model that was all there."""
        monkeypatch.setenv("HF_HUB_CACHE", str(tmp_path))
        blobs = tmp_path / "models--mlx-community--whisper-large-v3-turbo" / "blobs"
        blobs.mkdir(parents=True)
        (blobs / "951ed3fc").write_text("weights", encoding="utf-8")
        (blobs / "951ed3fc.dba8ab64.incomplete").write_text("partial", encoding="utf-8")
        fake_hf = MagicMock()
        fake_hf.try_to_load_from_cache.side_effect = lambda repo_id, filename: (
            "/cache/weights.safetensors" if filename == "weights.safetensors" else None
        )
        with patch.dict(sys.modules, {"huggingface_hub": fake_hf}):
            assert cache_state("mlx-community/whisper-large-v3-turbo") == "cached"

    def test_a_partial_of_an_unfinished_blob_still_counts(self, monkeypatch, tmp_path):
        """The heavy file is there but another blob is mid-download: not done."""
        monkeypatch.setenv("HF_HUB_CACHE", str(tmp_path))
        blobs = tmp_path / "models--mlx-community--whisper-large-v3-turbo" / "blobs"
        blobs.mkdir(parents=True)
        (blobs / "951ed3fc").write_text("weights", encoding="utf-8")
        (blobs / "6ac9a52a.incomplete").write_text("partial", encoding="utf-8")
        fake_hf = MagicMock()
        fake_hf.try_to_load_from_cache.return_value = "/cache/weights.safetensors"
        with patch.dict(sys.modules, {"huggingface_hub": fake_hf}):
            assert cache_state("mlx-community/whisper-large-v3-turbo") == "partial"

    def test_missing_when_neither(self, monkeypatch, tmp_path):
        monkeypatch.setenv("HF_HUB_CACHE", str(tmp_path))
        fake_hf = MagicMock()
        fake_hf.try_to_load_from_cache.return_value = None
        with patch.dict(sys.modules, {"huggingface_hub": fake_hf}):
            assert cache_state("openai/whisper-large-v3-turbo") == "missing"


# ---------------------------------------------------------------------------
# preflight_whisper orchestration
# ---------------------------------------------------------------------------


class TestPreflightWhisper:
    def test_cached_path_is_silent(self, capsys):
        console = Console(force_terminal=False, no_color=True)
        with patch("bristlenose.preflight.whisper.cache_state", return_value="cached"):
            with patch(
                "bristlenose.preflight.whisper._resolve_repo_id",
                return_value="mlx-community/whisper-large-v3-turbo",
            ):
                with patch(
                    "bristlenose.utils.package_install.ensure_hf_model"
                ) as fetch:
                    preflight_whisper(
                        settings=_settings(),
                        console=console,
                        status=None,
                        allow_fetch=True,
                    )
        fetch.assert_not_called()
        # No banner output on the silent path.
        assert "Bristlenose needs" not in capsys.readouterr().out

    def test_missing_with_allow_fetch_prints_banner_and_downloads(self, capsys):
        console = Console(force_terminal=False, no_color=True, width=80)
        with patch("bristlenose.preflight.whisper.cache_state", return_value="missing"):
            with patch(
                "bristlenose.preflight.whisper._resolve_repo_id",
                return_value="mlx-community/whisper-large-v3-turbo",
            ):
                with patch(
                    "bristlenose.utils.package_install.ensure_hf_model",
                    return_value="/cache/path",
                ) as fetch:
                    preflight_whisper(
                        settings=_settings(),
                        console=console,
                        status=None,
                        allow_fetch=True,
                    )
        fetch.assert_called_once_with("mlx-community/whisper-large-v3-turbo", tqdm_class=None)
        out = capsys.readouterr().out
        assert "Bristlenose needs the Whisper transcription model" in out
        assert "(~1.6 GB)" in out  # turbo on MLX: 1614 MB
        assert "Downloading" in out
        assert "Resuming" not in out
        assert "Whisper model ready" in out

    def test_partial_says_restarting_not_downloading(self, capsys):
        console = Console(force_terminal=False, no_color=True, width=80)
        with patch("bristlenose.preflight.whisper.cache_state", return_value="partial"):
            with patch(
                "bristlenose.preflight.whisper._resolve_repo_id",
                return_value="mlx-community/whisper-large-v3-turbo",
            ):
                with patch(
                    "bristlenose.utils.package_install.ensure_hf_model",
                    return_value="/cache/path",
                ):
                    preflight_whisper(
                        settings=_settings(),
                        console=console,
                        status=None,
                        allow_fetch=True,
                    )
        out = capsys.readouterr().out
        # Not "Resuming": through hf_xet a re-run starts the file again.
        assert "Restarting download" in out

    def test_no_fetch_with_missing_model_aborts(self):
        console = Console(force_terminal=False, no_color=True)
        with patch("bristlenose.preflight.whisper.cache_state", return_value="missing"):
            with patch(
                "bristlenose.preflight.whisper._resolve_repo_id",
                return_value="mlx-community/whisper-large-v3-turbo",
            ):
                with patch(
                    "bristlenose.utils.package_install.ensure_hf_model"
                ) as fetch:
                    with pytest.raises(WhisperPreflightAbortedError, match="--no-fetch"):
                        preflight_whisper(
                            settings=_settings(),
                            console=console,
                            status=None,
                            allow_fetch=False,
                        )
        fetch.assert_not_called()

    def test_no_fetch_with_cached_model_is_silent(self):
        # --no-fetch must not raise when the model is already cached.
        console = Console(force_terminal=False, no_color=True)
        with patch("bristlenose.preflight.whisper.cache_state", return_value="cached"):
            with patch(
                "bristlenose.preflight.whisper._resolve_repo_id",
                return_value="mlx-community/whisper-large-v3-turbo",
            ):
                preflight_whisper(
                    settings=_settings(),
                    console=console,
                    status=None,
                    allow_fetch=False,
                )

    def test_status_is_stopped_and_restarted_around_fetch(self):
        console = Console(force_terminal=False, no_color=True)
        status = MagicMock()
        with patch("bristlenose.preflight.whisper.cache_state", return_value="missing"):
            with patch(
                "bristlenose.preflight.whisper._resolve_repo_id",
                return_value="mlx-community/whisper-large-v3-turbo",
            ):
                with patch(
                    "bristlenose.utils.package_install.ensure_hf_model",
                    return_value="/cache/path",
                ):
                    preflight_whisper(
                        settings=_settings(),
                        console=console,
                        status=status,
                        allow_fetch=True,
                    )
        status.stop.assert_called_once()
        status.start.assert_called_once()


# ---------------------------------------------------------------------------
# Progress-bar suppression (regression for 12 May 2026 leak: `Fetching N files:`
# and `Download complete: : 0.00B` lines escaping past existing suppression.)
# ---------------------------------------------------------------------------


class TestProgressBarSuppression:
    def test_env_vars_set_at_bristlenose_import_time(self):
        """After `import bristlenose`, the suppression env vars must be in os.environ.

        Both vars are read by their respective libraries at first-import time
        (huggingface_hub.constants captures HF_HUB_DISABLE_PROGRESS_BARS into a
        module constant; tqdm reads TQDM_DISABLE on each instantiation). If
        either is set later (e.g. inside pipeline.py), a preflight that imports
        huggingface_hub before pipeline loads will freeze HF_HUB_DISABLE_PROGRESS_BARS
        as None and the env var has no effect.
        """
        import os

        import bristlenose  # noqa: F401 — import is the point

        assert os.environ.get("TQDM_DISABLE") == "1"
        assert os.environ.get("HF_HUB_DISABLE_PROGRESS_BARS") == "1"

    def test_hf_constant_is_true_after_full_preflight_chain(self):
        """After the import chain that triggered the original leak, the HF
        constant must read True.

        Sequence: bristlenose → doctor (imports huggingface_hub via
        `_check_whisper_model`) → pipeline → preflight_whisper. The original
        bug was that pipeline.py set the env vars too late — huggingface_hub
        had already been imported by the doctor preflight, freezing the
        constant as None.
        """
        import bristlenose  # noqa: F401
        from bristlenose.config import load_settings
        from bristlenose.doctor import run_preflight

        run_preflight(load_settings(), "run")

        from huggingface_hub.constants import HF_HUB_DISABLE_PROGRESS_BARS

        import bristlenose.pipeline  # noqa: F401

        assert HF_HUB_DISABLE_PROGRESS_BARS is True

    def test_hf_tqdm_instance_is_disabled_after_import_chain(self):
        """An hf_tqdm bar instantiated post-import-chain has `disable=True`.

        This is the direct check: even if env-var suppression failed silently
        (constant=False, but hf_tqdm decides on its own), the bar must still
        not print. Catches regressions where huggingface_hub.utils.tqdm
        changes its disable logic.
        """
        import bristlenose  # noqa: F401
        from bristlenose.config import load_settings
        from bristlenose.doctor import run_preflight

        run_preflight(load_settings(), "run")

        from huggingface_hub.utils import are_progress_bars_disabled
        from huggingface_hub.utils import tqdm as hf_tqdm

        assert are_progress_bars_disabled() is True
        bar = hf_tqdm(total=4, desc="Fetching 4 files")
        try:
            assert bar.disable is True, (
                "hf_tqdm bar should be disabled after bristlenose import + "
                "doctor preflight. If this fails, `Fetching N files:` and "
                "`Download complete: : 0.00B` lines will leak past "
                "suppression. See `bristlenose/__init__.py` env-var setup "
                "and `bristlenose/preflight/whisper.py` programmatic disable."
            )
        finally:
            bar.close()


# ---------------------------------------------------------------------------
# The one place HF's bars are allowed: the first-run download itself.
# ---------------------------------------------------------------------------


class _FakeTTY:
    """A stream tqdm treats as a terminal, so ``disable=None`` resolves to drawing."""

    def isatty(self) -> bool:
        return True

    def write(self, s: str) -> int:
        return len(s)

    def flush(self) -> None:
        pass


def _bar_state_during_fetch(*, tty: bool, fetch_raises: bool = False) -> dict:
    """Run the preflight's fetch path; record HF's bar state from inside the fetch."""
    import importlib

    from huggingface_hub.utils import are_progress_bars_disabled
    from huggingface_hub.utils import tqdm as hf_tqdm

    hf_tqdm_module = importlib.import_module("huggingface_hub.utils.tqdm")
    seen: dict = {}

    def fetch(repo_id: str, *, tqdm_class: type | None) -> str:
        seen["disabled"] = are_progress_bars_disabled()
        # Built the way snapshot_download builds its byte bars: through the
        # class it was handed, ``disable=None`` passed explicitly (which is
        # what beats TQDM_DISABLE=1), and never closed.
        bar = (tqdm_class or hf_tqdm)(total=1, file=_FakeTTY(), disable=None)
        seen["bar"] = bar
        seen["bar_disabled"] = bool(bar.disable)
        if fetch_raises:
            raise KeyboardInterrupt
        return "/cache/path"

    console = Console(force_terminal=False, no_color=True)
    with patch("bristlenose.preflight.whisper.cache_state", return_value="missing"), \
            patch(
                "bristlenose.preflight.whisper._resolve_repo_id",
                return_value="mlx-community/whisper-large-v3-turbo",
            ), \
            patch("bristlenose.preflight.whisper._stderr_is_tty", return_value=tty), \
            patch("bristlenose.utils.package_install.ensure_hf_model", side_effect=fetch):
        try:
            preflight_whisper(
                settings=_settings(), console=console, status=None, allow_fetch=True,
            )
        except KeyboardInterrupt:
            seen["raised"] = True
    seen["disabled_after"] = are_progress_bars_disabled()
    # tqdm marks a closed bar disabled; an open one would redraw at exit.
    seen["bar_closed_after"] = bool(seen["bar"].disable)
    seen["frozen_after"] = hf_tqdm_module.HF_HUB_DISABLE_PROGRESS_BARS
    return seen


class TestNativeDownloadProgress:
    def test_bars_draw_during_the_fetch_and_are_off_after(self):
        seen = _bar_state_during_fetch(tty=True)
        assert seen["disabled"] is False
        assert seen["bar_disabled"] is False, "an HF bar on a terminal must draw"
        assert seen["disabled_after"] is True
        assert seen["frozen_after"] is True
        assert seen["bar_closed_after"] is True, "a bar left open redraws after the run"

    def test_off_a_terminal_the_bars_stay_off(self):
        seen = _bar_state_during_fetch(tty=False)
        assert seen["disabled"] is True
        assert seen["bar_disabled"] is True
        assert seen["disabled_after"] is True

    def test_ctrl_c_mid_download_still_turns_them_off(self):
        seen = _bar_state_during_fetch(tty=True, fetch_raises=True)
        assert seen["raised"] is True
        assert seen["disabled"] is False
        assert seen["disabled_after"] is True
        assert seen["frozen_after"] is True
        assert seen["bar_closed_after"] is True


class TestBannerContext:
    def _banner(self, capsys, repo_id: str) -> str:
        console = Console(force_terminal=False, no_color=True, width=200)
        with patch("bristlenose.preflight.whisper.cache_state", return_value="missing"), \
                patch("bristlenose.preflight.whisper._resolve_repo_id", return_value=repo_id), \
                patch("bristlenose.utils.package_install.ensure_hf_model"):
            preflight_whisper(
                settings=_settings(), console=console, status=None, allow_fetch=True,
            )
        return capsys.readouterr().out

    def test_large_download_names_the_cache_and_ctrl_c(self, capsys, tmp_path, monkeypatch):
        monkeypatch.delenv("HF_HUB_CACHE", raising=False)
        monkeypatch.setenv("HF_HOME", str(tmp_path / "hf"))
        # Home moved away, so the cache is not under it and reads as a full path
        # on every platform (on Windows it always does: `display_path`).
        monkeypatch.setattr("pathlib.Path.home", lambda: tmp_path / "elsewhere")
        out = self._banner(capsys, "mlx-community/whisper-large-v3-turbo")
        assert f"It downloads once, to {tmp_path / 'hf' / 'hub'}." in out
        assert "Ctrl+C is safe" in out

    def test_cache_under_home_is_shown_with_a_tilde(self, capsys, monkeypatch):
        monkeypatch.setattr(sys, "platform", "linux")
        monkeypatch.delenv("HF_HUB_CACHE", raising=False)
        monkeypatch.delenv("HF_HOME", raising=False)
        out = self._banner(capsys, "mlx-community/whisper-large-v3-turbo")
        assert "to ~/.cache/huggingface/hub." in out.replace("\\", "/")

    def test_the_cache_is_shown_in_full_on_windows(self, capsys, monkeypatch):
        """cmd.exe has no ~, so a pasteable path is the whole one (`display_path`,
        19 Nov 2026)."""
        monkeypatch.setattr(sys, "platform", "win32")
        monkeypatch.delenv("HF_HUB_CACHE", raising=False)
        monkeypatch.delenv("HF_HOME", raising=False)
        out = self._banner(capsys, "mlx-community/whisper-large-v3-turbo")
        assert "to ~" not in out
        assert "huggingface" in out

    def test_small_download_skips_the_cache_line_but_keeps_ctrl_c(self, capsys):
        out = self._banner(capsys, "mlx-community/whisper-tiny-mlx")
        assert "It downloads once" not in out
        assert "Ctrl+C is safe" in out


# ---------------------------------------------------------------------------
# The cache root must be the one huggingface_hub itself uses.
# ---------------------------------------------------------------------------

_HF_CACHE_VARS = ("HF_HUB_CACHE", "HUGGINGFACE_HUB_CACHE", "HF_HOME", "XDG_CACHE_HOME")


@pytest.mark.parametrize(
    "env",
    [
        {},
        {"XDG_CACHE_HOME": "{tmp}/xdg"},
        {"XDG_CACHE_HOME": "{tmp}/xdg", "HF_HOME": "{tmp}/hfhome"},
        {"HF_HOME": "~/hf-under-home"},
        {"HF_HOME": "$BN_PROBE_DIR/expanded"},
        {"HUGGINGFACE_HUB_CACHE": "{tmp}/legacy", "HF_HOME": "{tmp}/hfhome"},
        {"HF_HUB_CACHE": "{tmp}/hub", "HUGGINGFACE_HUB_CACHE": "{tmp}/legacy"},
    ],
    ids=["default", "xdg", "hf-home-beats-xdg", "tilde", "dollar-var", "legacy", "hub-cache-wins"],
)
def test_cache_root_is_huggingface_hubs_own(env: dict[str, str], tmp_path):
    """Measured 15 Oct 2026: with ``XDG_CACHE_HOME`` set, HF downloaded to
    ``$XDG_CACHE_HOME/huggingface/hub`` while the banner named
    ``~/.cache/huggingface/hub`` and the partial check looked there too. Each
    case runs in a fresh interpreter, because huggingface_hub reads these
    variables once, at import."""
    import json
    import os
    import subprocess

    child_env = {k: v for k, v in os.environ.items() if k not in _HF_CACHE_VARS}
    child_env["HOME"] = str(tmp_path / "home")
    child_env["BN_PROBE_DIR"] = str(tmp_path / "probe")
    child_env.update({k: v.replace("{tmp}", str(tmp_path)) for k, v in env.items()})
    probe = (
        "import json, huggingface_hub.constants as c\n"
        "from bristlenose.preflight.whisper import _hf_cache_root\n"
        "print(json.dumps([c.HF_HUB_CACHE, str(_hf_cache_root())]))\n"
    )
    out = subprocess.run(
        [sys.executable, "-c", probe], env=child_env, capture_output=True, text=True, check=True
    )
    theirs, ours = json.loads(out.stdout.strip().splitlines()[-1])
    # The same folder, compared as a folder: HF hands back the variable as
    # written ("C:\\…/hub"), and ours went through Path.
    def same(p: str) -> str:
        return os.path.normcase(os.path.normpath(p))

    assert same(ours) == same(theirs)


# ---------------------------------------------------------------------------
# Host-delivered model directory (Background Assets spike)
# ---------------------------------------------------------------------------


def _pack(tmp_path, *, config=True, weights="weights.safetensors"):
    d = tmp_path / "large-v3-turbo"
    d.mkdir()
    if config:
        (d / "config.json").write_text("{}", encoding="utf-8")
    if weights:
        (d / weights).write_bytes(b"x" * (1024 * 1024))
    return d


class TestLocalModelDir:
    def test_valid_pack_is_returned_for_name_and_alias(self, tmp_path, monkeypatch):
        from bristlenose.preflight.whisper import local_model_dir

        d = _pack(tmp_path)
        monkeypatch.setenv("BRISTLENOSE_WHISPER_MODEL_DIR", str(tmp_path))
        with _on_backend("mlx"), patch("bristlenose.utils.hardware.detect_hardware"):
            assert local_model_dir(_settings(whisper_model="large-v3-turbo")) == d
            assert local_model_dir(_settings(whisper_model="turbo")) == d

    def test_unset_env_or_other_model_is_none(self, tmp_path, monkeypatch):
        from bristlenose.preflight.whisper import local_model_dir

        _pack(tmp_path)
        with _on_backend("mlx"), patch("bristlenose.utils.hardware.detect_hardware"):
            monkeypatch.delenv("BRISTLENOSE_WHISPER_MODEL_DIR", raising=False)
            assert local_model_dir(_settings()) is None
            monkeypatch.setenv("BRISTLENOSE_WHISPER_MODEL_DIR", str(tmp_path))
            assert local_model_dir(_settings(whisper_model="small")) is None
            assert local_model_dir(_settings(whisper_model="org/custom")) is None

    @pytest.mark.parametrize("kw", [{"config": False}, {"weights": None}])
    def test_half_delivered_pack_is_absent_not_a_crash(self, tmp_path, monkeypatch, kw):
        from bristlenose.preflight.whisper import local_model_dir, whisper_status_line

        _pack(tmp_path, **kw)
        monkeypatch.setenv("BRISTLENOSE_WHISPER_MODEL_DIR", str(tmp_path))
        with _on_backend("mlx"), patch("bristlenose.utils.hardware.detect_hardware"), patch(
            "bristlenose.preflight.whisper.cache_state", return_value="missing"
        ):
            assert local_model_dir(_settings()) is None
            assert " missing " in whisper_status_line(_settings())

    def test_a_stub_weights_file_is_absent(self, tmp_path, monkeypatch):
        from bristlenose.preflight.whisper import local_model_dir

        d = _pack(tmp_path)
        (d / "weights.safetensors").write_bytes(b"x" * 10)  # truncated copy
        monkeypatch.setenv("BRISTLENOSE_WHISPER_MODEL_DIR", str(tmp_path))
        with _on_backend("mlx"), patch("bristlenose.utils.hardware.detect_hardware"):
            assert local_model_dir(_settings()) is None

    def test_faster_whisper_backend_ignores_it(self, tmp_path, monkeypatch):
        from bristlenose.preflight.whisper import local_model_dir

        _pack(tmp_path)
        monkeypatch.setenv("BRISTLENOSE_WHISPER_MODEL_DIR", str(tmp_path))
        with _on_backend("faster-whisper"), patch("bristlenose.utils.hardware.detect_hardware"):
            assert local_model_dir(_settings()) is None

    def test_status_line_and_fetch_and_on_disk_use_it(self, tmp_path, monkeypatch):
        from bristlenose.preflight.whisper import fetch_with_progress_lines, whisper_status_line
        from bristlenose.stages.s05_transcribe import whisper_is_on_disk

        _pack(tmp_path)
        monkeypatch.setenv("BRISTLENOSE_WHISPER_MODEL_DIR", str(tmp_path))
        lines: list[str] = []
        with _on_backend("mlx"), patch("bristlenose.utils.hardware.detect_hardware"), patch(
            "bristlenose.preflight.whisper.cache_state", return_value="missing"
        ), patch("bristlenose.utils.package_install.ensure_hf_model") as fetch:
            assert whisper_status_line(_settings()) == (
                "@whisper-status cached mlx-community/whisper-large-v3-turbo 1048578"
            )
            assert whisper_is_on_disk(_settings()) is True
            fetch_with_progress_lines(_settings(), lines.append)
        fetch.assert_not_called()
        assert lines[-1] == "@download-done 0"

    def test_mlx_gets_the_directory_as_path_or_hf_repo(self, tmp_path, monkeypatch):
        """The caller, not only the helper: transcribe_mlx must pass the directory."""
        import numpy as np

        pytest.importorskip("mlx_whisper")
        import mlx_whisper
        import mlx_whisper.audio

        from bristlenose.stages import s05_transcribe

        d = _pack(tmp_path)
        monkeypatch.setenv("BRISTLENOSE_WHISPER_MODEL_DIR", str(tmp_path))
        seen: list[object] = []

        def _fake(_audio, **kw):
            seen.append(kw.get("path_or_hf_repo"))
            return {"language": "en", "segments": []}

        tone = (0.3 * np.sin(np.linspace(0, 2000 * np.pi, 16000 * 5))).astype("float32")
        monkeypatch.setattr(mlx_whisper.audio, "load_audio", lambda _p: tone)
        monkeypatch.setattr(mlx_whisper, "transcribe", _fake)
        settings = _settings()
        with _on_backend("mlx"), patch("bristlenose.utils.hardware.detect_hardware"):
            s05_transcribe._init_mlx_backend(settings)(tmp_path / "p1.wav", settings)
        assert seen == [str(d)]


class TestHostOwnsDownload:
    """``_BRISTLENOSE_WHISPER_HOST_OWNS=1``: the app owns the model, Python never fetches."""

    def _run(self, *, allow_fetch=True):
        with _on_backend("mlx"), patch("bristlenose.utils.hardware.detect_hardware"), patch(
            "bristlenose.preflight.whisper.cache_state", return_value="missing"
        ), patch("bristlenose.utils.package_install.ensure_hf_model") as fetch:
            try:
                preflight_whisper(
                    settings=_settings(),
                    console=Console(record=True),
                    status=None,
                    allow_fetch=allow_fetch,
                )
            finally:
                self.fetch = fetch

    def test_model_missing_does_not_abort_the_run_and_never_fetches(self, tmp_path, monkeypatch):
        """An abort here is a failed run on the Mac that never re-runs; sessions defer in stage 5."""
        monkeypatch.setenv("_BRISTLENOSE_WHISPER_HOST_OWNS", "1")
        monkeypatch.setenv("BRISTLENOSE_WHISPER_MODEL_DIR", str(tmp_path))  # empty
        self._run(allow_fetch=True)  # returns
        self.fetch.assert_not_called()

    def test_a_session_waits_for_the_app_instead_of_failing(self, monkeypatch, tmp_path):
        """Stage 5: the refusal inside the per-file closure becomes a DEFERRED failure, so the
        run completes with the session waiting: the row the Mac re-runs on (a run-level abort
        would be "Run failed" and never re-run)."""
        from datetime import datetime

        from bristlenose.events import CauseCategoryEnum
        from bristlenose.models import FileType, InputFile, InputSession
        from bristlenose.preflight import WhisperHostOwnsError
        from bristlenose.stages import s05_transcribe

        audio = tmp_path / "p1.wav"
        audio.write_bytes(b"RIFFxxxx")

        def _fake_init(_settings):
            def _t(_path, _settings, **_kw):
                raise WhisperHostOwnsError("not yet")

            return _t

        monkeypatch.setattr(s05_transcribe, "_init_mlx_backend", _fake_init)
        monkeypatch.setattr(s05_transcribe, "_resolve_backend", lambda _c, _h: "mlx")  # noqa: ARG005
        session = InputSession(
            session_id="s1", session_number=1, participant_id="p1", participant_number=1,
            files=[InputFile(path=audio, file_type=FileType.AUDIO,
                             created_at=datetime(2026, 11, 16), size_bytes=audio.stat().st_size)],
            audio_path=audio, session_date=datetime(2026, 11, 16),
        )
        settings = type("S", (), {
            "whisper_backend": "mlx", "whisper_model": "tiny", "whisper_language": "auto",
        })()
        _r, _l, outcome = s05_transcribe.transcribe_sessions([session], settings)
        assert len(outcome.failed) == 1
        cause = outcome.failed[0].cause
        assert cause.category == CauseCategoryEnum.DEFERRED
        assert cause.code == "host_downloading"
        assert cause.stage == "s05_transcribe" and cause.session_id == "s1"

    def test_without_the_env_the_same_state_fetches(self, tmp_path, monkeypatch):
        """The control: proves the test above can fail (the guard is what stops the fetch)."""
        monkeypatch.delenv("_BRISTLENOSE_WHISPER_HOST_OWNS", raising=False)
        monkeypatch.delenv("BRISTLENOSE_WHISPER_MODEL_DIR", raising=False)
        with patch("bristlenose.preflight.whisper.discard_stale_partials"), patch(
            "bristlenose.preflight.whisper.ensure_disk_room"
        ):
            self._run(allow_fetch=True)
        self.fetch.assert_called_once()

    def test_valid_pack_passes_the_preflight_without_the_hf_cache(self, tmp_path, monkeypatch):
        monkeypatch.setenv("_BRISTLENOSE_WHISPER_HOST_OWNS", "1")
        monkeypatch.setenv("BRISTLENOSE_WHISPER_MODEL_DIR", str(tmp_path))
        _pack(tmp_path)
        self._run(allow_fetch=True)  # returns, no abort
        self.fetch.assert_not_called()

    def test_absent_means_absent_everywhere_not_just_the_apps_directory(self, tmp_path, monkeypatch):
        """Only a model missing by EVERY route waits for the app. One already in the Hugging
        Face cache (another model the researcher chose, an older install) is usable, and
        refusing it would defer every session for a model the app will never deliver."""
        from bristlenose.preflight.whisper import host_owned_and_absent

        monkeypatch.setenv("BRISTLENOSE_WHISPER_MODEL_DIR", str(tmp_path))  # empty
        monkeypatch.delenv("_BRISTLENOSE_WHISPER_HOST_OWNS", raising=False)
        with _on_backend("mlx"), patch("bristlenose.utils.hardware.detect_hardware"), patch(
            "bristlenose.preflight.whisper.cache_state", return_value="missing"
        ):
            assert host_owned_and_absent(_settings()) is False, "the app does not own it"
            monkeypatch.setenv("_BRISTLENOSE_WHISPER_HOST_OWNS", "1")
            assert host_owned_and_absent(_settings()) is True, "owned and missing: wait"
            _pack(tmp_path)
            assert host_owned_and_absent(_settings()) is False, "the app's pack is here"
        (tmp_path / "large-v3-turbo" / "config.json").unlink()
        with _on_backend("mlx"), patch("bristlenose.utils.hardware.detect_hardware"), patch(
            "bristlenose.preflight.whisper.cache_state", return_value="cached"
        ):
            assert host_owned_and_absent(_settings()) is False, "in the Hugging Face cache: usable"

    def test_the_faster_whisper_backend_waits_instead_of_downloading(self, tmp_path, monkeypatch):
        """`WhisperModel(...)` fetches at construction, so the guard has to sit before it."""
        from bristlenose.preflight import WhisperHostOwnsError
        from bristlenose.stages import s05_transcribe

        monkeypatch.setenv("_BRISTLENOSE_WHISPER_HOST_OWNS", "1")
        monkeypatch.delenv("BRISTLENOSE_WHISPER_MODEL_DIR", raising=False)
        pytest.importorskip("faster_whisper")
        settings = _settings(whisper_backend="faster-whisper")
        hw = MagicMock()
        with patch("bristlenose.preflight.whisper.cache_state", return_value="missing"), patch(
            "faster_whisper.WhisperModel"
        ) as model:
            fn = s05_transcribe._init_faster_whisper_backend(settings, hw)
            with pytest.raises(WhisperHostOwnsError):
                fn(tmp_path / "x.wav", settings)
        model.assert_not_called()

    def test_faster_whisper_ignores_an_mlx_format_directory(self, tmp_path, monkeypatch):
        """The Mac app's pack is MLX format (config.json + weights.safetensors). Handed to
        faster-whisper as a local model it would fail on the first file."""
        from bristlenose.stages import s05_transcribe

        pytest.importorskip("faster_whisper")
        d = tmp_path / "large-v3-turbo"
        d.mkdir()
        (d / "config.json").write_text("{}", encoding="utf-8")
        (d / "weights.safetensors").write_bytes(b"x" * 16)
        monkeypatch.setenv("BRISTLENOSE_WHISPER_MODEL_DIR", str(tmp_path))
        monkeypatch.delenv("_BRISTLENOSE_WHISPER_HOST_OWNS", raising=False)
        settings = _settings(whisper_backend="faster-whisper")
        with patch("faster_whisper.WhisperModel") as model, patch(
            "bristlenose.preflight.whisper.cache_state", return_value="missing"
        ):
            s05_transcribe._init_faster_whisper_backend(settings, MagicMock())
        args, kwargs = model.call_args
        assert args[0] != str(d), "the MLX-format directory must not be loaded as a faster-whisper model"
        assert kwargs["local_files_only"] is False

    def test_faster_whisper_still_uses_a_directory_that_has_model_bin(self, tmp_path, monkeypatch):
        from bristlenose.stages import s05_transcribe

        pytest.importorskip("faster_whisper")
        d = tmp_path / "large-v3-turbo"
        d.mkdir()
        (d / "model.bin").write_bytes(b"x" * 16)
        monkeypatch.setenv("BRISTLENOSE_WHISPER_MODEL_DIR", str(tmp_path))
        monkeypatch.delenv("_BRISTLENOSE_WHISPER_HOST_OWNS", raising=False)
        settings = _settings(whisper_backend="faster-whisper")
        with patch("faster_whisper.WhisperModel") as model:
            s05_transcribe._init_faster_whisper_backend(settings, MagicMock())
        args, kwargs = model.call_args
        assert args[0] == str(d) and kwargs["local_files_only"] is True

    def test_doctor_and_the_run_agree_an_mlx_directory_is_not_a_faster_whisper_model(
        self, tmp_path, monkeypatch
    ):
        """doctor said "present" for any directory under faster-whisper while the run ignored an MLX-format
        one and went to download: they must read the same thing."""
        from bristlenose.doctor import CheckStatus, check_whisper_model
        from bristlenose.preflight.whisper import unknown_model_message

        d = tmp_path / "mymodel"
        d.mkdir()
        (d / "config.json").write_text("{}", encoding="utf-8")
        (d / "weights.safetensors").write_bytes(b"x" * 16)
        monkeypatch.setenv("BRISTLENOSE_WHISPER_MODEL_DIR", str(tmp_path))
        monkeypatch.delenv("_BRISTLENOSE_WHISPER_HOST_OWNS", raising=False)
        settings = _settings(whisper_backend="faster-whisper", whisper_model="mymodel")
        with _on_backend("faster-whisper"), patch("bristlenose.utils.hardware.detect_hardware"), patch(
            "bristlenose.preflight.whisper.cache_state", return_value="missing"
        ):
            assert "bundled" not in str(check_whisper_model(settings).detail)
            assert unknown_model_message(settings) is not None
            (d / "model.bin").write_bytes(b"x")
            assert check_whisper_model(settings).status == CheckStatus.OK
            assert unknown_model_message(settings) is None

    def test_the_run_itself_refuses_when_the_pack_vanished_after_preflight(
        self, tmp_path, monkeypatch
    ):
        """mlx-whisper would snapshot_download the repo if handed the repo id."""
        pytest.importorskip("mlx_whisper")
        from bristlenose.preflight import WhisperHostOwnsError
        from bristlenose.stages import s05_transcribe

        monkeypatch.setenv("_BRISTLENOSE_WHISPER_HOST_OWNS", "1")
        monkeypatch.setenv("BRISTLENOSE_WHISPER_MODEL_DIR", str(tmp_path))  # no pack
        settings = _settings()
        # The model must be missing by every route, whatever this machine's own cache holds:
        # a developer Mac with the pinned snapshot cached would load it (correctly) and go on
        # to read the audio, so the snapshot route is closed too.
        with _on_backend("mlx"), patch("bristlenose.utils.hardware.detect_hardware"), patch(
            "bristlenose.preflight.whisper.cache_state", return_value="missing"
        ), patch("bristlenose.utils.package_install.pinned_snapshot_dir", return_value=None):
            with pytest.raises(WhisperHostOwnsError):
                s05_transcribe._init_mlx_backend(settings)(tmp_path / "p1.wav", settings)

    def test_doctor_fetch_path_refuses_too(self, tmp_path, monkeypatch):
        from bristlenose.preflight import WhisperHostOwnsError
        from bristlenose.preflight.whisper import fetch_with_progress_lines

        monkeypatch.setenv("_BRISTLENOSE_WHISPER_HOST_OWNS", "1")
        monkeypatch.setenv("BRISTLENOSE_WHISPER_MODEL_DIR", str(tmp_path))
        with _on_backend("mlx"), patch("bristlenose.utils.hardware.detect_hardware"), patch(
            "bristlenose.preflight.whisper.cache_state", return_value="missing"
        ), patch("bristlenose.utils.package_install.ensure_hf_model") as fetch:
            with pytest.raises(WhisperHostOwnsError):
                fetch_with_progress_lines(_settings(), lambda _l: None)
        fetch.assert_not_called()

    def test_the_refusal_is_a_not_yet_not_a_failure(self) -> None:
        """Deferred is what the app re-runs on (the model landing); a type and a category, not
        English: the sentence is a locale string."""
        from bristlenose.events import CauseCategoryEnum
        from bristlenose.preflight import PreflightAbortedError, WhisperHostOwnsError
        from bristlenose.run_lifecycle import categorise_exception

        err = WhisperHostOwnsError("anything at all")
        assert isinstance(err, PreflightAbortedError)  # callers that catch the base still work
        assert categorise_exception(err).category == CauseCategoryEnum.DEFERRED
        # Not the --no-fetch refusal, which is the researcher's own setting and stays a failure.
        plain = categorise_exception(WhisperPreflightAbortedError("x is not in cache"))
        assert plain.category != CauseCategoryEnum.DEFERRED

    def test_the_message_is_its_own_key_and_takes_no_arguments(self) -> None:
        from bristlenose.i18n import t

        text = t("preflight.whisper.aborted_host_owns")
        assert text and "aborted_host_owns" not in text, "the key resolves"
        assert "--no-fetch" not in text and "{" not in text

    def test_doctor_reads_the_delivered_pack_and_refuses_a_bare_directory(
        self, tmp_path, monkeypatch
    ):
        from bristlenose.doctor import CheckStatus, check_whisper_model

        monkeypatch.setenv("BRISTLENOSE_WHISPER_MODEL_DIR", str(tmp_path))
        (tmp_path / "large-v3-turbo").mkdir()  # bare directory, no config or weights
        with _on_backend("mlx"), patch("bristlenose.utils.hardware.detect_hardware"), patch(
            "bristlenose.preflight.whisper.cache_state", return_value="missing"
        ):
            assert check_whisper_model(_settings()).status != CheckStatus.OK
        (tmp_path / "large-v3-turbo" / "config.json").write_text("{}", encoding="utf-8")
        (tmp_path / "large-v3-turbo" / "weights.safetensors").write_bytes(b"x" * (1024 * 1024))
        with _on_backend("mlx"), patch("bristlenose.utils.hardware.detect_hardware"):
            r = check_whisper_model(_settings())
        assert r.status == CheckStatus.OK and "delivered by the app" in r.detail
