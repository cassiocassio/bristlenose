"""Run `bristlenose` with a Gemini thinking level forced on every call.

Bristlenose sends no thinking config to Gemini, so the model's own default
applies (high on Gemini 4 Hydrogen). This wrapper sets GH_THINKING
(LOW / MEDIUM / HIGH) on every GenerateContentConfig the run builds, so one
build can be measured at several levels without a product setting.

Usage: GH_THINKING=MEDIUM BRISTLENOSE_LLM_MODEL=gemini-4-hydrogen \
         python run.py analyze transcripts-raw --llm gemini
"""
import os
import sys

level = os.environ.get("GH_THINKING")
if level:
    from google.genai import types

    _Base = types.GenerateContentConfig

    class _WithThinking(_Base):
        def __init__(self, **kw):
            kw.setdefault("thinking_config", types.ThinkingConfig(thinking_level=level))
            super().__init__(**kw)

    types.GenerateContentConfig = _WithThinking

sys.argv = ["bristlenose", *sys.argv[1:]]
from bristlenose.cli import app  # noqa: E402

app()
