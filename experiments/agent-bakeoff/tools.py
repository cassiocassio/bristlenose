"""Bake-off tool set: the real MCP read tools over a COPY of the Talismanic
study (public test data), plus stand-in action tools that only record.

The read tools go through the real FastMCP server (real descriptions, real
argument validation), as experiments/mcp-lab/tool_cli.py does.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import anyio

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))

from bristlenose.server.db import create_session_factory, get_engine  # noqa: E402
from bristlenose.server.mcp_server import create_mcp_server  # noqa: E402

DB_COPY = HERE / "study.db"


def make_server():
    from sqlalchemy import create_engine

    engine = create_engine(f"sqlite:///{DB_COPY}")
    factory = create_session_factory(engine)
    return create_mcp_server(factory, lambda: None)


async def _list(server):
    return await server.list_tools()


async def _call(server, name: str, args: dict):
    result = await server.call_tool(name, args)
    if isinstance(result, tuple):
        result = result[1] if result[1] is not None else result[0]
    if isinstance(result, dict):
        return result
    structured = getattr(result, "structuredContent", None) or getattr(result, "structured_content", None)
    if structured:
        return structured
    blocks = getattr(result, "content", result)
    return json.loads(blocks[0].text)


# ---- stand-in action tools: record and return "done" -----------------------

CHIP = {
    "type": "object",
    "properties": {
        "kind": {"type": "string", "enum": ["person", "tag", "text"]},
        "mode": {
            "type": "string",
            "enum": ["said_by", "mentions", "not", "tagged", "contains", "not_tagged"],
            "description": "person: said_by | mentions | not. tag: tagged | not_tagged. text: contains.",
        },
        "value": {"type": "string", "description": "Speaker code (p1), tag name as the project spells it, or free text."},
    },
    "required": ["kind", "mode", "value"],
    "additionalProperties": False,
}

ACTION_TOOLS = [
    {
        "name": "set_quote_filter_chips",
        "description": (
            "Set the Quotes view's filter chips, the same chips the toolbar search sets. "
            "Replaces the whole chip set: send every chip that should remain, or an empty "
            "list to clear the filter. Opens the Quotes view. Just do it; no preview."
        ),
        "input_schema": {
            "type": "object",
            "properties": {"chips": {"type": "array", "items": CHIP}},
            "required": ["chips"],
            "additionalProperties": False,
        },
    },
    {
        "name": "open_lens",
        "description": "Open a view in the report beside the panel. Just do it; no preview.",
        "input_schema": {
            "type": "object",
            "properties": {
                "lens": {"type": "string", "enum": ["quotes", "sections", "themes", "signals", "codebook", "sessions"]},
                "item": {"type": "string", "description": "Optional: a signal card, section or theme to scroll to."},
            },
            "required": ["lens"],
            "additionalProperties": False,
        },
    },
    {
        "name": "hide_quotes_preview",
        "description": (
            "Preview hiding a set of quotes, chosen by tag. Returns the count and a sample for "
            "the researcher to confirm; nothing is hidden until they say yes, and one Edit > Undo "
            "restores it. Never choose quotes by your own judgement."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "tag": {"type": "string"},
                "quote_ids": {"type": "array", "items": {"type": "string"}, "description": "Optional explicit ids."},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "star_quotes_preview",
        "description": (
            "Preview starring a set of quotes. Returns the count for the researcher to confirm; "
            "nothing changes until they say yes; one Edit > Undo restores it."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "tag": {"type": "string"},
                "quote_ids": {"type": "array", "items": {"type": "string"}},
            },
            "additionalProperties": False,
        },
    },
]
ACTION_NAMES = {t["name"] for t in ACTION_TOOLS}


class Toolbox:
    def __init__(self) -> None:
        self.server = make_server()
        self.actions: list[dict[str, Any]] = []

    def anthropic_tools(self) -> list[dict[str, Any]]:
        out = []
        for tool in anyio.run(_list, self.server):
            if tool.name == "list_projects":
                continue
            schema = dict(getattr(tool, "inputSchema", None) or getattr(tool, "input_schema", {}))
            props = dict(schema.get("properties", {}))
            props.pop("project_id", None)  # one study; the panel knows which
            schema["properties"] = props
            schema["required"] = [r for r in schema.get("required", []) if r != "project_id"]
            out.append({"name": tool.name, "description": tool.description, "input_schema": schema})
        return out + ACTION_TOOLS

    def call(self, name: str, args: dict[str, Any]) -> Any:
        if name in ACTION_NAMES:
            self.actions.append({"tool": name, "args": args})
            if name == "hide_quotes_preview" and args.get("tag"):
                res = self.call("search_quotes", {"tag": args["tag"], "limit": 3})
                if isinstance(res, dict) and "error" not in res:
                    return {"status": "preview", "would_hide": res.get("total_matched"),
                            "note": "nothing hidden yet; waiting for the researcher's yes"}
            return {"status": "done"}
        try:
            return anyio.run(_call, self.server, name, {"project_id": 1, **args})
        except Exception as exc:  # the model sees the error text, as over MCP
            return {"error": f"{type(exc).__name__}: {exc}"}
