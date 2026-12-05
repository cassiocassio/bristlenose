"""Measure one non-English Bristlenose run: verbatim quotes, generated language, roles.

Usage: .venv/bin/python measure.py [--save] <lang> <output dir> [<output dir> ...]
  --save        also write measure.json beside each output dir (never on originals)
  <lang>        es | ja | en — the language the interviews are in
  <output dir>  a run's bristlenose-output folder

Three questions, per run:

1. **Are the quotes verbatim?** `experiments/ollama-quality/compare.py` normalises
   to `[a-z0-9' ]`, which deletes every Japanese character and every accented
   Spanish letter, so it cannot answer this. Here text is NFKC-normalised and
   case-folded, punctuation of any script is dropped, and matching is on word
   5-grams for spaced scripts and on character 8-grams for Japanese (no spaces to
   split on). The prompt allows `...` cuts and `[inserted words]`, so a quote is
   split on ellipses and brackets are removed first, as compare.py does.
   Classes: exact (every fragment found), joined (>= 90% of n-grams found),
   altered (>= 50%), invented. Compared against `transcripts-cooked` when the
   run redacted PII (the model saw that text), else `transcripts-raw`.
2. **Did the model-written text come back in the interview's language?** Each
   generated field is classed ja / es / en / ? by script and by stopwords.
3. **Did the moderator come out as the researcher?** From the `[m1]`/`[p1]`
   codes in the transcript against the VTT voice names (Moderator = researcher).
"""
from __future__ import annotations

import json
import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path

_JA = re.compile(r"[぀-ヿ㐀-䶿一-鿿ｦ-ﾟ]")
_LATIN = re.compile(r"[A-Za-zÀ-ɏ]")
_ES_WORDS = set(
    "de la que el en y los las del por con una un para es se su al lo como más pero sus "
    "le ya o este sí porque muy sin sobre también me hasta hay donde quien desde todo nos "
    "durante uno ni contra ese eso mí qué otro él cuando muy".split()
)
_EN_WORDS = set(
    "the and of to in with for is on a an by from at as that this it its are be or not "
    "about into over after their they how what when why".split()
)
_ES_MARKS = re.compile(r"[áéíóúñ¿¡ü]", re.IGNORECASE)
_PLACEHOLDER = re.compile(r"\[(NAME|PHONE|EMAIL|CARD|SSN|NHS|IBAN|IP|PII)[^\]]*\]")


def classify(text: str) -> str:
    """ja / es / en / ? for one model-written string."""
    if not text or not text.strip():
        return "empty"
    ja = len(_JA.findall(text))
    lat = len(_LATIN.findall(text))
    if ja and ja >= lat:
        return "ja"
    words = re.findall(r"[^\W\d_]+", text.lower())
    es = sum(w in _ES_WORDS for w in words) + 2 * len(_ES_MARKS.findall(text))
    en = sum(w in _EN_WORDS for w in words)
    if es > en:
        return "es"
    if en > es:
        return "en"
    return "?"


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKC", s).casefold()
    # Any punctuation or symbol of any script becomes a space; letters and digits stay.
    s = "".join(" " if unicodedata.category(c)[0] in "PSZ" else c for c in s)
    return re.sub(r"\s+", " ", s).strip()


def _grams(s: str, cjk: bool) -> list[str]:
    if cjk:
        t = s.replace(" ", "")
        n = 8
        return [t] if len(t) < n else [t[i : i + n] for i in range(len(t) - n + 1)]
    w = s.split()
    n = 5
    return [" ".join(w)] if len(w) < n else [" ".join(w[i : i + n]) for i in range(len(w) - n + 1)]


def verbatim(quote: str, text: str, cjk: bool) -> str:
    s = re.sub(r"\[[^\]]*\]", " ", quote)
    frags = [norm(p) for p in re.split(r"\.\.\.|…|‥|\n\s*\n", s) if norm(p)]
    if not frags:
        return "empty"
    hay = text.replace(" ", "") if cjk else text
    if all((f.replace(" ", "") if cjk else f) in hay for f in frags):
        return "exact"
    grams = [g for f in frags for g in _grams(f, cjk)]
    share = sum(g in hay for g in grams) / len(grams)
    return "joined" if share >= 0.9 else ("altered" if share >= 0.5 else "invented")


def _read(folder: Path) -> tuple[dict[str, str], dict[str, dict[str, str]]]:
    texts, roles = {}, {}
    for f in sorted(folder.glob("s*.txt")):
        body, codes = [], {}
        for line in f.read_text(encoding="utf-8").splitlines():
            m = re.match(r"^\[[\d:]+\]\s*\[(\w+)\]\s*(?:\(([^)]*)\)\s*)?(.*)$", line)
            if not m:
                continue
            code, name, said = m.groups()
            if name:
                codes[name] = code
            body.append(said)
        # A bracketed marker ([NAME], [inaudible]) is dropped on both sides, as in quotes.
        texts[f.stem] = norm(re.sub(r"\[[^\]]*\]", " ", " ".join(body)))
        roles[f.stem] = codes
    return texts, roles


def transcripts(out: Path) -> tuple[str, dict[str, str], dict[str, dict[str, str]]]:
    """Text the model saw (cooked if redacted, else raw); roles always from raw,
    because the cooked transcript leaves out the voice names."""
    folder = out / "transcripts-cooked"
    if not folder.is_dir():
        folder = out / "transcripts-raw"
    texts, _ = _read(folder)
    _, roles = _read(out / "transcripts-raw")
    return folder.name, texts, roles


def _read_raw_inaudible(out: Path) -> list[str]:
    """The transcript text the model saw, lower-cased, markers kept."""
    folder = out / "transcripts-cooked"
    if not folder.is_dir():
        folder = out / "transcripts-raw"
    return [f.read_text(encoding="utf-8").lower() for f in sorted(folder.glob("s*.txt"))]


def measure(lang: str, out: Path) -> dict:
    cjk = lang == "ja"
    inter = out / ".bristlenose" / "intermediate"
    source, texts, roles = transcripts(out)
    quotes = json.loads((inter / "extracted_quotes.json").read_text(encoding="utf-8"))
    vb_text = Counter(verbatim(q["text"], texts.get(q["session_id"], ""), cjk) for q in quotes)
    vb_ex = Counter(
        verbatim(q.get("verbatim_excerpt") or q["text"], texts.get(q["session_id"], ""), cjk)
        for q in quotes
    )
    bad = [
        (q["session_id"], verbatim(q["text"], texts.get(q["session_id"], ""), cjk), q["text"])
        for q in quotes
        if verbatim(q["text"], texts.get(q["session_id"], ""), cjk) in ("altered", "invented")
    ]
    placeholders = sum(len(_PLACEHOLDER.findall(q["text"])) for q in quotes)
    quotes_with_placeholder = sum(bool(_PLACEHOLDER.search(q["text"])) for q in quotes)
    inaudible_in_quotes = sum(q["text"].lower().count("[inaudible") for q in quotes)
    inaudible_in_source = sum(t.count("inaudible") for t in _read_raw_inaudible(out))

    fields: dict[str, list[str]] = {
        "s08 topic_label (boundaries)": [
            b["topic_label"]
            for t in json.loads((inter / "topic_boundaries.json").read_text(encoding="utf-8"))
            for b in t["boundaries"]
        ],
        "s09 quote topic_label": [q.get("topic_label") or "" for q in quotes],
        "s09 researcher_context": [q["researcher_context"] for q in quotes if q.get("researcher_context")],
    }
    sc = inter / "screen_clusters.json"
    if sc.exists():
        clusters = json.loads(sc.read_text(encoding="utf-8"))
        fields["s10 screen_label"] = [c["screen_label"] for c in clusters]
        fields["s10 description"] = [c["description"] for c in clusters]
    tg = inter / "theme_groups.json"
    if tg.exists():
        themes = json.loads(tg.read_text(encoding="utf-8"))
        fields["s11 theme_label"] = [t["theme_label"] for t in themes]
        fields["s11 description"] = [t["description"] for t in themes]
    lang_counts = {k: dict(Counter(classify(v) for v in vals)) for k, vals in fields.items()}

    role_ok = {
        s: ("ok" if c.get("Moderator", "").startswith("m")
            and all(v.startswith("p") for n, v in c.items() if n != "Moderator") else f"WRONG {c}")
        for s, c in roles.items()
    }
    return {
        "run": str(out),
        "compared_against": source,
        "quotes": len(quotes),
        "verbatim_text": dict(vb_text),
        "verbatim_excerpt": dict(vb_ex),
        "not_verbatim": bad,
        "placeholders_in_quotes": placeholders,
        "quotes_with_placeholder": quotes_with_placeholder,
        "inaudible_in_quotes": inaudible_in_quotes,
        "inaudible_in_transcript_seen": inaudible_in_source,
        "generated_language": lang_counts,
        "generated_samples": {k: v[:4] for k, v in fields.items()},
        "roles": role_ok,
    }


def main() -> None:
    args = sys.argv[1:]
    save = args[:1] == ["--save"]
    args = args[1:] if save else args
    lang, runs = args[0], [Path(p) for p in args[1:]]
    for out in runs:
        r = measure(lang, out)
        print(f"\n===== {r['run']}  ({r['compared_against']})")
        print(f"quotes {r['quotes']}  text {r['verbatim_text']}  excerpt {r['verbatim_excerpt']}")
        print(f"placeholders in quotes: {r['placeholders_in_quotes']} "
              f"in {r['quotes_with_placeholder']} quotes")
        print(f"[inaudible] in quotes: {r['inaudible_in_quotes']}, "
              f"in the transcript the model saw: {r['inaudible_in_transcript_seen']}")
        print(f"roles: {r['roles']}")
        for k, v in r["generated_language"].items():
            print(f"  {k:<30} {v}   e.g. {r['generated_samples'][k][:3]}")
        for s, cls, text in r["not_verbatim"]:
            print(f"  NOT VERBATIM {s} {cls}: {text[:140]}")
        if save:
            (out.parent / "measure.json").write_text(
                json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8"
            )


if __name__ == "__main__":
    main()
