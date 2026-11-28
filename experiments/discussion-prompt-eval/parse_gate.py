"""Gate: does each provider parse a study's guide into the same spine?

Every arm is scored on one frozen spine (Claude's parse of the guide, from the
study's own run). A user who picks ChatGPT or Gemini gets THEIR provider's
parse, so the cross-model comparison only holds for them if that parse has the
same sections and items. This runs the stage's own ``_parse_guide`` once per
provider and compares section and item counts and item text with the frozen
spine.

    .venv/bin/python experiments/discussion-prompt-eval/parse_gate.py EVAL_DIR STUDY PROJECT_DIR \
        [--providers anthropic,openai] [--repeat 3] [--cap 9.5]

Writes EVAL_DIR/parse-gate-<STUDY>.json (private: it holds guide text).
"""

from __future__ import annotations

import argparse
import asyncio
import difflib
import json
import sys
import time
from pathlib import Path

import bristlenose.discussion.stage as stage
from bristlenose.config import load_settings
from bristlenose.discussion.guide import find_guide
from bristlenose.llm.client import LLMClient

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from run_arm import PRICE, spent  # noqa: E402


async def run(args: argparse.Namespace) -> None:
    ev = Path(args.eval_dir)
    frozen = json.loads((ev / f"inputs-{args.study}.json").read_text(encoding="utf-8"))["spine"]
    guide = find_guide(Path(args.project_dir))
    if guide is None or not guide.text:
        sys.exit("no readable guide in that project")
    out_path = ev / f"parse-gate-{args.study}.json"
    result = json.loads(out_path.read_text(encoding="utf-8")) if out_path.exists() else {
        "study": args.study, "guide_sha": guide.sha, "studies": {}}
    jobs = [(prov, prov if k == 1 else f"{prov}#{k}")
            for prov in args.providers.split(",") for k in range(1, args.repeat + 1)]
    for prov, tag in jobs:
        if tag in result["studies"]:
            continue
        if spent(ev) >= args.cap:
            print("spend cap reached; stopping")
            break
        settings = load_settings(llm_provider=prov)
        client = LLMClient(settings)
        t0 = time.perf_counter()
        spine = await stage._parse_guide(client, guide)
        tin, tout = client.tracker.input_tokens, client.tracker.output_tokens
        p = PRICE[settings.llm_model]
        got = [{"id": s.id, "title": s.title, "kind": s.kind,
                "items": [{"id": i.id, "text": i.verbatim} for i in s.items]} for s in spine]
        fi = [(it["id"], it["text"]) for s in frozen for it in s["items"]]
        gi = [(it["id"], it["text"]) for s in got for it in s["items"]]
        def close(x: str, y: str) -> bool:
            return difflib.SequenceMatcher(None, x.lower(), y.lower()).ratio() > 0.8
        gid = dict(gi)
        same_ids = sum(1 for a, x in fi if a in gid and close(x, gid[a]))
        found = sum(1 for _, x in fi if any(close(x, y) for _, y in gi))
        rec = {"model": settings.llm_model, "spine": got,
               "sections": len(got), "items": len(gi),
               "frozen_sections": len(frozen), "frozen_items": len(fi),
               "section_kinds": [s["kind"] for s in got],
               "frozen_section_kinds": [s["kind"] for s in frozen],
               "items_same_id_and_text": same_ids, "frozen_items_found_anywhere": found,
               "items_per_section": [len(s["items"]) for s in got],
               "run_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "tokens": [tin, tout],
               "cost_usd": round((tin * p[0] + tout * p[1]) / 1e6, 4),
               "elapsed_s": round(time.perf_counter() - t0, 1)}
        result["studies"][tag] = rec
        out_path.write_text(json.dumps(result, indent=1, ensure_ascii=False), encoding="utf-8")
        print(f"{tag} {settings.llm_model}: {rec['sections']} sections / {rec['items']} items "
              f"(frozen {rec['frozen_sections']} / {rec['frozen_items']}); same id+text "
              f"{same_ids}/{len(fi)}, found anywhere {found}; per section {rec['items_per_section']}; kinds {rec['section_kinds']} ${rec['cost_usd']}", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("eval_dir")
    ap.add_argument("study")
    ap.add_argument("project_dir")
    ap.add_argument("--providers", default="anthropic,openai")
    ap.add_argument("--cap", type=float, default=9.5)
    ap.add_argument("--repeat", type=int, default=1, help="parses per provider (stability)")
    asyncio.run(run(ap.parse_args()))


if __name__ == "__main__":
    main()
