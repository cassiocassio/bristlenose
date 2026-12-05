"""Run `bristlenose` with a ChatGPT reasoning effort set on every request.

Bristlenose sends no `reasoning_effort` to OpenAI (`request_params`), so each
model runs at its own default. This wrapper adds one at the SDK so one build
can be measured at several levels without a product setting. Nothing here is
a product setting.

Environment (optional):
  CG_EFFORT=none|low|medium|high|xhigh|max   reasoning_effort on every call
  CG_ERRLOG=<file>   append each refused request's status, code and message
                     (JSON lines), verbatim, for the failure classifier

Usage: CG_EFFORT=medium BRISTLENOSE_LLM_MODEL=gpt-6.1-terra \
         python run.py analyze transcripts-raw --llm chatgpt
"""
import json
import os
import sys
import time

EFFORT = os.environ.get("CG_EFFORT")
ERRLOG = os.environ.get("CG_ERRLOG")

from openai import APIStatusError  # noqa: E402
from openai.resources.chat.completions import AsyncCompletions  # noqa: E402

_create = AsyncCompletions.create


async def create(self, *args, **kw):
    if EFFORT:
        kw["reasoning_effort"] = EFFORT
    try:
        return await _create(self, *args, **kw)
    except APIStatusError as exc:
        if ERRLOG:
            with open(ERRLOG, "a", encoding="utf-8") as f:
                f.write(json.dumps({
                    "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                    "model": kw.get("model"),
                    "status": exc.status_code,
                    "type": type(exc).__name__,
                    "code": getattr(exc, "code", None),
                    "err_type": getattr(exc, "type", None),
                    "message": exc.message,
                    "body": exc.body,
                }) + "\n")
        raise


AsyncCompletions.create = create

if __name__ == "__main__":
    sys.argv = ["bristlenose", *sys.argv[1:]]
    from bristlenose.cli import app  # noqa: E402

    app()
