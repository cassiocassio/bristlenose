# ChatGPT default comparison

Tools for `docs/research/chatgpt-gpt-6-1-terra-2026-12.md`. They measure which
OpenAI model should be Bristlenose's ChatGPT default, and at which reasoning
effort.

- `run.sh <name> <model> <transcripts-raw folder>` runs one timed
  `bristlenose analyze` on a copy of a study's transcripts.
  - `CG_DIR` is the runs folder. Keep it in a gitignored folder, because runs
    carry the transcripts.
  - `CG_EFFORT` sets the reasoning effort.
- `run.py` patches the OpenAI SDK's `chat.completions.create`, so one build can
  be measured at several efforts without a product setting.
  - `CG_EFFORT` sets `reasoning_effort`.
  - `CG_ERRLOG` appends every non-2xx response to a JSONL file, verbatim
    (status, type, code, message, body). That wording is what the failure
    classifier needs.
  - Bristlenose itself sends no `reasoning_effort`, so a model runs at its own
    default.
- `measure.py <runs folder> <run>...` is `experiments/claude-default/measure.py`
  with prices added for models `pricing.py` does not know yet.
- `stability.py <quote-stability args>` runs `experiments/quote-stability/run.py`
  with `run.py`'s patch applied, so `CG_EFFORT` reaches the stability passes.
  Use `--tag` to name the setting.

The runs of 5 Dec 2026 are kept locally, not tracked.
