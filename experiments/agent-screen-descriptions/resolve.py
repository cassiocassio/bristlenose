"""Step 4: does a local text search over descriptions + OCR text find the screen a researcher means?

BM25 over one document per screen, per source. No model call: this is the search the Mac would run
locally. Ground truth was set by looking at the stills, before any search was run.
"""

from __future__ import annotations

import json
import math
import re
import unicodedata
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
screens = {s["n"]: s for s in json.loads((HERE / "screens.json").read_text(encoding="utf-8"))}
son = {r["n"]: r for r in json.loads((HERE / "sonnet-results.json").read_text(encoding="utf-8"))["screens"]}
fm = {r["n"]: r for r in json.loads((HERE / "fm-results.json").read_text(encoding="utf-8"))["screens"]}

QUESTIONS = [
    ("the screen with the glass teapot with the metal infuser", {15}),
    ("the one where the crock pot search was still loading", {17}),
    ("the German sale page with the TV benches", {5}),
    ("the delivery options screen with express delivery", {2}),
    ("the green and blue striped tea towel", {16}),
]
# A second set, added after the first proved easy for OCR alone: references to what the still
# shows rather than what it says. Ground truth from looking at the stills (03, 08, 10, 23 and the
# cookie banner on 06/09), set before this set was run.
VISUAL = [
    ("the page with the yellow dish rack", {23, 10}),
    ("the blank white page with Chrome's banner", {3}),
    ("the list of German stores in a side panel", {8}),
    ("the wooden plate rack", {23}),
    ("the cookie pop-up", {6, 9}),
]

STOP = set("""a an and are as at be by for from in is it of on or the this to was with where
one screen page which that they there still""".split())


def toks(text: str) -> list[str]:
    t = unicodedata.normalize("NFKD", text.lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    out = []
    for w in re.findall(r"[a-z0-9]+", t):
        if w in STOP:
            continue
        if len(w) > 4 and w.endswith("es") and not w.endswith("ses"):
            w = w[:-2]
        elif len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
            w = w[:-1]
        out.append(w)
    return out


def ocr_doc(n: int) -> str:
    s = screens[n]
    return " ".join([s["name"], s["heading"], *s["ocr"]])


SOURCES = {
    "OCR only (today's index)": lambda n: ocr_doc(n),
    "Sonnet vision": lambda n: son[n]["vision"],
    "Sonnet text-from-OCR": lambda n: son[n]["text"],
    "Apple vision": lambda n: fm[n].get("vision") or "",
    "Apple text-from-OCR": lambda n: fm[n].get("text") or "",
    "OCR + Sonnet vision": lambda n: ocr_doc(n) + " " + son[n]["vision"],
    "OCR + Sonnet text": lambda n: ocr_doc(n) + " " + son[n]["text"],
    "OCR + Apple vision": lambda n: ocr_doc(n) + " " + (fm[n].get("vision") or ""),
    "OCR + Apple text": lambda n: ocr_doc(n) + " " + (fm[n].get("text") or ""),
}


def bm25(docs: dict[int, list[str]], q: list[str], k1: float = 1.2, b: float = 0.75) -> list[tuple[int, float]]:
    N = len(docs)
    avg = sum(len(d) for d in docs.values()) / N
    df = Counter(w for d in docs.values() for w in set(d))
    out = []
    for n, d in docs.items():
        tf = Counter(d)
        s = 0.0
        for w in q:
            if w not in tf:
                continue
            idf = math.log(1 + (N - df[w] + 0.5) / (df[w] + 0.5))
            s += idf * tf[w] * (k1 + 1) / (tf[w] + k1 * (1 - b + b * len(d) / avg))
        out.append((n, s))
    return sorted(out, key=lambda x: (-x[1], x[0]))


import sys
SET = sys.argv[1] if len(sys.argv) > 1 else "first"
QUESTIONS = VISUAL if SET == "visual" else QUESTIONS
results = {}
for name, fn in SOURCES.items():
    docs = {n: toks(fn(n)) for n in screens}
    rows = []
    for q, want in QUESTIONS:
        ranked = bm25(docs, toks(q))
        rank = next((i + 1 for i, (n, s) in enumerate(ranked) if n in want and s > 0), None)
        rows.append({"q": q, "want": sorted(want), "top3": [n for n, s in ranked[:3] if s > 0], "rank": rank})
    results[name] = {"top1": sum(r["rank"] == 1 for r in rows), "top3": sum(r["rank"] is not None and r["rank"] <= 3 for r in rows), "rows": rows}

(HERE / f"resolve-results-{SET}.json").write_text(json.dumps(results, indent=1), encoding="utf-8")
w = max(len(k) for k in results)
print(f"{'source':<{w}}  top1  top3   ranks per question")
for name, r in results.items():
    print(f"{name:<{w}}  {r['top1']}/5   {r['top3']}/5   " + " ".join(str(x["rank"] or "-") for x in r["rows"]))
print()
for name, r in results.items():
    print(name)
    for x in r["rows"]:
        print(f"   want {x['want']} got {x['top3']}  | {x['q']}")
