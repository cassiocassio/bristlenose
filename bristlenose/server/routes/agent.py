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


class _StepRequest(BaseModel):
    messages: list[dict[str, Any]]
    project_id: int = 1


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
        names = [t.get("name", "") for t in group.get("tags", []) if t.get("name")]
        if names:
            parts.append(f"{group.get('name', '')}: {', '.join(names)}.")
    return " ".join(parts) or "No tags yet."


def build_system_prompt(db: Any, project_id: int, lean: bool) -> str:
    from bristlenose.llm.prompts import get_prompt_template
    from bristlenose.server.agent import escape_markers
    from bristlenose.server.models import Project

    project = db.query(Project).filter_by(id=project_id).first()
    if project is None:
        raise HTTPException(status_code=404, detail=f"Project {project_id} not found")
    template = get_prompt_template("agent-lean" if lean else "agent")
    # Names and tags are data the researcher wrote: escaped, and braces
    # doubled so a tag named "{question}" can't reach format().
    name = escape_markers(str(project.name)).replace("{", "(").replace("}", ")")
    codebook = escape_markers(_codebook_line(db, project_id)).replace("{", "(").replace("}", ")")
    return template.system.format(project_name=name, codebook=codebook)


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
        run_read_tool,
    )

    table = HandleTable(body.next_handle)
    db = request.app.state.db_factory()
    try:
        try:
            raw = run_read_tool(db, body.project_id, body.tool, body.args)
        except AgentToolError as exc:
            return {"error": str(exc), "refs": {}, "next_handle": table.next}
        except Exception:
            # Never str(exc) to the model: SQL errors carry paths.
            logger.exception("agent_read_failed | tool=%s", body.tool)
            return {"error": f"{body.tool} failed inside the app", "refs": {}, "next_handle": table.next}
    finally:
        db.close()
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
            return await claude_step(settings, system, body.messages)
    except AgentToolError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.error("agent_claude_step_failed | %s: %s", type(exc).__name__, failure_summary(exc))
        raise HTTPException(
            status_code=502, detail=f"{type(exc).__name__}: {failure_summary(exc)}"
        ) from exc
