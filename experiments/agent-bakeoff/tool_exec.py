"""One tool call, for the Apple runner: prints the LEAN result as JSON.

    python tool_exec.py <main|swap> <tool> '<json args>'

Lean = what fits the on-device 4,096-token window: the same MCP tools, fewer
rows and fewer fields (rows capped, text never cut). Action tools are the
same stand-ins as the Claude run. Every call is appended to the log named by
BAKEOFF_LOG, so the runner can grade end state.
"""

from __future__ import annotations

import json
import logging
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
logging.disable(logging.CRITICAL)

import tools  # noqa: E402

LEAN_ROWS = 5


def lean(name: str, res):
    if not isinstance(res, dict) or "error" in res:
        return res
    if name == "get_project_overview":
        return {
            "sessions": [
                {"session_id": s["session_id"], "visible_quotes": s["visible_quotes"],
                 "speakers": [{k: sp[k] for k in ("code", "role", "visible_quotes", "quotes_set_aside", "slot_code") if k in sp}
                              for sp in s["speakers"]]}
                for s in res["sessions"]["items"]],
            "participants": [p["code"] for p in res["participants"]["speakers"]],
            "quotes": res["quotes"],
            "sections": [[s["label"], s["quote_count"]] for s in res["sections"]],
            "themes": [[t["label"], t["quote_count"]] for t in res["themes"]],
            "top_signals": [{k: c[k] for k in ("location", "sentiment", "quote_count", "participants")}
                            for c in res["top_signals"][:3]],
        }
    if name == "search_quotes":
        return {"total_matched": res.get("total_matched"),
                "shown": min(LEAN_ROWS, len(res.get("quotes", []))),
                "quotes": [{"quote_id": q["quote_id"], "participant": q["participant"],
                            "text": q["text"], "tags": q.get("tags")} for q in res.get("quotes", [])[:LEAN_ROWS]]}
    if name == "get_signals":
        return {"signals": [{"location": c["location"], "sentiment": c.get("sentiment") or c.get("group"),
                             "quote_count": c["quote_count"], "participants": c["participants"],
                             "confidence": c.get("confidence")} for c in res.get("signals", [])[:3]]}
    return res


def main() -> None:
    study, name, raw = sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else "{}"
    tools.DB_COPY = HERE / ("study-swap.db" if study == "swap" else "study.db")
    args = json.loads(raw or "{}")
    # The on-device model sometimes sends empty strings for optional fields.
    args = {k: v for k, v in args.items() if v not in ("", None)}
    if name == "search_quotes":
        args["limit"] = min(int(args.get("limit") or LEAN_ROWS), LEAN_ROWS)
    tb = tools.Toolbox()
    res = lean(name, tb.call(name, args))
    log = os.environ.get("BAKEOFF_LOG")
    if log:
        with open(log, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"tool": name, "args": args, "result": res}, default=str) + "\n")
    print(json.dumps(res, ensure_ascii=False, default=str))


if __name__ == "__main__":
    main()
