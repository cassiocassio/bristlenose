"""The figures for docs/research/claude-sonnet-5-5-2026-12.md, per run.

Usage: python measure.py <runs folder> <run> [<run> ...]

Per run: cost (each call's tokens x PRICING, the same arithmetic as
`cost_usd_actual_estimate`), wall-clock (`/usr/bin/time -p` in <run>.log),
calls and their outcomes, replies cut off at the cap, quotes, how many are word
for word (experiments/ollama-quality/compare.py's rule, imported, not copied),
quoted words as a share of participant words, themes and their sizes.
A run folder may hold any number of sessions; FOSSDA s3 alone is a run too.
"""
import json
import re
import sys
from collections import Counter
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
from bristlenose.llm.pricing import PRICING  # noqa: E402

ROOT = Path(sys.argv[1])
RUNS = sys.argv[2:]

# compare.py runs its report at import; load only its helpers.
_src = (REPO / "experiments/ollama-quality/compare.py").read_text(encoding="utf-8")
_helpers = _src[: _src.index("\nfor run in RUNS:")]
_cmp: dict = {"__name__": "compare_helpers", "sys": sys}
_saved = sys.argv
sys.argv = ["compare", str(ROOT), "none"]
exec(compile(_helpers, "compare.py", "exec"), _cmp)  # noqa: S102 -- our own file
sys.argv = _saved
norm, verbatim = _cmp["norm"], _cmp["verbatim"]

SPEAKER = re.compile(r"^\[\d\d:\d\d(?::\d\d)?\]\s*\[(\w+)\]")


def participant_words(run: Path) -> tuple[int, dict[str, str]]:
    words, texts = 0, {}
    for f in sorted((run / "transcripts-raw").glob("s*.txt")):
        body = []
        for line in f.read_text(encoding="utf-8").splitlines():
            if line.startswith("#"):
                continue
            m = SPEAKER.match(line)
            text = re.sub(r"^\[\d\d:\d\d(:\d\d)?\]\s*\[\w+\]\s*(\(Speaker \w+\)\s*)?", "", line)
            body.append(text)
            if m and m.group(1).startswith("p"):
                words += len(text.split())
        texts[f.stem] = norm(" ".join(body))
    return words, texts


for name in RUNS:
    run = ROOT / name
    inter = run / ".bristlenose" / "intermediate"
    print(f"\n===== {name}")
    calls = [
        json.loads(line)
        for line in (run / ".bristlenose" / "llm-calls.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    cost = 0.0
    for c in calls:
        rate = PRICING.get(c.get("gen_ai.request.model") or "")
        if rate:
            cost += ((c.get("gen_ai.usage.input_tokens") or 0) * rate[0]
                     + (c.get("gen_ai.usage.output_tokens") or 0) * rate[1]) / 1e6
    tin = sum(c.get("gen_ai.usage.input_tokens") or 0 for c in calls)
    tout = sum(c.get("gen_ai.usage.output_tokens") or 0 for c in calls)
    s09_out = sum(c.get("gen_ai.usage.output_tokens") or 0 for c in calls
                  if c.get("stage") == "s09_quote_extraction")
    log = (ROOT / f"{name}.log").read_text(encoding="utf-8", errors="replace")
    real = re.findall(r"^real\s+([\d.]+)", log, re.M)
    print(f"cost ${cost:.2f}  tokens in {tin:,} out {tout:,} (s09 out {s09_out:,})  "
          f"wall {float(real[-1]) / 60:.1f} min" if real else "wall ?")
    print("calls", len(calls), "outcomes", dict(Counter(c.get("outcome") for c in calls)),
          "finish", dict(Counter(c.get("finish_reason") for c in calls)))
    print("log: truncated", log.count("TruncatedResponseError"),
          "| tool not called", log.count("llm_tool_not_called"),
          "| shape repairs", log.count("llm_shape_repair"),
          "| call failures", log.count("llm_call_failed"),
          "| exit", re.findall(r"^exit (\d+)", log, re.M))

    pwords, texts = participant_words(run)
    try:
        quotes = json.loads((inter / "extracted_quotes.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        print("no extracted_quotes.json")
        continue
    vb = Counter()
    lengths, quoted = [], 0
    for q in quotes:
        ex = q.get("verbatim_excerpt") or q["text"]
        vb[verbatim(ex, texts.get(q["session_id"], ""))] += 1
        n = len(ex.split())
        lengths.append(n)
        quoted += n
    lengths.sort()
    # The quote a researcher reads is `text` (cleaned: filler cut to "...",
    # [inserted words]); `verbatim_excerpt` is what the transcript highlights
    # and what duplicates are keyed on. Check the text too, and how much of
    # it the excerpt covers: a one-sentence excerpt highlights one sentence.
    vt = Counter(verbatim(q["text"], texts.get(q["session_id"], "")) for q in quotes)
    cover = []
    for q in quotes:
        ex = norm(q.get("verbatim_excerpt") or "")
        grams = [g for f in _cmp["fragments"](q["text"]) for g in (
            [" ".join(f.split()[i:i + 3]) for i in range(max(len(f.split()) - 2, 1))])]
        cover.append(sum(g in ex for g in grams) / len(grams) if grams else 0.0)
    cover.sort()
    text_words = sorted(len(q["text"].split()) for q in quotes)
    print(f"text: verbatim {dict(vt)}  median words {text_words[len(text_words) // 2] if text_words else None}")
    print(f"excerpt covers the text: median {cover[len(cover) // 2]:.0%}, "
          f"under half for {sum(c < 0.5 for c in cover)} of {len(cover)}" if cover else "")
    print(f"quotes {len(quotes)} by session {dict(Counter(q['session_id'] for q in quotes))}")
    print(f"verbatim {dict(vb)}  median words {lengths[len(lengths) // 2] if lengths else None}")
    print(f"quoted words {quoted:,} / participant words {pwords:,} = "
          f"{quoted / pwords:.1%}" if pwords else "no participant words")
    for fname, label in (("theme_groups.json", "theme_label"), ("screen_clusters.json", "screen_label")):
        p = inter / fname
        if p.exists():
            groups = json.loads(p.read_text(encoding="utf-8"))
            print(f"{fname}: {len(groups)}")
            for g in groups:
                print(f"   - {g.get(label) or g.get('label')} ({len(g.get('quotes', []))})")
