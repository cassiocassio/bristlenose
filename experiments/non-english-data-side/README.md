# Non-English data side

How the analysis behaves on Spanish and Japanese interviews. Findings:
`docs/research/non-english-data-side-2026-12.md`.

- `corpora/pii-{es,ja,en}/` — fictional interviews with planted personal
  details; `pii-en` is the Spanish one translated, as a control.
  `corpora/pii-<lang>-expected.json` lists the planted items.
- `pii_score.py` — runs the shipped stage-7 redaction over a corpus and scores
  it. Local, no LLM. `.venv/bin/python experiments/non-english-data-side/pii_score.py en es ja`
- `measure.py` — one run's quotes (Unicode-aware verbatim check), the
  language of every model-written field, and speaker roles.
  `.venv/bin/python experiments/non-english-data-side/measure.py ja <run>/bristlenose-output`
- `run.sh` — one ChatGPT `bristlenose run` on a copy of a VTT folder, at the
  shipped model, with the interface language and optional `--redact-pii`.
  Costs money: ask first.

`out/` is written by `pii_score.py` and is not tracked.
