"""Score Bristlenose's shipped PII redaction against planted-PII interviews.

Runs the real stage-7 code (`_init_presidio` + `_redact_text`, the same calls
`remove_pii` makes per segment) over each cue of a corpus's VTT, then checks
every planted item by the share of its characters inside a redacted span:
caught (all of every occurrence), partial, or missed (none). Also counts the
ordinary (non-planted) characters redacted, the data-destruction side.
No LLM call; free. Reads the expected items from `corpora/pii-<lang>-expected.json`.

Usage: .venv/bin/python experiments/non-english-data-side/pii_score.py en es ja
"""
from __future__ import annotations

import datetime
import json
import re
import sys
from pathlib import Path

from bristlenose.config import BristlenoseSettings
from bristlenose.models import FileType, InputFile
from bristlenose.stages.s03_parse_subtitles import parse_subtitle_file
from bristlenose.stages.s07_pii_removal import (
    _DEFAULT_ENTITIES,
    _init_presidio,
    _redact_text,
    analysis_floor,
    score_bar,
)

HERE = Path(__file__).parent / "corpora"


def _spans(text: str, analyzer: object, settings: BristlenoseSettings) -> list[tuple[int, int, str]]:
    """The spans `_redact_text` replaces: the same `analyze` call and per-entity bar."""
    results = analyzer.analyze(  # type: ignore[attr-defined]
        text=text,
        language="en",
        entities=_DEFAULT_ENTITIES,
        score_threshold=analysis_floor(settings.pii_score_threshold),
    )
    return [
        (r.start, r.end, r.entity_type)
        for r in results
        if r.score >= score_bar(r.entity_type, settings.pii_score_threshold)
    ]


def score(lang: str, analyzer: object, anonymizer: object, settings: BristlenoseSettings) -> dict:
    vtt = next((HERE / f"pii-{lang}").glob("*.vtt"))
    segs = parse_subtitle_file(
        InputFile(
            path=vtt,
            file_type=FileType.SUBTITLE_VTT,
            created_at=datetime.datetime.now(),
            size_bytes=vtt.stat().st_size,
        )
    )
    expected = json.loads((HERE / f"pii-{lang}-expected.json").read_text(encoding="utf-8"))
    planted = [
        (scope, kind, item)
        for scope in ("in_scope", "out_of_scope")
        for kind, items in expected[scope].items()
        for item in items
    ]
    coverage: dict[str, list[float]] = {item: [] for _, _, item in planted}
    redacted, detections = [], []
    planted_chars = covered_planted = other_chars = covered_other = 0
    for seg in segs:
        text = seg.text
        # Cross-check: the spans we score are the ones the stage removes.
        stage_text, reds = _redact_text(text, seg.start_time, analyzer, anonymizer, settings)
        spans = _spans(text, analyzer, settings)
        assert len(spans) == len(reds), (lang, text)
        redacted.append(stage_text)
        detections += [(t, text[a:b]) for a, b, t in spans]
        hit = [False] * len(text)
        for a, b, _ in spans:
            for i in range(a, b):
                hit[i] = True
        is_planted = [False] * len(text)
        for _, _, item in planted:
            for m in re.finditer(re.escape(item), text):
                for i in range(m.start(), m.end()):
                    is_planted[i] = True
                coverage[item].append(sum(hit[m.start() : m.end()]) / (m.end() - m.start()))
        for i, ch in enumerate(text):
            if ch.isspace():
                continue
            if is_planted[i]:
                planted_chars += 1
                covered_planted += hit[i]
            else:
                other_chars += 1
                covered_other += hit[i]
    rows = []
    for scope, kind, item in planted:
        cov = coverage[item]
        assert cov, f"{lang}: planted item not in corpus: {item}"
        worst = min(cov)
        status = "caught" if worst == 1 else ("missed" if max(cov) == 0 else "partial")
        rows.append({"scope": scope, "kind": kind, "item": item, "status": status,
                     "occurrences": len(cov), "worst_coverage": round(worst, 2)})
    return {
        "lang": lang,
        "rows": rows,
        "detections": detections,
        "over_redaction": {"non_planted_chars": other_chars, "redacted": covered_other,
                           "share": round(covered_other / max(other_chars, 1), 3)},
        "redacted": redacted,
    }


def main() -> None:
    settings = BristlenoseSettings(pii_enabled=True, no_fetch=True)
    analyzer, anonymizer = _init_presidio(settings)
    results = [score(lang, analyzer, anonymizer, settings) for lang in sys.argv[1:]]
    for res in results:
        ins = [r for r in res["rows"] if r["scope"] == "in_scope"]
        caught = sum(r["status"] == "caught" for r in ins)
        ov = res["over_redaction"]
        print(f"\n== {res['lang']}: in scope {caught}/{len(ins)} caught; "
              f"{ov['redacted']}/{ov['non_planted_chars']} ordinary characters redacted ({ov['share']:.0%})")
        for r in res["rows"]:
            print(f"  {r['scope']:<12} {r['kind']:<14} {r['status']:<8} {r['worst_coverage']:<5} {r['item']}")
        print("  detections (type, text, score):")
        for d in res["detections"]:
            print("   ", d)
    out = Path(__file__).parent / "out"
    out.mkdir(exist_ok=True)
    (out / "pii_score.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8"
    )


if __name__ == "__main__":
    main()
