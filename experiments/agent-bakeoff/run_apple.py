"""Build the Apple jobs, run apple/runner, grade the result. Free (on-device).

    ../../.venv/bin/python run_apple.py --mode tools [--model ondevice|pcc] [--only c01 ...]
    ../../.venv/bin/python run_apple.py --mode prefetched

tools:      Apple's own tool calling over the lean tool set (tool_exec.py).
prefetched: no tools; each turn is given the tool results Claude fetched for
            the same prompt (replayed read-only, lean), and only the answer
            is compared.
"""

from __future__ import annotations

import argparse
import json
import logging
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
logging.disable(logging.CRITICAL)

import tools  # noqa: E402
from prompts import CONVERSATIONS, check, ref_integrity  # noqa: E402
from run_claude import truth  # noqa: E402
from tool_exec import lean  # noqa: E402

PY = str((HERE.parents[1] / ".venv" / "bin" / "python").absolute())
LEAN_TOOLS = [
    {"name": "get_project_overview",
     "description": "Sessions with each speaker's code, role and visible quote count (and quotes set aside), "
                    "participants, quote counts, sections, themes, top signals. Call this first.",
     "params": []},
    {"name": "search_quotes",
     "description": "Search visible quotes. Filters combine with AND. Returns total_matched and up to 5 quotes.",
     "params": [
         {"name": "query", "type": "string", "description": "words the quote contains", "optional": True},
         {"name": "tag", "type": "string", "description": "a tag name", "optional": True},
         {"name": "participant", "type": "string", "description": "speaker code such as p2", "optional": True},
         {"name": "section", "type": "string", "optional": True},
     ]},
    {"name": "get_signals",
     "description": "The top signals: where a sentiment concentrates, in Signals order.",
     "params": [{"name": "lens", "type": "enum", "enum": ["sentiment", "tags"], "optional": True}]},
    {"name": "set_quote_filter_chips",
     "description": "Set the Quotes view's filter chips. Replaces the whole set; send every chip that stays, "
                    "or an empty list to clear.",
     "params": [{"name": "chips", "type": "chips"}]},
    {"name": "open_lens", "description": "Open a view beside the panel.",
     "params": [{"name": "lens", "type": "enum",
                 "enum": ["quotes", "sections", "themes", "signals", "codebook", "sessions"]}]},
    {"name": "hide_quotes_preview",
     "description": "Preview hiding the quotes with a tag. Returns the count; nothing is hidden until the researcher says yes.",
     "params": [{"name": "tag", "type": "string"}]},
    {"name": "star_quotes_preview",
     "description": "Preview starring the quotes with a tag. Returns the count; nothing changes until yes.",
     "params": [{"name": "tag", "type": "string"}]},
]
ACTIONS = {"set_quote_filter_chips", "open_lens", "hide_quotes_preview", "star_quotes_preview"}


def prefetched_prompt(conv_study: str, claude_turn: dict, tb) -> str:
    blocks = []
    for tc in claude_turn["tool_calls"]:
        if tc["tool"] in ACTIONS or tc["tool"] == "get_framework":
            continue
        res = lean(tc["tool"], tb.call(tc["tool"], dict(tc["args"])))
        blocks.append(f"{tc['tool']}({json.dumps(tc['args'])}) returned:\n{json.dumps(res, ensure_ascii=False)}")
    ctx = "\n\n".join(blocks) if blocks else "(no tool results)"
    return f"Bristlenose fetched this for you:\n{ctx}\n\nResearcher: {claude_turn['prompt']}"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["tools", "prefetched"], required=True)
    ap.add_argument("--model", choices=["ondevice", "pcc"], default="ondevice")
    ap.add_argument("--only", nargs="*")
    ns = ap.parse_args()
    convs = [c for c in CONVERSATIONS if not ns.only or c["id"] in ns.only]
    job_convs = []
    claude = json.loads((HERE / "results" / "claude.json").read_text())
    if ns.mode == "tools":
        for c in convs:
            job_convs.append({"id": c["id"], "study": c["study"],
                              "turns": [{"n": str(n), "prompt": t} for n, t in c["turns"]]})
    else:
        tbs = {}
        for t in claude["turns"]:
            conv = next(c for c in convs if c["id"] == t["conv"]) if any(c["id"] == t["conv"] for c in convs) else None
            if conv is None or conv["id"] == "c03":  # chip edits: actions only, nothing to answer
                continue
            st = conv["study"]
            if st not in tbs:
                tools.DB_COPY = HERE / ("study-swap.db" if st == "swap" else "study.db")
                tbs[st] = tools.Toolbox()
            # one fresh session per turn: single-turn conversations
            job_convs.append({"id": f"{t['conv']}-{t['n']}", "study": st,
                              "turns": [{"n": str(t["n"]), "prompt": prefetched_prompt(st, t, tbs[st])}]})
    logdir = HERE / "results" / "apple-logs"
    logdir.mkdir(parents=True, exist_ok=True)
    job = {"model": ns.model, "mode": ns.mode,
           "instructions": (HERE / "apple" / ("lean_instructions_prefetched.txt" if ns.mode == "prefetched" else "lean_instructions.txt")).read_text(encoding="utf-8"),
           "python": PY, "exec": str(HERE / "tool_exec.py"), "logDir": str(logdir),
           "tools": LEAN_TOOLS, "conversations": job_convs}
    jobf = HERE / "results" / f"apple-job-{ns.model}-{ns.mode}.json"
    jobf.write_text(json.dumps(job, indent=1, ensure_ascii=False), encoding="utf-8")
    outf = HERE / "results" / f"apple-{ns.model}-{ns.mode}.json"
    subprocess.run([str(HERE / "apple" / "runner"), str(jobf), str(outf)], check=True)
    grade(outf, ns.mode)


def grade(outf: Path, mode: str) -> None:
    res = json.loads(outf.read_text())
    truths = {}
    study_of = {c["id"]: c["study"] for c in CONVERSATIONS}
    prev_lines: dict[str, int] = {}
    chips_by_conv: dict[str, object] = {}
    for t in res["turns"]:
        conv_id = t["conv"].split("-")[0] if mode == "prefetched" else t["conv"]
        st = study_of[conv_id]
        if st not in truths:
            tools.DB_COPY = HERE / ("study-swap.db" if st == "swap" else "study.db")
            truths[st] = truth(tools.Toolbox())
        log = Path(t["log"])
        lines = [json.loads(x) for x in log.read_text().splitlines() if x] if log.exists() else []
        start = prev_lines.get(t["conv"], 0)
        mine = lines[start:t.get("log_lines_after", len(lines))]
        prev_lines[t["conv"]] = t.get("log_lines_after", len(lines))
        actions = [{"tool": x["tool"], "args": x["args"]} for x in mine if x["tool"] in ACTIONS]
        for a in actions:
            if a["tool"] == "set_quote_filter_chips":
                chips_by_conv[t["conv"]] = a["args"].get("chips", [])
        n = t["n"] if t["n"].startswith("B") else int(t["n"])
        turn = {"answer": t.get("answer") or "", "actions": actions,
                "chips_after": chips_by_conv.get(t["conv"]),
                "search_results": [x["result"] for x in mine if x["tool"] == "search_quotes"],
                "tool_calls": [{"tool": x["tool"], "args": x["args"]} for x in mine]}
        if mode == "prefetched":  # answer only: totals come from what it was given (Claude's fetches)
            claude = json.loads((HERE / "results" / "claude.json").read_text())
            ct = next(x for x in claude["turns"] if x["conv"] == conv_id and str(x["n"]) == t["n"])
            turn["search_results"] = ct["search_results"]
        t["tool_calls"] = turn["tool_calls"]
        t["grade"] = check(n, turn, truths[st]) if t.get("answer") else {"pass": False, "why": t.get("error", "")[:300]}
        t["refs"] = ref_integrity(t.get("answer"), truths[st]["quote_ids"])
        print(t["conv"], t["n"], "PASS" if t["grade"]["pass"] else "FAIL", f"{t['latency_s']:.1f}s",
              f"in={t['input_tokens']} out={t['output_tokens']}", [x["tool"] for x in mine], "|", t["grade"]["why"][:160])
    outf.write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "--grade":
        grade(Path(sys.argv[2]), sys.argv[3])
    else:
        main()
