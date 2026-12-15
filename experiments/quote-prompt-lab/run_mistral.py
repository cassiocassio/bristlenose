"""Mistral columns for the quote prompt lab, without touching run.py.

    .venv/bin/python experiments/quote-prompt-lab/run_mistral.py cell tal-s2 p060b mistral-medium-3-5

Registers two models into run.MODELS in this process only (through any-llm, the
route Bristlenose ships for Mistral), then runs one cell exactly as run.py does,
so the cell file lands in the same place in the same shape. Spends money.
Public samples only (tal-*, fossda-*, escuela-*): the spike's rule until Mistral's
data terms are read (experiments/mistral-default/README.md section C).

Do NOT add these rows to MODELS in run.py: "run.py all" would then run the whole grid
for them (including the private sample), and a plain "run.py cell" would lack the
load_settings patch below and go to the saved OpenRouter model. The lab shows them
through a display-only list instead (EXTRA_MODELS in run.py, read by build.py; columns
unticked by default, and a ticked model votes in the page's consensus). Always run Mistral cells through this wrapper.
"""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run  # noqa: E402

MISTRAL_MODELS = [
    dict(id="mistral-large-4", label="Mistral Large 4", tag="new Mistral", provider="anyllm",
         model="mistral:mistral-large-latest"),
    dict(id="mistral-medium-3-5", label="Mistral Medium 3.5", tag="new Mistral", provider="anyllm",
         model="mistral:mistral-medium-latest"),
]
for m in MISTRAL_MODELS:
    if not any(x["id"] == m["id"] for x in run.MODELS):
        run.MODELS.append(m)

# any-llm reads its model from anyllm_model (config.py _MODEL_FIELD), not llm_model; without this
# the run fell back to the saved OpenRouter model. run_cell imports load_settings inside the
# function, so patching the module attribute is enough.
import bristlenose.config as _cfg  # noqa: E402

_orig = _cfg.load_settings


def _load(**kw):
    if kw.get("llm_provider") == "anyllm":
        kw["anyllm_model"] = kw["llm_model"]
    return _orig(**kw)


_cfg.load_settings = _load

PUBLIC = ("tal-", "fossda-", "escuela-")
if __name__ == "__main__":
    _, cmd, sample, prompt, model = sys.argv
    assert cmd == "cell" and sample.startswith(PUBLIC), "public samples only"
    asyncio.run(run.run_cell(sample, prompt, model))
