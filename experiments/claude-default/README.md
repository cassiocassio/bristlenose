# Claude default comparison

Tools for `docs/research/claude-sonnet-5-5-2026-12.md`: whether the latest
Sonnet is fit to be Bristlenose's Claude default, and at which effort level.

- `run.sh <name> <model> <transcripts-raw folder>` — one `bristlenose analyze`
  on a copy of a study's transcripts, timed. `CD_DIR` is the runs folder
  (keep it in a gitignored folder: runs carry the transcripts).
- `run.py` — rewrites each Claude request at the SDK so one build can be
  measured at several settings without a product setting. `CD_EFFORT` sets
  `output_config.effort`. `CD_AUTO` / `CD_STRICT` were how Sonnet 5.5 was
  first made to run (2 Dec 2026); since `61f52178b` the product sends that
  shape itself, so they matter only for models in `_ANTHROPIC_FORCED_TOOL`.
- `measure.py <runs folder> <run>...` — cost, wall-clock, calls, cut-offs,
  quotes, word-for-word rate on both the excerpt and the quote text, how much
  of each quote its excerpt covers, themes. Reuses
  `experiments/ollama-quality/compare.py`'s matching rule.

The runs of 4 Dec 2026 are kept locally, not tracked.
