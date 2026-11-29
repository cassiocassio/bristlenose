"""End-to-end inputs: the same turns on each provider's OWN guide parse.

The rater arms all classify against one frozen spine, which isolates the
classify step. A user gets their provider's parse of the guide, and the parse
gate (``parse_gate.py``) showed the parses differ, between providers and run
to run. For each parse a gate recorded, this writes
``inputs-<study>~<provider><k>.json``: the study's turns with that parse as
the spine, so ``run_arm.py --studies <study>~openai1,...`` classifies on it.

    .venv/bin/python experiments/discussion-prompt-eval/e2e_inputs.py EVAL_DIR STUDY [--parses 3]
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("eval_dir")
    ap.add_argument("study")
    ap.add_argument("--parses", type=int, default=3)
    args = ap.parse_args()
    ev = Path(args.eval_dir)
    inp = json.loads((ev / f"inputs-{args.study}.json").read_text(encoding="utf-8"))
    gate = json.loads((ev / f"parse-gate-{args.study}.json").read_text(encoding="utf-8"))
    for tag, rec in gate["studies"].items():
        prov, _, k = tag.partition("#")
        k = int(k or 1)
        if k > args.parses:
            continue
        name = f"{args.study}~{prov}{k}"
        out = dict(inp, study=name, spine=rec["spine"], parse_of=tag,
                   desc=f"{inp['desc']} · spine: {rec['model']} parse {k}")
        out.pop("gold", None)  # gold ids refer to the frozen spine
        (ev / f"inputs-{name}.json").write_text(json.dumps(out, indent=1, ensure_ascii=False),
                                                encoding="utf-8")
        print(name, len(rec["spine"]), "sections", sum(len(s["items"]) for s in rec["spine"]), "items",
              [s["kind"] for s in rec["spine"]])


if __name__ == "__main__":
    main()
