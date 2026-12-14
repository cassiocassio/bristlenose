"""A judge model reviews everything the owner did NOT mark, so the owner can say yes or no to it.

    judge.py plan  [--sample S] [--model M] [--out DIR]       # calls, tokens, cost estimate. No API call.
    judge.py run   [--sample S] [--model M] [--stub] [--yes]   # run the judge (PAID unless --stub)
    judge.py build [--out DIR]                                 # rewrite review.js from the caches (no calls)

Why: the owner marks "gold" findings in the lab's Mark view, but a passage they did not mark is not
thereby worthless. The judge gives every such passage a verdict and a one-line reason, and the owner
confirms yes or no in the lab's Review view. That yields (a) candidate findings the owner missed and
(b) an over-selection measure per model: quotes a model kept that the owner judges NOT valuable.

Two lists per sample, both independent of the owner's gold set (so the judge runs once):

  KEPT passages    the word spans [g0, g1] of every model's quotes, across every prompt, merged into
                   unique passages (overlapping spans that agree on at least half of the shorter one,
                   up to MAX_PASSAGE_WORDS). The judge sees each passage with a few words of context
                   and answers {valuable: yes/no/maybe, value, kind}. Many passages per call; ids, not
                   text, round-trip, and the text always comes from the transcript in code.
  MISSED spans     the judge reads the sample's turns (participants' words are the only ones it may
                   choose; passages already kept are fenced off with the markers) and returns spans as
                   turn ids plus first and last words. Code rebuilds each span from the transcript
                   (the anchor matching of run.py) and rejects any that does not match word for word.

The judge is never told which model kept what. It uses bristlenose's LLMClient like run.py; the
prompt (prompts/judge.md) is the same for every judge model. Outputs hold participants' words, so
the caches live in the gitignored lab folder: <out>/work/judge/<sample>.json (real) or
<sample>.stub.json (--stub: deterministic fake verdicts, no API, marked as fake everywhere).
Errors never fabricate a verdict: a passage with no answer stays unanswered, and is retried next run.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import run as lab  # noqa: E402  (the anchor matching and the output folder live there)

JUDGE_MODEL = "claude-sonnet-4-6"  # fixed judge; --model changes it (the prompt never changes with it)
MAX_PASSAGE_WORDS = 120   # a merged passage never grows past this (a single longer quote stands alone)
CONTEXT_BEFORE, CONTEXT_AFTER = 12, 8   # words of context the judge sees around a passage
BATCH = 20                # passages per call
CHUNK_WORDS = 4000        # a sample longer than this goes to the missed-span judge in chunks of whole turns
MIN_SPAN, MAX_SPAN = 4, 160
VERDICTS = ("yes", "no", "maybe")
CACHE_VERSION = 1
PROMPT_FILE = HERE / "prompts" / "judge.md"


def norm(tok: str) -> str:
    return re.sub(r"[^\w']", "", tok.lower().replace("’", "'").replace("‘", "'"))


# --------------------------------------------------------------------------- data

def load_data(out: Path) -> dict:
    text = (out / "data.js").read_text(encoding="utf-8")
    return json.loads(text[text.index("=") + 1:].rstrip().rstrip(";"))


class Sample:
    """One sample's words, turn lookup and fingerprint (the fingerprint must equal lab.html's)."""

    def __init__(self, s: dict):
        self.s = s
        self.id = s["id"]
        self.turns = s["turns"]
        self.N = s.get("n_words") or sum(len(t["words"]) for t in self.turns)
        self.W = [""] * self.N
        self.turn_of = [0] * self.N
        for ti, t in enumerate(self.turns):
            for k, w in enumerate(t["words"]):
                self.W[t["g"] + k] = w
                self.turn_of[t["g"] + k] = ti
        self.part = [self.turns[self.turn_of[g]]["role"] == "participant" for g in range(self.N)]
        h = 0x811C9DC5
        for w in self.W:
            b = w.encode("utf-16-le")  # JS charCodeAt walks UTF-16 code units
            for i in range(0, len(b), 2):
                h ^= b[i] | (b[i + 1] << 8)
                h = (h * 16777619) & 0xFFFFFFFF
            h ^= 1
            h = (h * 16777619) & 0xFFFFFFFF
        self.fp = f"{self.id}:{self.N}:{h:x}"

    def text(self, a: int, b: int) -> str:
        return " ".join(self.W[a:b + 1])

    def render(self, a: int, b: int, lead: bool = False) -> str:
        """Words a..b with '/ speaker:' wherever another turn begins (and at a, if lead)."""
        out = []
        for g in range(max(0, a), min(self.N, b + 1)):
            if g > 0 and self.turn_of[g] != self.turn_of[g - 1] and (g > a or lead):
                out.append(f"/ {self.turns[self.turn_of[g]]['speaker']}:")
            out.append(self.W[g])
        return " ".join(out)

    def clock(self, g: int) -> str:
        s = int(round(self.turns[self.turn_of[g]]["start"]))
        return f"{s // 60:02d}:{s % 60:02d}"


# --------------------------------------------------------------------------- passages (the kept list)

def build_passages(S: Sample, runs: list[dict]) -> list[dict]:
    """Unique passages from every usable run's quotes: {g0, g1, by: {"prompt|model": [quote ids]}}."""
    spans = []
    for r in runs:
        if r["sample"] != S.id or (r["status"] == "error" and not r.get("quotes")):
            continue
        for q in r.get("quotes") or []:
            if 0 <= q["g0"] <= q["g1"] < S.N:
                spans.append((q["g0"], q["g1"], f"{r['prompt']}|{r['model']}", q["id"]))
    spans.sort()
    out: list[dict] = []
    cur = None
    for g0, g1, rk, qid in spans:
        if cur and g0 <= cur["g1"]:
            ov = min(g1, cur["g1"]) - g0 + 1
            shorter = min(g1 - g0 + 1, cur["g1"] - cur["g0"] + 1)
            grown = max(g1, cur["g1"]) - cur["g0"] + 1
            if ov * 2 >= shorter and (g1 <= cur["g1"] or grown <= MAX_PASSAGE_WORDS):
                cur["g1"] = max(cur["g1"], g1)
                cur["by"].setdefault(rk, []).append(qid)
                continue
        cur = dict(g0=g0, g1=g1, by={rk: [qid]})
        out.append(cur)
    for p in out:
        p["by"] = {k: sorted(v) for k, v in sorted(p["by"].items())}
    return out


def covered_words(S: Sample, passages: list[dict]) -> list[bool]:
    cov = [False] * S.N
    for p in passages:
        for g in range(p["g0"], p["g1"] + 1):
            cov[g] = True
    return cov


# --------------------------------------------------------------------------- prompt

def prompt_parts() -> tuple[str, str, str, str]:
    raw = PROMPT_FILE.read_text(encoding="utf-8")
    body = raw.split("---", 2)[2]
    system = body.split("## System", 1)[1].split("## Task A", 1)[0].strip()
    task_a = body.split("## Task A: passages", 1)[1].split("## Task B", 1)[0].strip()
    task_b = body.split("## Task B: missed spans", 1)[1].strip()
    return system, task_a, task_b, hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]


def passage_block(S: Sample, pid: str, p: dict) -> str:
    g0, g1 = p["g0"], p["g1"]
    t = S.turns[S.turn_of[g0]]
    before = S.render(g0 - CONTEXT_BEFORE, g0 - 1, lead=False) if g0 else ""
    after = S.render(g1 + 1, g1 + CONTEXT_AFTER, lead=True) if g1 + 1 < S.N else ""
    return (f"[{pid}] speaker {t['speaker']} ({t['role']}) at {S.clock(g0)}\n"
            f"before: {before or '(start of the interview)'}\nPASSAGE: {S.render(g0, g1)}\n"
            f"after: {after or '(end of the interview)'}")


def batch_prompt(S: Sample, batch: list[tuple[str, dict]]) -> tuple[str, str]:
    from bristlenose.llm.boundary import wrap_untrusted

    system, task_a, _task_b, _sha = prompt_parts()
    body = "\n\n".join(passage_block(S, pid, p) for pid, p in batch)
    return system, task_a.replace("{passages}", wrap_untrusted("passages", body))


def chunk_turns(S: Sample) -> list[tuple[int, int]]:
    """Whole-turn windows of at most CHUNK_WORDS words (one window for most samples)."""
    out, a, words = [], 0, 0
    for i, t in enumerate(S.turns):
        n = len(t["words"])
        if words and words + n > CHUNK_WORDS:
            out.append((a, i - 1))
            a, words = i, 0
        words += n
    if S.turns:
        out.append((a, len(S.turns) - 1))
    return out


def chunk_text(S: Sample, a: int, b: int, cov: list[bool]) -> str:
    lines = []
    for i in range(a, b + 1):
        t = S.turns[i]
        toks, inside = [], False
        for k, w in enumerate(t["words"]):
            c = cov[t["g"] + k]
            if c and not inside:
                toks.append("⟦")
            if inside and not c:
                toks.append("⟧")
            inside = c
            toks.append(w)
        if inside:
            toks.append("⟧")
        role = "PARTICIPANT" if t["role"] == "participant" else "CONTEXT-ONLY"
        lines.append(f"[T{i}] [{S.clock(t['g']) if t['words'] else '00:00'}] [{role} {t['speaker']}] {' '.join(toks)}")
    return "\n".join(lines)


def chunk_prompt(S: Sample, a: int, b: int, cov: list[bool]) -> tuple[str, str]:
    from bristlenose.llm.boundary import wrap_untrusted

    system, _task_a, task_b, _sha = prompt_parts()
    return system, task_b.replace("{transcript}", wrap_untrusted("transcript", chunk_text(S, a, b, cov)))


def chunk_key(S: Sample, a: int, b: int, cov: list[bool], model: str, sha: str) -> str:
    h = hashlib.sha1(f"{model}|{sha}|{a}-{b}|{chunk_text(S, a, b, cov)}".encode("utf-8")).hexdigest()[:16]
    return f"{a}-{b}:{h}"


# --------------------------------------------------------------------------- validating what the judge says

def clean_verdict(v) -> dict | None:
    val = (getattr(v, "valuable", "") or "").strip().lower()
    value = " ".join((getattr(v, "value", "") or "").split())[:300]
    if val not in VERDICTS or not value:
        return None
    return dict(valuable=val, value=value, kind=" ".join((getattr(v, "kind", "") or "").split())[:60])


def locate(S: Sample, it: dict, cov: list[bool]) -> tuple[tuple[int, int] | None, str]:
    """Rebuild a span from first/last-word anchors inside the named turns. (span, '') or (None, why)."""
    try:
        a, b = int(it["first_turn"]), int(it["last_turn"])
    except (KeyError, TypeError, ValueError):
        return None, "bad turn ids"
    if not (0 <= a <= b < len(S.turns)):
        return None, "turn ids out of range"
    if any(S.turns[i]["role"] != "participant" for i in range(a, b + 1)):
        return None, "reaches into a researcher or observer turn"
    if len({S.turns[i]["speaker"] for i in range(a, b + 1)}) > 1:
        return None, "runs across two speakers"
    base = S.turns[a]["g"]
    last = S.turns[b]
    toks = S.W[base:last["g"] + len(last["words"])]
    start_w, end_w = str(it.get("starts_with", "")).split(), str(it.get("ends_with", "")).split()
    sn, en = [norm(w) for w in start_w if norm(w)], [norm(w) for w in end_w if norm(w)]
    if len(sn) < 2 or len(en) < 2:
        return None, "anchor too short"
    i0 = lab._find_seq(toks, start_w)
    if i0 < 0 or [norm(x) for x in toks[i0:i0 + len(sn)]] != sn:
        return None, "start anchor not found word for word"
    i1 = lab._find_seq(toks, end_w, start=i0)
    if i1 < 0 or [norm(x) for x in toks[i1:i1 + len(en)]] != en:
        return None, "end anchor not found word for word"
    g0, g1 = base + i0, base + i1 + len(en) - 1
    if g1 < g0 or g1 - g0 + 1 < MIN_SPAN or g1 - g0 + 1 > MAX_SPAN:
        return None, "span too short or too long"
    inside = sum(1 for g in range(g0, g1 + 1) if cov[g])
    if inside * 2 > g1 - g0 + 1:
        return None, "already inside a kept passage"
    return (g0, g1), ""


def valid_candidates(S: Sample, raws: list[dict], cov: list[bool]) -> tuple[list[dict], dict]:
    out, why = [], {}
    for it in raws:
        span, reason = locate(S, it, cov)
        if span is None:
            why[reason] = why.get(reason, 0) + 1
            continue
        value = " ".join(str(it.get("value", "")).split())[:300]
        if not value:
            why["no value line"] = why.get("no value line", 0) + 1
            continue
        out.append(dict(g0=span[0], g1=span[1], v=dict(valuable="yes", value=value,
                                                        kind=" ".join(str(it.get("kind", "")).split())[:60])))
    out.sort(key=lambda c: (c["g0"], c["g1"]))
    keep: list[dict] = []
    for c in out:  # two reports of the same stretch are one candidate
        if keep and c["g0"] <= keep[-1]["g1"]:
            ov = min(c["g1"], keep[-1]["g1"]) - c["g0"] + 1
            if ov * 2 >= min(c["g1"] - c["g0"] + 1, keep[-1]["g1"] - keep[-1]["g0"] + 1):
                why["duplicate of another candidate"] = why.get("duplicate of another candidate", 0) + 1
                continue
        keep.append(c)
    return keep, why


# --------------------------------------------------------------------------- stub (no API, deterministic)

def _h(*parts) -> int:
    return int(hashlib.sha1("|".join(map(str, parts)).encode("utf-8")).hexdigest()[:8], 16)


STUB_VALUE = ["placeholder: names a moment of confusion", "placeholder: a workaround the participant used",
              "placeholder: small talk, nothing to use", "placeholder: a worry about trust",
              "placeholder: reads out a label with no reaction", "placeholder: a wish for something different"]
STUB_KIND = ["confusion", "workaround", "context", "trust", "narration", "suggestion"]


def stub_verdict(sid: str, g0: int, g1: int) -> dict:
    h = _h("v", sid, g0, g1)
    i = h % len(STUB_VALUE)
    return dict(valuable=("yes", "yes", "maybe", "no", "no", "maybe", "no")[h % 7],
                value="[stub] " + STUB_VALUE[i], kind=STUB_KIND[i])


def stub_missed(S: Sample, a: int, b: int, cov: list[bool]) -> list[dict]:
    """Fake candidates: runs of uncovered participant words, one in three, plus two deliberately bad ones."""
    items = []
    for ti in range(a, b + 1):
        t = S.turns[ti]
        if t["role"] != "participant":
            continue
        g, end = t["g"], t["g"] + len(t["words"])
        while g < end:
            if cov[g]:
                g += 1
                continue
            h = g
            while h < end and not cov[h]:
                h += 1
            if h - g >= 6 and _h("m", S.id, g) % 3 == 0:
                w = S.W[g:h]
                i = _h("k", S.id, g) % len(STUB_VALUE)
                items.append(dict(first_turn=ti, last_turn=ti, starts_with=" ".join(w[:5]), ends_with=" ".join(w[-5:]),
                                  value="[stub] " + STUB_VALUE[i], kind=STUB_KIND[i]))
            g = h
    items.append(dict(first_turn=a, last_turn=a, starts_with="zzz qqq xxx", ends_with="vvv www yyy",
                      value="[stub] invented words, must be rejected", kind="reject"))
    items.append(dict(first_turn=b + 5000, last_turn=b + 5000, starts_with="a b c", ends_with="d e f",
                      value="[stub] bad turn, must be rejected", kind="reject"))
    return items


# --------------------------------------------------------------------------- cache

def judge_dir(out: Path) -> Path:
    return out / "work" / "judge"


def cache_file(out: Path, sid: str, stub: bool) -> Path:
    return judge_dir(out) / (f"{sid}.stub.json" if stub else f"{sid}.json")


def load_cache(out: Path, S: Sample, model: str, sha: str, stub: bool, fresh: bool) -> dict:
    f = cache_file(out, S.id, stub)
    fresh_cache = dict(version=CACHE_VERSION, sample=S.id, fp=S.fp, model=model, prompt_sha=sha, stub=stub,
                       kept={}, chunks={}, errors=[], usage=dict(calls=0, tokens_in=0, tokens_out=0, cost_usd=0.0))
    if not f.exists() or fresh:
        return fresh_cache
    c = json.loads(f.read_text(encoding="utf-8"))
    for k, mine in (("fp", S.fp), ("model", model), ("prompt_sha", sha)):
        if c.get(k) != mine:
            raise SystemExit(f"{f.name}: its {k} is {c.get(k)!r} but this run has {mine!r}. The cache holds paid "
                             f"answers, so it is not discarded silently: pass --fresh to start over, or move the file.")
    return c


def save_cache(out: Path, c: dict) -> None:
    f = cache_file(out, c["sample"], c["stub"])
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(c, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(f)


# --------------------------------------------------------------------------- work list and plan

def todo_for(S: Sample, runs: list[dict], cache: dict | None, model: str, sha: str):
    passages = build_passages(S, runs)
    cov = covered_words(S, passages)
    pend = [(f"k{i}", p) for i, p in enumerate(passages) if cache is None or f"{p['g0']}-{p['g1']}" not in cache["kept"]]
    batches = [pend[i:i + BATCH] for i in range(0, len(pend), BATCH)]
    chunks = []
    for a, b in chunk_turns(S):
        key = chunk_key(S, a, b, cov, model, sha)
        if cache is None or key not in cache["chunks"]:
            chunks.append((a, b, key))
    return passages, cov, batches, chunks


def est_tokens(*texts: str) -> int:
    return int(sum(len(t) for t in texts) / 3.5) + 350   # characters / 3.5, plus the structured-output schema


def plan_sample(S: Sample, runs: list[dict], out: Path, model: str, stub: bool) -> dict:
    sha = prompt_parts()[3]
    f = cache_file(out, S.id, stub)
    cache = None
    if f.exists():
        try:
            cache = json.loads(f.read_text(encoding="utf-8"))
            if (cache.get("fp"), cache.get("model"), cache.get("prompt_sha")) != (S.fp, model, sha):
                cache = None
        except (OSError, ValueError):
            cache = None
    passages, cov, batches, chunks = todo_for(S, runs, cache, model, sha)
    tin = tout = 0
    for batch in batches:
        sy, us = batch_prompt(S, batch)
        tin += est_tokens(sy, us)
        tout += 40 + 70 * len(batch)
    for a, b, _k in chunks:
        sy, us = chunk_prompt(S, a, b, cov)
        tin += est_tokens(sy, us)
        part_uncovered = sum(1 for g in range(S.turns[a]["g"], S.turns[b]["g"] + len(S.turns[b]["words"])) if S.part[g] and not cov[g])
        tout += 40 + 85 * max(3, part_uncovered // 80)   # assume one candidate per ~80 uncovered participant words
    return dict(sample=S.id, passages=len(passages), quotes=sum(len(v) for p in passages for v in p["by"].values()),
                words=sum(p["g1"] - p["g0"] + 1 for p in passages), calls_a=len(batches), calls_b=len(chunks),
                cached=len(passages) - sum(len(b) for b in batches), tin=tin, tout=tout, covered=sum(cov), part=sum(S.part))


def print_plan(rows: list[dict], model: str, stub: bool) -> float | None:
    from bristlenose.llm.pricing import estimate_cost

    print(f"\nJudge plan, model {model}{'  (STUB: no API call, no cost)' if stub else ''}\n")
    print(f"{'sample':<12}{'quotes':>7}{'passages':>9}{'avg w':>6}{'cached':>7}{'calls A':>8}{'calls B':>8}{'tokens in':>11}{'tokens out':>11}")
    for r in rows:
        avg = r["words"] / r["passages"] if r["passages"] else 0
        print(f"{r['sample']:<12}{r['quotes']:>7}{r['passages']:>9}{avg:>6.0f}{r['cached']:>7}{r['calls_a']:>8}{r['calls_b']:>8}{r['tin']:>11}{r['tout']:>11}")
    tin, tout = sum(r["tin"] for r in rows), sum(r["tout"] for r in rows)
    calls = sum(r["calls_a"] + r["calls_b"] for r in rows)
    cost = estimate_cost(model, tin, tout)
    print(f"{'total':<12}{'':>7}{sum(r['passages'] for r in rows):>9}{'':>6}{sum(r['cached'] for r in rows):>7}"
          f"{sum(r['calls_a'] for r in rows):>8}{sum(r['calls_b'] for r in rows):>8}{tin:>11}{tout:>11}")
    est = "unknown (model not in bristlenose/llm/pricing.py)" if cost is None else f"about ${cost:.2f}"
    print(f"\n{calls} call(s) still to make. Estimated cost of those calls: {est}.")
    print("This is an estimate: tokens are counted as characters / 3.5 plus a schema allowance per call, passages are")
    print("assumed to need ~70 output tokens each, and ~1 missed-span candidate per 80 uncovered participant words.")
    print("Passages already answered in the cache are not charged again.")
    return cost


# --------------------------------------------------------------------------- the calls

async def run_sample(S: Sample, runs: list[dict], out: Path, model: str, provider: str, stub: bool,
                     parallel: int, fresh: bool) -> None:
    from pydantic import BaseModel, Field

    sha = prompt_parts()[3]
    cache = load_cache(out, S, model, sha, stub, fresh)
    passages, cov, batches, chunks = todo_for(S, runs, cache, model, sha)
    client = None
    if not stub and (batches or chunks):
        from bristlenose.config import load_settings
        from bristlenose.llm.client import LLMClient

        client = LLMClient(load_settings(llm_provider=provider, llm_model=model))

    class PV(BaseModel):
        id: str = Field(description="The passage id exactly as written, for example k12")
        valuable: str = Field(description="yes, maybe or no")
        value: str = Field(description="One short plain-English sentence on the research value, or why there is none")
        kind: str = Field(default="", description="A few free words naming the sort of value; empty if none")

    class PassagesOut(BaseModel):
        verdicts: list[PV]

    class MS(BaseModel):
        first_turn: int = Field(description="Turn id where the span starts")
        last_turn: int = Field(description="Turn id where the span ends")
        starts_with: str = Field(description="First five words of the span, exactly as written")
        ends_with: str = Field(description="Last five words of the span, exactly as written")
        value: str = Field(description="One short plain-English sentence on the research value")
        kind: str = Field(default="", description="A few free words naming the sort of value")

    class MissedOut(BaseModel):
        spans: list[MS]

    sem = asyncio.Semaphore(max(1, parallel))

    async def ask(system: str, user: str, model_cls):
        async with sem:
            tr = client.tracker
            a0, b0, c0 = tr.input_tokens, tr.output_tokens, tr.calls
            try:
                return await client.analyze(system_prompt=system, user_prompt=user, response_model=model_cls, max_tokens=8000)
            finally:
                cache["usage"]["calls"] += tr.calls - c0
                cache["usage"]["tokens_in"] += tr.input_tokens - a0
                cache["usage"]["tokens_out"] += tr.output_tokens - b0
                from bristlenose.llm.pricing import estimate_cost

                cache["usage"]["cost_usd"] = round(cache["usage"]["cost_usd"] + (estimate_cost(
                    model, tr.input_tokens - a0, tr.output_tokens - b0) or 0), 4)

    async def do_batch(i: int, batch):
        tag = f"{S.id} passages {i + 1}/{len(batches)}"
        try:
            if stub:
                res = PassagesOut(verdicts=[PV(id=pid, **stub_verdict(S.id, p["g0"], p["g1"])) for pid, p in batch])
            else:
                system, user = batch_prompt(S, batch)
                res = await ask(system, user, PassagesOut)
        except Exception as exc:  # noqa: BLE001 - recorded, never turned into a verdict
            cache["errors"].append(f"{tag}: {type(exc).__name__}: {str(exc)[:200]}")
            print(f"  {tag}: FAILED {type(exc).__name__}", flush=True)
            save_cache(out, cache)
            return
        by_id = dict(batch)
        got, bad = 0, 0
        for v in res.verdicts:
            p = by_id.get(v.id)
            cv = clean_verdict(v)
            key = f"{p['g0']}-{p['g1']}" if p else None
            if p is None or cv is None or key in cache["kept"]:
                bad += 1
                continue
            cache["kept"][key] = cv
            got += 1
        missing = len(batch) - got
        if missing:
            cache["errors"].append(f"{tag}: {missing} passage(s) came back without a usable verdict ({bad} unusable)")
        print(f"  {tag}: {got}/{len(batch)} verdicts", flush=True)
        save_cache(out, cache)

    async def do_chunk(j: int, a: int, b: int, key: str):
        tag = f"{S.id} missed-span chunk {j + 1}/{len(chunks)}"
        try:
            if stub:
                raws = stub_missed(S, a, b, cov)
            else:
                system, user = chunk_prompt(S, a, b, cov)
                res = await ask(system, user, MissedOut)
                raws = [s.model_dump() for s in res.spans]
        except Exception as exc:  # noqa: BLE001
            cache["errors"].append(f"{tag}: {type(exc).__name__}: {str(exc)[:200]}")
            print(f"  {tag}: FAILED {type(exc).__name__}", flush=True)
            save_cache(out, cache)
            return
        cache["chunks"][key] = dict(turns=[a, b], raw=raws)
        ok, why = valid_candidates(S, raws, cov)
        print(f"  {tag}: {len(ok)} of {len(raws)} spans kept" + (f" (rejected: {why})" if why else ""), flush=True)
        save_cache(out, cache)

    await asyncio.gather(*[do_batch(i, b) for i, b in enumerate(batches)],
                         *[do_chunk(j, a, b, k) for j, (a, b, k) in enumerate(chunks)])
    save_cache(out, cache)


# --------------------------------------------------------------------------- review.js

def write_review(out: Path, quiet: bool = False) -> Path | None:
    """Write <out>/review.js from the caches (real preferred over stub, per sample). None if no cache exists."""
    if not judge_dir(out).exists():
        return None
    lab_data = load_data(out)
    sha = prompt_parts()[3]
    samples, models, any_stub, notes = {}, set(), False, []
    for sd in lab_data["samples"]:
        S = Sample(sd)
        f = cache_file(out, S.id, False)
        if not f.exists():
            f = cache_file(out, S.id, True)
        if not f.exists():
            continue
        c = json.loads(f.read_text(encoding="utf-8"))
        if c.get("fp") != S.fp:
            notes.append(f"{S.id}: cache is for a different version of the text, skipped")
            continue
        passages = build_passages(S, lab_data["runs"])
        cov = covered_words(S, passages)
        kept, unresolved = [], 0
        for p in passages:
            v = c["kept"].get(f"{p['g0']}-{p['g1']}")
            unresolved += v is None
            kept.append(dict(g0=p["g0"], g1=p["g1"], by=p["by"], v=v))
        raws, stale = [], 0
        live = {chunk_key(S, a, b, cov, c["model"], c["prompt_sha"]) for a, b in chunk_turns(S)}
        for k, ch in c["chunks"].items():
            if k in live:
                raws += ch["raw"]
            else:
                stale += 1
        missed, why = valid_candidates(S, raws, cov)
        unchecked = len(live - set(c["chunks"]))
        samples[S.id] = dict(fp=S.fp, model=c["model"], stub=bool(c.get("stub")), kept=kept, missed=missed,
                             unresolved=unresolved, missed_chunks_missing=unchecked, rejected=why,
                             errors=c.get("errors", [])[-5:], prompt_sha_current=(c["prompt_sha"] == sha))
        models.add(c["model"])
        any_stub = any_stub or bool(c.get("stub"))
        if stale:
            notes.append(f"{S.id}: {stale} cached missed-span chunk(s) belong to older data and are not used")
    if not samples:
        return None
    review = dict(generated=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), data_generated=lab_data.get("generated"),
                  judge_models=sorted(models), stub=any_stub, samples=samples)
    path = out / "review.js"
    path.write_text("window.REVIEW = " + json.dumps(review, ensure_ascii=False) + ";\n", encoding="utf-8")
    if not quiet:
        nk = sum(len(s["kept"]) for s in samples.values())
        nm = sum(len(s["missed"]) for s in samples.values())
        nu = sum(s["unresolved"] for s in samples.values())
        print(f"review.js: {len(samples)} sample(s), {nk} kept passages ({nu} without a verdict), {nm} missed-span candidates"
              f"{'  [CONTAINS STUB VERDICTS]' if any_stub else ''} -> {path}")
        for n in notes:
            print("  note:", n)
    return path


# --------------------------------------------------------------------------- cli

def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("plan", "run", "build"):
        sp = sub.add_parser(name)
        sp.add_argument("--out", type=Path, default=lab.OUT, help="folder holding data.js (default: trial-runs/quote-prompt-lab)")
        if name != "build":
            sp.add_argument("--sample", action="append", help="only this sample id (repeatable)")
            sp.add_argument("--model", default=JUDGE_MODEL, help=f"judge model (default {JUDGE_MODEL})")
            sp.add_argument("--provider", default=None, help="default: from the model name (claude-* anthropic, gpt-* openai, gemini-* google)")
            sp.add_argument("--stub", action="store_true", help="deterministic fake verdicts, no API call")
        if name == "run":
            sp.add_argument("--parallel", type=int, default=3)
            sp.add_argument("--yes", action="store_true", help="do not ask before making paid calls")
            sp.add_argument("--fresh", action="store_true", help="ignore and replace an existing cache")
    args = ap.parse_args()
    out = args.out.resolve()
    if args.cmd == "build":
        if write_review(out) is None:
            print("no judge output to build from")
        return
    data = load_data(out)
    if data.get("fixture"):
        print("*** FIXTURE DATA ***")
    samples = [Sample(s) for s in data["samples"] if not args.sample or s["id"] in args.sample]
    if not samples:
        raise SystemExit(f"no such sample; data.js has {[s['id'] for s in data['samples']]}")
    model = args.model
    provider = args.provider or ("anthropic" if model.startswith("claude") else "openai" if model.startswith(("gpt", "o")) else "google")
    rows = [plan_sample(S, data["runs"], out, model, args.stub) for S in samples]
    if args.cmd == "plan":
        print_plan(rows, model, args.stub)
        return
    print_plan(rows, model, args.stub)
    todo = sum(r["calls_a"] + r["calls_b"] for r in rows)
    if not todo:
        print("nothing to do: every passage and chunk is already answered")
    elif not args.stub and not args.yes:
        if not sys.stdin.isatty():
            raise SystemExit("this run spends money; re-run with --yes after reading the estimate above")
        if input("Make these paid calls? [y/N] ").strip().lower() != "y":
            raise SystemExit("not run")
    t0 = time.time()
    for S in samples:
        asyncio.run(run_sample(S, data["runs"], out, model, provider, args.stub, args.parallel, args.fresh))
    print(f"done in {time.time() - t0:.1f}s")
    write_review(out)


if __name__ == "__main__":
    main()
