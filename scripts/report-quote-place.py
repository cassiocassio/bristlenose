#!/usr/bin/env python3
"""Report where ``quote_place.place`` would put each quote of the studies you name.

Design: ``docs/design-quote-play-from.md`` (step 2). Nothing in the product
calls the resolver yet; this is how its rule is measured before anything does.

For each study it prints counts and times only, never a word of a transcript
or a quote: how many quotes are placed, how many are not and why, how far a
placed start is from the stored one, and two checks of whether a placed start
is right.

It works on a copy of each study's database in a temporary folder, so the
study is left exactly as it was. If the study is open in Bristlenose while the
copy is made, the copy may be torn; the script says so and the figures for
that study should be taken again with the app closed. It makes no model call.

Usage
-----
    .venv/bin/python scripts/report-quote-place.py <study output folder or .db> [...]
        [--names]   label studies by folder name (default: "study 1", "study 2", ...)

The two checks
--------------
Neither is ground truth: both read the same word times the rule reads.

*The head check* finds the quote's first five words (or four) as an exact run
that occurs once in the whole session, any speaker, within three minutes of
the stored start. It reaches further than the rule and ignores who spoke, so
it can say where the first word is for a quote the rule refuses, and it scores
"opens well": the recording opens from half a second after to three seconds
before that word. It shares the rule's first words, so it cannot catch a quote
whose opening was reworded at extraction.

*The tail check* can. It finds the quote's last four words as an exact run
that occurs once in its speaker's words, and asks whether the placed start
comes before it and not implausibly long before it. A start that comes after
the quote's own last words is wrong, whatever the head check says.
"""

from __future__ import annotations

import argparse
import re
import shutil
import sqlite3
import statistics
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from bristlenose.server import quote_place as qp  # noqa: E402

REFERENCE_REACH = 180.0
LATE = -0.5  # opens more than half a second after the first word
EARLY = 3.0  # opens more than three seconds before it
TAIL_RUN = 4
#: A quote is the speaker's words with some removed, so the stretch of speech
#: it comes from has at least about as many words as it has, and not many
#: times more.
SPAN_SLACK = 4.0

SessionKey = tuple[int, str]


def _database(path: Path) -> Path | None:
    if path.is_file():
        return path
    for candidate in (
        path / ".bristlenose" / "bristlenose.db",
        path / "bristlenose-output" / ".bristlenose" / "bristlenose.db",
    ):
        if candidate.is_file():
            return candidate
    return None


def _stamp(db: Path) -> list[tuple[int, int] | None]:
    out: list[tuple[int, int] | None] = []
    for ext in ("", "-wal", "-shm"):
        try:
            st = Path(str(db) + ext).stat()
            out.append((st.st_size, st.st_mtime_ns))
        except FileNotFoundError:
            out.append(None)
    return out


def _copy(db: Path, into: Path) -> tuple[Path, bool]:
    """The copy, and whether the study changed while it was being made."""
    before = _stamp(db)
    for ext in ("", "-wal", "-shm"):
        src = Path(str(db) + ext)
        if src.exists():
            shutil.copy2(src, into / ("study.db" + ext))
    return into / "study.db", _stamp(db) != before


def _all_words(text: str) -> list[str]:
    """Every word of the quote, in the resolver's spelling. Unlike the rule's
    own opening run this does not stop at a cut."""
    words = (qp._norm(raw) for raw in re.sub(r"\[[^\]]*\]", " ", text).split())
    return [w for w in words if w]


def _unique_run(run: list[str], tokens: tuple[str, ...] | list[str]) -> int | None:
    n = len(run)
    hits = [i for i in range(len(tokens) - n + 1) if list(tokens[i : i + n]) == run]
    return hits[0] if len(hits) == 1 else None


def _head(words: list[str], stored: float, tokens: list[str], starts: list[float]) -> float | None:
    for n in (5, 4):
        if len(words) < n:
            continue
        i = _unique_run(words[:n], tokens)
        if i is not None and abs(starts[i] - stored) <= REFERENCE_REACH:
            return starts[i]
    return None


def _tail(words: list[str], placed: float, own: qp.SpeakerWords) -> str | None:
    """"after" when the placed start is after the quote's own last words,
    "far" when it is implausibly long before them, "ok", or None (no tail)."""
    if len(words) < qp.MIN_RUN + TAIL_RUN:
        return None
    i = _unique_run(words[-TAIL_RUN:], own.tokens)
    if i is None:
        return None
    head = own.starts.index(placed)
    spoken = i + TAIL_RUN - head
    if spoken < TAIL_RUN:
        return "after"
    if spoken > SPAN_SLACK * len(words) + 20:
        return "far"
    return "ok"


def _well(gap: float) -> bool:
    """``gap`` is first word minus where the recording opens."""
    return LATE <= gap <= EARLY


def report(db: Path) -> dict[str, object]:
    con = sqlite3.connect(db)
    con.row_factory = sqlite3.Row
    t0 = time.perf_counter()
    by_session: dict[SessionKey, dict[str, qp.SpeakerWords]] = {}
    everyone: dict[SessionKey, tuple[list[str], list[float]]] = {}
    for s in con.execute("select id, project_id, session_id from sessions"):
        key = (s["project_id"], s["session_id"])
        rows = con.execute(
            "select speaker_code, words_json from transcript_segments where session_id = ?",
            (s["id"],),
        ).fetchall()
        speakers = qp.words_by_speaker((r["speaker_code"], r["words_json"]) for r in rows)
        by_session[key] = speakers
        merged = sorted(
            (start, token)
            for w in speakers.values()
            for start, token in zip(w.starts, w.tokens, strict=True)
        )
        everyone[key] = ([t for _, t in merged], [st for st, _ in merged])
    t_load = time.perf_counter() - t0

    quotes = con.execute(
        "select project_id, session_id, participant_id, start_timecode, end_timecode, text "
        "from quotes "
        "where start_timecode is not null"
    ).fetchall()
    con.close()

    def own(q: sqlite3.Row) -> qp.SpeakerWords | None:
        return by_session.get((q["project_id"], q["session_id"]), {}).get(q["participant_id"])

    t0 = time.perf_counter()
    placed = [qp.place(q["text"] or "", float(q["start_timecode"]), own(q)) for q in quotes]
    t_place = time.perf_counter() - t0

    reasons: Counter[str] = Counter(p.reason for p in placed)
    ref: Counter[str] = Counter()
    moves: list[float] = []
    end_ratios: list[float] = []
    orphaned = 0
    for q, p in zip(quotes, placed, strict=True):
        tokens, starts = everyone.get((q["project_id"], q["session_id"]), ([], []))
        stored = float(q["start_timecode"])
        words = _all_words(q["text"] or "")
        # The quote's speaker has no paragraphs of their own in a session where
        # others do: the study credits the words to someone else.
        orphaned += p.reason == qp.NO_WORD_TIMES and bool(tokens)
        speakers_words = own(q)
        if p.speech_start is not None and speakers_words is not None:
            moves.append(p.speech_start - stored)
            # The end, by the rule clips are cut with. The ratio is the words
            # spoken from the found start to the found end over the words in
            # the quote: well under 1 would be an end on an earlier repeat.
            stored_end = float(q["end_timecode"] or stored)
            end = qp.place_end(q["text"] or "", p.speech_start, stored_end, speakers_words)
            ref["end asked"] += 1
            if end is not None:
                ref["end found"] += 1
                ref["end stored short"] += end - stored_end > 0.5
                ref["end stored late"] += stored_end - end > 2.0
                spoken = sum(
                    p.speech_start <= at < end for at in speakers_words.starts
                )
                end_ratios.append(spoken / max(1, len(words)))
            verdict = _tail(words, p.speech_start, speakers_words)
            if verdict:
                ref["tail checked"] += 1
                ref["tail " + verdict] += 1
        truth = _head(words, stored, tokens, starts)
        if truth is None:
            ref["no head"] += 1
            continue
        ref["head"] += 1
        opens = p.speech_start if p.speech_start is not None else stored
        ref["well today"] += _well(truth - stored)
        ref["well with the rule"] += _well(truth - opens)
        ref["made late"] += (truth - stored) >= LATE and (truth - opens) < LATE
        if p.speech_start is not None:
            ref["head placed"] += 1
            ref["head off"] += abs(p.speech_start - truth) > 0.5
    return {
        "quotes": len(quotes),
        "sessions": len(by_session),
        "words": sum(len(t) for t, _ in everyone.values()),
        "reasons": reasons,
        "orphaned": orphaned,
        "moves": moves,
        "end_ratios": end_ratios,
        "ref": ref,
        "ms_load": t_load * 1000,
        "ms_place": t_place * 1000,
    }


def _pct(n: int, d: int) -> str:
    return f"{n}/{d} ({100 * n / d:.0f}%)" if d else f"{n}/0"


def _print(label: str, r: dict[str, object]) -> None:
    reasons: Counter[str] = r["reasons"]  # type: ignore[assignment]
    moves: list[float] = r["moves"]  # type: ignore[assignment]
    ref: Counter[str] = r["ref"]  # type: ignore[assignment]
    n: int = r["quotes"]  # type: ignore[assignment]
    print(f"\n{label}: {n} quotes, {r['sessions']} sessions, {r['words']} timed words")
    print(f"  placed            {_pct(reasons[qp.PLACED], n)}")
    for reason in (qp.NO_WORD_TIMES, qp.NOT_FOUND, qp.AMBIGUOUS, qp.TOO_SHORT):
        if reasons[reason]:
            print(f"  {reason:<17} {_pct(reasons[reason], n)}")
        if reason == qp.NO_WORD_TIMES and r["orphaned"]:
            print(
                f"    of which {r['orphaned']} are in a session with word times, "
                "none of them credited to the quote's speaker"
            )
    if moves:
        ordered = sorted(moves)
        later = sum(1 for m in moves if m > 0.3)
        earlier = sum(1 for m in moves if m < -0.3)
        print(
            f"  a placed start is later than stored for {later}, earlier for {earlier}, "
            f"within 0.3 s for {len(moves) - later - earlier}"
        )
        print(
            f"  move, seconds: median {statistics.median(ordered):+.1f}, "
            f"earliest {ordered[0]:+.1f}, latest {ordered[-1]:+.1f}"
        )
    d = ref["head"]
    if d:
        print(f"  head check ({d} quotes; {ref['no head']} have no unique first words):")
        print(f"    opens well today         {_pct(ref['well today'], d)}")
        print(f"    opens well with the rule {_pct(ref['well with the rule'], d)}")
        print(f"    fine today, late with the rule: {ref['made late']}")
        print(f"    placed over 0.5 s off it: {ref['head off']} of {ref['head placed']}")
    d = ref["tail checked"]
    if d:
        print(f"  tail check ({d} placed quotes with unique last words):")
        print(f"    start is after the quote's own last words: {ref['tail after']}")
        print(f"    start is implausibly long before them:     {ref['tail far']}")
    if ref["end asked"]:
        d = ref["end asked"]
        ratios = sorted(r["end_ratios"])  # type: ignore[call-overload]
        print(f"  end ({d} placed quotes):")
        print(f"    end found                          {_pct(ref['end found'], d)}")
        print(f"    stored end over 0.5 s before it:   {ref['end stored short']}")
        print(f"    stored end over 2 s after it:      {ref['end stored late']}")
        if ratios:
            print(
                f"    words spoken over words quoted: min {ratios[0]:.2f}, "
                f"median {ratios[len(ratios) // 2]:.2f}, max {ratios[-1]:.2f}"
            )
    print(f"  time: {r['ms_load']:.0f} ms to read the words, {r['ms_place']:.0f} ms to place")


def _add(total: dict[str, object], r: dict[str, object]) -> None:
    for key, value in r.items():
        if isinstance(value, Counter):
            total.setdefault(key, Counter()).update(value)  # type: ignore[attr-defined]
        elif isinstance(value, list):
            total.setdefault(key, []).extend(value)  # type: ignore[attr-defined]
        else:
            total[key] = total.get(key, 0) + value  # type: ignore[operator]


def main() -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("studies", nargs="+", type=Path)
    ap.add_argument("--names", action="store_true", help="label studies by folder name")
    args = ap.parse_args()
    status = 0
    total: dict[str, object] = {}
    done = 0
    for i, study in enumerate(args.studies, 1):
        label = study.name if args.names else f"study {i}"
        db = _database(study)
        if db is None:
            print(f"\n{label}: no study database found", file=sys.stderr)
            status = 1
            continue
        with tempfile.TemporaryDirectory() as tmp:
            try:
                copy, changed = _copy(db, Path(tmp))
                r = report(copy)
            except sqlite3.Error as exc:
                print(f"\n{label}: could not be read ({type(exc).__name__}: {exc})", file=sys.stderr)
                status = 1
                continue
        _print(label, r)
        if changed:
            print("  the study changed while it was copied: take these figures again with it closed")
        _add(total, r)
        done += 1
    if done > 1:
        _print(f"all {done} studies", total)
    return status


if __name__ == "__main__":
    raise SystemExit(main())
