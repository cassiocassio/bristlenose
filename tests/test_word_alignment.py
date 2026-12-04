"""The numpy word alignment is mlx-whisper's, without numba or scipy.

`bristlenose/utils/word_alignment.py` replaces the two functions in
`mlx_whisper/timing.py` that kept numba, llvmlite and scipy in the Mac sidecar. These
tests hold it to the originals: a plain-Python copy of the original loops everywhere
(Linux CI has no mlx), the real numba and scipy versions wherever they are installed,
and the import with numba and scipy absent, as in the sidecar, in a subprocess.
"""

from __future__ import annotations

import subprocess
import sys
import textwrap

import numpy as np
import pytest

from bristlenose.utils import word_alignment as wa


def _reference_dtw(x: np.ndarray) -> np.ndarray:
    """`mlx_whisper.timing.dtw_cpu` (0.4.3) as plain Python: the loops, unjitted.

    The cost is float64 because that is what numba makes of the original's
    ``np.ones(..., dtype=np.float32) * np.inf``. Unjitted numpy would keep float32,
    agree with a float32 port, and both would disagree with numba on near-ties.
    """
    n, m = x.shape
    cost = np.full((n + 1, m + 1), np.inf, dtype=np.float64)
    trace = -np.ones((n + 1, m + 1), dtype=np.float32)
    cost[0, 0] = 0
    for j in range(1, m + 1):
        for i in range(1, n + 1):
            c0 = cost[i - 1, j - 1]
            c1 = cost[i - 1, j]
            c2 = cost[i, j - 1]
            if c0 < c1 and c0 < c2:
                c, t = c0, 0
            elif c1 < c0 and c1 < c2:
                c, t = c1, 1
            else:
                c, t = c2, 2
            cost[i, j] = x[i - 1, j - 1] + c
            trace[i, j] = t
    return wa.backtrace(trace)


def _reference_median(x: np.ndarray, width: int) -> np.ndarray:
    """The median of each full window of the reflect-padded input, one window at a time."""
    pad = width // 2
    if x.shape[-1] <= pad:
        return x
    shaped = x if x.ndim > 2 else x[None, None, :]
    padded = np.pad(shaped, ((0, 0), (0, 0), (pad, pad)), mode="reflect").astype(np.float32)
    length = shaped.shape[-1]
    out = np.empty(shaped.shape, dtype=np.float32)
    for k in range(length):
        out[..., k] = np.median(padded[..., k : k + width], axis=-1)
    out = out[..., :0] if pad == 0 else out
    return out[0, 0] if x.ndim <= 2 else out


def _dtw_inputs() -> list[np.ndarray]:
    rng = np.random.default_rng(7)
    cases = [np.zeros((1, 1), np.float32), np.zeros((1, 9), np.float32), np.zeros((9, 1), np.float32)]
    for trial in range(120):
        n, m = int(rng.integers(1, 40)), int(rng.integers(1, 120))
        kind = trial % 4
        if kind == 0:
            cases.append(rng.standard_normal((n, m)).astype(np.float32))
        elif kind == 1:  # many exact ties: the tie-breaking order decides the path
            cases.append(rng.integers(-2, 3, (n, m)).astype(np.float32))
        elif kind == 2:
            cases.append(np.zeros((n, m), np.float32))
        else:  # float64 input
            cases.append(rng.standard_normal((n, m)))
    for _ in range(30):  # near-ties: where float32 and float64 accumulation part ways
        n, m = int(rng.integers(5, 40)), int(rng.integers(20, 120))
        noise = rng.standard_normal((n, m))
        cases.append((1000 + 1e-3 * noise).astype(np.float32))
        cases.append(1000 + 1e-3 * noise)
    return cases


def _full_window() -> np.ndarray:
    """One 30 s window's shape: about 220 text tokens by 1500 audio frames."""
    return np.random.default_rng(3).standard_normal((220, 1500)).astype(np.float32)


def _median_inputs() -> list[tuple[np.ndarray, int]]:
    rng = np.random.default_rng(11)
    cases = []
    for trial in range(90):
        width = int(rng.choice([1, 3, 5, 7, 9]))
        frames = int(rng.integers(1, 160))
        # 3-D is what mlx-whisper passes; 1-D is the original's other working path
        shape = [(int(rng.integers(1, 7)), int(rng.integers(1, 30)), frames), (frames,)][trial % 2]
        x = rng.standard_normal(shape).astype(np.float32)
        cases.append((np.round(x) if trial % 4 == 0 else x, width))
    return cases


def test_dtw_matches_the_original_loops():
    for x in [*_dtw_inputs(), _full_window()]:
        want, got = _reference_dtw(x.copy()), wa.dtw_cpu(x.copy())
        assert got.dtype == want.dtype and got.shape == want.shape
        assert np.array_equal(got, want), x.shape


def test_median_filter_matches_a_window_by_window_median():
    for x, width in _median_inputs():
        want, got = _reference_median(x.copy(), width), wa.median_filter(x.copy(), width)
        assert got.dtype == want.dtype and got.shape == want.shape, (x.shape, width)
        assert np.array_equal(got, want), (x.shape, width)


def test_width_one_returns_nothing_like_the_original():
    """The original slices ``[..., 0:-0]``; mlx-whisper always passes 7, but drop-in means drop-in."""
    assert wa.median_filter(np.ones((2, 3, 10), np.float32), 1).shape == (2, 3, 0)


def test_a_2d_input_raises_like_the_original():
    """The original's 2-D branch pads a 4-D array with a 3-axis pad and raises; same here."""
    with pytest.raises(ValueError):
        wa.median_filter(np.ones((5, 40), np.float32), 7)


def test_a_nan_window_is_the_documented_boundary_and_does_not_raise():
    """NaN is where scipy's rank filter and a sort may disagree (see the docstring); only
    that the call completes and keeps its shape is promised."""
    x = np.array([[[1, np.nan, 3, 2, 5, 4, 0]]], np.float32)
    assert wa.median_filter(x, 3).shape == x.shape


def test_matches_the_real_numba_and_scipy_versions_where_installed():
    pytest.importorskip("numba")
    pytest.importorskip("scipy")
    timing = pytest.importorskip("mlx_whisper.timing")
    # Once stage 5 has run in this process the module is patched; the originals are kept.
    originals = getattr(timing, "_bristlenose_originals", None) or {
        "dtw_cpu": timing.dtw_cpu,
        "median_filter": timing.median_filter,
    }
    original_dtw, original_median = originals["dtw_cpu"], originals["median_filter"]
    assert original_dtw is not wa.dtw_cpu and original_median is not wa.median_filter
    # The original numba `dtw_cpu` looks `backtrace` up in its module when it compiles: with
    # the module patched (stage 5 ran earlier in this process), numba would meet the numpy
    # `backtrace` and fail to type it. So the originals go back for the comparison.
    patched = {name: getattr(timing, name) for name in originals}
    for name, fn in originals.items():
        setattr(timing, name, fn)
    try:
        for x in [*_dtw_inputs(), _full_window()]:
            assert np.array_equal(original_dtw(x.copy()), wa.dtw_cpu(x.copy())), x.shape
        for x, width in _median_inputs():
            want, got = original_median(x.copy(), width), wa.median_filter(x.copy(), width)
            assert want.dtype == got.dtype and np.array_equal(want, got), (x.shape, width)
    finally:
        for name, fn in patched.items():
            setattr(timing, name, fn)


_WITHOUT_NUMBA_OR_SCIPY = textwrap.dedent(
    """
    import importlib.abc, sys

    class Refuse(importlib.abc.MetaPathFinder):
        def find_spec(self, name, path=None, target=None):
            if name.split(".")[0] in ("numba", "llvmlite", "scipy"):
                raise ModuleNotFoundError(name)
            return None

    sys.meta_path.insert(0, Refuse())
    try:
        import mlx_whisper  # noqa: F401
    except ModuleNotFoundError:
        print("bare-import-fails")
    for name in [n for n in sys.modules if n.startswith("mlx_whisper")]:
        del sys.modules[name]

    from bristlenose.utils import word_alignment as wa
    mlx_whisper = wa.import_mlx_whisper()
    import mlx_whisper.timing as timing
    left = sorted(n for n in sys.modules if n.split(".")[0] in ("numba", "llvmlite", "scipy"))
    print("stubs-left", left)
    print("patched", timing.dtw_cpu is wa.dtw_cpu and timing.median_filter is wa.median_filter
          and timing.backtrace is wa.backtrace)
    print("transcribe", callable(mlx_whisper.transcribe))
    import numpy as np
    x = np.random.default_rng(5).standard_normal((30, 200)).astype(np.float32)
    path = timing.dtw(x)
    print("dtw-runs", path.shape[0] == 2 and path.shape[1] >= 200)
    print("median-runs", timing.median_filter(np.ones((2, 30, 200), np.float32), 7).shape)
    """
)


def test_imports_and_patches_without_numba_or_scipy_as_in_the_sidecar():
    """The sidecar excludes numba, llvmlite and scipy. Blocked here in a fresh process, so
    no other test sees a re-imported mlx_whisper."""
    pytest.importorskip("mlx_whisper")
    out = subprocess.run(
        [sys.executable, "-c", _WITHOUT_NUMBA_OR_SCIPY],
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert out.returncode == 0, out.stderr[-2000:]
    lines = out.stdout.splitlines()
    assert "bare-import-fails" in lines  # the blocker works, so the shim is what made it import
    assert "stubs-left []" in lines  # no stand-in outlives the import
    assert "patched True" in lines
    assert "transcribe True" in lines
    assert "dtw-runs True" in lines  # the alignment itself runs with numba and scipy absent
    assert "median-runs (2, 30, 200)" in lines


def test_stage_five_imports_mlx_whisper_through_the_shim(monkeypatch):
    """Pin the caller: a bare ``import mlx_whisper`` in stage 5 would fail in the sidecar."""
    pytest.importorskip("mlx_whisper")
    from bristlenose.stages import s05_transcribe

    calls = []
    real = wa.import_mlx_whisper

    def spy():
        calls.append(1)
        return real()

    monkeypatch.setattr(wa, "import_mlx_whisper", spy)
    from bristlenose.config import BristlenoseSettings

    s05_transcribe._init_mlx_backend(BristlenoseSettings())
    assert calls, "stage 5 imported mlx_whisper without import_mlx_whisper()"
    import mlx_whisper.timing as timing

    assert timing.dtw_cpu is wa.dtw_cpu  # and the alignment it then uses is the numpy one


def test_upstream_still_has_the_shape_we_replace():
    """A newer mlx-whisper that renames or inlines these fails here first, not in a run."""
    timing = pytest.importorskip("mlx_whisper.timing")
    import inspect

    for name in wa._REPLACED:
        assert hasattr(timing, name), name
    assert "dtw_cpu(" in inspect.getsource(timing.dtw)
    assert "median_filter(" in inspect.getsource(timing.find_alignment)
    assert "dtw(" in inspect.getsource(timing.find_alignment)


def test_a_renamed_upstream_is_left_alone_where_numba_exists(monkeypatch, caplog):
    timing = pytest.importorskip("mlx_whisper.timing")
    monkeypatch.setattr(wa, "_REPLACED", (*wa._REPLACED, "renamed_upstream"))
    monkeypatch.setattr(wa, "_importable", lambda _name: True)
    before = timing.dtw_cpu
    with caplog.at_level("WARNING", logger="bristlenose.utils.word_alignment"):
        wa.import_mlx_whisper()
    assert timing.dtw_cpu is before  # nothing replaced
    assert "renamed_upstream" in caplog.text


def test_a_renamed_upstream_fails_clearly_without_numba(monkeypatch):
    pytest.importorskip("mlx_whisper.timing")
    monkeypatch.setattr(wa, "_REPLACED", (*wa._REPLACED, "renamed_upstream"))
    monkeypatch.setattr(wa, "_importable", lambda _name: False)
    with pytest.raises(RuntimeError, match="renamed_upstream missing"):
        wa.import_mlx_whisper()
