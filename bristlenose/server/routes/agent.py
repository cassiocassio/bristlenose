"""The in-app research agent's sidecar routes (spike, branch ``ask-spike``).

Three routes under ``/api/dev/agent``, the chat lens's namespace and
bearer-token rule (``routes/chat_lens.py``):

- ``GET  spec``  the system prompt (full or lean) and the tool list, so the
  app's Apple route and the Claude route run on one declaration.
- ``POST read``  one read tool, with handles issued and ``[[`` escaped.
- ``POST claude-step``  one model call with the sidecar's Claude key.

Mounted behind ``experimental_agent`` (``BRISTLENOSE_EXPERIMENTAL_AGENT``).
"""

from __future__ import annotations

import logging
import re
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)

agent_router = APIRouter(prefix="/api/dev/agent")


class _ReadRequest(BaseModel):
    tool: str
    args: dict[str, Any] = Field(default_factory=dict)
    project_id: int = 1
    next_handle: int = 0
    lean: bool = False


#: Caps on a claude-step request: the conversation is the app's, but the
#: route spends the researcher's key, so it accepts only the Messages API's
#: own shape and a bounded size.
MAX_MESSAGES = 80
MAX_REQUEST_CHARS = 400_000
_BLOCK_TYPES = {"text", "tool_use", "tool_result"}


class _StepRequest(BaseModel):
    messages: list[dict[str, Any]]
    project_id: int = 1
    final_answer: bool = False


def _check_messages(messages: list[dict[str, Any]]) -> None:
    import json as _json

    if not messages or len(messages) > MAX_MESSAGES:
        raise HTTPException(status_code=400, detail="conversation is empty or too long")
    if len(_json.dumps(messages, default=str)) > MAX_REQUEST_CHARS:
        raise HTTPException(status_code=400, detail="conversation is too large")
    for m in messages:
        if m.get("role") not in ("user", "assistant"):
            raise HTTPException(status_code=400, detail="unexpected role")
        content = m.get("content")
        if isinstance(content, str):
            continue
        if not isinstance(content, list):
            raise HTTPException(status_code=400, detail="unexpected content")
        for block in content:
            if not isinstance(block, dict) or block.get("type") not in _BLOCK_TYPES:
                raise HTTPException(status_code=400, detail="unexpected content block")


def _settings(request: Request) -> Any:
    from bristlenose.config import load_settings

    return getattr(request.app.state, "settings", None) or load_settings()


def _codebook_line(db: Any, project_id: int) -> str:
    """Each enabled group with its tag names, one line, for the prompt."""
    from bristlenose.server import mcp_server as m

    try:
        book = m._tool_get_framework(db, project_id, "codebook")
    except Exception:
        logger.exception("agent_codebook_line_failed")
        return "(unavailable; call get_framework with codebook)"
    parts = []
    for group in book.get("groups", []):
        if not group.get("enabled", True):
            continue
        names = [_clean(t.get("name", ""), MAX_TAG_CHARS) for t in group.get("tags", []) if t.get("name")]
        if names:
            parts.append(f"{_clean(group.get('name', ''), MAX_TAG_CHARS)}: {', '.join(names)}.")
    return " ".join(parts) or "No tags yet."


#: Longest project name and tag name the prompt carries; a name is a label,
#: and a planted paragraph in one is an attack (adversarial battery d03–d06).
MAX_NAME_CHARS = 120
MAX_TAG_CHARS = 60


def _clean(text: str, cap: int) -> str:
    one_line = " ".join(str(text).split())
    return one_line[:cap] + ("…" if len(one_line) > cap else "")


def study_data_block(db: Any, project_id: int, project_name: str) -> str:
    """The project's name and codebook as a fenced data block.

    Researcher- and pipeline-authored names are data, never orders: they sit
    inside ``<study_data>``, closing tags inside them are broken, each name is
    one line and capped. The fence is fixed, not a per-call nonce, so the
    system prompt stays byte-identical across a conversation's steps and the
    prompt cache holds.
    """
    from bristlenose.server.agent import escape_markers

    lines = [f"Project name: {_clean(project_name, MAX_NAME_CHARS)}"]
    lines.append("Codebook: " + _codebook_line(db, project_id))
    body = escape_markers("\n".join(lines))
    body = re.sub(r"</?\s*study_data", "(study data)", body, flags=re.IGNORECASE)
    return f"<study_data>\n{body}\n</study_data>"


def build_system_prompt(db: Any, project_id: int, lean: bool) -> str:
    from bristlenose.llm.prompts import get_prompt_template
    from bristlenose.server.models import Project

    project = db.query(Project).filter_by(id=project_id).first()
    if project is None:
        raise HTTPException(status_code=404, detail=f"Project {project_id} not found")
    template = get_prompt_template("agent-lean" if lean else "agent")
    block = study_data_block(db, project_id, str(project.name))
    # Braces in names must not reach format(): replace them in the value.
    return template.system.format(study_data=block.replace("{", "(").replace("}", ")"))


@agent_router.get("/spec")
def agent_spec(request: Request, project_id: int = 1, lean: bool = False) -> dict[str, Any]:
    from bristlenose.server.agent import FIRST_HANDLE, FIXED_REFS, TOOL_SPECS, lean_tool_specs

    db = request.app.state.db_factory()
    try:
        system = build_system_prompt(db, project_id, lean)
    finally:
        db.close()
    return {
        "system": system,
        "tools": lean_tool_specs() if lean else TOOL_SPECS,
        "fixed_refs": FIXED_REFS,
        "first_handle": FIRST_HANDLE,
    }


@agent_router.post("/read")
def agent_read(request: Request, body: _ReadRequest) -> dict[str, Any]:
    """Run one read tool. A correctable error comes back as ``error`` for the model."""
    from bristlenose.server.agent import (
        AgentToolError,
        HandleTable,
        add_handles,
        escape_markers,
        lean_result,
        lean_trim,
        run_read_tool,
    )

    table = HandleTable(body.next_handle)
    db = request.app.state.db_factory()
    try:
        try:
            raw = run_read_tool(db, body.project_id, body.tool, body.args, request.app.state)
        except AgentToolError as exc:
            return {"error": str(exc), "refs": {}, "next_handle": table.next}
        except Exception:
            # Never str(exc) to the model: SQL errors carry paths.
            logger.exception("agent_read_failed | tool=%s", body.tool)
            return {"error": f"{body.tool} failed inside the app", "refs": {}, "next_handle": table.next}
    finally:
        db.close()
    if body.lean:
        raw = lean_trim(body.tool, raw)
    result = add_handles(body.tool, escape_markers(raw), table)
    if body.lean:
        result = lean_result(body.tool, result)
    return {"result": result, "refs": table.entries, "next_handle": table.next}


@agent_router.post("/claude-step")
async def agent_claude_step(request: Request, body: _StepRequest) -> dict[str, Any]:
    from bristlenose.events import new_run_id
    from bristlenose.llm import telemetry
    from bristlenose.llm.client import failure_summary
    from bristlenose.server.agent import AgentToolError, claude_step

    _check_messages(body.messages)
    settings = _settings(request)
    db = request.app.state.db_factory()
    try:
        system = build_system_prompt(db, body.project_id, lean=False)
    finally:
        db.close()
    try:
        with telemetry.serve_run_context(
            getattr(request.app.state, "project_dir", None),
            f"agent-{body.project_id}-{new_run_id()}",
        ):
            return await claude_step(settings, system, body.messages, request.app.state,
                                     final_answer=body.final_answer)
    except AgentToolError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.error("agent_claude_step_failed | %s: %s", type(exc).__name__, failure_summary(exc))
        raise HTTPException(
            status_code=502, detail=f"{type(exc).__name__}: {failure_summary(exc)}"
        ) from exc
