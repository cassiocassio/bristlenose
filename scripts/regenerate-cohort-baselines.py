#!/usr/bin/env python3
"""Regenerate ``bristlenose/llm/cohort-baselines.json`` from run telemetry.

The baselines are what a *new* user's pre-run cost forecast is built on —
they have no local ``llm-calls.jsonl``, so with an empty file
``estimate_pipeline_cost`` returns ``None`` and the forecast never fires.
That was the shipped state from Slice C (2026-04-28) until 2026-09-21.

Usage::

    .venv/bin/python scripts/regenerate-cohort-baselines.py trial-runs/
    .venv/bin/python scripts/regenerate-cohort-baselines.py trial-runs/ --dry-run
    .venv/bin/python scripts/regenerate-cohort-baselines.py <one model's runs> --merge

Several corpus folders may be given, and ``--exclude`` drops any log whose
path contains a given text (a run at a setting that does not ship, a killed
run, a held-out set).

``--merge`` adds (or replaces) only the families its corpus measures and
leaves the pooled ``*`` cohort and every other family as they are: the way
to add a model measured on its own (Gemini, 2 Dec 2026) without
re-calibrating the rest. ``--pooled`` is its mirror: it replaces only the
pooled ``*`` rows and leaves every family as it is. Each row's cohort key is recomputed from its own
model with today's normaliser, so a name the normaliser learned later
(``gemini-4-hydrogen``) still lands in the cohort the forecast looks up.

**Length (schema 2, 8 Dec 2026).** Each row also gets a straight-line fit of
its tokens against interview length, read from the ``transcripts-raw/``
beside each log (``pricing.transcript_file_length``): a fixed part and a rate
per 1,000 estimated tokens of speech, for input and output. Per-session stages
fit one session's tokens against its length (``length_basis: "session"``);
per-run stages (s10, s11, s11b) fit a run's tokens against the study's total
(``"study"``). A run whose transcripts are missing still counts in the
medians, only not in the fit.

**Privacy.** The inputs are re-identification keys: every row carries a
session id, a prompt sha and a timing fingerprint. This script emits
**aggregates only** — per-(family, major, stage) medians, fitted
coefficients and a sample count — and asserts before writing that no
session id, run id, timestamp, prompt sha or length reached the output. No
minimum or maximum length is written: either would be one session's length.
Point it at a gitignored corpus and commit the result; never commit the
inputs.

Rows are filtered to pipeline stages (``s<digit>…``) with
``outcome == "ok"`` and ``usage_source == "reported"``: serve-mode rows
(``serve_autocode``, ``serve_signal_elaboration``) would inflate a pre-run
estimate with spend that a run does not incur.
"""

from __future__ import annotations

import argparse
import collections
import json
import re
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from bristlenose.llm.cohort_normalise import normalise_model  # noqa: E402
from bristlenose.llm.pricing import transcript_file_length  # noqa: E402

DEFAULT_OUT = REPO_ROOT / "bristlenose" / "llm" / "cohort-baselines.json"

SCHEMA_VERSION = 2

# Stages fitted against one session's length; the rest against the study's.
# s11b is per-run here although the median path bills it per session: its
# calls follow the quotes, which follow the study's length (R^2 0.95, ChatGPT).
_SESSION_STAGES = ("s05b", "s08", "s09", "s11c")
_STUDY_STAGES = ("s10", "s11", "s11b")

# Where a row's lengths live: never emitted.
_LENGTHS = "_lengths"
_LOG = "_log"

# Pooled fallback cohort — see _GENERIC_COHORT in pricing.py.
GENERIC = "*"

# Fields that must never reach the output file.
_FORBIDDEN_KEYS = frozenset({
    "session_id", "run_id", "ts", "prompt_sha", "elapsed_ms",
    "input_chars", "gen_ai.response.model", "gen_ai.request.model",
    _LENGTHS, _LOG, "length", "lengths", "session_length", "study_length",
    "min_length", "max_length",
})


def _is_pipeline_stage(stage: object) -> bool:
    """True for pipeline-stage rows (``s05b_…``), false for serve-mode rows."""
    return (
        isinstance(stage, str)
        and len(stage) >= 2
        and stage[0] == "s"
        and stage[1].isdigit()
    )


def session_lengths(log: Path) -> dict[str, float]:
    """Each session's length, keyed by its id (``s1``) and its participant
    codes (``p1``), from the ``transcripts-raw/`` beside a run's log.

    Telemetry names a session ``s1`` in some stages and ``p1`` in others, so
    both keys point at the same length. Empty when there are no transcripts.
    """
    run_dir = log.parent.parent
    tx = run_dir / "transcripts-raw"
    if not tx.is_dir():
        return {}
    lengths: dict[str, float] = {}
    for path in sorted(tx.glob("s*.txt")):
        length = transcript_file_length(path)
        if length is None:
            continue
        lengths[path.stem] = length
        text = path.read_text(encoding="utf-8")
        for code in set(re.findall(r"\[(p\d+)\]", text)):
            lengths.setdefault(code, length)
    return lengths


def load_rows(
    roots: Path | list[Path], exclude: tuple[str, ...] = (),
) -> list[dict[str, Any]]:
    """Read every ``llm-calls.jsonl`` under the roots, keeping usable rows.

    Each kept row carries its log's session lengths under a private key that
    ``build_cohorts`` reads and never writes out.
    """
    kept: list[dict[str, Any]] = []
    roots = [roots] if isinstance(roots, Path) else roots
    files = sorted({
        path for root in roots for path in root.glob("**/llm-calls.jsonl")
        if not any(text in str(path) for text in exclude)
    })
    if not files:
        print(f"no llm-calls.jsonl found under {roots}", file=sys.stderr)
    for path in files:
        lengths = session_lengths(path)
        with path.open(encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if row.get("outcome") != "ok":
                    continue
                if row.get("usage_source") != "reported":
                    continue
                if not _is_pipeline_stage(row.get("stage")):
                    continue
                if not isinstance(row.get("gen_ai.usage.input_tokens"), int):
                    continue
                if not isinstance(row.get("gen_ai.usage.output_tokens"), int):
                    continue
                row[_LENGTHS] = lengths
                row[_LOG] = str(path)
                kept.append(row)
    return kept


def fit_line(
    xs: list[float], ys: list[float], *, study: bool,
) -> tuple[float, float]:
    """``(fixed, per_1k)`` for ``y = fixed + per_1k * x``, x in thousands.

    A Theil-Sen line: the slope is the median of the slopes between every two
    points, the intercept the median of what is left. Least squares let a few
    calls that stalled to the deadline and were redone in halves (logged with a
    fraction of their output) set the intercept, and every two-minute session
    was then forecast at twice its output (8 Dec 2026).

    Per-session (``study=False``): a line through three or more points at
    different lengths, else the median and no slope. Per-run (``study=True``):
    a line through two or more study lengths; with one, tokens in proportion
    to length (``fixed`` 0), since a per-run stage's size follows the study.
    A negative slope falls back the same way; a negative intercept is refitted
    through zero, so no length forecasts below nothing.
    """
    n = len(xs)
    if n == 0:
        return 0.0, 0.0

    def fallback() -> tuple[float, float]:
        if study and sum(xs) > 0:
            return 0.0, sum(ys) / sum(xs)
        return float(statistics.median(ys)), 0.0

    slopes = [
        (ys[j] - ys[i]) / (xs[j] - xs[i])
        for i in range(n) for j in range(i + 1, n)
        if xs[j] != xs[i]
    ]
    if not slopes or (n < 3 and not study):
        return fallback()
    slope = float(statistics.median(slopes))
    if slope < 0:
        return fallback()
    fixed = float(statistics.median(y - slope * x for x, y in zip(xs, ys, strict=True)))
    if fixed < 0:
        slope = float(statistics.median(y / x for x, y in zip(xs, ys, strict=True) if x > 0))
        fixed = 0.0
    return fixed, slope


def _stage_prefix(stage: str) -> str:
    return stage.split("_", 1)[0]


def length_points(
    rows: list[dict[str, Any]],
) -> dict[tuple[str, str, str], dict[str, list[float]]]:
    """Per (family, major, stage), the (length, input, output) points to fit.

    A per-session stage adds one point per session per run: that session's
    tokens summed over its calls, against its length. A per-run stage adds one
    point per run: the run's tokens, against the sum of the lengths of the
    sessions it extracted from (its s08/s09 sessions). A session or run whose
    length is unknown adds nothing.
    """
    session_tokens: dict[tuple[Any, ...], list[int]] = collections.defaultdict(
        lambda: [0, 0],
    )
    run_tokens: dict[tuple[Any, ...], list[int]] = collections.defaultdict(
        lambda: [0, 0],
    )
    run_sessions: dict[tuple[str, Any], set[str]] = collections.defaultdict(set)
    run_lengths: dict[tuple[str, Any], dict[str, float]] = {}

    for row in rows:
        family, major = cohort_key(row)
        stage = str(row.get("stage", ""))
        prefix = _stage_prefix(stage)
        lengths: dict[str, float] = row.get(_LENGTHS) or {}
        run = (str(row.get(_LOG, "")), row.get("run_id"))
        run_lengths[run] = lengths
        sid = row.get("session_id")
        if prefix in ("s08", "s09") and isinstance(sid, str):
            run_sessions[run].add(sid)
        tokens = (row["gen_ai.usage.input_tokens"], row["gen_ai.usage.output_tokens"])
        for key in ((family, major, stage), (GENERIC, GENERIC, stage)):
            if prefix in _SESSION_STAGES and isinstance(sid, str) and sid in lengths:
                bucket = session_tokens[(key, run, sid)]
            elif prefix in _STUDY_STAGES:
                bucket = run_tokens[(key, run)]
            else:
                continue
            bucket[0] += tokens[0]
            bucket[1] += tokens[1]

    points: dict[tuple[str, str, str], dict[str, list[float]]] = collections.defaultdict(
        lambda: {"x": [], "in": [], "out": []},
    )
    for (key, run, sid), (tin, tout) in session_tokens.items():
        point = points[key]
        point["x"].append(run_lengths[run][sid] / 1000)
        point["in"].append(tin)
        point["out"].append(tout)
    for (key, run), (tin, tout) in run_tokens.items():
        sids = run_sessions.get(run)
        lengths = run_lengths[run]
        if not sids or any(sid not in lengths for sid in sids):
            continue
        point = points[key]
        point["x"].append(sum(lengths[sid] for sid in sids) / 1000)
        point["in"].append(tin)
        point["out"].append(tout)
    return dict(points)


def cohort_key(row: dict[str, Any]) -> tuple[str, str]:
    """The row's ``(family, major)`` under today's normaliser.

    A row carries the key its run computed, and the normaliser learns new
    names over time: ``gemini-4-hydrogen`` rows written before 2 Dec 2026 say
    ``("gemini-4-hydrogen", "0")``, where today's regex says
    ``("gemini-hydrogen", "4")``, the key the forecast looks up. So the key is
    recomputed from the row's own provider and model, the way telemetry does
    (any-llm on the request model), and the stored one is used only when the
    row names no model.
    """
    provider = str(row.get("gen_ai.system", ""))
    request = row.get("gen_ai.request.model")
    response = row.get("gen_ai.response.model")
    model = request if provider == "anyllm" else (response or request)
    if provider and isinstance(model, str) and model:
        return normalise_model(provider, model)
    return str(row.get("model_family", "")), str(row.get("model_major", ""))


def build_cohorts(rows: list[dict[str, Any]], min_samples: int) -> list[dict[str, Any]]:
    """Aggregate rows into per-(family, major, stage) baseline entries.

    Also emits a pooled ``("*", "*")` cohort across every family, which is
    what an unmeasured model resolves to. Three of the four cloud providers'
    current defaults normalise to a family with no measured rows.
    """
    buckets: dict[tuple[str, str, str], dict[str, list[int]]] = collections.defaultdict(
        lambda: {"in": [], "out": []},
    )
    prompt_ids: dict[tuple[str, str, str], str | None] = {}
    versions: dict[tuple[str, str, str], collections.Counter[str]] = (
        collections.defaultdict(collections.Counter)
    )

    for row in rows:
        family, major = cohort_key(row)
        stage = str(row.get("stage", ""))
        if not family or not stage:
            continue
        for key in ((family, major, stage), (GENERIC, GENERIC, stage)):
            buckets[key]["in"].append(row["gen_ai.usage.input_tokens"])
            buckets[key]["out"].append(row["gen_ai.usage.output_tokens"])
            prompt_ids.setdefault(key, row.get("prompt_id"))
            version = row.get("prompt_version")
            if version:
                versions[key][str(version)] += 1

    points = length_points(rows)

    cohorts: list[dict[str, Any]] = []
    for (family, major, stage), vals in sorted(buckets.items()):
        n = len(vals["in"])
        if n < min_samples:
            print(
                f"  skip {family}/{major} {stage}: n={n} < {min_samples}",
                file=sys.stderr,
            )
            continue
        key = (family, major, stage)
        seen = versions[key]
        # A median over a mix of prompt versions is a real number about a
        # blend, so name the blend. Recording only the first version seen
        # would claim a calibration the medians do not have.
        contributing = sorted(seen)
        cohorts.append({
            "stage_id": stage,
            "prompt_id": prompt_ids[key],
            "prompt_version": seen.most_common(1)[0][0] if seen else None,
            "prompt_versions_contributing": contributing,
            "model_family": family,
            "model_major": major,
            "median_input_tokens": int(statistics.median(vals["in"])),
            "median_output_tokens": int(statistics.median(vals["out"])),
            "sample_count": n,
        })
        fit = points.get(key)
        if fit and fit["x"]:
            study = _stage_prefix(stage) in _STUDY_STAGES
            in_fixed, in_rate = fit_line(fit["x"], fit["in"], study=study)
            out_fixed, out_rate = fit_line(fit["x"], fit["out"], study=study)
            cohorts[-1].update({
                "length_basis": "study" if study else "session",
                "length_sample_count": len(fit["x"]),
                "input_tokens_fixed": round(in_fixed),
                "input_tokens_per_1k": round(in_rate, 1),
                "output_tokens_fixed": round(out_fixed),
                "output_tokens_per_1k": round(out_rate, 1),
            })
        if len(contributing) > 1:
            print(
                f"  note {family}/{major} {stage}: median blends prompt "
                f"versions {', '.join(contributing)} "
                f"({dict(seen)}) — re-run the corpus to re-calibrate",
                file=sys.stderr,
            )
    return cohorts


def existing_cohorts(path: Path) -> list[dict[str, Any]]:
    """The cohorts already in ``path``, or none if it is absent."""
    if not path.exists():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    cohorts = data.get("cohorts", [])
    return cohorts if isinstance(cohorts, list) else []


def merge_into(
    existing: list[dict[str, Any]], measured: list[dict[str, Any]],
    *, pooled: bool = False,
) -> list[dict[str, Any]]:
    """Existing cohorts, with the measured families added or replaced.

    The measured set's pooled ``*`` rows are dropped: a corpus of one model
    would otherwise re-price every unmeasured model as that one. With
    ``pooled`` it is the other way round: only the ``*`` rows are replaced,
    and every family stays as it was.
    """
    if pooled:
        measured = [c for c in measured if c["model_family"] == GENERIC]
        kept = [c for c in existing if c.get("model_family") != GENERIC]
        print(f"  merge {GENERIC}/{GENERIC}", file=sys.stderr)
        return measured + kept
    measured = [c for c in measured if c["model_family"] != GENERIC]
    families = {(c["model_family"], c["model_major"]) for c in measured}
    kept = [
        c for c in existing
        if (c.get("model_family"), c.get("model_major")) not in families
    ]
    for family, major in sorted(families):
        print(f"  merge {family}/{major}", file=sys.stderr)
    return kept + measured


def assert_no_identifiers(payload: dict[str, Any]) -> None:
    """Fail loudly if any re-identifying field reached the output.

    A silent leak here would put session ids on the public repo. The check
    is on the *serialised* form so a nested value cannot slip past a
    key-only scan.
    """
    blob = json.dumps(payload)
    for cohort in payload.get("cohorts", []):
        for key in cohort:
            if key in _FORBIDDEN_KEYS:
                msg = f"cohort entry carries forbidden field {key!r}"
                raise AssertionError(msg)
    for needle in ("session_id", "run_id", "prompt_sha", '"ts"'):
        if needle in blob:
            msg = f"output contains {needle!r} — refusing to write"
            raise AssertionError(msg)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "corpus", type=Path, nargs="+",
        help="directories to scan recursively for llm-calls.jsonl",
    )
    parser.add_argument(
        "--exclude", action="append", default=[], metavar="TEXT",
        help="skip any log whose path contains TEXT (repeatable)",
    )
    parser.add_argument(
        "--out", type=Path, default=DEFAULT_OUT,
        help=f"output path (default: {DEFAULT_OUT.relative_to(REPO_ROOT)})",
    )
    parser.add_argument(
        "--min-samples", type=int, default=3,
        help="minimum rows before a cohort cell is emitted (default: 3)",
    )
    parser.add_argument(
        "--dry-run", action="store_true",
        help="print the result without writing",
    )
    parser.add_argument(
        "--merge", action="store_true",
        help=(
            "keep the existing file and add (or replace) only the families the "
            "corpus measures; the pooled '*' cohort and every other family stay "
            "as they are. For a model measured on its own, without "
            "re-calibrating the rest"
        ),
    )
    parser.add_argument(
        "--pooled", action="store_true",
        help=(
            "keep the existing file and replace only the pooled '*' rows; "
            "every family stays as it is"
        ),
    )
    args = parser.parse_args()

    rows = load_rows(args.corpus, tuple(args.exclude))
    print(f"read {len(rows)} usable pipeline rows from {args.corpus}", file=sys.stderr)
    if not rows:
        return 1

    cohorts = build_cohorts(rows, args.min_samples)
    if not cohorts:
        print("no cohort cleared --min-samples; nothing written", file=sys.stderr)
        return 1
    if args.merge or args.pooled:
        cohorts = merge_into(existing_cohorts(args.out), cohorts, pooled=args.pooled)

    payload = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": datetime.now(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z"),
        "source": (
            "aggregated by scripts/regenerate-cohort-baselines.py from "
            "maintainer dogfood runs; medians, length fits and counts only, "
            "no per-call rows"
        ),
        "cohorts": cohorts,
    }
    assert_no_identifiers(payload)

    text = json.dumps(payload, indent=2, ensure_ascii=True) + "\n"
    if args.dry_run:
        sys.stdout.write(text)
        return 0

    args.out.write_text(text, encoding="utf-8")
    families = {(c["model_family"], c["model_major"]) for c in cohorts}
    print(
        f"wrote {len(cohorts)} rows across {len(families)} cohorts to {args.out}",
        file=sys.stderr,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
