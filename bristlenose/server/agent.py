"""The in-app research agent ("Ask"): tools, handles and one Claude step.

Spike only (branch ``ask-spike``; brief ``docs/design-agent-spike-brief.md``).
The Mac app runs the tool loop in Swift; this module is the sidecar's half:

- **The tool list, declared once** (``TOOL_SPECS``). The read tools are the
  MCP tools (``mcp_server._tool_*``, built on ``grounding.py``), so the
  agent reads exactly what an external agent reads: hidden and set-aside
  quotes are never returned. The view and action tools are run natively by
  the app through the report's own controls; they are declared here so
  Swift's Apple route and this module's Claude route see the same list.
- **Handles** (``docs/design-agent-reference-format.md`` §5.1). Every quote,
  participant, session, signal and heading a read tool returns gets a short
  handle (``r7``). The model writes ``[[r7]]``; a handle not in the table is
  fabrication by construction. Every string in a tool result has ``[[``
  escaped first, so text inside a quote can never be read as a marker.
- **One Claude step** with the key the sidecar already holds: the app sends
  the conversation, the server makes one model call with the system prompt
  and tools it owns, and returns the content blocks.
"""

from __future__ import annotations

import logging
import time
from typing import Any

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# The tool list
# ---------------------------------------------------------------------------

# A parameter: name, type (string | integer | boolean | enum | chips |
# string_array), description, optional, enum. The Swift Apple route builds
# DynamicGenerationSchema from this; ``anthropic_tools`` builds JSON schema.
READ_TOOL_NAMES = ("get_project_overview", "search_quotes", "get_signals", "get_framework", "get_autocode", "get_session_status", "get_talk_share", "get_report_coverage")

TOOL_SPECS: list[dict[str, Any]] = [
    {"name": "get_report_coverage", "kind": "read", "description": "For each session, the percentage of audible words represented by visible participant quotes in the report; reports missing transcripts.", "params": []},
    {"name": "get_talk_share", "kind": "read", "description": (
        "Speaking time as a percentage of each whole session for each participant; reports missing statistics. "
        "Shares across sessions do not establish who spoke longest across sessions."
    ), "params": []},
    {"name": "get_session_status", "kind": "read", "description": "Sessions processing, waiting, readable or failed as shown in Sessions, with failure reasons.", "params": []},
    {"name": "get_autocode", "kind": "read", "description": "AutoCode jobs and pending visible suggestions across all confidence levels.", "params": []},
    {
        "name": "get_project_overview",
        "kind": "read",
        "description": (
            "Orientation: the sessions with their speakers (code, role, visible quote count, "
            "quotes set aside by a role change), the participants, sections, themes, the "
            "codebook, counts (hidden_by_researcher counts quotes no tool returns) and the "
            "top signals. Call this first."
        ),
        "params": [],
    },
    {
        "name": "search_quotes",
        "kind": "read",
        "description": (
            "Search the visible quotes (hidden and set-aside quotes are never returned). "
            "Filters combine with AND. query is a case-insensitive substring of the quote's "
            "own words. participant is a code such as p3. tag is a tag name; group is a "
            "codebook group's name (any tag in it). limit is at most 50; page with offset. "
            "Each quote carries a ref."
        ),
        "params": [
            {"name": "query", "type": "string", "optional": True, "description": "Words in the quote"},
            {"name": "participant", "type": "string", "optional": True, "description": "A participant code, such as p3"},
            {"name": "tag", "type": "string", "optional": True, "description": "A tag name as the project spells it"},
            {"name": "group", "type": "string", "optional": True, "description": "A codebook group's name"},
            {"name": "sentiment", "type": "string", "optional": True, "description": "A sentiment, such as frustration"},
            {"name": "section", "type": "string", "optional": True, "description": "A section's label"},
            {"name": "theme", "type": "string", "optional": True, "description": "A theme's label"},
            {"name": "session", "type": "string", "optional": True, "description": "A session id, such as s2"},
            {"name": "starred_only", "type": "boolean", "optional": True, "description": "Only starred quotes"},
            {"name": "limit", "type": "integer", "optional": True, "description": "At most 50; default 20"},
            {"name": "offset", "type": "integer", "optional": True, "description": "For the next page"},
        ],
    },
    {
        "name": "get_signals",
        "kind": "read",
        "description": (
            "Signals: where a sentiment or tag concentrates, in the Signals view's own order. "
            "lens is sentiment (default) or tags. Each signal carries a ref."
        ),
        "params": [
            {"name": "lens", "type": "enum", "enum": ["sentiment", "tags"], "optional": True, "description": "Which lens"},
            {"name": "limit", "type": "integer", "optional": True, "description": "How many, default 5"},
        ],
    },
    {
        "name": "get_framework",
        "kind": "read",
        "description": (
            "One codebook framework in full: its groups, tags and their definitions. "
            "framework_id is an id from the overview, or codebook for this project's live codebook."
        ),
        "params": [
            {"name": "framework_id", "type": "string", "description": "A framework id, or codebook"},
        ],
    },
    {
        "name": "set_filter",
        "kind": "view",
        "description": (
            "Set the search on the Quotes view, exactly as the researcher's search field does, "
            "and open Quotes. Replaces the whole search: send every chip that should stay, or "
            "no chips and no text to clear it. A person chip is a participant code with mode "
            "said, mentions or not; a tag chip is a tag name with mode tagged, contains or not. "
            "text is words the quotes must contain. Returns what the field now shows."
        ),
        "params": [
            {"name": "chips", "type": "chips", "description": "Every chip the search should hold"},
            {"name": "text", "type": "string", "optional": True, "description": "Words the quotes must contain"},
        ],
    },
    {
        "name": "set_quote_view",
        "kind": "view",
        "description": "Show all quotes or the Starred view, clearing the current search first.",
        "params": [{"name": "mode", "type": "enum", "enum": ["all", "starred"], "description": "The Quotes view"}],
    },
    {
        "name": "open_view",
        "kind": "view",
        "description": (
            "Open a view of the report: project, sessions, quotes, codebook, signals, discussion or screens. "
            "ref, optional, is a signal, section, theme or session to scroll to."
        ),
        "params": [
            {"name": "view", "type": "enum", "enum": ["project", "sessions", "quotes", "codebook", "signals", "discussion", "screens"],
             "description": "The view"},
            {"name": "ref", "type": "string", "optional": True, "description": "A ref to scroll to"},
        ],
    },
    {
        "name": "mark_quotes",
        "kind": "view",
        "description": (
            "Mark these quotes in the report so the researcher sees which ones you mean, and "
            "scroll to the first. Use it for a set you chose by meaning. Replaces the last mark."
        ),
        "params": [
            {"name": "refs", "type": "string_array", "description": "Quote refs, such as r7"},
        ],
    },
    {
        "name": "preview_hide",
        "kind": "action",
        "description": (
            "Ask the app to show the researcher a card for hiding these quotes. Nothing is "
            "hidden by this call: the card appears after your answer, and the quotes are "
            "hidden only if the researcher presses its button."
        ),
        "params": [
            {"name": "refs", "type": "string_array", "description": "The quote refs to hide"},
        ],
    },
]

_SPEC_BY_NAME = {t["name"]: t for t in TOOL_SPECS}

#: The on-device model's tool list: its window is 4,096 tokens for
#: instructions, tools, the conversation and the answer together, and the full
#: search_quotes schema alone overflowed it (measured 3 Dec 2026, Ask probe).
#: Fewer tools, fewer parameters, one-line descriptions.
_LEAN_PARAMS = {
    "search_quotes": ("query", "participant", "tag", "limit"),
    "get_signals": ("limit",),
}
_LEAN_DESCRIPTIONS = {
    "get_report_coverage": "Per-session share of audible words in visible participant quotes.",
    "get_talk_share": "Speaking time as a percentage of each whole session. Shares across sessions do not establish who spoke longest across sessions.",
    "get_session_status": "Session processing and failure states.",
    "get_autocode": "AutoCode jobs and pending visible suggestions.",
    "get_project_overview": "Sessions, participants with quote counts, sections, themes, hidden count.",
    "search_quotes": "Visible quotes by words, participant code (p3) or tag. Shows at most 5, with the total.",
    "get_signals": "Signals in the Signals view's order.",
    "set_filter": "Set the Quotes search: chips (person said/mentions/not, tag tagged/contains/not) and text. Replaces the whole search.",
    "set_quote_view": "Show all or starred quotes, clearing the search.",
    "open_view": "Open a view: project, sessions, quotes, codebook, signals, discussion or screens.",
    "mark_quotes": "Mark quotes in the report by ref.",
    "preview_hide": "Show the researcher a card to hide these quotes. Nothing is hidden yet.",
}


def lean_tool_specs() -> list[dict[str, Any]]:
    out = []
    for spec in TOOL_SPECS:
        if spec["name"] not in _LEAN_DESCRIPTIONS:
            continue
        keep = _LEAN_PARAMS.get(spec["name"])
        params = [
            {k: v for k, v in p.items() if k != "description"}
            for p in spec["params"]
            if keep is None or p["name"] in keep
        ]
        if spec["name"] == "open_view":
            params = [p for p in params if p["name"] == "view"]
        out.append({**spec, "description": _LEAN_DESCRIPTIONS[spec["name"]], "params": params})
    return out


def lean_trim(tool: str, result: Any) -> Any:
    """Cut a raw read result to what the on-device model will see, BEFORE
    handles are issued, so every issued handle names a row the model saw
    (a handle for an unseen row would make a guessed ``r12`` resolve)."""
    if not isinstance(result, dict):
        return result
    out = dict(result)
    if tool == "search_quotes":
        out["quotes"] = list(result.get("quotes") or [])[:LEAN_QUOTES]
    elif tool == "get_project_overview":
        out["sections_total"] = len(result.get("sections") or [])
        out["sections"] = list(result.get("sections") or [])[:LEAN_SECTIONS]
        out["themes"] = []
        out["top_signals"] = []
    elif tool == "get_signals":
        out["signals"] = [
            {**g, "supporting_quotes": []} for g in (result.get("signals") or [])[:LEAN_SIGNALS]
        ]
    return out


LEAN_QUOTES = 5
LEAN_SECTIONS = 8
LEAN_SIGNALS = 3


def lean_result(tool: str, result: Any) -> Any:
    """A read result cut to fit the on-device window: few rows, few fields.

    Quote text is never cut (the bake-off's rule): rows are dropped instead.
    """
    if not isinstance(result, dict):
        return result
    if tool == "search_quotes":
        rows = [
            {"ref": q.get("ref"), "participant": q.get("participant"), "text": q.get("text")}
            for q in (result.get("quotes") or [])
        ]
        return {"total_matched": result.get("total_matched"), "shown": len(rows), "quotes": rows}
    if tool == "get_project_overview":
        sessions = []
        for item in (result.get("sessions") or {}).get("items", []):
            for sp in item.get("speakers", []):
                if sp.get("role") == "participant":
                    sessions.append({"session": item.get("session_id"), "session_ref": item.get("ref"),
                                     "participant": sp.get("code"), "ref": sp.get("ref"),
                                     "quotes": sp.get("visible_quotes"),
                                     "set_aside": sp.get("quotes_set_aside", 0)})
        return {"participants": sessions, "quotes": result.get("quotes"),
                "sections": [{"label": s.get("label"), "ref": s.get("ref")} for s in result.get("sections", [])],
                "sections_total": result.get("sections_total")}
    if tool == "get_signals":
        return {"signals": [
            {"ref": g.get("ref"), "location": g.get("location"), "column": g.get("sentiment") or g.get("tag"),
             "quotes": g.get("quote_count"), "participants": g.get("participants")}
            for g in (result.get("signals") or [])
        ]}
    return result

#: Fixed handles every conversation starts with: the views, and the one
#: Settings place the agent may send the researcher to. r1… are issued after.
FIXED_REFS: dict[str, dict[str, Any]] = {
    "r1": {"kind": "view", "view": "project", "label": "Project"},
    "r2": {"kind": "view", "view": "sessions", "label": "Sessions"},
    "r3": {"kind": "view", "view": "quotes", "label": "Quotes"},
    "r4": {"kind": "view", "view": "codebook", "label": "Codebooks"},
    "r5": {"kind": "view", "view": "signals", "label": "Signals"},
    "r6": {"kind": "settings", "pane": "mcp-agents", "label": "MCP Agents"},
}
FIRST_HANDLE = len(FIXED_REFS) + 1


def _json_schema(param: dict[str, Any]) -> dict[str, Any]:
    kind = param["type"]
    if kind == "integer":
        out: dict[str, Any] = {"type": "integer"}
    elif kind == "boolean":
        out = {"type": "boolean"}
    elif kind == "enum":
        out = {"type": "string", "enum": list(param["enum"])}
    elif kind == "string_array":
        out = {"type": "array", "items": {"type": "string"}}
    elif kind == "chips":
        out = {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "kind": {"type": "string", "enum": ["person", "tag"]},
                    "value": {"type": "string", "description": "A participant code or a tag name"},
                    "mode": {
                        "type": "string",
                        "enum": ["said", "mentions", "not", "tagged", "contains"],
                        "description": "person: said, mentions or not. tag: tagged, contains or not.",
                    },
                },
                "required": ["kind", "value", "mode"],
                "additionalProperties": False,
            },
        }
    else:
        out = {"type": "string"}
    if param.get("description"):
        out["description"] = param["description"]
    return out


def anthropic_tools() -> list[dict[str, Any]]:
    """The tool list in the Messages API's shape."""
    tools = []
    for spec in TOOL_SPECS:
        props = {p["name"]: _json_schema(p) for p in spec["params"]}
        required = [p["name"] for p in spec["params"] if not p.get("optional")]
        tools.append({
            "name": spec["name"],
            "description": spec["description"],
            "input_schema": {
                "type": "object",
                "properties": props,
                "required": required,
                "additionalProperties": False,
            },
        })
    return tools


# ---------------------------------------------------------------------------
# Handles and escaping
# ---------------------------------------------------------------------------


def escape_markers(value: Any) -> Any:
    """Every string in a tool result with ``[[`` and ``]]`` broken, recursively.

    Text the tools return is data (quotes, headings, names, definitions): a
    quote that happens to contain ``[[r7]]`` must never be echoed into a valid
    marker (reference format §5.1, rule 4).
    """
    if isinstance(value, str):
        return value.replace("[[", "[ [").replace("]]", "] ]")
    if isinstance(value, list):
        return [escape_markers(v) for v in value]
    if isinstance(value, dict):
        return {k: escape_markers(v) for k, v in value.items()}
    return value


def _words(text: str, n: int = 6) -> str:
    parts = text.split()
    return " ".join(parts[:n]) + ("…" if len(parts) > n else "")


class HandleTable:
    """Issues handles for a tool result, starting at ``next_handle``.

    The app owns the conversation's table; each read sends the next free
    number and gets back the new entries. One item seen twice in one result
    keeps one handle.
    """

    def __init__(self, next_handle: int) -> None:
        self.next = max(int(next_handle), FIRST_HANDLE)
        self.entries: dict[str, dict[str, Any]] = {}
        self._by_key: dict[str, str] = {}

    def issue(self, key: str, entry: dict[str, Any]) -> str:
        if key in self._by_key:
            return self._by_key[key]
        handle = f"r{self.next}"
        self.next += 1
        self._by_key[key] = handle
        self.entries[handle] = entry
        return handle


def add_handles(tool: str, result: Any, table: HandleTable) -> Any:
    """Attach a ``ref`` to each thing in a read tool's result that can be cited."""

    def walk(node: Any, parent_key: str | None, session_id: str | None) -> Any:
        if isinstance(node, list):
            return [walk(v, parent_key, session_id) for v in node]
        if not isinstance(node, dict):
            return node
        sid = node.get("session_id") if isinstance(node.get("session_id"), str) else session_id
        out = {k: walk(v, k, sid) for k, v in node.items()}
        if "quote_id" in node and isinstance(node.get("text"), str):
            out["ref"] = table.issue(f"q:{node['quote_id']}", {
                "kind": "quote",
                "id": node["quote_id"],
                "participant": node.get("participant"),
                "session_id": node.get("session_id"),
                "timecode": node.get("timecode"),
                "words": _words(node["text"]),
            })
        elif tool == "get_report_coverage" and parent_key == "sessions" and "session_id" in node:
            out["ref"] = table.issue(f"s:{node['session_id']}", {
                "kind": "session", "id": node["session_id"], "participants": [],
            })
        elif tool == "get_session_status" and parent_key == "sessions" and "session_id" in node:
            out["ref"] = table.issue(f"status:{node['session_id']}", {
                "kind": "session_status", "id": node["session_id"], "number": node.get("session_number"),
            })
        elif parent_key == "speakers" and "code" in node and node.get("role") == "participant":
            code = node["code"]
            out["ref"] = table.issue(f"p:{code}", {"kind": "speaker", "code": code, "session_id": sid})
        elif parent_key == "items" and "session_id" in node and "speakers" in node:
            people = [s.get("code") for s in node.get("speakers", []) if s.get("role") == "participant"]
            out["ref"] = table.issue(f"s:{node['session_id']}", {
                "kind": "session", "id": node["session_id"], "participants": people,
            })
        elif "location" in node and ("sentiment" in node or "tag" in node) and "quote_count" in node:
            column = node.get("sentiment") or node.get("tag")
            out["ref"] = table.issue(f"g:{node['location']}|{column}", {
                "kind": "signal",
                "location": node["location"],
                "source_type": node.get("source_type"),
                "column": column,
                "quote_count": node.get("quote_count"),
                "participants": node.get("participants"),
            })
        elif parent_key in ("sections", "themes") and "label" in node:
            kind = "section" if parent_key == "sections" else "theme"
            out["ref"] = table.issue(f"h:{kind}:{node['label']}", {
                "kind": kind, "label": node["label"], "quote_count": node.get("quote_count"),
            })
        return out

    return walk(result, None, None)


# ---------------------------------------------------------------------------
# Running a read tool
# ---------------------------------------------------------------------------


class AgentToolError(ValueError):
    """A tool call the model can correct: the message goes back to it."""


def _int(args: dict[str, Any], name: str, default: int, lo: int, hi: int) -> int:
    raw = args.get(name, default)
    try:
        value = int(raw) if raw is not None else default
    except (TypeError, ValueError) as exc:
        raise AgentToolError(f"{name} must be a whole number") from exc
    return min(max(value, lo), hi)


def _str(args: dict[str, Any], name: str) -> str | None:
    raw = args.get(name)
    if raw is None:
        return None
    text = str(raw).strip()
    return text or None


def run_read_tool(db: Any, project_id: int, tool: str, args: dict[str, Any], app_state: Any = None) -> dict[str, Any]:
    """Call one read tool exactly as the MCP server does, without its transport."""
    from bristlenose.server import mcp_server as m

    if tool not in READ_TOOL_NAMES:
        raise AgentToolError(f"{tool} is not a read tool")
    args = args or {}
    try:
        if tool in ("get_autocode", "get_session_status", "get_talk_share", "get_report_coverage"):
            from bristlenose.server.models import Project

            if db.get(Project, project_id) is None:
                raise AgentToolError("project not found")
        if tool == "get_report_coverage":
            from bristlenose.server.grounding import load_report_coverage

            return load_report_coverage(db, project_id)
        if tool == "get_talk_share":
            from bristlenose.server.grounding import load_talk_share

            return load_talk_share(db, project_id)
        if tool == "get_session_status":
            from bristlenose.server.grounding import load_session_status

            return load_session_status(db, project_id, app_state)
        if tool == "get_autocode":
            from bristlenose.server.grounding import load_autocode_state

            return load_autocode_state(db, project_id)
        if tool == "get_project_overview":
            return m._tool_get_project_overview(db, project_id, None)
        if tool == "search_quotes":
            return m._tool_search_quotes(
                db, project_id,
                _str(args, "query"), _str(args, "tag"), _str(args, "sentiment"),
                _str(args, "participant"), _str(args, "section"), _str(args, "theme"),
                args.get("starred_only") is True or str(args.get("starred_only")).lower() == "true",
                _int(args, "limit", 20, 1, 50), _int(args, "offset", 0, 0, 100_000),
                None, None, "time", _str(args, "group"), _str(args, "session"),
            )
        if tool == "get_signals":
            lens = _str(args, "lens") or "sentiment"
            if lens not in ("sentiment", "tags"):
                raise AgentToolError("lens is sentiment or tags")
            return m._tool_get_signals(db, project_id, lens, _int(args, "limit", 5, 1, 20))
        framework_id = _str(args, "framework_id")
        if not framework_id:
            raise AgentToolError("framework_id is required")
        return m._tool_get_framework(db, project_id, framework_id)
    except m.ToolInputError as exc:
        # The MCP tools' own correctable errors (an unknown code, a bad group).
        raise AgentToolError(str(exc)) from exc


# ---------------------------------------------------------------------------
# One Claude step
# ---------------------------------------------------------------------------

#: Output cap per step. An answer is one line plus references; a step that
#: calls tools writes less.
MAX_TOKENS = 1500


def claude_model(settings: Any) -> str:
    """The researcher's Claude model: theirs when Claude is current, else the default."""
    from bristlenose.providers import PROVIDERS

    if getattr(settings, "llm_provider", "") == "anthropic" and getattr(settings, "llm_model", ""):
        return str(settings.llm_model)
    return PROVIDERS["anthropic"].default_model


def _with_history_breakpoint(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """A copy whose last block carries a cache breakpoint, so the history so
    far is read from the prompt cache on the next step (perf review: without
    it every step re-billed the whole conversation at full price)."""
    if not messages:
        return messages
    out = [dict(m) for m in messages]
    last = out[-1]
    content = last.get("content")
    if isinstance(content, str):
        content = [{"type": "text", "text": content}]
    if isinstance(content, list) and content:
        content = [dict(b) for b in content]
        content[-1]["cache_control"] = {"type": "ephemeral"}
        last["content"] = content
    return out


def _client(settings: Any, model: str, holder: Any) -> Any:
    """One LLMClient per sidecar and key, reused across steps (one TLS pool)."""
    from bristlenose.llm.client import LLMClient

    key = (getattr(settings, "anthropic_api_key", ""), model)
    cached = getattr(holder, "agent_llm_client", None) if holder is not None else None
    if cached is not None and cached[0] == key:
        return cached[1]
    # The agent's Claude route is Claude whatever provider runs the pipeline:
    # LLMClient validates the current provider, so hand it a copy set to Claude.
    client = LLMClient(settings.model_copy(update={"llm_provider": "anthropic", "llm_model": model}))
    if holder is not None:
        holder.agent_llm_client = (key, client)
    return client


async def claude_step(
    settings: Any, system: str, messages: list[dict[str, Any]], holder: Any = None, *,
    final_answer: bool = False,
) -> dict[str, Any]:
    """One Messages API call with the sidecar's Claude key; returns the content blocks."""
    if not getattr(settings, "anthropic_api_key", ""):
        raise AgentToolError("no Claude key is set up")
    model = claude_model(settings)
    client = _client(settings, model, holder)
    anthropic_client = client._ensure_anthropic_client()
    messages = _with_history_breakpoint(messages)
    started = time.perf_counter()
    input_chars = len(system) + sum(len(str(m.get("content", ""))) for m in messages)
    try:
        tool_options = {} if final_answer else {"tools": anthropic_tools()}
        response = await anthropic_client.messages.create(
            model=model,
            max_tokens=MAX_TOKENS,
            system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            messages=messages,
            **tool_options,
        )
    except Exception:
        client._record_call(
            request_model=model, response_model=None, input_chars=input_chars,
            elapsed_ms=int((time.perf_counter() - started) * 1000),
            outcome="error", prompt_template=None,
        )
        raise
    usage = response.usage
    client._record_call(
        request_model=model,
        response_model=getattr(response, "model", None),
        input_chars=input_chars,
        elapsed_ms=int((time.perf_counter() - started) * 1000),
        outcome="truncated" if response.stop_reason == "max_tokens" else "ok",
        prompt_template=None,
        input_tokens=usage.input_tokens,
        output_tokens=usage.output_tokens,
        cache_read_input_tokens=getattr(usage, "cache_read_input_tokens", None),
        cache_creation_input_tokens=getattr(usage, "cache_creation_input_tokens", None),
        finish_reason=response.stop_reason,
    )
    return {
        "content": [block.model_dump(exclude_none=True) for block in response.content],
        "stop_reason": response.stop_reason,
        "model": model,
        "usage": {
            "input_tokens": usage.input_tokens,
            "output_tokens": usage.output_tokens,
            "cache_read_input_tokens": getattr(usage, "cache_read_input_tokens", None),
            "cache_creation_input_tokens": getattr(usage, "cache_creation_input_tokens", None),
        },
    }
