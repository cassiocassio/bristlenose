"""Quote prompt lab runner: collect each model's quotes for each prompt, per sample.

**This spends money** (paid LLM calls, about $5 to $8 for the full grid). Outputs hold
participants' words, so they go in a gitignored folder (default
``trial-runs/quote-prompt-lab/``), never in this folder.

    run.py prepare                         # cut the sample windows into <out>/work/
    run.py cell SAMPLE PROMPT MODEL        # one cell, in this process
    run.py all [--parallel 6] [--only ...] # every missing cell, one process each
    run.py plan                            # list cells and what is done

A cell is (sample, prompt, model). Prompts are the files in ``prompts/``: the two
free-text versions go through the real ``extract_quotes`` (so split-on-truncation,
timecode repair and the rest are the shipped behaviour); ``a010`` is the anchors
prototype, which asks the model for line numbers and the first and last words of
each passage and cuts the text out of the transcript in code.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
OUT = REPO / "trial-runs" / "quote-prompt-lab"

# (id, title, blurb, language, source transcript, word cap)
TR = REPO / "trial-runs"
SAMPLES = [
    dict(id="tal-s1", title="IKEA website, moderated think-aloud",
         blurb="One participant, one researcher: a purchase on a retail site, narrated as they go.",
         language="en", src=TR / "claude-default-2026-12-04/src-tal/s1.txt", cap=None),
    dict(id="tal-s2", title="IKEA website, screen-share session",
         blurb="Navigation-heavy: menu items read out, clicks described, reactions in between.",
         language="en", src=TR / "claude-default-2026-12-04/src-tal/s2.txt", cap=3300),
    dict(id="fossda-s1", title="Open-source pioneer, life-story interview",
         blurb="Thematic and reflective: long answers about career, community and licences.",
         language="en", src=TR / "fossda-opensource/bristlenose-output/transcripts-raw/s1.txt", cap=3300),
    dict(id="fish-s15", title="Fishkeeping, three participants",
         blurb="Interaction-heavy: several voices, interruptions, agreement and disagreement.",
         language="en", src=TR / "Fishkeeping/bristlenose-output/transcripts-raw/s15.txt", cap=3300),
    dict(id="escuela-s1", title="Escuela gastronómica (Spanish demo)",
         blurb="Short, synthetic, in Spanish: does the behaviour hold outside English?",
         language="es", src=TR / "demo-escuela-gastronomica/bristlenose-output/transcripts-raw/s1.txt", cap=None),
]

PROMPTS = [
    dict(id="p030", label="0.3.0 (shipped)", version="0.3.0", kind="free-text",
         note="The shipped prompt: clean up the quote, and never paraphrase."),
    dict(id="p040", label="0.4.0 (stated invariant)", version="0.4.0", kind="free-text",
         note="Adds: every word is the participant's, in order; no joining turns; cover the whole interview; "
              "the excerpt is the whole passage."),
    dict(id="c030", label="0.3.0, long turns split in the input", version="0.3.0", kind="free-text", file="p030", chunk=100,
         note="The shipped prompt, unchanged. Only the input differs: participant turns over 100 words are cut into "
              "lines of at most 100 words at sentence ends."),
    dict(id="x050", label="no length cap (ablation)", version="x0.5.0", kind="free-text",
         note="0.3.0 with rule 7's '20 to 120 words' and 'split where the reasoning turns' removed, and 'keep extracting "
              "until the participant has finished speaking' added."),
    dict(id="p060a", label="0.6.0-a (0.4.0 + no length cap)", version="0.6.0-a", kind="free-text",
         note="The repo's 0.4.0 with rule 7's length range removed and 'keep extracting until the participant has finished "
              "speaking' added (the x050 finding). Candidate A: the other session's 0.5.0 is not on disk yet."),
    dict(id="p060a2", label="0.6.0-a, repeat run", file="p060a", version="0.6.0-a", kind="free-text",
         note="Identical text to p060a, run again to measure run-to-run variance."),
    dict(id="p050", label="0.5.0 (other session's draft)", version="0.5.0", kind="free-text",
         note="Closed list of allowed edits, output fields defined once, one worked example. Written by the "
              "'Quote extraction prompt evaluation' session; it keeps 0.4.0's rule-7 length wording."),
    dict(id="p060b", label="0.6.0-b (0.6.0-a + excerpt rule 9 sentence)", version="0.6.0-b", kind="free-text",
         note="0.6.0-a with only rule 9's last sentence replaced (the parsimony control from the other session)."),
    dict(id="p060c", label="0.6.0-c (0.5.0 without the length range)", version="0.6.0-c", kind="free-text",
         note="The other session's 0.5.0 with its length-range bullet replaced by the no-upper-limit wording."),
    dict(id="p060b2", label="0.6.0-b, repeat run", file="p060b", version="0.6.0-b", kind="free-text", note="Repeat of p060b."),
    dict(id="p060c2", label="0.6.0-c, repeat run", file="p060c", version="0.6.0-c", kind="free-text", note="Repeat of p060c."),
    dict(id="a010", label="anchors prototype", version="a0.1.0", kind="anchors",
         note="The model points (line numbers plus first and last five words); code cuts the passage out of the "
              "transcript, so it cannot reword or reorder."),
]

MODELS = [
    dict(id="sonnet-4-6", label="Claude Sonnet 4.6", tag="old Claude", provider="anthropic", model="claude-sonnet-4-6"),
    dict(id="sonnet-5-5", label="Claude Sonnet 5.5", tag="new Claude", provider="anthropic", model="claude-sonnet-5-5"),
    dict(id="gemini-4", label="Gemini 4 Hydrogen", tag="new Gemini", provider="google", model="gemini-4-hydrogen"),
    dict(id="gpt-6-1", label="ChatGPT 6.1 Terra", tag="new ChatGPT", provider="openai", model="gpt-6.1-terra"),
]

# Models another script ran (run_mistral.py): the page shows them, this file never runs them. They are not in
# MODELS on purpose. `all` loops over MODELS for every sample and prompt, so a row there would queue every missing
# cell for that model, the private sample included, and `cell` would call it without that script's settings.
# build.py lists them after MODELS and marks them `extra`; the page starts with them unticked, so they are in the
# consensus only when someone ticks them.
EXTRA_MODELS = [
    dict(id="mistral-large-4", label="Mistral Large 4", tag="new Mistral", provider="anyllm"),
    dict(id="mistral-medium-3-5", label="Mistral Medium 3.5", tag="new Mistral", provider="anyllm"),
]


def out_dir() -> Path:
    return OUT


def work_file(sample_id: str) -> Path:
    return OUT / "work" / sample_id / "transcripts" / "s1.txt"


def cell_file(sample: str, prompt: str, model: str) -> Path:
    return OUT / "cells" / f"{sample}__{prompt}__{model}.json"


# --------------------------------------------------------------------------- prepare


def prepare() -> None:
    for s in SAMPLES:
        lines = Path(s["src"]).read_text(encoding="utf-8").splitlines()
        kept: list[str] = []
        words = 0
        for ln in lines:
            if ln.startswith("["):
                n = len(ln.split())
                if s["cap"] and words + n > s["cap"] and words > 0:
                    break
                words += n
            kept.append(ln)
        # The header names the source file; drop it (it is a participant's file name).
        kept = [ln for ln in kept if not ln.startswith("# Source:")]
        dest = work_file(s["id"])
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text("\n".join(kept) + "\n", encoding="utf-8")
        print(f"{s['id']}: {words} words")


# --------------------------------------------------------------------------- one cell


def _cleaned(raw_tokens: list[str]) -> str:
    """Deterministic editorial cleanup for the anchors prototype: filler becomes '…'."""
    filler = {"um", "uh", "er", "erm", "ah", "hmm", "mm"}
    out: list[str] = []
    for tok in raw_tokens:
        bare = re.sub(r"[^\w']", "", tok.lower())
        if bare in filler:
            if not out or out[-1] != "...":
                out.append("...")
        else:
            out.append(tok)
    return " ".join(out)


def _norm(tok: str) -> str:
    return re.sub(r"[^\w']", "", tok.lower())


def _find_seq(tokens: list[str], needle: list[str], start: int = 0) -> int:
    """Index of the first run of tokens equal (normalised) to the needle, else -1."""
    n = [_norm(t) for t in needle if _norm(t)]
    if not n:
        return -1
    t = [_norm(x) for x in tokens]
    for i in range(start, len(t) - len(n) + 1):
        if t[i:i + len(n)] == n:
            return i
    # Forgive a wrong last word or two: match the first 3 words.
    k = min(3, len(n))
    for i in range(start, len(t) - k + 1):
        if t[i:i + k] == n[:k]:
            return i
    return -1


async def _anchors(transcripts, client, errors: list[str]) -> list[dict]:
    from pydantic import BaseModel, Field

    from bristlenose.llm.boundary import wrap_untrusted

    class AnchorQuote(BaseModel):
        first_line: int = Field(description="Line number where the passage starts")
        last_line: int = Field(description="Line number where the passage ends")
        starts_with: str = Field(description="First five words of the passage, exactly as written")
        ends_with: str = Field(description="Last five words of the passage, exactly as written")
        topic_label: str = Field(description="Two to five words naming the point or screen")
        quote_type: str = Field(default="screen_specific", description="screen_specific or general_context")
        sentiment: str | None = Field(default=None, description="frustration, confusion, doubt, surprise, "
                                      "satisfaction, delight, confidence, or empty")
        intensity: int = Field(default=1, description="1 (mild), 2 (moderate), 3 (strong)")

    class AnchorResult(BaseModel):
        quotes: list[AnchorQuote]

    raw = (HERE / "prompts" / "a010.md").read_text(encoding="utf-8")
    body = raw.split("---", 2)[2]
    system = body.split("## System", 1)[1].split("## User", 1)[0].strip()
    user = body.split("## User", 1)[1].strip()
    t = transcripts[0]
    lines = []
    for i, seg in enumerate(t.segments):
        role = {"researcher": "RESEARCHER", "observer": "OBSERVER"}.get(
            getattr(seg.speaker_role, "value", str(seg.speaker_role)), "PARTICIPANT")
        m, s = divmod(int(seg.start_time), 60)
        lines.append(f"[{i}] [{m:02d}:{s:02d}] [{role} {seg.speaker_code}] {seg.line_text}")
    prompt = user.replace("{transcript_text}", wrap_untrusted("transcript", "\n".join(lines)))
    res = await client.analyze(system_prompt=system, user_prompt=prompt, response_model=AnchorResult)
    quotes: list[dict] = []
    for q in res.quotes:
        a, b = q.first_line, q.last_line
        if not (0 <= a <= b < len(t.segments)):
            errors.append(f"anchor lines out of range: {a}-{b}")
            continue
        toks: list[str] = []
        seg_of: list[int] = []
        for k in range(a, b + 1):
            w = t.segments[k].line_text.split()
            toks += w
            seg_of += [k] * len(w)
        i0 = _find_seq(toks, q.starts_with.split())
        if i0 < 0:
            errors.append(f"start anchor not found: {q.starts_with!r}")
            i0 = 0
        end_words = q.ends_with.split()
        i1 = _find_seq(toks, end_words, start=i0)
        if i1 < 0:
            errors.append(f"end anchor not found: {q.ends_with!r}")
            i1 = len(toks) - len(end_words)
        i1 = min(len(toks) - 1, i1 + len(end_words) - 1)
        span = toks[i0:i1 + 1]
        quotes.append(dict(
            start=t.segments[seg_of[i0]].start_time, end=t.segments[seg_of[i1]].end_time,
            text=_cleaned(span), excerpt=" ".join(span), topic=q.topic_label,
            sentiment=q.sentiment or None, intensity=q.intensity))
    return quotes


def _chunked_dir(sample: str, limit: int) -> Path:
    """A copy of the sample's transcript with long participant turns cut into lines of at most `limit` words,
    at sentence ends. The words and their order are unchanged, so the lab aligns the output to the same source."""
    out = Path(tempfile.mkdtemp(prefix=f"chunk-{sample}-")) / "transcripts"
    out.mkdir(parents=True)
    lines = []
    for ln in work_file(sample).read_text(encoding="utf-8").splitlines():
        m = re.match(r"^(\[[^\]]+\] \[p\w*\] )((?:\([^)]*\) )?)(.*)$", ln)
        if not m or len(m.group(3).split()) <= limit:
            lines.append(ln)
            continue
        head, spk, body = m.groups()
        sents = re.findall(r".*?[.?!](?:\s+|$)|.+$", body)
        cur: list[str] = []
        for snt in sents:
            if cur and len(" ".join(cur + [snt]).split()) > limit:
                lines.append(head + spk + " ".join(c.strip() for c in cur))
                lines.append("")
                spk = ""  # the speaker label is a word of the transcript: only the turn's first line carries it
                cur = []
            cur.append(snt)
        if cur:
            lines.append(head + spk + " ".join(c.strip() for c in cur))
    (out / "s1.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out


async def run_cell(sample: str, prompt: str, model_id: str) -> None:
    import bristlenose.llm.prompts as prompts
    from bristlenose.config import load_settings
    from bristlenose.llm.client import LLMClient
    from bristlenose.llm.pricing import estimate_cost
    from bristlenose.pipeline import load_transcripts_from_dir
    import bristlenose.stages.s09_quote_extraction as s09
    from bristlenose.stages.s09_quote_extraction import extract_quotes

    # A work-in-progress system-prompt steer (lead-in language) must not leak into a prompt comparison.
    if hasattr(s09, "quote_context_steer"):
        s09.quote_context_steer = lambda: ""

    m = next(x for x in MODELS if x["id"] == model_id)
    p = next(x for x in PROMPTS if x["id"] == prompt)
    dest = cell_file(sample, prompt, model_id)
    dest.parent.mkdir(parents=True, exist_ok=True)
    result: dict = dict(sample=sample, prompt=prompt, model=model_id, status="ok", error=None, quotes=[])
    t0 = time.time()
    errors: list[str] = []
    client = None
    try:
        settings = load_settings(llm_provider=m["provider"], llm_model=m["model"])
        client = LLMClient(settings)
        wdir = work_file(sample).parent
        if p.get("chunk"):
            wdir = _chunked_dir(sample, p["chunk"])
        transcripts = load_transcripts_from_dir(wdir)
        if p["kind"] == "anchors":
            result["quotes"] = await _anchors(transcripts, client, errors)
        else:
            with tempfile.TemporaryDirectory() as tmp:
                repo_prompts = Path(prompts.__file__).resolve().parent
                target = Path(tmp) / "prompts"
                shutil.copytree(repo_prompts, target, ignore=shutil.ignore_patterns("__pycache__", "*.py"))
                shutil.copy2(HERE / "prompts" / f"{p.get('file', prompt)}.md", target / "quote-extraction.md")
                prompts._PROMPTS_DIR = target
                prompts._load_template.cache_clear()
                quotes, _outcome = await extract_quotes(
                    transcripts, [], client, min_quote_words=settings.min_quote_words,
                    concurrency=1, errors=errors)
            result["quotes"] = [dict(
                start=q.start_timecode, end=q.end_timecode, text=q.text, excerpt=q.verbatim_excerpt,
                topic=q.topic_label, sentiment=q.sentiment.value if q.sentiment else None,
                intensity=q.intensity) for q in quotes]
        if errors:
            result["status"] = "partial"
            result["error"] = "; ".join(dict.fromkeys(errors))[:300]
        if not result["quotes"]:
            result["status"] = "error"
            result["error"] = result["error"] or "no quotes came back"
    except Exception as exc:  # noqa: BLE001 - a lab records any failure and moves on
        result["status"] = "error"
        result["error"] = f"{type(exc).__name__}: {str(exc)[:200]}"
    result["seconds"] = round(time.time() - t0, 1)
    tr = client.tracker if client else None
    result["tokens_in"] = tr.input_tokens if tr else 0
    result["tokens_out"] = tr.output_tokens if tr else 0
    result["calls"] = tr.calls if tr else 0
    result["cancelled_calls"] = tr.cancelled_calls if tr else 0
    cost = estimate_cost(m["model"], result["tokens_in"], result["tokens_out"])
    result["cost_usd"] = round(cost, 4) if cost is not None else None
    dest.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{sample} {prompt} {model_id}: {result['status']} {len(result['quotes'])} quotes "
          f"{result['seconds']}s ${result['cost_usd']}")


# --------------------------------------------------------------------------- orchestration


def cells(only: list[str] | None = None) -> list[tuple[str, str, str]]:
    out = []
    for s in SAMPLES:
        for p in PROMPTS:
            for m in MODELS:
                key = (s["id"], p["id"], m["id"])
                if only and not all(any(o == part for part in key) for o in only):
                    continue
                out.append(key)
    return out


def run_all(parallel: int, only: list[str] | None, redo_errors: bool) -> None:
    todo = []
    for c in cells(only):
        f = cell_file(*c)
        if f.exists():
            if not (redo_errors and json.loads(f.read_text(encoding="utf-8"))["status"] == "error"):
                continue
        todo.append(c)
    print(f"{len(todo)} cells to run, {parallel} at a time")
    running: list[tuple[subprocess.Popen, tuple]] = []
    while todo or running:
        while todo and len(running) < parallel:
            c = todo.pop(0)
            proc = subprocess.Popen([sys.executable, str(Path(__file__)), "cell", *c],
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            running.append((proc, c))
        time.sleep(2)
        for item in list(running):
            proc, c = item
            if proc.poll() is not None:
                running.remove(item)
                tail = (proc.stdout.read() or "").strip().splitlines()[-1:] if proc.stdout else []
                print(" ".join(tail) or f"{c}: exit {proc.returncode}", flush=True)
    print("all cells done")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("prepare")
    sub.add_parser("plan")
    c = sub.add_parser("cell")
    c.add_argument("sample"), c.add_argument("prompt"), c.add_argument("model")
    a = sub.add_parser("all")
    a.add_argument("--parallel", type=int, default=6)
    a.add_argument("--only", nargs="*", help="sample, prompt or model ids to restrict to (all must match)")
    a.add_argument("--redo-errors", action="store_true")
    args = ap.parse_args()
    if args.cmd == "prepare":
        prepare()
    elif args.cmd == "plan":
        for cc in cells():
            print(("done  " if cell_file(*cc).exists() else "todo  ") + " ".join(cc))
    elif args.cmd == "cell":
        asyncio.run(run_cell(args.sample, args.prompt, args.model))
    else:
        run_all(args.parallel, args.only, args.redo_errors)


if __name__ == "__main__":
    main()
