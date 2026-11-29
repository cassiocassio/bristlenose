"""What the Discussion tab would show under one arm's labels.

Takes an arm's per-session labels (from ``run_arm.py``) and runs the rest of
the stage on them with the SAME provider the arm used: the consolidate call,
the deterministic structure (``structure.build_structure``) and quote routing
(the route call plus ``anchor`` / ``decide_route``, as ``stage.run_discussion``
step 4 does). The spine and the quotes are held fixed for every arm: the
frozen inputs' spine, and the study's own quotes (Talismanic's extracted
quotes; the synthetic corpus's gold quotes). So a difference between two arms
here is a consequence of their labels and their provider's consolidate and
route calls, nothing else.

    .venv/bin/python experiments/discussion-prompt-eval/downstream.py EVAL_DIR ARM \
        [--studies talismanic,synthetic-gold] [--cap 9.5] [--tag -again]

Writes EVAL_DIR/downstream-<ARM><TAG>.json (private: it holds quote and turn text).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from pathlib import Path

import bristlenose.discussion.stage as stage
from bristlenose.config import load_settings
from bristlenose.discussion import structure as st
from bristlenose.llm.client import LLMClient
from bristlenose.models import ExtractedQuote

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from run_arm import PRICE, spent  # noqa: E402

REPO = HERE.parents[1]
TAL = REPO / "trial-runs/talismanic-fresh/bristlenose-output/.bristlenose/intermediate"
GOLD = REPO / "experiments/discussion-lens/synthetic/gold.json"


def study_quotes(name: str) -> tuple[list[ExtractedQuote], dict[str, float], list[str | None]]:
    """(quotes, session lengths in seconds, gold section per quote or None)."""
    if name == "talismanic":
        raw = json.loads((TAL / "extracted_quotes.json").read_text(encoding="utf-8"))
        rec = json.loads((TAL / "discussion.json").read_text(encoding="utf-8"))
        lengths = {s["id"]: s["seconds"] for s in rec["sessions"]}
        return [ExtractedQuote.model_validate(q) for q in raw], lengths, [None] * len(raw)
    if name == "synthetic-gold":
        g = json.loads(GOLD.read_text(encoding="utf-8"))
        # gold ids are g0..; the frozen inputs number sections s1.. in guide order
        remap = {gid: f"s{i}" for i, gid in enumerate(g["spine"], 1)}
        qs = [ExtractedQuote(session_id=q["session_id"], participant_id=q["participant_id"],
                             start_timecode=q["start"], end_timecode=q["start"] + 5, text=q["text"],
                             topic_label="", quote_type="general_context") for q in g["quotes"]]
        return qs, {s: v["seconds"] for s, v in g["sessions"].items()}, [
            remap.get(q.get("section", ""), None) for q in g["quotes"]]
    raise SystemExit(f"{name}: no quotes for this study")


def item_json(it: st.Item) -> dict:
    return {"id": it.id, "terse": it.terse, "source": it.source, "role": it.role,
            "placed": it.placed, "turns": list(it.turns)}


async def one_run(client: LLMClient, inp: dict, arm_study: dict, name: str) -> dict:
    spine = [st.Section(s["id"], s["title"], s["kind"], "planned", s["title"],
                        [st.Item(it["id"], it["text"][:24], it["text"]) for it in s["items"]])
             for s in inp["spine"]]
    turns: dict[str, st.Turn] = {}
    for sid, ts in inp["sessions"].items():
        if (arm_study.get(sid) or {}).get("error"):
            continue  # the stage drops a failed session's turns too
        for t in ts:
            tc = t["id"].split("@")[1].rstrip("'")
            turns[t["id"]] = st.Turn(t["id"], sid, st.tc_seconds(tc), t["text"])
    labels = [st.Label(**lb) for rec in arm_study.values() for lb in (rec.get("labels") or [])
              if lb["turn_id"] in turns]
    quotes, lengths, gold_sec = study_quotes(name)
    out: dict[str, object] = {"errors": []}
    try:
        cons, topics = await stage._consolidate(client, labels, turns, spine)
    except Exception as exc:  # noqa: BLE001 — the stage degrades the same way
        out["errors"].append(f"consolidate: {type(exc).__name__}")
        cons, topics = [], []
    sections, standalone, stats = st.build_structure(spine, labels, cons, topics, turns, lengths)
    sec_of = st.section_of_item(sections)
    asked = st.asked_index(sections, standalone, turns)
    keyed = [(f"q{i}", q) for i, q in enumerate(quotes)]
    topical = {}
    try:
        topical = await stage._route(client, sections, keyed)
    except stage._PartialRouteError as part:
        topical = part.routed
        out["errors"].append(f"route: {type(part.cause).__name__}")
    except Exception as exc:  # noqa: BLE001
        out["errors"].append(f"route: {type(exc).__name__}")
    valid = {s.id for s in sections if s.kind != "instruction"}
    routed = []
    for (k, q), gsec in zip(keyed, gold_sec, strict=True):
        a_item = st.anchor(q.session_id, q.start_timecode, asked.get(q.session_id, []))
        a_sec = sec_of.get(a_item) if a_item else None
        r = topical.get(k)
        t_sec = r.section_id if r and r.section_id in valid else None
        section, how = st.decide_route(a_sec, t_sec, r.confidence if r else 0.0)
        routed.append({"session": q.session_id, "sec": q.start_timecode, "section": section,
                       "how": how, "anchor_item": a_item, "topic_section": t_sec, "gold": gsec})
    out.update({
        "sections": [{"id": s.id, "title": s.title, "origin": s.origin, "kind": s.kind,
                      "items": [item_json(i) for i in s.items]} for s in sections],
        "standalone": [item_json(i) for i in standalone],
        "topics": [t.name for t in topics],
        "stats": dict(stats),
        "quotes": routed,
    })
    return out


async def run(args: argparse.Namespace) -> None:
    ev = Path(args.eval_dir)
    arm = json.loads((ev / f"arm-{args.arm}.json").read_text(encoding="utf-8"))
    settings = load_settings(llm_provider=arm["llm"], llm_model=arm["model"])
    client = LLMClient(settings)
    model = settings.llm_model
    if model not in PRICE:
        sys.exit(f"{model}: no list price, so the spend cap cannot be kept")
    out_path = ev / f"downstream-{args.arm}{args.tag}.json"
    result = json.loads(out_path.read_text(encoding="utf-8")) if out_path.exists() else {
        "arm": args.arm, "llm": arm["llm"], "model": model, "studies": {}}
    for name in args.studies.split(","):
        if name in result["studies"] and not args.redo:
            continue
        if spent(ev) >= args.cap:
            print(f"spend cap ${args.cap:.2f} reached (${spent(ev):.3f}); stopping", flush=True)
            break
        inp = json.loads((ev / f"inputs-{name}.json").read_text(encoding="utf-8"))
        tin0, tout0 = client.tracker.input_tokens, client.tracker.output_tokens
        t0 = time.perf_counter()
        rec = await one_run(client, inp, arm["studies"][name], name)
        tin, tout = client.tracker.input_tokens - tin0, client.tracker.output_tokens - tout0
        p = PRICE[model]
        rec.update({"run_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "tokens": [tin, tout],
                    "cost_usd": round((tin * p[0] + tout * p[1]) / 1e6, 4),
                    "elapsed_s": round(time.perf_counter() - t0, 1)})
        # one record per study, kept under a "run" key so spent() reads it like an arm session
        result["studies"][name] = {"run": rec}
        out_path.write_text(json.dumps(result, indent=1, ensure_ascii=False), encoding="utf-8")
        print(f"downstream {args.arm} {name}: sections={len(rec['sections'])} "
              f"standalone={len(rec['standalone'])} errors={rec['errors']} ${rec['cost_usd']}", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("eval_dir")
    ap.add_argument("arm")
    ap.add_argument("--studies", default="talismanic,synthetic-gold")
    ap.add_argument("--redo", action="store_true")
    ap.add_argument("--cap", type=float, default=9.5)
    ap.add_argument("--tag", default="", help="suffix for a repeat on the same labels (noise floor)")
    asyncio.run(run(ap.parse_args()))


if __name__ == "__main__":
    main()
