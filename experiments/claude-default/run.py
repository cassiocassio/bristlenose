"""Run `bristlenose` with the Claude request adapted for models that refuse it.

Bristlenose forces its one tool (`tool_choice: {"type": "tool"}`). Sonnet 5.5,
Opus 5.5 and Fable 5.2 refuse a forced tool with a 400, and they cannot switch
thinking off with `{"type": "disabled"}`. This wrapper rewrites each
`messages.create` call at the SDK so one build can be measured on those models
without a product change. Nothing here is a product setting.

Environment (all optional; unset = the request Bristlenose sends today):
  CD_AUTO=1         tool_choice -> {"type": "auto"}, plus one system line naming the tool
  CD_STRICT=1       the tool gets `strict: true` and a strict-compatible schema
                    (every object closed, every property required, defaulted
                    fields nullable); nulls are dropped from the reply before
                    Bristlenose validates it, as the OpenAI path does
  CD_EFFORT=low|medium|high|xhigh|max   output_config.effort
  CD_THINKING=adaptive|between_tools|disabled   thinking.type

Usage: CD_AUTO=1 CD_STRICT=1 CD_EFFORT=medium BRISTLENOSE_LLM_MODEL=claude-sonnet-5-5 \
         python run.py analyze transcripts-raw --llm claude
"""
import copy
import os
import sys

AUTO = os.environ.get("CD_AUTO") == "1"
STRICT = os.environ.get("CD_STRICT") == "1"
EFFORT = os.environ.get("CD_EFFORT")
THINKING = os.environ.get("CD_THINKING")


_UNSUPPORTED = {
    "default", "minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum",
    "multipleOf", "minLength", "maxLength", "maxItems",
}


def _strict(node):
    if isinstance(node, list):
        return [_strict(v) for v in node]
    if not isinstance(node, dict):
        return node
    # Claude's strict tools refuse numeric and length constraints ("For
    # 'integer' type, property 'minimum' is not supported", live, 2 Dec 2026).
    # Pydantic still checks them on the reply.
    out = {k: _strict(v) for k, v in node.items() if k not in _UNSUPPORTED}
    if out.get("minItems", 0) > 1:
        del out["minItems"]
    if "properties" in out:
        req = set(out.get("required", []))
        for name, prop in out["properties"].items():
            if name not in req:
                out["properties"][name] = {"anyOf": [prop, {"type": "null"}]}
        out["required"] = list(out["properties"])
        out["additionalProperties"] = False
    return out


def _drop_nulls(v):
    if isinstance(v, dict):
        return {k: _drop_nulls(x) for k, x in v.items() if x is not None}
    if isinstance(v, list):
        return [_drop_nulls(x) for x in v]
    return v


if AUTO or STRICT or EFFORT or THINKING:
    from anthropic.resources.messages import AsyncMessages

    _create = AsyncMessages.create

    async def create(self, **kw):
        tools = copy.deepcopy(kw.get("tools") or [])
        body = dict(kw.get("extra_body") or {})
        if AUTO and tools:
            kw["tool_choice"] = {"type": "auto"}
            name = tools[0]["name"]
            kw["system"] = (kw.get("system") or "") + (
                f"\n\nGive your answer only by calling the `{name}` tool, once."
            )
        if STRICT and tools:
            for t in tools:
                t["input_schema"] = _strict(t["input_schema"])
                t["strict"] = True
        if tools:
            kw["tools"] = tools
        if EFFORT:
            body["output_config"] = {"effort": EFFORT}
        if THINKING:
            body["thinking"] = {"type": THINKING}
        kw["extra_body"] = body or None
        resp = await _create(self, **kw)
        if STRICT:
            for block in resp.content:
                if block.type == "tool_use" and isinstance(block.input, dict):
                    block.input = _drop_nulls(block.input)
        return resp

    AsyncMessages.create = create

if __name__ == "__main__":
    sys.argv = ["bristlenose", *sys.argv[1:]]
    from bristlenose.cli import app  # noqa: E402

    app()
