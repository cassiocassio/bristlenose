"""LLM pricing estimates for token usage reporting.

Prices are approximate and may be outdated — users see a verification link
in the CLI output so they can check current rates. The estimate is honest
by construction: see ``cost_usd_estimate`` in ``bristlenose/events.py``
and the design-pipeline-resilience.md cost discussion.

Pre-run forecast (``estimate_pipeline_cost``) is data-driven (Slice C):
it reads the project's own ``llm-calls.jsonl`` for cohort medians, falls
back to shipped baselines in ``cohort-baselines.json``, and returns
``None`` when neither matches. Set ``BRISTLENOSE_LLM_FORECAST=legacy`` to
short-circuit to the pre-Slice-C constant.

Since 8 Dec 2026 it also reads interview length. A shipped row may carry a
fixed part and a rate per 1,000 estimated tokens of spoken text
(``session_length_tokens``), and a caller that knows its sessions' lengths
gets fixed + rate x length per stage instead of one median per session. See
``docs/design-cost-forecast-phase1.md`` § "Length".
"""

from __future__ import annotations

import json
import os
import re
import statistics
from collections import defaultdict
from collections.abc import Sequence
from functools import lru_cache
from pathlib import Path
from typing import Any

from .cohort_normalise import normalise_model
from .telemetry import iter_rows

# Bump when any rate changes — stamped onto every cost-bearing event so a
# future reader can recompute against a newer table.
PRICE_TABLE_VERSION = "2026-11-16"
CURRENCY = "USD"

# Pricing per million tokens: (input_rate_usd, output_rate_usd).
PRICING: dict[str, tuple[float, float]] = {
    # Anthropic (Claude). The three 5.5 rows (added 16 Nov 2026) are from the
    # Claude API skill's model table, cached 3 Nov 2026 (input / output per MTok:
    # Fable 5.2 $8/$40, Opus 5.5 $4/$20, Sonnet 5.5 $2/$10). Checked against
    # Anthropic's published pricing page on 19 Nov 2026: all three match.
    # Haiku 5.5 is deliberately absent: its price
    # is tiered on prompt size ($0.10/$0.50 up to 100K tokens, $0.50/$2.50 beyond),
    # which a flat pair would misstate for long prompts.
    "claude-fable-5-2": (8.0, 40.0),
    "claude-opus-5-5": (4.0, 20.0),
    "claude-sonnet-5-5": (2.0, 10.0),
    "claude-sonnet-5": (2.0, 10.0),
    "claude-opus-5": (5.0, 25.0),
    "claude-haiku-4-5-20251001": (1.0, 5.0),
    # Legacy — kept because a user pinned to one in Settings still needs a
    # cost estimate. `estimate_cost` returns None for anything unlisted, so a
    # missing row is a silently absent feature, not an error.
    "claude-sonnet-4-6": (3.0, 15.0),
    "claude-opus-4-8": (5.0, 25.0),
    "claude-sonnet-4-20250514": (3.0, 15.0),
    "claude-haiku-3-5-20241022": (0.80, 4.0),
    # OpenAI (ChatGPT) — verified against developers.openai.com/api/docs/models
    # on 2026-09-04; the GPT-6 rows and the 5.6-sol fix against the pricing
    # page on 2026-12-05 (standard tier). 5.6-sol read $4/$20 until then,
    # a Fast-tier figure for another model; the page says $5/$30.
    "gpt-6.2-astra": (8.0, 40.0),
    "gpt-6.2-sol": (2.0, 10.0),
    "gpt-6.1-terra": (1.0, 5.0),
    "gpt-6-luna": (0.10, 0.50),
    "gpt-6-astra": (10.0, 50.0),
    "gpt-5.6-sol": (5.0, 30.0),
    "gpt-5.6-terra": (2.0, 12.0),
    "gpt-5.6-luna": (0.20, 1.20),
    # Legacy — still selectable, and still the Azure picker's list.
    "gpt-4o": (2.50, 10.0),
    "gpt-4o-mini": (0.15, 0.60),
    # Google (Gemini). Verified against aistudio.google.com/docs/pricing
    # on 2026-09-04 — the 2.5-flash row was wrong in BOTH directions ($0.15/
    # $3.50 recorded against an actual $0.30/$2.50), so every Gemini cost
    # estimate has been understating input and overstating output.
    #
    # NOTE the 3.x rows are PROMOTIONAL through 2026-12-31 and roughly double
    # on 2027-01-01 (3.8-flash goes to $1.50/$7.50). Re-check at the turn of
    # the year rather than trusting these.
    # 4-hydrogen is not promotional: $1.50/$7.50 in AI Studio's own model
    # picker, 2 Dec 2026, the same per-token price 3.8-flash moves to.
    "gemini-4-hydrogen": (1.50, 7.50),
    "gemini-2.5-flash": (0.30, 2.50),
    "gemini-2.5-pro": (1.25, 10.0),
    "gemini-3.8-flash": (0.75, 3.75),
    "gemini-3.7-flash": (0.75, 3.75),
    "gemini-3.6-flash": (0.75, 3.75),
    "gemini-3.5-flash": (1.50, 9.00),
    "gemini-3.5-flash-lite": (0.30, 2.50),
}

# Mirrors PRICING — provider lookup for cohort key resolution.
_MODEL_PROVIDER: dict[str, str] = {
    "claude-fable-5-2": "anthropic",
    "claude-opus-5-5": "anthropic",
    "claude-sonnet-5-5": "anthropic",
    "claude-sonnet-5": "anthropic",
    "claude-opus-5": "anthropic",
    "claude-haiku-4-5-20251001": "anthropic",
    "claude-sonnet-4-6": "anthropic",
    "claude-opus-4-8": "anthropic",
    "claude-sonnet-4-20250514": "anthropic",
    "claude-haiku-3-5-20241022": "anthropic",
    "gpt-6.2-astra": "openai",
    "gpt-6.2-sol": "openai",
    "gpt-6.1-terra": "openai",
    "gpt-6-luna": "openai",
    "gpt-6-astra": "openai",
    "gpt-5.6-sol": "openai",
    "gpt-5.6-terra": "openai",
    "gpt-5.6-luna": "openai",
    "gpt-4o": "openai",
    "gpt-4o-mini": "openai",
    "gemini-4-hydrogen": "google",
    "gemini-2.5-flash": "google",
    "gemini-2.5-pro": "google",
    "gemini-3.8-flash": "google",
    "gemini-3.7-flash": "google",
    "gemini-3.6-flash": "google",
    "gemini-3.5-flash": "google",
    "gemini-3.5-flash-lite": "google",
}

PRICING_URLS: dict[str, str] = {
    "anthropic": "https://platform.claude.com/docs/en/about-claude/pricing",
    "openai": "https://developers.openai.com/api/docs/pricing",
    "azure": "https://azure.microsoft.com/en-us/pricing/details/azure-openai/",
    "google": "https://aistudio.google.com/docs/pricing",
    # Local provider has no pricing — models are free
}

# Pre-Slice-C hardcoded constant. Retained as kill switch behind
# ``BRISTLENOSE_LLM_FORECAST=legacy``. Remove in Phase 2.
_LEGACY_TOKENS_PER_SESSION: tuple[int, int] = (17_000, 10_000)

_BASELINES_PATH = Path(__file__).parent / "cohort-baselines.json"

# Minimum sample size before a local-cohort cell is trusted over the
# shipped baseline. Three is enough to compute a non-degenerate median
# while still being conservative.
#
# It applies to PER-SESSION stages only. A per-run stage (s10, s11) issues
# exactly one call per run by construction, so demanding three samples
# demands three runs of the same project — and because an under-sampled
# bucket used to veto the whole forecast, a single-run project could never
# use its own data no matter how many sessions it had. Measured 21 Sep 2026
# on the FOSSDA log: 39 well-sampled per-session rows thrown away because
# s10 and s11 had one row each, which is all they will ever have.
_LOCAL_N_THRESHOLD = 3

# Per-run stages need one sample, because one is the whole population.
_PER_RUN_N_THRESHOLD = 1

# Cohort key used when no family-specific baseline matches. Token usage is
# driven by the transcript and the prompt schema far more than by the model,
# so a pooled median is a better answer than no answer at all — which is
# what every unseen model got before 21 Sep 2026, including three of the
# four cloud providers' current defaults.
_GENERIC_COHORT = "*"


#: A transcript line's ``[00:02] [p1] (Name) `` prefix: timecode, speaker code,
#: optional label. Not speech, so not counted in a session's length.
_LINE_PREFIX = re.compile(r"^\[[0-9:]+\]\s*(\[[^\]]+\]\s*)?(\([^)]*\)\s*)?")


def session_length_tokens(text: str) -> float:
    """A session's length in estimated tokens of spoken text.

    One token per four characters, and one per character of a script written
    without spaces (kana, Han, Thai: the class ``reading_length`` uses). Words
    would call a Japanese session of 1,000 tokens 194 words; characters alone
    would call it a quarter of its size. Measured on s08 prompts, 7 Dec 2026:
    Latin text is 0.24-0.28 tokens a character on all three providers, Japanese
    0.90-0.95, so this one number tracks every provider's prompt within a few
    percent.
    """
    from bristlenose.stages.s06_merge_transcript import _NO_SPACE_CHAR

    no_space = len(_NO_SPACE_CHAR.findall(text))
    return (len(text) - no_space) / 4 + no_space


def transcript_file_length(path: Path) -> float | None:
    """``session_length_tokens`` of a transcript ``.txt`` on disk.

    Skips the ``#`` header and each line's timecode, code and label, so the
    figure matches one taken from the segments before the file was written.
    ``None`` when the file cannot be read.
    """
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    speech = "".join(
        _LINE_PREFIX.sub("", line)
        for line in lines
        if line.strip() and not line.startswith("#")
    )
    return session_length_tokens(speech)


def estimate_cost(
    model: str, input_tokens: int, output_tokens: int,
) -> float | None:
    """Return estimated cost in USD, or None if model not in pricing table."""
    if model not in PRICING:
        return None
    inp_rate, out_rate = PRICING[model]
    return (input_tokens * inp_rate + output_tokens * out_rate) / 1_000_000


@lru_cache(maxsize=1)
def _load_baselines() -> list[dict[str, Any]]:
    """Load shipped cohort baselines. Cached for the process lifetime."""
    try:
        raw = _BASELINES_PATH.read_text(encoding="utf-8")
    except OSError:
        return []
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return []
    cohorts = data.get("cohorts", [])
    return cohorts if isinstance(cohorts, list) else []


def _baseline_lookup(family: str, major: str) -> list[dict[str, Any]]:
    """Return one baseline row per stage for the nearest matching cohort.

    Resolution is widest-last, and returns at most one row per ``stage_id``
    so a family carrying two majors cannot double-count a stage:

      1. exact ``(family, major)``;
      2. same ``family``, nearest major (prefer the highest below the one
         asked for, else the lowest above it);
      3. the pooled ``("*", "*")`` cohort.

    A stage the matched cohort has no row for is filled from the pooled
    cohort, so a family measured on ``analyze`` runs (no ``s05b``) still
    forecasts the speaker pass a full ``run`` makes.

    Step 2 exists because a model generation bump does not change how many
    tokens a transcript is. ``claude-sonnet-5`` is priced but unseen, and
    before this it forecast ``None`` while ``claude-sonnet-4`` rows sat in
    the same file. Step 3 covers a family we have never measured at all,
    such as ``gpt-5.6-terra`` before 5 Dec 2026, when it was the ChatGPT
    default.
    """
    rows = _load_baselines()

    generic = [
        row for row in rows
        if row.get("model_family") == _GENERIC_COHORT
    ]

    exact = [
        row for row in rows
        if row.get("model_family") == family and row.get("model_major") == major
    ]
    if exact:
        return _one_row_per_stage(exact + generic)

    same_family = [row for row in rows if row.get("model_family") == family]
    if same_family:
        nearest = _nearest_major(same_family, major)
        if nearest is not None:
            return _one_row_per_stage(
                [row for row in same_family if row.get("model_major") == nearest]
                + generic,
            )

    return _one_row_per_stage(generic)


def _one_row_per_stage(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Collapse to the first row seen per ``stage_id``.

    A forecast sums across stages, so two rows for one stage would silently
    bill it twice.
    """
    seen: dict[str, dict[str, Any]] = {}
    for row in rows:
        stage_id = str(row.get("stage_id", ""))
        if stage_id and stage_id not in seen:
            seen[stage_id] = row
    return list(seen.values())


def _nearest_major(rows: list[dict[str, Any]], major: str) -> str | None:
    """Pick the closest available major: highest below, else lowest above."""
    try:
        want = int(major)
    except (TypeError, ValueError):
        return None
    available: set[int] = set()
    for row in rows:
        try:
            available.add(int(str(row.get("model_major"))))
        except (TypeError, ValueError):
            continue
    if not available:
        return None
    below = [m for m in available if m <= want]
    return str(max(below)) if below else str(min(available))


def _scan_local_jsonl(
    run_dir: Path, family: str, major: str,
) -> dict[str, dict[str, Any]]:
    """Aggregate local JSONL rows into per-stage cohort buckets.

    Returns a dict keyed by ``stage_id`` containing:
      - ``input_tokens``: list[int] of observed values
      - ``output_tokens``: list[int]
      - ``per_session``: bool — True if any row had a non-null session_id

    Only includes pipeline-stage rows (``stage.startswith("s")``) — excludes
    serve-mode autocode rows that would inflate the next pre-run estimate.
    Only includes rows with usage_source == "reported" (skip rows where the
    provider didn't return token counts).
    """
    buckets: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"input_tokens": [], "output_tokens": [], "per_session": False},
    )
    for row in iter_rows(run_dir):
        if row.get("model_family") != family or row.get("model_major") != major:
            continue
        stage = row.get("stage")
        # Accept pipeline-stage rows only (e.g. "s05b_identify_speakers",
        # "s09_quote_extraction"); reject serve-mode rows like
        # "serve_autocode" which would inflate the next pre-run estimate.
        if not isinstance(stage, str) or len(stage) < 2 or stage[0] != "s" \
                or not stage[1].isdigit():
            continue
        if row.get("usage_source") != "reported":
            continue
        in_tok = row.get("gen_ai.usage.input_tokens")
        out_tok = row.get("gen_ai.usage.output_tokens")
        if not isinstance(in_tok, int) or not isinstance(out_tok, int):
            continue
        bucket = buckets[stage]
        bucket["input_tokens"].append(in_tok)
        bucket["output_tokens"].append(out_tok)
        if row.get("session_id") is not None or _is_per_session_stage(stage):
            bucket["per_session"] = True
    return dict(buckets)


def _forecast_from_local(
    buckets: dict[str, dict[str, Any]], n_sessions: int,
) -> tuple[int, int] | None:
    """Sum per-stage medians; multiply per-session stages by n_sessions.

    Returns ``(total_input_tokens, total_output_tokens)``, or ``None`` when
    no bucket clears its threshold.

    The threshold is per-bucket and depends on the stage's cardinality:
    ``_LOCAL_N_THRESHOLD`` for a per-session stage, ``_PER_RUN_N_THRESHOLD``
    for a per-run one. A bucket that misses its threshold is **skipped**
    rather than vetoing the forecast — the caller tops the result up from
    the shipped baseline for whichever stages the local data could not
    speak for, so one thin cell no longer discards every good one.
    """
    if not buckets:
        return None
    covered = _local_covered_stages(buckets)
    if not covered:
        return None
    total_in = 0
    total_out = 0
    for stage_id in covered:
        bucket = buckets[stage_id]
        med_in = int(statistics.median(bucket["input_tokens"]))
        med_out = int(statistics.median(bucket["output_tokens"]))
        multiplier = n_sessions if bucket["per_session"] else 1
        total_in += med_in * multiplier
        total_out += med_out * multiplier
    return total_in, total_out


def _local_covered_stages(buckets: dict[str, dict[str, Any]]) -> set[str]:
    """Stage ids whose local bucket cleared its threshold.

    The single place the threshold rule lives — ``_forecast_from_local``
    sums exactly these stages and ``estimate_pipeline_cost`` skips exactly
    these when topping up from the shipped baseline, so the two cannot
    disagree about which stage the local data spoke for.
    """
    covered: set[str] = set()
    for stage_id, bucket in buckets.items():
        threshold = (
            _LOCAL_N_THRESHOLD if bucket["per_session"] else _PER_RUN_N_THRESHOLD
        )
        if len(bucket["input_tokens"]) >= threshold:
            covered.add(stage_id)
    return covered


# Stages whose calls grow with the number of sessions. Everything else is
# per-run. s11b (the discussion lens) carries no session id, but after one
# consolidate call it routes quotes in batches of 25, so its calls track the
# quotes: 9, 13 and 3 calls on 10, 10 and 2 FOSSDA sessions (2 Dec 2026).
# Billed once per run, it forecast one call where a run makes about one per
# session.
_PER_SESSION_STAGE_PREFIXES = ("s05b", "s08", "s09", "s11b", "s11c")


def _is_per_session_stage(stage_id: str) -> bool:
    return str(stage_id).startswith(_PER_SESSION_STAGE_PREFIXES)


_RATE_KEYS = (
    "input_tokens_fixed", "input_tokens_per_1k",
    "output_tokens_fixed", "output_tokens_per_1k",
)


def _row_rate(row: dict[str, Any]) -> tuple[str, float, float, float, float] | None:
    """A row's length fit, ``(basis, in_fixed, in_per_1k, out_fixed, out_per_1k)``.

    ``basis`` is ``"session"`` (the stage's tokens for one session, against
    that session's length) or ``"study"`` (the stage's tokens for a whole run,
    against the study's total). ``None`` for a row fitted before 8 Dec 2026,
    or one with too little data to fit: it is priced by its median.
    """
    basis = row.get("length_basis")
    if basis not in ("session", "study"):
        return None
    values: list[float] = []
    for key in _RATE_KEYS:
        value = row.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
            return None
        values.append(float(value))
    in_fixed, in_rate, out_fixed, out_rate = values
    return basis, in_fixed, in_rate, out_fixed, out_rate


def _rated_stages(baseline_rows: list[dict[str, Any]]) -> set[str]:
    """Stages whose shipped row can be priced by length."""
    return {
        str(row.get("stage_id", "")) for row in baseline_rows
        if _row_rate(row) is not None
    }


def _forecast_from_baselines(
    baseline_rows: list[dict[str, Any]],
    n_sessions: int,
    skip_stages: set[str] | None = None,
    session_lengths: Sequence[float] | None = None,
    study_length: float | None = None,
) -> tuple[int, int] | None:
    """Sum baseline tokens per stage, by length where the row and caller allow.

    With ``session_lengths`` (one per session priced, in
    ``session_length_tokens``) a row with a length fit is priced as
    fixed + rate x length: per session for a ``"session"`` row, once on
    ``study_length`` (default: their sum) for a ``"study"`` row. Every other
    row, and every row when lengths are unknown, is its median, multiplied by
    ``n_sessions`` for a per-session stage.

    ``skip_stages`` names stages the local log already answered for, so the
    two sources compose instead of competing — local where it is trusted,
    shipped baseline for the rest.
    """
    if not baseline_rows:
        return None
    skip = skip_stages or set()
    lengths = list(session_lengths) if session_lengths is not None else None
    if lengths is not None and len(lengths) != n_sessions:
        lengths = None
    study = study_length if study_length is not None else (
        sum(lengths) if lengths is not None else None
    )
    total_in = 0.0
    total_out = 0.0
    for row in baseline_rows:
        stage_id = str(row.get("stage_id", ""))
        if stage_id in skip:
            continue
        rate = _row_rate(row) if lengths is not None else None
        if rate is not None and study is not None:
            basis, in_fixed, in_rate, out_fixed, out_rate = rate
            if basis == "session":
                for length in lengths or []:
                    total_in += in_fixed + in_rate * length / 1000
                    total_out += out_fixed + out_rate * length / 1000
            else:
                total_in += in_fixed + in_rate * study / 1000
                total_out += out_fixed + out_rate * study / 1000
            continue
        med_in = row.get("median_input_tokens")
        med_out = row.get("median_output_tokens")
        if not isinstance(med_in, int) or not isinstance(med_out, int):
            continue
        multiplier = n_sessions if _is_per_session_stage(stage_id) else 1
        total_in += med_in * multiplier
        total_out += med_out * multiplier
    if total_in == 0 and total_out == 0:
        return None
    return round(total_in), round(total_out)


def cohort_medians(family: str, major: str, stage_id: str) -> tuple[int, int] | None:
    """Shipped per-call median ``(input, output)`` tokens for one stage.

    Used by ``telemetry.record_call`` to stamp ``cost_usd_predicted`` on each
    row, so the residual against ``cost_usd_actual_estimate`` measures how far
    the *shipped* calibration is from reality. Reads the lru-cached baselines
    only — never the JSONL, since this runs on every LLM call.
    """
    for row in _baseline_lookup(family, major):
        if str(row.get("stage_id", "")) != stage_id:
            continue
        med_in = row.get("median_input_tokens")
        med_out = row.get("median_output_tokens")
        if isinstance(med_in, int) and isinstance(med_out, int):
            return med_in, med_out
    return None


def estimate_pipeline_cost(
    model: str,
    n_sessions: int,
    run_dir: Path | None = None,
    session_lengths: Sequence[float] | None = None,
    study_length: float | None = None,
) -> float | None:
    """Estimate total LLM cost for a pipeline run before it starts.

    Returns estimated USD, or ``None`` when the model isn't priced or no
    cohort data is available (neither local nor shipped baseline).

    Resolution order:
      1. ``BRISTLENOSE_LLM_FORECAST=legacy`` → pre-Slice-C constant.
      2. Local ``llm-calls.jsonl`` cohort medians, per stage, for every
         stage whose bucket clears its threshold.
      3. Shipped ``cohort-baselines.json`` for whichever stages step 2 could
         not speak for — nearest cohort, pooled ``*`` last.
      4. ``None`` when neither source has anything.

    Steps 2 and 3 **compose**: a project with plenty of per-session rows and
    a single per-run row uses its own numbers for the former and the shipped
    ones for the latter, rather than discarding either.

    **Length.** ``session_lengths`` are the priced sessions' lengths
    (``session_length_tokens``, one per session, so ``n_sessions`` of them);
    ``study_length`` is the whole study's, which the per-run stages read
    (default: the sum). When they are given, a shipped row with a length fit
    takes precedence over the local medians for its stage: a median of one
    study's sessions is calibrated to that study's interview length, and read
    4x high on two-minute interviews (8 Dec 2026). Local medians still answer
    for stages no shipped row prices by length. Without lengths, nothing
    changes.
    """
    if n_sessions <= 0:
        return None

    if os.environ.get("BRISTLENOSE_LLM_FORECAST") == "legacy":
        inp, out = _LEGACY_TOKENS_PER_SESSION
        return estimate_cost(model, inp * n_sessions, out * n_sessions)

    if model not in PRICING:
        return None

    provider = _MODEL_PROVIDER.get(model)
    if provider is None:
        return None
    family, major = normalise_model(provider, model)

    total_in = 0
    total_out = 0
    covered: set[str] = set()

    baseline_rows = _baseline_lookup(family, major)
    lengths_known = session_lengths is not None and len(session_lengths) == n_sessions
    by_length = _rated_stages(baseline_rows) if lengths_known else set()

    if run_dir is not None:
        buckets = {
            stage: bucket
            for stage, bucket in _scan_local_jsonl(run_dir, family, major).items()
            if stage not in by_length
        }
        local = _forecast_from_local(buckets, n_sessions)
        if local is not None:
            total_in, total_out = local
            covered = _local_covered_stages(buckets)

    baseline = _forecast_from_baselines(
        baseline_rows, n_sessions, skip_stages=covered,
        session_lengths=session_lengths if lengths_known else None,
        study_length=study_length,
    )
    if baseline is not None:
        total_in += baseline[0]
        total_out += baseline[1]

    if total_in == 0 and total_out == 0:
        return None
    return estimate_cost(model, total_in, total_out)
