"""Align every cell's quotes to its source transcript, compute the stats, write data.js.

    build.py            # reads trial-runs/quote-prompt-lab/cells, writes data.js + lab.html beside them
                        # (and prints finding survival if a gold.json sits there: see gold.py;
                        # and writes review.js if the judge has run: see judge.py)

No LLM calls. See SCHEMA.md for what data.js holds and what the page does with it.
"""

from __future__ import annotations

import difflib
import json
import re
import shutil
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import run as lab  # noqa: E402

KINDS = ("same", "new", "moved", "bracket", "cut")


def norm(tok: str) -> str:
    # curly apostrophes and quotes are the same word as the straight ones in the transcript
    return re.sub(r"[^\w']", "", tok.lower().replace("\u2019", "'").replace("\u2018", "'"))


def load_sample(meta: dict) -> dict:
    from bristlenose.pipeline import load_transcripts_from_dir

    t = load_transcripts_from_dir(lab.work_file(meta["id"]).parent)[0]
    turns, g = [], 0
    for i, seg in enumerate(t.segments):
        words = seg.line_text.split()
        role = getattr(seg.speaker_role, "value", str(seg.speaker_role))
        role = {"researcher": "moderator"}.get(role, role)
        if role == "unknown":
            role = "participant" if seg.speaker_code.startswith("p") else "moderator"
        turns.append(dict(i=i, start=seg.start_time, speaker=seg.speaker_code, role=role, g=g, words=words))
        g += len(words)
    n_part = sum(len(x["words"]) for x in turns if x["role"] == "participant")
    return dict(id=meta["id"], title=meta["title"], blurb=meta["blurb"], language=meta["language"],
                turns=turns, n_words=g, n_participant_words=n_part)


# Words the editorial policy lets a model drop (the earlier measurements forgave them too).
FILLERS = {"um", "umm", "uh", "uhh", "er", "erm", "ah", "hmm", "hm", "mm", "like", "so", "well",
           "yeah", "okay", "ok", "just", "actually", "basically", "right"}


LABEL_MAX = 4  # the most tokens a speaker label runs to


def label_len(words: list[str]) -> int:
    """How many leading tokens are the line's speaker label: 2 for "(Speaker A)", 1 for "(Ana)", 0 for none.

    The transcript writer puts the label after the speaker code, and the lab reads transcripts with the
    labels left in the text. They stay in the word stream (word numbers must not move: the owner's marks
    are kept by word number), but nobody said them."""
    if words and words[0].startswith("("):
        for k, w in enumerate(words[:LABEL_MAX]):
            if w.endswith(")"):
                return k + 1
    return 0


def flat(sample: dict) -> tuple[list[str], list[float], list[bool], list[bool]]:
    toks, times, part, ign = [], [], [], []
    for t in sample["turns"]:
        n_label = label_len(t["words"])
        for k, w in enumerate(t["words"]):
            n = norm(w)
            # ignorable when silently dropped: filler words, stutters ("it's it's"), bare punctuation,
            # and the line's speaker label (a quote that runs across a line break has not left it out)
            ign.append(k < n_label or not n or n in FILLERS or (bool(toks) and toks[-1] == n))
            toks.append(n)
            times.append(t["start"])
            part.append(t["role"] == "participant")
    return toks, times, part, ign


def tokenise_quote(text: str) -> list[tuple[str, str]]:
    """Quote words with a first-pass kind: 'cut', 'bracket' or 'word'."""
    out, in_br = [], False
    # models often glue the mark to a word ("what's new.... I clicked"); space it out so it counts
    # as a cut, not as silently dropped words. Runs of 3+ dots, or the ellipsis character.
    text = re.sub(r"(\.{3,}|…)", r" \1 ", text)
    for w in text.split():
        if in_br or w.startswith("["):
            out.append((w, "bracket"))
            in_br = "]" not in w
        elif re.fullmatch(r"[.…]+", w):
            out.append((w, "cut"))
        else:
            # a word glued to an ellipsis ("so...") keeps the word; the dots are not a word
            out.append((w, "word"))
    return out


LEAD_FAR = 12    # source words between a quote's first matched block and its second before the first is doubted
LEAD_REACH = 12  # how far before the second block the same words are looked for


def settle_lead(blocks: list[difflib.Match], qn: list[str], toks: list[str], base: int) -> list[difflib.Match]:
    """Put a stray leading match beside the rest of the quote.

    difflib takes the earliest of several equal matches. Where a quote opens with a word or two and then
    leaves words out ("Okay... maybe I'd have to try"), the opening is matched to the first "okay" in the
    window, well before the quote, and every word in between counts as left out. So a first block that
    sits more than LEAD_FAR words before the second is moved to the same words within LEAD_REACH words
    before it. If they are not there and the block is one or two words, it is left unmatched (the quote
    words then show as new) and the next block is looked at the same way. A longer block stays put.

    Measured 14 Dec 2026 over the 4,113 quotes of the grid, against a check that finds the quote's own
    excerpt first: starts more than 8 words apart, 105 before this and 7 after; no end moved.
    docs/design-prompt-ledger.md, Scoring traps."""
    bl = list(blocks)
    while len(bl) > 1 and bl[1].b - (bl[0].b + bl[0].size) > LEAD_FAR:
        m = bl[0]
        want = qn[m.a:m.a + m.size]
        nxt = base + bl[1].b
        hit = None
        for s in range(nxt - m.size, max(base, nxt - m.size - LEAD_REACH) - 1, -1):
            if toks[s:s + m.size] == want:
                hit = s
                break
        if hit is not None:
            bl[0] = difflib.Match(m.a, hit - base, m.size)
            break
        if m.size > 2:
            break
        bl.pop(0)
    return bl


def align_quote(q: dict, toks: list[str], times: list[float], ign: list[bool]) -> dict:
    qt = tokenise_quote(q["text"])
    start, end = float(q.get("start") or 0), float(q.get("end") or 0)
    lo = hi = None
    for slack in (60, 240):
        idx = [i for i, tm in enumerate(times) if start - slack <= tm <= end + slack]
        if idx:
            lo, hi = idx[0], idx[-1] + 1
            break
    words = [(w, k) for w, k in qt if k == "word" and norm(w)]
    qn = [norm(w) for w, _ in words]

    def match(a: int, b: int):
        sm = difflib.SequenceMatcher(None, qn, toks[a:b], autojunk=False)
        blocks = [m for m in sm.get_matching_blocks() if m.size]
        return sum(m.size for m in blocks), blocks

    best = (0, [], 0, len(toks))
    if lo is not None:
        n, bl = match(lo, hi)
        best = (n, bl, lo, hi)
    if best[0] < 0.6 * max(1, len(qn)):
        n, bl = match(0, len(toks))
        if n > best[0]:
            best = (n, bl, 0, len(toks))
    _, blocks, base, _ = best
    blocks = settle_lead(blocks, qn, toks, base)

    qmatch: dict[int, int] = {}
    for m in blocks:
        for j in range(m.size):
            qmatch[m.a + j] = base + m.b + j
    kept_src = sorted(qmatch.values())
    ops, wi = [], 0
    unmatched_src = set()
    if kept_src:
        unmatched_src = set(range(kept_src[0], kept_src[-1] + 1)) - set(kept_src)
    pool = {toks[i] for i in unmatched_src}
    n_same = 0
    for w, kind in qt:
        if kind == "bracket":
            ops.append(dict(k="bracket", w=w))
        elif kind == "cut":
            ops.append(dict(k="cut", w="…"))
        elif not norm(w):
            ops.append(dict(k="same", w=w))
        else:
            if wi in qmatch:
                ops.append(dict(k="same", w=w))
                n_same += 1
            elif norm(w) in pool:
                ops.append(dict(k="moved", w=w))
            else:
                ops.append(dict(k="new", w=w))
            wi += 1
    # Source gaps between consecutive matched words: marked by a cut in the quote, or dropped.
    dropped, cut_words, ignored = [], [], []
    prev_j, prev_s = None, None
    gap_cut = {}
    # which quote positions carry a cut op, as positions among matchable words
    wpos = 0
    cut_before: set[int] = set()
    for w, kind in qt:
        if kind == "cut":
            cut_before.add(wpos)
        elif kind == "word" and norm(w):
            wpos += 1
    cut_before_end = wpos in cut_before
    for j in sorted(qmatch):
        s = qmatch[j]
        if prev_s is not None and s - prev_s > 1:
            ignored.extend(x for x in range(prev_s + 1, s) if ign[x])  # filler the model took out: not part of the quote
            gap = [x for x in range(prev_s + 1, s) if not ign[x]]
            marked = any(p in cut_before for p in range(prev_j + 1, j + 1))
            (cut_words if marked else dropped).extend(gap)
        prev_j, prev_s = j, s
    del gap_cut, cut_before_end
    g0 = kept_src[0] if kept_src else -1
    g1 = kept_src[-1] if kept_src else -1
    scored = sum(1 for o in ops if o["k"] in ("same", "new", "moved"))
    return dict(
        g0=g0, g1=g1, start=start, end=end, text=q["text"], excerpt=q.get("excerpt") or "",
        topic=q.get("topic") or "", sentiment=q.get("sentiment"), intensity=q.get("intensity") or 1,
        ops=ops, dropped=dropped, cut=cut_words, ignored=ignored,
        match=round(n_same / scored, 3) if scored else 0.0,
        _kept=kept_src,
    )


def stats_for(quotes: list[dict], sample: dict, toks: list[str], part: list[bool]) -> dict:
    n_part = max(1, sum(part))
    kept: set[int] = set()
    kinds = dict.fromkeys(KINDS, 0)
    exact = 0
    covers, lengths = [], []
    for q in quotes:
        kept.update(q["_kept"])
        for o in q["ops"]:
            kinds[o["k"]] += 1
        if not q["dropped"] and not any(o["k"] in ("new", "moved") for o in q["ops"]):
            exact += 1
        lengths.append(sum(1 for o in q["ops"] if o["k"] != "cut"))
        span = (q["g1"] - q["g0"] + 1) if q["g0"] >= 0 else 0
        ex = len(q["excerpt"].split())
        covers.append(min(1.0, ex / span) if span else 0.0)
    total = max(1, sum(kinds.values()))
    pw = [i for i, p in enumerate(part) if p]
    thirds = []
    for a in range(3):
        seg = pw[a * len(pw) // 3:(a + 1) * len(pw) // 3]
        thirds.append(round(100 * sum(1 for i in seg if i in kept) / max(1, len(seg)), 1))
    pct = lambda x: round(100 * x, 1)  # noqa: E731
    return dict(
        n_quotes=len(quotes),
        median_quote_words=statistics.median(lengths) if lengths else 0,
        selected_pct=pct(sum(1 for i in kept if i < len(part) and part[i]) / n_part),
        same_pct=pct(kinds["same"] / total), new_pct=pct(kinds["new"] / total),
        moved_pct=pct(kinds["moved"] / total), bracket_pct=pct(kinds["bracket"] / total),
        cut_pct=pct(kinds["cut"] / total),
        exact_pct=pct(exact / max(1, len(quotes))),
        excerpt_cover_median=pct(statistics.median(covers)) if covers else 0.0,
        third_pct=thirds,
    )


def mod_in_turn(sample: dict, labels: list[dict]) -> list[int]:
    """Global word indices of moderator words that sit inside a participant's turn (hand labels, status "sure").

    Each phrase is found in the participant-only word stream. A label with a `context` matches context + phrase
    and marks only the phrase. A phrase that occurs more than once is taken at the occurrence nearest its `at` time."""
    stream = [(t["g"] + k, norm(w), t["start"]) for t in sample["turns"] if t["role"] == "participant"
              for k, w in enumerate(t["words"])]
    toks = [x[1] for x in stream]
    out: set[int] = set()
    for lab_ in labels:
        if lab_.get("status") != "sure":
            continue
        ph = [norm(w) for w in lab_["phrase"].split()]
        cx = [norm(w) for w in lab_.get("context", "").split()]
        want = cx + ph
        hits = [i + len(cx) for i in range(len(toks) - len(want) + 1) if toks[i:i + len(want)] == want]
        if not hits:
            print(f"  moderator-in-turn: not found in {sample['id']}: {lab_['phrase'][:40]!r}")
            continue
        mm, ss = (lab_.get("at") or "0:0").split(":")[-2:]
        at = int(mm) * 60 + int(ss)
        i = min(hits, key=lambda h: abs(stream[h][2] - at))
        out.update(stream[i + k][0] for k in range(len(ph)))
    return sorted(out)


def main() -> None:
    out = lab.OUT
    samples = {m["id"]: load_sample(m) for m in lab.SAMPLES}
    mit = out / "moderator-in-turn.json"  # optional hand labels (private, beside data.js): see mod_in_turn()
    if mit.exists():
        lbl = json.loads(mit.read_text(encoding="utf-8")).get("samples", {})
        for sid, smp in samples.items():
            if lbl.get(sid):
                smp["mod_in_turn"] = mod_in_turn(smp, lbl[sid])
                print(f"  {sid}: {len(smp['mod_in_turn'])} moderator words inside participant turns")
    flats = {sid: flat(s) for sid, s in samples.items()}
    runs = []
    for f in sorted((out / "cells").glob("*.json")):
        c = json.loads(f.read_text(encoding="utf-8"))
        toks, times, part, ign = flats[c["sample"]]
        quotes = []
        for q in c["quotes"]:
            quotes.append(align_quote(q, toks, times, ign))
        quotes.sort(key=lambda q: (q["g0"] if q["g0"] >= 0 else 10**9, q["start"]))
        for i, q in enumerate(quotes):
            q["id"] = i
        stats = stats_for(quotes, samples[c["sample"]], toks, part) if quotes else None
        for q in quotes:
            q.pop("_kept")
        runs.append(dict(
            sample=c["sample"], prompt=c["prompt"], model=c["model"], status=c["status"], error=c.get("error"),
            seconds=c.get("seconds"), cost_usd=c.get("cost_usd"), tokens_in=c.get("tokens_in"),
            tokens_out=c.get("tokens_out"), calls=c.get("calls"), stats=stats, quotes=quotes))
    prompts = []
    for p in lab.PROMPTS:
        prompts.append({**p, "text": (HERE / "prompts" / f"{p.get('file', p['id'])}.md").read_text(encoding="utf-8")})
    models = [{k: m[k] for k in ("id", "label", "tag", "provider")} for m in lab.MODELS]
    models += [{**{k: m[k] for k in ("id", "label", "tag", "provider")}, "extra": True} for m in lab.EXTRA_MODELS]
    data = dict(generated=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                samples=list(samples.values()), prompts=prompts, models=models, runs=runs)
    (out / "data.js").write_text("window.LAB = " + json.dumps(data, ensure_ascii=False) + ";\n", encoding="utf-8")
    page = HERE / "lab.html"
    if page.exists():
        shutil.copy2(page, out / "lab.html")
    print(f"{len(runs)} runs, {sum(len(r['quotes']) for r in runs)} quotes -> {out / 'data.js'}")
    if (out / "work" / "judge").exists():  # the judge's verdicts, if judge.py has run: review.js beside data.js
        import judge  # noqa: E402

        judge.write_review(out)
    if (out / "gold.json").exists() or (out / "review.json").exists():  # the owner's answers, exported from the page
        import gold  # noqa: E402

        gold.report(out)


if __name__ == "__main__":
    main()
