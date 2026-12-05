"""experiments/quote-stability/run.py with a ChatGPT reasoning effort set.

Usage: CG_EFFORT=medium python stability.py --provider openai --model gpt-6.1-terra \
         --passes 4 --tag effort-medium
Loads this folder's run.py for its SDK patch (CG_EFFORT), then runs the
quote-stability harness unchanged.
"""
import importlib.util
import runpy
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("cg_patch", HERE / "run.py")
spec.loader.exec_module(importlib.util.module_from_spec(spec))
target = HERE.parent / "quote-stability" / "run.py"
sys.argv = [str(target), *sys.argv[1:]]
runpy.run_path(str(target), run_name="__main__")
