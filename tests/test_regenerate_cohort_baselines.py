"""`scripts/regenerate-cohort-baselines.py`: re-keying old rows, and `--merge`.

The script is what puts a model's measured token use into the shipped forecast,
so two of its rules decide whether a new user's estimate is right: a row's
cohort key comes from today's normaliser, not the one its run had, and a merge
adds the measured families without re-pricing anyone else.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

_SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "regenerate-cohort-baselines.py"


def _load():
    spec = importlib.util.spec_from_file_location("regenerate_cohort_baselines", _SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _row(model: str, stored_family: str, stored_major: str, stage: str, out: int) -> dict:
    return {
        "gen_ai.system": "google",
        "gen_ai.request.model": model,
        "gen_ai.response.model": model,
        "model_family": stored_family,
        "model_major": stored_major,
        "stage": stage,
        "prompt_id": "p",
        "prompt_version": "1.0.0",
        "gen_ai.usage.input_tokens": 1000,
        "gen_ai.usage.output_tokens": out,
    }


def test_old_rows_take_todays_cohort_key() -> None:
    """Hydrogen rows written before the normaliser knew the name say
    ("gemini-4-hydrogen", "0"); the forecast looks up ("gemini-hydrogen", "4")."""
    regen = _load()
    rows = [_row("gemini-4-hydrogen", "gemini-4-hydrogen", "0", "s09_quote_extraction", 2000)
            for _ in range(3)]
    keys = {(c["model_family"], c["model_major"]) for c in regen.build_cohorts(rows, 3)}
    assert ("gemini-hydrogen", "4") in keys
    assert ("gemini-4-hydrogen", "0") not in keys


def test_merge_adds_the_measured_family_and_leaves_everything_else() -> None:
    regen = _load()
    existing = [
        {"stage_id": "s09_quote_extraction", "model_family": "*", "model_major": "*",
         "median_input_tokens": 3, "median_output_tokens": 2, "sample_count": 9},
        {"stage_id": "s09_quote_extraction", "model_family": "claude-sonnet", "model_major": "4",
         "median_input_tokens": 4, "median_output_tokens": 3, "sample_count": 9},
        {"stage_id": "s09_quote_extraction", "model_family": "gemini-hydrogen",
         "model_major": "4", "median_input_tokens": 1, "median_output_tokens": 1,
         "sample_count": 3},
    ]
    rows = [_row("gemini-4-hydrogen", "x", "0", "s09_quote_extraction", 20000)
            for _ in range(3)]
    merged = regen.merge_into(existing, regen.build_cohorts(rows, 3))

    by_key = {(c["model_family"], c["model_major"]): c for c in merged}
    # Untouched: the pooled cohort (not re-priced as Gemini) and another family.
    assert by_key[("*", "*")] == existing[0]
    assert by_key[("claude-sonnet", "4")] == existing[1]
    # Replaced, not duplicated: one row per stage for the measured family.
    assert by_key[("gemini-hydrogen", "4")]["median_output_tokens"] == 20000
    assert len(merged) == 3
