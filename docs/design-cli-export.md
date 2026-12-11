---
status: proposal. Command name and scope ruled by the owner on 11 Dec 2026; the format list, options and sequencing below are recommendations for the owner. Not started.
last-trued: 2026-12-11
trued-against: HEAD@main on 2026-12-11
---

# `bristlenose export`

**The ruling (owner, 11 Dec 2026):** one command, `bristlenose export`, that does every export the Mac app does where that is easy to replicate without the app, **and** the exports a terminal user wants that the app's audience doesn't reach for (JSON for handing a study to an agent or another tool). Not `dump`.

It began as the debugging command in [`design-study-state-into-the-database.md`](design-study-state-into-the-database.md) (decision 2): once the pipeline writes the database, the intermediate JSON a maintainer reads by eye is gone. It grew into the CLI's export surface. It doesn't depend on that move: today's database already holds everything it would export.

## Shape

```
bristlenose export interviews/ --format html
bristlenose export interviews/ --format csv --anonymise
bristlenose export interviews/ --format json -o study/
bristlenose export interviews/ --format jsonl | jq 'select(.sentiment == "frustration")'
```

- `--format` chooses the export. **Recommended default: none**, so `bristlenose export interviews/` lists the formats instead of guessing: in the app, Export means the HTML report, and a JSON default would surprise anyone who knows the app.
- `-o PATH` names the output file or folder; the default is the app's own file name, written beside the report in `bristlenose-output/`. `-o -` writes to stdout for the text formats.
- `--anonymise`, as the app's Anonymise checkbox: names, roles and source file names are taken out, by the same code.
- Precedent in this CLI: `bristlenose pipeline --json` (`bristlenose/pipeline_view/cli.py`).

## Formats

### What the app exports, and whether the CLI does it

Inventory of 11 Dec 2026 (web toolbar `frontend/src/components/ExportDropdown.tsx`, Mac menus `desktop/Bristlenose/Bristlenose/MenuCommands.swift`).

| The app's export | Built where | CLI | Why |
|---|---|---|---|
| Export Report (offline HTML) | `server/routes/export.py` | **`--format html`** | Built in Python from the database; needs no browser. Gives the CLI the leave-behind it can't make today. |
| Save as Spreadsheet (CSV, XLSX) | `server/routes/quotes_export.py`, `server/export_core.py` | **`--format csv`, `--format xlsx`** | Python, from the database. |
| Extract Video Clips (with burned-in subtitles) | `server/routes/clips_export.py` | **`--format clips`** (`--subtitles`) | Python and FFmpeg, which the CLI already needs. |
| Export Screens (stills) | `server/routes/screens_export.py` | **`--format screens`** | Python and FFmpeg. |
| Send to FigJam (board JSON) | `server/routes/figjam.py` | **`--format figjam`** | Python, from the database. |
| Copy Quotes (text) | TypeScript only | **`--format text`**, to stdout | Easy in Python; pipe to `pbcopy` for the clipboard. |
| Copy as CSV, Copy Screens, Copy board data | TypeScript, Swift | No | Clipboard variants of exports above; a terminal user pipes instead. |
| Send to Miro (two boards) | `server/routes/miro.py`, `miro_export.py` | **No, for now** | Needs a browser sign-in (OAuth) and a stored token; the CLI has no sign-in flow. FigJam's JSON covers the offline case. |
| Copy from a transcript | TypeScript only | No | A selection, not an export; `run` already writes every transcript as `.txt` and `.md`. |

### For the terminal

| Format | What it writes | For |
|---|---|---|
| **`json`** | A folder: the study's sessions, quotes (with tags, sentiment, stars, edits applied), sections and themes, codebooks, people and signals, one file each, with a `manifest.json` saying the Bristlenose version and the study's format. | Handing a study to an agent or another tool; debugging. |
| **`jsonl`** | One quote per line, every field flat, to stdout. | `jq`, `grep`, streaming into anything. |
| **`md`** | One Markdown document: sections and themes with their quotes, each with participant and timecode. | The CLI deliverable parked in `docs/design-cli-improvements.md` §Future direction and `docs/design-cli-text-mode.md`: emailable, greppable, diffable, pasteable. This is where it lands. Its content still needs that design pass. |

The JSON shapes are a contract other people's tools will read, so they are versioned from the first release (`manifest.json` carries a format number) and held to `docs/design-schema-evolution.md`'s promise for persisted files: a new field doesn't bump the version; a change that would make an older reader misread does.

## Rules every format keeps

- **One core, two callers.** The CLI calls the same Python functions the server's routes call, never HTTP and never a running serve. Where a builder lives inside a route today, it moves into a core function both call (as `export_core.extract_quotes_for_export` already is for CSV, XLSX, Miro and FigJam). No CLI-only copy of an export: the two would drift.
- **The app's leave-out rules apply unchanged.** Hidden quotes are left out (`_drop_hidden_quotes`, `export_core`); non-evidence quotes are left out where the app leaves them out; re-identification records (`pii_summary.txt`, `llm-calls.jsonl`, the transcription-quality record) are never exported in any format. `tests/test_export_hidden_quotes.py` gains the CLI formats.
- **Opening the study is the rulebook's.** `export` opens a study exactly as the serve does (`docs/design-schema-evolution.md`, "How an upgrade runs"): an older study is upgraded after its copy is made; a newer one is refused, untouched. Whether an export, which only reads, should instead refuse to upgrade is open decision 3.
- **CLI chrome is English** (CLAUDE.md); the HTML export's own language follows the app's rule for it.

## Checked: hidden quotes and clips (11 Dec 2026)

`_load_starred_quotes` in `server/routes/clips_export.py` filters on starred but not hidden, and hiding a quote doesn't clear its star. It is not a leak: the clip set is always drawn from `speaker_slots.analysis_quotes`, which leaves hidden quotes out, and `_load_starred_quotes` only supplies ids for ordering. Pinned by `tests/test_serve_hidden_counts_nowhere.py` (`test_a_starred_quote_that_is_hidden_is_not_clipped`). When the CLI reuses the clip builder, it draws from the same place.

## Open decisions

1. **Default format:** none (list the formats), recommended; or `html`, to match the app's Export.
2. **When:** this is a feature, in a reliability phase that wants almost none. Recommended: after the rulebook's seven-step plan, `json` and `jsonl` first (small, and the debugging need), then the app's formats.
3. **Does `export` upgrade an older study?** Recommended yes, as opening does: one routine for every way a study is opened. The alternative is a read-only export of an older study, which needs R8's read-only path first.
4. **Miro from the CLI:** not now; revisit if a CLI user asks.
5. **User-facing surfaces:** a new command lands with README, `man/bristlenose.1` and the website's `docs-src/cli.md`.
