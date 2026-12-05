"""The figures for the ChatGPT default record, per run.

Usage: python measure.py <runs folder> <run> [<run> ...]

experiments/claude-default/measure.py, run unchanged, with the OpenAI models
`bristlenose/llm/pricing.py` does not list yet added to its price table
(developers.openai.com/api/docs/pricing, standard tier, read 5 Dec 2026).
"""
import runpy
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
from bristlenose.llm.pricing import PRICING  # noqa: E402

PRICING.update({
    "gpt-6.2-astra": (8.0, 40.0),
    "gpt-6.2-sol": (2.0, 10.0),
    "gpt-6.1-terra": (1.0, 5.0),
    "gpt-6-luna": (0.10, 0.50),
})
runpy.run_path(str(REPO / "experiments/claude-default/measure.py"), run_name="__main__")
