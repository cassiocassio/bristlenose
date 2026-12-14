# Quote prompt lab

Compares quote-extraction (stage 9) prompts across models on the same interviews, then lets the owner mark what the right quotes are. Throwaway research tooling: `experiments/` is excluded from `ruff`.

**Milestone, 14 Dec 2026:** prompt 0.6.0 (the lab's 0.6.0-b) is the repo prompt. One prompt for all four models (Sonnet 4.6, Sonnet 5.5, Gemini 4 Hydrogen, ChatGPT 6.1), no per-model wording and no client change. Against the shipped 0.3.0, Sonnet 5.5 keeps 78% of the participant's words instead of 50%, and nobody is the odd one out. Results, decision and open items: [`REPORT-2026-12-14.md`](REPORT-2026-12-14.md).

## What is in here

| file | what |
|---|---|
| `run.py` | runs prompt × model × sample cells against the live APIs (costs money); `run.py all --only <prompt> <model> --parallel N`, `run.py cell <sample> <prompt> <model>` |
| `build.py` | scores the cells (coverage, odd-one-out, finding survival) and writes `data.js` + `lab.html` into the data folder |
| `lab.html` | the viewer and the **Mark** view: consensus words bright, loose words dim; click to toggle a word, drag to extend; marks save to `gold.json` |
| `gold.py` | scores any prompt against the owner's marks, no new spend |
| `serve.py` | local server (127.0.0.1 only) for `lab.html`, with `/autosave` for the marks |
| `judge.py`, `prompts/judge.md` | an LLM judge for quote quality (not used for the decision) |
| `prompts/` | every candidate: `p030` (0.3.0 shipped then), `p040`, `p050` (frozen), `p060a/b/c`; `p060b` became the repo prompt |
| `SCHEMA.md` | the data contract between `build.py` and `lab.html` |

**Data never lives here.** Samples, model outputs, `data.js` and `gold.json` hold participants' words and are written to a gitignored folder under the repo's private runs directory (the scripts' default, named in their headers). Do not copy any of it into this folder.

## Run it

```
.venv/bin/python experiments/quote-prompt-lab/build.py     # rebuild after new cells
python3 experiments/quote-prompt-lab/serve.py              # then open http://127.0.0.1:8765/lab.html
.venv/bin/python experiments/quote-prompt-lab/gold.py      # score every prompt against the marks
```

`lab.html` is copied from here into the data folder by `build.py`; edit this copy.

## Still open (details in the report)

1. The owner's gold marks: the experiment so far measures coverage and fidelity, not whether the kept quotes are the right ones.
2. Per-model client settings (thinking on/off, effort): not adopted; a setting is coupled to the prompt and needs its own on/off run for each new model.
3. The early-stop guard and the unmarked-cut check are not in the pipeline.
4. A confirmation run of the repo prompt text (one stray clause in rule 9 was removed after the measurements).
