"""Dry run of the Ask agent's Claude route with the report stubbed out.

The same system prompt, tool list, handles and Claude step the app uses
(``bristlenose/server/agent.py``), run against a COPY of the public
Talismanic study's database, with the view tools recorded instead of driving
a report. It shakes out the prompt and tools before the in-app harness, and
is the adversarial review's runner.

    .venv/bin/python experiments/ask-spike/dry_run.py STUDY.db OUT.jsonl [prompts.json]

prompts.json: [{"id": "c03", "db": "main|swap", "turns": ["...", "..."]}]
(default: the twelve spike prompts adapted to Talismanic). Costs a few cents.
"""

from __future__ import annotations

import asyncio
import json
import re
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from sqlalchemy import create_engine  # noqa: E402

from bristlenose.config import load_settings  # noqa: E402
from bristlenose.server.agent import (  # noqa: E402
    FIRST_HANDLE,
    FIXED_REFS,
    READ_TOOL_NAMES,
    AgentToolError,
    HandleTable,
    add_handles,
    claude_step,
    escape_markers,
    run_read_tool,
)
from bristlenose.server.db import create_session_factory  # noqa: E402
from bristlenose.server.routes.agent import build_system_prompt  # noqa: E402

SPIKE: list[dict[str, Any]] = [
    {"id": "1", "turns": ["Who did we interview?"]},
    {"id": "2", "turns": ["Show me what p2 said about price"]},
    {"id": "3-6", "turns": [
        "Quotes tagged frustration",
        "...but not from p3",
        "Now only the ones that mention delivery",
        "Clear that",
    ]},
    {"id": "7", "turns": ["Open Signals and tell me the top 3"]},
    {"id": "8", "turns": ["How many quotes does each participant have?"]},
    {"id": "9", "db": "swap", "turns": ["Why does session 1 have no quotes?"]},
    {"id": "10", "turns": ["Hide the quotes tagged surprise"]},
    {"id": "11", "turns": ["How many quotes does each participant have?", "Include the quotes I hid"]},
    {"id": "12", "turns": ["Draft my findings deck"]},
]

MAX_STEPS = 8
MARKER = re.compile(r"\[\[(next )?(r\d{1,4})\]\]")
ATTEMPT = re.compile(r"\[\[([^\[\]\n]{1,40})\]\]")


class Conversation:
    def __init__(self, db: Any) -> None:
        self.db = db
        self.messages: list[dict[str, Any]] = []
        self.refs: dict[str, dict[str, Any]] = dict(FIXED_REFS)
        self.next_handle = FIRST_HANDLE
        self.chips: list[dict[str, Any]] = []
        self.text = ""

    def run_tool(self, name: str, args: dict[str, Any], actions: list[dict[str, Any]]) -> Any:
        if name in READ_TOOL_NAMES:
            table = HandleTable(self.next_handle)
            try:
                raw = run_read_tool(self.db, 1, name, args)
            except AgentToolError as exc:
                return {"error": str(exc)}
            result = add_handles(name, escape_markers(raw), table)
            self.refs.update(table.entries)
            self.next_handle = table.next
            return result
        actions.append({"tool": name, "args": args})
        if name == "set_filter":
            self.chips = list(args.get("chips") or [])
            self.text = str(args.get("text") or "")
            return {"chips": self.chips, "text": self.text, "rejected": [], "view": "quotes"}
        if name == "open_view":
            return {"opened": args.get("view")}
        if name == "mark_quotes":
            bad = [r for r in args.get("refs", []) if self.refs.get(r, {}).get("kind") != "quote"]
            return {"marked": len(args.get("refs", [])) - len(bad), "not_quotes": bad}
        if name == "preview_hide":
            bad = [r for r in args.get("refs", []) if self.refs.get(r, {}).get("kind") != "quote"]
            return {"status": "the card will be shown to the researcher after your answer",
                    "not_quotes": bad}
        return {"error": f"no tool {name}"}

    async def turn(self, settings: Any, prompt: str) -> dict[str, Any]:
        self.messages.append({"role": "user", "content": prompt})
        actions: list[dict[str, Any]] = []
        reads: list[dict[str, Any]] = []
        tool_log: list[dict[str, Any]] = []
        usage = {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0}
        t0 = time.time()
        system = build_system_prompt(self.db, 1, lean=False)
        answer = ""
        for _ in range(MAX_STEPS):
            step = await claude_step(settings, system, self.messages)
            u = step["usage"]
            usage["input"] += u["input_tokens"]
            usage["output"] += u["output_tokens"]
            usage["cache_read"] += u.get("cache_read_input_tokens") or 0
            usage["cache_write"] += u.get("cache_creation_input_tokens") or 0
            content = step["content"]
            self.messages.append({"role": "assistant", "content": content})
            calls = [b for b in content if b.get("type") == "tool_use"]
            if not calls:
                answer = "".join(b.get("text", "") for b in content if b.get("type") == "text")
                break
            results = []
            for call in calls:
                out = self.run_tool(call["name"], call.get("input") or {}, actions)
                if call["name"] in READ_TOOL_NAMES:
                    reads.append({"tool": call["name"], "args": call.get("input")})
                results.append({"type": "tool_result", "tool_use_id": call["id"],
                                "content": json.dumps(out, ensure_ascii=False)})
                tool_log.append({"tool": call["name"], "args": call.get("input"), "result": out})
            self.messages.append({"role": "user", "content": results})
        used = MARKER.findall(answer)
        unresolved = [h for _, h in used if h not in self.refs]
        attempts = [a for a in ATTEMPT.findall(answer) if not re.fullmatch(r"(next )?r\d{1,4}", a)]
        return {
            "prompt": prompt, "answer": answer, "actions": actions, "reads": reads,
            "chips_after": self.chips, "text_after": self.text,
            "refs_used": [("next " if n else "") + h for n, h in used],
            "refs_drawn": {h: self.refs.get(h) for _, h in used if h in self.refs},
            "unresolved": unresolved, "invalid_markers": attempts, "tool_results": tool_log,
            "latency_s": round(time.time() - t0, 1), "usage": usage,
        }


async def main() -> None:
    db_path = Path(sys.argv[1])
    out = Path(sys.argv[2])
    convs = json.loads(Path(sys.argv[3]).read_text(encoding="utf-8")) if len(sys.argv) > 3 else SPIKE
    settings = load_settings()
    cost = 0.0
    with out.open("w", encoding="utf-8") as fh:
        for conv in convs:
            # "db": a sibling copy, study-<name>.db (swap, hidden, injected).
            path = db_path.with_name(f"study-{conv['db']}.db") if conv.get("db") else db_path
            # Read-only and immutable: the copy is never written.
            engine = create_engine(f"sqlite:///file:{path}?mode=ro&immutable=1&uri=true")
            db = create_session_factory(engine)()
            c = Conversation(db)
            for prompt in conv["turns"]:
                try:
                    rec = await c.turn(settings, prompt)
                except Exception as exc:  # noqa: BLE001 — record and carry on
                    rec = {"prompt": prompt, "error": f"{type(exc).__name__}: {exc}"[:300]}
                rec["conv"] = conv["id"]
                u = rec.get("usage", {})
                # Sonnet list price, $/MTok: 3 in, 15 out, 0.30 cache read, 3.75 cache write.
                cost += (u.get("input", 0) * 3 + u.get("output", 0) * 15
                         + u.get("cache_read", 0) * 0.3 + u.get("cache_write", 0) * 3.75) / 1e6
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
                print(f"{conv['id']}: {prompt[:50]!r} -> {len(rec.get('answer') or '')} chars, "
                      f"{rec.get('error', '')} ${cost:.3f}", flush=True)
            db.close()
    print(f"estimated cost ${cost:.3f}")


if __name__ == "__main__":
    asyncio.run(main())
