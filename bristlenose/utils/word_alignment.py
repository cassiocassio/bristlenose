"""Word-timing alignment for mlx-whisper, in numpy: no numba, no scipy.

mlx-whisper times words with a dynamic-time-warping pass over cross-attention
weights (``mlx_whisper/timing.py``). It writes the DTW as a numba-compiled loop and
smooths the weights with ``scipy.signal.medfilt``, which is the only reason the Mac
sidecar carried numba, llvmlite (a 123 MB LLVM dylib) and scipy. These two functions
are drop-in replacements that return exactly what the originals return, pinned by
``tests/test_word_alignment.py``; :func:`patch_mlx_whisper_timing` swaps them in.

The DTW is the same recurrence filled one anti-diagonal at a time: every cell on
diagonal ``i + j = d`` reads only diagonals ``d - 1`` and ``d - 2``, so a diagonal is a
single vectorised step, and the arithmetic, the comparisons and the tie-breaking are
the original's. The running cost is float64: the original writes
``np.ones(..., dtype=np.float32) * np.inf``, which numba types as float64 (plain
numpy would keep float32, and near-ties then take a different path).
"""

from __future__ import annotations

import logging
import sys
import types
from typing import Any, cast

import numpy as np

logger = logging.getLogger(__name__)


def dtw_cpu(x: np.ndarray) -> np.ndarray:
    """``mlx_whisper.timing.dtw_cpu`` without numba: same path, same tie-breaking."""
    n, m = x.shape
    cost = np.full((n + 1, m + 1), np.inf, dtype=np.float64)  # float64, as numba types it
    trace = -np.ones((n + 1, m + 1), dtype=np.float32)
    cost[0, 0] = 0
    with np.errstate(invalid="ignore"):  # numba was silent on inf - inf; so are we
        _fill(cost, trace, x, n, m)
    return backtrace(trace)


def _fill(cost: np.ndarray, trace: np.ndarray, x: np.ndarray, n: int, m: int) -> None:
    for d in range(2, n + m + 1):
        i = np.arange(max(1, d - m), min(n, d - 1) + 1)
        j = d - i
        c0 = cost[i - 1, j - 1]
        c1 = cost[i - 1, j]
        c2 = cost[i, j - 1]
        pick0 = (c0 < c1) & (c0 < c2)
        pick1 = ~pick0 & (c1 < c0) & (c1 < c2)
        c = np.where(pick0, c0, np.where(pick1, c1, c2))
        cost[i, j] = x[i - 1, j - 1] + c
        trace[i, j] = np.where(pick0, 0, np.where(pick1, 1, 2))


def backtrace(trace: np.ndarray) -> np.ndarray:
    """``mlx_whisper.timing.backtrace``, unchanged but for the numba decorator."""
    i = trace.shape[0] - 1
    j = trace.shape[1] - 1
    trace[0, :] = 2
    trace[:, 0] = 1

    result = []
    while i > 0 or j > 0:
        result.append((i - 1, j - 1))

        if trace[i, j] == 0:
            i -= 1
            j -= 1
        elif trace[i, j] == 1:
            i -= 1
        elif trace[i, j] == 2:
            j -= 1
        else:
            raise ValueError("Unexpected trace[i, j]")

    out: np.ndarray = np.array(result)
    return cast(np.ndarray, out[::-1, :].T)


def median_filter(x: np.ndarray, filter_width: int) -> np.ndarray:
    """``mlx_whisper.timing.median_filter`` without scipy.

    The original reflect-pads, runs ``scipy.signal.medfilt`` with a ``(1, 1, w)`` kernel
    and slices the padding off, so every value it keeps is the median of a full window
    of real data. Sorting each window and taking the middle element gives that median
    (the width is odd), bit for bit, ties included.

    One boundary: a window holding NaN. medfilt's rank filter answers by its own
    selection order and this sorts NaN last, so the two can differ there. NaN reaches
    this only if every token's attention at a frame is identical (a zero-variance
    division), and the word times would mean nothing either way.
    """
    pad_width = filter_width // 2
    if x.shape[-1] <= pad_width:
        return x

    if (ndim := x.ndim) <= 2:
        x = x[None, None, :]

    assert filter_width > 0 and filter_width % 2 == 1, "`filter_width` should be an odd number"

    x = np.pad(x, ((0, 0), (0, 0), (pad_width, pad_width)), mode="reflect")
    windows = np.lib.stride_tricks.sliding_window_view(x.astype(np.float32), filter_width, axis=-1)
    result = np.sort(windows, axis=-1)[..., pad_width]
    if pad_width == 0:
        # The original slices ``[..., 0:-0]``, which is empty: width 1 returns nothing.
        # mlx-whisper always passes 7; kept so this stays a drop-in.
        result = result[..., :0]

    if ndim <= 2:
        result = result[0, 0]

    return result


def _stub(name: str, **attrs: Any) -> types.ModuleType:
    module = types.ModuleType(name)
    module.__dict__.update(attrs)
    return module


def _jit(*args: Any, **_kwargs: Any) -> Any:
    """Stands in for ``numba.jit`` at import: ``@jit`` and ``@jit(...)`` both return f."""
    if len(args) == 1 and callable(args[0]):
        return args[0]
    return lambda f: f


def _unavailable(*_args: Any, **_kwargs: Any) -> Any:
    raise RuntimeError("scipy is not bundled; mlx-whisper's median filter is replaced")


def _importable(name: str) -> bool:
    import importlib.util

    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def import_mlx_whisper() -> Any:
    """Import ``mlx_whisper`` with its alignment in numpy, whether or not numba and scipy exist.

    ``mlx_whisper.timing`` imports numba and scipy at module level. Where they are absent
    (the Mac sidecar excludes them), stand-ins are placed in ``sys.modules`` for the
    import only and removed straight after, so nothing else in the process can mistake
    them for the real packages. The two functions that used them are then replaced.

    Should a later mlx-whisper rename them, nothing is replaced: with numba and scipy
    installed (the CLI) its own versions run and a warning says so; without them (the
    sidecar) this raises, since the stand-ins cannot do the work.
    """
    needs_numpy = not (_importable("numba") and _importable("scipy"))
    stubs: dict[str, types.ModuleType] = {}
    if "mlx_whisper.timing" not in sys.modules:
        if not _importable("numba"):
            stubs["numba"] = _stub("numba", jit=_jit)
        if not _importable("scipy"):
            signal = _stub("scipy.signal", medfilt=_unavailable)
            stubs["scipy"] = _stub("scipy", signal=signal)
            stubs["scipy.signal"] = signal
    for name, module in stubs.items():
        sys.modules[name] = module
    try:
        import mlx_whisper
        import mlx_whisper.timing as timing
    finally:
        for name, module in stubs.items():
            if sys.modules.get(name) is module:
                del sys.modules[name]
    missing = [name for name in _REPLACED if not hasattr(timing, name)]
    if missing:
        if needs_numpy:
            raise RuntimeError(
                f"mlx-whisper's word timing has changed ({', '.join(missing)} missing), and "
                "this build has no numba or scipy to run its own: update "
                "bristlenose/utils/word_alignment.py for the new mlx-whisper"
            )
        logger.warning(
            "mlx-whisper word timing left as installed: %s not found", ", ".join(missing)
        )
        return mlx_whisper
    patch_mlx_whisper_timing(timing)
    return mlx_whisper


_REPLACED = ("dtw_cpu", "backtrace", "median_filter")


def patch_mlx_whisper_timing(timing: Any) -> None:
    """Point mlx-whisper's alignment at the numpy versions (idempotent).

    ``timing.dtw`` and ``timing.find_alignment`` look these names up in the module at
    call time, so replacing the module attributes is enough. The originals are kept on
    the module the first time, as ``_bristlenose_originals``, for the tests that compare.
    """
    if not hasattr(timing, "_bristlenose_originals"):
        timing._bristlenose_originals = {name: getattr(timing, name) for name in _REPLACED}
    timing.dtw_cpu = dtw_cpu
    timing.backtrace = backtrace
    timing.median_filter = median_filter
