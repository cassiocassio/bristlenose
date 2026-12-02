# Gemini 4 Hydrogen against 3.8 Flash — 2 Dec 2026

The harness behind `docs/research/gemini-4-hydrogen-2026-12.md`, which holds
the results and the decision. Raw run folders were kept out of git and are
reproducible from this.

- `run.py` runs the `bristlenose` CLI with a Gemini thinking level forced on
  every request (`GH_THINKING=LOW|MEDIUM|HIGH`), so one build can be measured
  at several levels without a product setting.
- `run.sh <name> <model> [level]` runs one `analyze` in `$GH_DIR/<name>/`,
  which must hold a `transcripts-raw/` copy, and times it.

```bash
export GH_DIR=<a gitignored folder, one sub-folder per run>
experiments/gemini-hydrogen/run.sh flash gemini-3.8-flash
experiments/gemini-hydrogen/run.sh hyd-medium gemini-4-hydrogen MEDIUM
python3 experiments/ollama-quality/compare.py $GH_DIR flash hyd-medium
```

Each full FOSSDA run cost $1.50–7 (2 Dec 2026). Check the AI Studio balance
first; a prepaid account with auto-reload off stops at zero.
