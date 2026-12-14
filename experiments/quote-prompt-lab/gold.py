"""Print finding survival per (sample, prompt, model) from a gold set, without the browser.

    gold.py [folder]     # folder holds data.js and gold.json (default: trial-runs/quote-prompt-lab)

gold.json is the file the page's Export button writes: {sample: [{g0, g1, type, text, spans?}]} (spans: [[a, b], ...] only when a finding has several parts) (type may be
null: a finding marked without one). build.py calls report() at the end when a gold.json or a
review.json sits next to data.js.

review.json is what the Review view exports: the owner's yes/no on the judge's passages. From it the
report adds OVER-KEPT per (prompt, model): the quotes of that model inside kept passages the owner
answered "no" (Not valuable), as a count and a share of the model's kept words. Same rules as lab.html:
only answered passages count, and a "no" passage that overlaps a gold finding is ignored (valuable by
definition).

The rules are the same as in lab.html (keep the two in step):
  a finding SURVIVES iff its whole word span lies inside ONE quote's [g0, g1] and no word of
  the span inside that quote is silently dropped, or sits where the quote has a new or moved
  word. Otherwise the miss is NOT SELECTED (no quote touches it), CLIPPED (some quotes overlap
  but together leave words uncovered), SPLIT (two or more quotes, each partial, together
  cover every word) or HOLLOWED (one quote covers it, but words inside are dropped or reworded).
Words the quote left out at a marked "..." are not silent, so they do not hollow a finding.

No LLM calls, no dependencies.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT = HERE.parent.parent / "trial-runs" / "quote-prompt-lab"
CLASSES = (("kept", "kept"), ("miss", "not selected"), ("clip", "clipped"), ("hollow", "hollowed"), ("split", "split"))


def norm(tok: str) -> str:
    return re.sub(r"[^\w']", "", tok.lower().replace("’", "'").replace("‘", "'"))


def load_lab(folder: Path) -> dict:
    text = (folder / "data.js").read_text(encoding="utf-8")
    return json.loads(text[text.index("=") + 1:].rstrip().rstrip(";"))


def sample_words(sample: dict) -> list[str]:
    words: list[str] = [""] * sample["n_words"]
    for t in sample["turns"]:
        for k, w in enumerate(t["words"]):
            words[t["g"] + k] = w
    return words


def insertions(q: dict, wn: list[str]) -> list[tuple[int, int, int]]:
    """(a, b, n): n new or moved words sitting between source words a and b that the quote matched."""
    dropped, cut = set(q.get("dropped") or []), set(q.get("cut") or [])
    cand = [g for g in range(q["g0"], q["g1"] + 1) if g not in dropped and g not in cut]
    ci, prev, pend, out = 0, -1, 0, []
    for o in q.get("ops") or []:
        if o["k"] in ("new", "moved"):
            pend += 1
            continue
        if o["k"] != "same":
            continue
        n = norm(o["w"])
        if not n:
            continue
        j = ci
        while j < len(cand) and wn[cand[j]] != n:
            j += 1
        if j >= len(cand):
            continue
        at = cand[j]
        ci = j + 1
        if pend:
            out.append((prev, at, pend))
            pend = 0
        prev = at
    return out


def spans_of(f: dict) -> list[tuple[int, int]]:
    """A finding's parts: [(g0, g1), ...]. One part unless the owner marked a gap (Shift-drag in the page)."""
    sp = f.get("spans")
    return [(int(a), int(b)) for a, b in sp] if sp else [(f["g0"], f["g1"])]


def classify(f: dict, quotes: list[dict], wn: list[str]) -> dict:
    sp = spans_of(f)
    cover = [q for q in quotes if q["g0"] <= f["g0"] and q["g1"] >= f["g1"]]
    over = [q for q in quotes if any(q["g0"] <= b and q["g1"] >= a for a, b in sp)]
    if cover:
        bad = None
        for q in cover:
            dropped = sum(1 for g in q.get("dropped") or [] if any(a <= g <= b for a, b in sp))
            ins = sum(n for a, b, n in insertions(q, wn) if any(a >= x and b <= y for x, y in sp))
            if not dropped and not ins:
                return dict(cls="kept", why=f"whole in quote #{q['id']}")
            if bad is None or dropped + ins < bad[1] + bad[2]:
                bad = (q["id"], dropped, ins)
        qid, dropped, ins = bad
        bits = ([f"{dropped} left out"] if dropped else []) + ([f"{ins} new or moved"] if ins else [])
        return dict(cls="hollow", why=f"quote #{qid}: " + ", ".join(bits))
    if not over:
        return dict(cls="miss", why="no quote touches it")
    covered = set()
    for q in over:
        for a, b in sp:
            covered.update(range(max(q["g0"], a), min(q["g1"], b) + 1))
    ids = ", ".join(f"#{q['id']}" for q in over)
    n, total = len(covered), sum(b - a + 1 for a, b in sp)
    if n == total and len(over) > 1:
        return dict(cls="split", why=f"quotes {ids}, each partial")
    return dict(cls="clip", why=f"{'quotes' if len(over) > 1 else 'quote'} {ids} cover{'' if len(over) > 1 else 's'} {n} of {total} words")


def results(lab: dict, gold: dict):
    """Yield (sample, prompt, model, [finding, ...], [classification, ...]) for every usable run."""
    samples = {s["id"]: s for s in lab["samples"]}
    for sid, items in gold.items():
        if sid.startswith("_"):
            continue
        s = samples.get(sid)
        if not s:
            print(f"gold.json names sample {sid!r}, which data.js does not have: skipped", file=sys.stderr)
            continue
        words = sample_words(s)
        wn = [norm(w) for w in words]
        for it in items:
            text = " … ".join(" ".join(words[a:b + 1]) for a, b in spans_of(it))
            if it.get("text") and " ".join(it["text"].split()) != text:
                raise SystemExit(f"{sid} {it['g0']}-{it['g1']}: the finding's text is not this data's text; wrong dataset?")
        for r in lab["runs"]:
            if r["sample"] != sid or (r["status"] == "error" and not r["quotes"]):
                continue
            qs = [q for q in r["quotes"] if q["g0"] >= 0 and q["g1"] >= q["g0"]]
            yield sid, r["prompt"], r["model"], items, [classify(f, qs, wn) for f in items]


def kept_words(q: dict) -> int:
    if q["g0"] < 0:
        return 0
    return max(0, q["g1"] - q["g0"] + 1 - len(q.get("dropped") or []) - len(q.get("cut") or []))


def overkept(lab: dict, review: dict, gold: dict) -> dict:
    """{(prompt, model): {n, m, w, tw}} over every sample the review answered.

    n = quotes inside passages answered "no", m = quotes inside passages answered yes or no (the
    denominator of what was reviewed), w = kept words of the n quotes, tw = all kept words of the
    model's run in the samples counted.
    """
    out: dict[tuple[str, str], dict[str, int]] = {}
    runs = {(r["sample"], r["prompt"], r["model"]): r for r in lab["runs"]}
    samples = {s["id"] for s in lab["samples"]}
    for sid, items in review.items():
        if sid.startswith("_") or sid not in samples:
            continue
        golds = gold.get(sid, [])
        counted: set[tuple[str, str]] = set()
        for e in items:
            if e.get("kind") != "kept" or e.get("answer") not in ("yes", "no"):
                continue
            if e["answer"] == "no" and any(a <= e["g1"] and b >= e["g0"] for f in golds for a, b in spans_of(f)):
                continue
            for key, qids in (e.get("by") or {}).items():
                pid, mid = key.split("|", 1)
                r = runs.get((sid, pid, mid))
                if not r:
                    continue
                byid = {q["id"]: q for q in r["quotes"]}
                t = out.setdefault((pid, mid), {"n": 0, "m": 0, "w": 0, "tw": 0})
                if (pid, mid) not in counted:
                    counted.add((pid, mid))
                    t["tw"] += sum(kept_words(q) for q in r["quotes"])
                for qid in qids:
                    t["m"] += 1
                    if e["answer"] == "no":
                        t["n"] += 1
                        t["w"] += kept_words(byid[qid]) if qid in byid else 0
    return out


def report_overkept(lab: dict, folder: Path, gold: dict) -> None:
    rp = folder / "review.json"
    if not rp.exists():
        return
    review = json.loads(rp.read_text(encoding="utf-8"))
    meta = review.get("_meta") or {}
    answered = sum(1 for k, v in review.items() if not k.startswith("_") for e in v)
    print(f"\nOver-kept: {answered} review answer(s) from {rp}")
    if meta.get("stub") or lab.get("fixture"):
        print("*** " + ("STUB JUDGE VERDICTS, " if meta.get("stub") else "") + "FIXTURE DATA: NOT A REAL MEASUREMENT ***")
    print("Quotes a model kept inside passages you answered Not valuable. Only passages you have answered count.")
    ok = overkept(lab, review, gold)
    prompts = {p["id"]: p["label"] for p in lab["prompts"]}
    models = {m["id"]: m["label"] for m in lab["models"]}
    mids = [m["id"] for m in lab["models"]]
    w = max([len(v) for v in models.values()] + [5])
    print(f"\n{'prompt':<20}" + "".join(f"{models[m]:<{w + 2}}" for m in mids))
    for p in lab["prompts"]:
        line = f"{p['label']:<20}"
        for m in mids:
            t = ok.get((p["id"], m))
            cell = "-" if not t else f"{t['n']}/{t['m']} q, {100 * t['w'] / t['tw']:.1f}% words" if t["tw"] else "-"
            line += f"{cell:<{w + 2}}"
        print(line)
    print("(n/m q = quotes in Not valuable passages / quotes in all answered passages; % = share of the model's kept words)")


def report(folder: Path = DEFAULT) -> None:
    gp = folder / "gold.json"
    if not gp.exists():
        if (folder / "review.json").exists():
            report_overkept(load_lab(folder), folder, {})
        return
    lab = load_lab(folder)
    gold = {k: sorted(v, key=lambda f: (f["g0"], f["g1"])) for k, v in json.loads(gp.read_text(encoding="utf-8")).items() if not k.startswith("_")}
    n = sum(len(v) for v in gold.values())
    print(f"\nFinding survival: {n} findings in {len(gold)} sample(s), from {gp}")
    if lab.get("fixture"):
        print("*** FIXTURE DATA, NOT REAL MODEL OUTPUT ***")
    prompts = {p["id"]: p["label"] for p in lab["prompts"]}
    models = {m["id"]: m["label"] for m in lab["models"]}
    rows = list(results(lab, gold))
    w = max([len(v) for v in models.values()] + [5])
    print(f"\n{'sample':<8}{'prompt':<20}{'model':<{w + 2}}{'kept':>7}  misses")
    totals: dict[tuple[str, str], list[int]] = {}
    for sid, pid, mid, items, res in rows:
        kept = sum(1 for r in res if r["cls"] == "kept")
        miss = ", ".join(f"{c[1]} {sum(1 for r in res if r['cls'] == c[0])}" for c in CLASSES[1:]
                         if any(r["cls"] == c[0] for r in res)) or "-"
        print(f"{sid:<8}{prompts[pid]:<20}{models[mid]:<{w + 2}}{kept:>3}/{len(items):<3}  {miss}")
        t = totals.setdefault((pid, mid), [0, 0])
        t[0] += kept
        t[1] += len(items)
    print("\nAll samples (findings kept / findings, runs that exist only)")
    mids = [m["id"] for m in lab["models"]]
    print(f"{'prompt':<20}" + "".join(f"{models[m]:<{w + 2}}" for m in mids))
    for p in lab["prompts"]:
        line = f"{p['label']:<20}"
        for m in mids:
            t = totals.get((p["id"], m))
            line += f"{(f'{t[0]}/{t[1]} {round(100 * t[0] / t[1])}%' if t and t[1] else '-'):<{w + 2}}"
        print(line)
    print("\nMisses, finding by finding")
    for sid, pid, mid, items, res in rows:
        for f, r in zip(items, res):
            if r["cls"] != "kept":
                print(f"  {sid} {prompts[pid]} / {models[mid]}: [{f['g0']}-{f['g1']}] {f.get('type') or 'finding'} "
                      f"{dict(CLASSES)[r['cls']].upper()}: {r['why']}")
    report_overkept(lab, folder, gold)


if __name__ == "__main__":
    report(Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT)
