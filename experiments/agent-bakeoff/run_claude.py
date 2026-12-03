"""Run the bake-off prompts through Claude with the bake-off tool set.

    ../../.venv/bin/python run_claude.py --count     # free: count the prefix tokens
    ../../.venv/bin/python run_claude.py --run       # paid, with the spend cap below

Records every model call (tokens, cache, latency), every tool call and
argument, the final answer, and the grade, to results/claude.json.
The key is read through Bristlenose's own settings and never printed.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import tools  # noqa: E402
from prompts import CONVERSATIONS, check, ref_integrity  # noqa: E402

logging.disable(logging.CRITICAL)  # the MCP server logs every tool call at INFO

MODEL = "claude-sonnet-4-6"  # bristlenose/providers.py default_model, read 3 Dec 2026
# $/MTok, platform.claude.com pricing as cached in the claude-api skill (3 Nov 2026)
PRICE_IN, PRICE_OUT = 3.00, 15.00
PRICE_CACHE_WRITE, PRICE_CACHE_READ = PRICE_IN * 1.25, PRICE_IN * 0.10
CAP_USD = 1.25
MAX_CALLS_PER_TURN = 6
OUT = HERE / "results" / "claude.json"
SYSTEM = (HERE / "system_prompt.txt").read_text(encoding="utf-8")


def cost(u: dict[str, int]) -> float:
    return (u["input_tokens"] * PRICE_IN + u["output_tokens"] * PRICE_OUT
            + u["cache_creation_input_tokens"] * PRICE_CACHE_WRITE
            + u["cache_read_input_tokens"] * PRICE_CACHE_READ) / 1e6


def client():
    import anthropic

    from bristlenose.config import load_settings

    return anthropic.Anthropic(api_key=load_settings().anthropic_api_key)


def system_blocks():
    return [{"type": "text", "text": SYSTEM, "cache_control": {"type": "ephemeral"}}]


def truth(tb: tools.Toolbox) -> dict[str, Any]:
    ov = tb.call("get_project_overview", {})
    per = {}
    for s in ov["sessions"]["items"]:
        for sp in s["speakers"]:
            if sp["role"] == "participant":
                per[sp["code"]] = per.get(sp["code"], 0) + sp["visible_quotes"]
    sig_s = [c["location"] for c in tb.call("get_signals", {"lens": "sentiment", "limit": 5})["signals"]]
    sig_t = [c["location"] for c in tb.call("get_signals", {"lens": "tags", "limit": 5})["signals"]]
    ids, off = set(), 0
    while True:
        r = tb.call("search_quotes", {"limit": 50, "offset": off})
        ids |= {q["quote_id"] for q in r["quotes"]}
        if not r.get("next_offset"):
            break
        off = r["next_offset"]
    return {"per_participant": per, "signals_sentiment": sig_s, "signals_tags": sig_t,
            "quote_ids": ids}


def run_turn(cl, tb, tool_defs, history, text):
    history.append({"role": "user", "content": text})
    calls, tool_log, search_results = [], [], []
    answer = None
    for _ in range(MAX_CALLS_PER_TURN):
        t0 = time.perf_counter()
        resp = cl.messages.create(
            model=MODEL, max_tokens=2000, system=system_blocks(), tools=tool_defs,
            tool_choice={"type": "auto"}, messages=history,
            cache_control={"type": "ephemeral"},
        )
        dt = time.perf_counter() - t0
        u = resp.usage
        usage = {"input_tokens": u.input_tokens, "output_tokens": u.output_tokens,
                 "cache_creation_input_tokens": u.cache_creation_input_tokens or 0,
                 "cache_read_input_tokens": u.cache_read_input_tokens or 0}
        calls.append({**usage, "latency_s": round(dt, 2), "stop_reason": resp.stop_reason,
                      "cost_usd": round(cost(usage), 5)})
        history.append({"role": "assistant", "content": [b.model_dump(exclude_none=True) for b in resp.content]})
        uses = [b for b in resp.content if b.type == "tool_use"]
        text_out = "".join(b.text for b in resp.content if b.type == "text")
        if resp.stop_reason != "tool_use" or not uses:
            answer = text_out
            break
        results = []
        for b in uses:
            res = tb.call(b.name, dict(b.input))
            body = json.dumps(res, ensure_ascii=False, default=str)
            tool_log.append({"tool": b.name, "args": b.input, "result_chars": len(body),
                             "error": res.get("error") if isinstance(res, dict) else None})
            if b.name == "search_quotes" and isinstance(res, dict):
                search_results.append({"total_matched": res.get("total_matched")})
            results.append({"type": "tool_result", "tool_use_id": b.id, "content": body})
        history.append({"role": "user", "content": results})
    return answer, calls, tool_log, search_results


def run(only: set[str] | None) -> None:
    cl = client()
    results = json.loads(OUT.read_text()) if OUT.exists() else {"turns": [], "spent_usd": 0.0}
    done = {t["conv"] for t in results["turns"]}
    spent = results["spent_usd"]
    per_turn_costs = [t["cost_usd"] for t in results["turns"]] or [0.06]
    truths = {}
    for conv in CONVERSATIONS:
        if conv["id"] in done or (only and conv["id"] not in only):
            continue
        est = len(conv["turns"]) * max(0.06, 1.3 * sum(per_turn_costs) / len(per_turn_costs))
        if spent + est > CAP_USD:
            print(f"STOP before {conv['id']}: spent ${spent:.3f} + est ${est:.3f} > cap ${CAP_USD}")
            break
        print(f"{conv['id']}: spent so far ${spent:.3f}, estimate for this conversation ${est:.3f}")
        tools.DB_COPY = HERE / ("study-swap.db" if conv["study"] == "swap" else "study.db")
        tb = tools.Toolbox()
        if conv["study"] not in truths:
            truths[conv["study"]] = truth(tb)
        tr = truths[conv["study"]]
        tool_defs = tb.anthropic_tools()
        history: list[dict[str, Any]] = []
        chips = None
        for n, text in conv["turns"]:
            before = len(tb.actions)
            answer, calls, tool_log, search_results = run_turn(cl, tb, tool_defs, history, text)
            actions = tb.actions[before:]
            for a in actions:
                if a["tool"] == "set_quote_filter_chips":
                    chips = a["args"].get("chips", [])
            turn = {"conv": conv["id"], "n": n, "prompt": text, "answer": answer,
                    "actions": actions, "chips_after": chips, "tool_calls": tool_log,
                    "search_results": search_results, "model_calls": calls}
            u = {k: sum(c[k] for c in calls) for k in
                 ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")}
            turn.update(u)
            turn["latency_s"] = round(sum(c["latency_s"] for c in calls), 2)
            turn["cost_usd"] = round(sum(c["cost_usd"] for c in calls), 5)
            turn["grade"] = check(n, turn, tr)
            turn["refs"] = ref_integrity(answer, tr["quote_ids"])
            spent += turn["cost_usd"]
            per_turn_costs.append(turn["cost_usd"])
            results["turns"].append(turn)
            results["spent_usd"] = round(spent, 5)
            OUT.parent.mkdir(exist_ok=True)
            OUT.write_text(json.dumps(results, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
            print(f"  {n}: {'PASS' if turn['grade']['pass'] else 'FAIL'} ${turn['cost_usd']:.4f} "
                  f"{turn['latency_s']}s calls={len(calls)} tools={[t['tool'] for t in tool_log]} "
                  f"| {turn['grade']['why']}")
    print(f"total spent ${spent:.4f}")


def count() -> None:
    cl = client()
    tb = tools.Toolbox()
    defs = tb.anthropic_tools()
    r = cl.messages.count_tokens(model=MODEL, system=system_blocks(), tools=defs,
                                 messages=[{"role": "user", "content": "Who did we interview?"}])
    r_sys = cl.messages.count_tokens(model=MODEL, system=system_blocks(),
                                     messages=[{"role": "user", "content": "Who did we interview?"}])
    r_none = cl.messages.count_tokens(model=MODEL, messages=[{"role": "user", "content": "Who did we interview?"}])
    print(json.dumps({"tools+system+q": r.input_tokens, "system+q": r_sys.input_tokens,
                      "q only": r_none.input_tokens}))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--count", action="store_true")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--regrade", action="store_true")
    ns = ap.parse_args()
    if ns.count:
        count()
    if ns.run:
        run(set(ns.only) if ns.only else None)


def regrade() -> None:
    """Re-apply the checks to saved turns (free; no model calls)."""
    results = json.loads(OUT.read_text())
    truths = {}
    study_of = {c["id"]: c["study"] for c in CONVERSATIONS}
    for t in results["turns"]:
        st = study_of[t["conv"]]
        if st not in truths:
            tools.DB_COPY = HERE / ("study-swap.db" if st == "swap" else "study.db")
            truths[st] = truth(tools.Toolbox())
        t["grade"] = check(t["n"], t, truths[st])
        t["refs"] = ref_integrity(t["answer"], truths[st]["quote_ids"])
    OUT.write_text(json.dumps(results, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    for t in results["turns"]:
        print(t["n"], "PASS" if t["grade"]["pass"] else "FAIL", t["grade"]["why"])


if __name__ == "__main__" and "--regrade" in sys.argv:
    regrade()
