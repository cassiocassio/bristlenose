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


# ---------------------------------------------------------------------------
# Length fits (schema 2, 8 Dec 2026)
# ---------------------------------------------------------------------------


def test_a_session_fit_is_a_line_through_three_lengths() -> None:
    regen = _load()
    fixed, rate = regen.fit_line([1.0, 2.0, 4.0], [1500, 2500, 4500], study=False)
    assert (fixed, rate) == (500, 1000)


def test_a_session_fit_resists_a_call_logged_with_part_of_its_output() -> None:
    """A call that stalled to the deadline and was redone in halves is logged with
    a fraction of its output; least squares let two of those double every short
    session's forecast. The median line ignores them."""
    regen = _load()
    xs = [1.0, 2.0, 3.0, 4.0, 5.0, 16.0]
    ys = [1500, 2500, 3500, 4500, 5500, 3000]  # the last one lost most of its output
    fixed, rate = regen.fit_line(xs, ys, study=False)
    assert (fixed, rate) == (500, 1000)


def test_too_few_sessions_or_one_length_is_the_median_with_no_slope() -> None:
    regen = _load()
    assert regen.fit_line([1.0, 9.0], [100, 900], study=False) == (500, 0)
    assert regen.fit_line([3.0, 3.0, 3.0], [100, 300, 200], study=False) == (200, 0)


def test_a_negative_slope_is_the_median_and_a_negative_intercept_goes_through_zero() -> None:
    regen = _load()
    assert regen.fit_line([1.0, 2.0, 3.0], [300, 200, 100], study=False) == (200, 0)
    fixed, rate = regen.fit_line([1.0, 2.0, 3.0], [100, 1100, 2100], study=False)
    assert fixed == 0
    assert rate == 550  # median of 100, 550, 700


def test_a_study_stage_with_one_study_length_is_in_proportion_to_it() -> None:
    regen = _load()
    assert regen.fit_line([10.0], [5000], study=True) == (0, 500)
    assert regen.fit_line([10.0, 30.0], [6000, 16000], study=True) == (1000, 500)


def _study_rows() -> list[dict]:
    """One run of a two-session study: p1 is 1,000 tokens long, p2 3,000."""
    lengths = {"s1": 1000.0, "p1": 1000.0, "s2": 3000.0, "p2": 3000.0}

    def row(stage: str, sid: str | None, inp: int, out: int) -> dict:
        r = _row("gemini-4-hydrogen", "x", "0", stage, out)
        r.update({
            "gen_ai.usage.input_tokens": inp, "session_id": sid, "run_id": "r1",
            "_lengths": lengths, "_log": "trial/.bristlenose/llm-calls.jsonl",
        })
        return r

    return [
        row("s09_quote_extraction", "p1", 2000, 200),
        row("s09_quote_extraction", "p2", 2000, 300),  # p2 in two calls: summed
        row("s09_quote_extraction", "p2", 2000, 300),
        row("s11b_discussion", None, 900, 90),
        row("s11b_discussion", None, 900, 90),
    ]


def test_cohorts_carry_a_fit_per_session_and_per_study() -> None:
    regen = _load()
    rows = {
        (c["model_family"], c["stage_id"]): c for c in regen.build_cohorts(_study_rows(), 1)
    }
    s09 = rows[("gemini-hydrogen", "s09_quote_extraction")]
    assert s09["length_basis"] == "session"
    assert s09["length_sample_count"] == 2  # two sessions, three calls
    # Two sessions: the median of their totals (2,000 and 4,000), no slope.
    assert (s09["input_tokens_fixed"], s09["input_tokens_per_1k"]) == (3000, 0)
    s11b = rows[("gemini-hydrogen", "s11b_discussion")]
    assert s11b["length_basis"] == "study"
    # One run of a 4,000-token study made 1,800 input tokens: 450 per 1k.
    assert (s11b["input_tokens_fixed"], s11b["input_tokens_per_1k"]) == (0, 450)


def test_the_output_carries_no_length_and_no_private_key() -> None:
    import json

    import pytest

    regen = _load()
    cohorts = regen.build_cohorts(_study_rows(), 1)
    blob = json.dumps(cohorts)
    assert "_lengths" not in blob and "_log" not in blob
    for value in ("1000.0", "3000.0", "4000.0"):
        assert value not in blob
    regen.assert_no_identifiers({"cohorts": cohorts})
    with pytest.raises(AssertionError):
        regen.assert_no_identifiers({"cohorts": [{**cohorts[0], "min_length": 1}]})


def test_a_run_whose_transcripts_are_missing_counts_in_the_median_only() -> None:
    regen = _load()
    rows = _study_rows()
    for r in rows:
        r["_lengths"] = {}
    [c] = [c for c in regen.build_cohorts(rows, 1)
           if c["model_family"] == "gemini-hydrogen" and c["stage_id"].startswith("s09")]
    assert c["sample_count"] == 3
    assert "length_basis" not in c


def test_lengths_are_read_from_the_transcripts_beside_the_log(tmp_path) -> None:
    regen = _load()
    run = tmp_path / "study"
    (run / ".bristlenose").mkdir(parents=True)
    (run / "transcripts-raw").mkdir()
    (run / "transcripts-raw" / "s1.txt").write_text(
        "# Transcript: s1\n\n[00:01] [m1] " + "abcd" * 100 + "\n\n[00:05] [p1] " + "abcd" * 300,
        encoding="utf-8",
    )
    log = run / ".bristlenose" / "llm-calls.jsonl"
    log.write_text("", encoding="utf-8")
    assert regen.session_lengths(log) == {"s1": 400, "p1": 400}


def test_excluded_logs_are_not_read(tmp_path) -> None:
    import json

    regen = _load()
    for name in ("keep", "hyd-high"):
        d = tmp_path / name / ".bristlenose"
        d.mkdir(parents=True)
        r = _row("gemini-4-hydrogen", "x", "0", "s09_quote_extraction", 1)
        r.update({"outcome": "ok", "usage_source": "reported"})
        (d / "llm-calls.jsonl").write_text(json.dumps(r) + "\n", encoding="utf-8")
    assert len(regen.load_rows([tmp_path])) == 2
    assert len(regen.load_rows([tmp_path], ("hyd-high",))) == 1


def test_pooled_merge_replaces_only_the_pooled_rows() -> None:
    regen = _load()
    existing = [
        {"stage_id": "s09_quote_extraction", "model_family": "*", "model_major": "*",
         "median_input_tokens": 3, "median_output_tokens": 2, "sample_count": 9},
        {"stage_id": "s09_quote_extraction", "model_family": "claude-sonnet", "model_major": "4",
         "median_input_tokens": 4, "median_output_tokens": 3, "sample_count": 9},
    ]
    rows = [_row("gemini-4-hydrogen", "x", "0", "s09_quote_extraction", 20000)
            for _ in range(3)]
    merged = regen.merge_into(existing, regen.build_cohorts(rows, 3), pooled=True)
    by_key = {(c["model_family"], c["model_major"]): c for c in merged}
    assert by_key[("*", "*")]["median_output_tokens"] == 20000
    assert by_key[("claude-sonnet", "4")] == existing[1]
    assert ("gemini-hydrogen", "4") not in by_key
