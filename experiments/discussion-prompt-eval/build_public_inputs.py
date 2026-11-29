"""Frozen classify inputs for two public interview studies that publish their guide.

- ``lefoll``: Le Foll (2025), "Semi-structured interviews with linguists about
  Open Science", Zenodo 10.5281/zenodo.17630137, CC BY-SA 4.0. 26 Zoom
  interviews, one turn per line, ``Interviewer:`` / ``Interviewee NN:``; A01 is
  German and left out.
- ``nn``: Marshall, Freitas & Jay (2020), "Scholarly Neural Network Diagram
  Interviews", figshare 10.6084/m9.figshare.12765596, CC BY 4.0. 12 interviews
  in one .docx, ``Interviewer:`` / ``Participant:``.

The data and the spines live in the gitignored ``trial-runs/public-guided/``
(the guide text stays out of tracked files: CC BY-SA asks adaptations to
share its licence). Each spine was transcribed BY HAND from the guide's own
numbering, with no model involved: Le Foll's flat 1–11 as one section of 11
items (its consent script and thanks as instruction sections), NN's six
numbered questions as six sections, each led by its own question, then its
(a)–(f). Neither dataset has timestamps, so turn times are synthetic, in
order (20 s a turn, every speaker counted), only to make the stage's turn ids.
Moderator turns are filtered by the stage's own askable length.

    .venv/bin/python experiments/discussion-prompt-eval/build_public_inputs.py EVAL_DIR [--n 6]
"""

from __future__ import annotations

import argparse
import json
import random
import re
from pathlib import Path

from bristlenose.discussion.moderator import is_askable_length
from bristlenose.discussion.stage import _turn_id

REPO = Path(__file__).resolve().parents[2]
PG = REPO / "trial-runs/public-guided"
SEED = 20261128
STEP_S = 20.0


def lefoll_sessions() -> dict[str, list[tuple[str, str]]]:
    out = {}
    for p in sorted((PG / "lefoll-open-science/raw").glob("A*.txt")):
        if p.stem == "A01":  # German
            continue
        turns = []
        for line in p.read_text(encoding="utf-8").splitlines():
            m = re.match(r"^(Interviewer|Interviewee \d+):\s*(.*)$", line.strip())
            if m:
                turns.append(("m" if m.group(1) == "Interviewer" else "p", m.group(2)))
        out[p.stem] = turns
    return out


def nn_sessions() -> dict[str, list[tuple[str, str]]]:
    import docx  # python-docx, in the dev extras

    d = docx.Document(str(PG / "nn-diagrams/raw/Neural Network Interview Full Transcripts.docx"))
    out: dict[str, list[tuple[str, str]]] = {}
    cur = None
    for para in d.paragraphs:
        t = para.text.strip()
        m = re.match(r"^Participant (\d+) \(P\d+\)", t)
        if m:
            cur = f"P{int(m.group(1)):02d}"
            out[cur] = []
            continue
        m = re.match(r"^(Interviewer|Participant):\s*(.*)$", t)
        if m and cur:
            out[cur].append(("m" if m.group(1) == "Interviewer" else "p", m.group(2)))
    return out


STUDIES = {
    "lefoll": (lefoll_sessions, "lefoll-open-science",
               "real · guide · Le Foll 2025, linguists on Open Science (Zenodo, CC BY-SA 4.0)"),
    "nn": (nn_sessions, "nn-diagrams",
           "real · guide · Marshall, Freitas & Jay 2020, NN diagram interviews (figshare, CC BY 4.0)"),
}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("eval_dir")
    ap.add_argument("--n", type=int, default=6, help="interviews per study (seeded random pick)")
    args = ap.parse_args()
    ev = Path(args.eval_dir)
    for name, (load, folder, desc) in STUDIES.items():
        raw = load()
        pick = sorted(random.Random(SEED).sample(sorted(raw), args.n))
        sessions: dict[str, list[dict]] = {}
        context: dict[str, list[dict]] = {}
        source: dict[str, str] = {}
        for k, src in enumerate(pick, 1):
            sid = f"s{k}"
            source[sid] = src
            seen: set[str] = set()
            for i, (who, text) in enumerate(raw[src]):
                tid = _turn_id(sid, i * STEP_S, seen)
                context.setdefault(sid, []).append({"id": tid, "who": who, "text": text})
                if who == "m" and is_askable_length(text):
                    sessions.setdefault(sid, []).append({"id": tid, "text": text})
        spine = json.loads((PG / folder / "spine.json").read_text(encoding="utf-8"))
        data = {"study": name, "desc": desc, "spine": spine, "sessions": sessions,
                "source": source, "synthetic_times": True}
        (ev / f"inputs-{name}.json").write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
        (ev / f"context-{name}.json").write_text(json.dumps(context, indent=1, ensure_ascii=False),
                                                 encoding="utf-8")
        print(name, {s: (source[s], len(v)) for s, v in sessions.items()},
              "turns", sum(len(v) for v in sessions.values()))


if __name__ == "__main__":
    main()
