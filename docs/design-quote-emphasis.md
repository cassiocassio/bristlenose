# Quote emphasis — bold, italic and highlight inside a quote

**Parked 16 Dec 2026.** Owner ruling, 16 Dec: everything outside Notebook and Ask ships in the DMG by Christmas or is parked. This plan is still at Phase 0 with D1–D9 open, so it is parked and filed in the maintainer's backlog for triage. Pick it up from Phase 0 (the mockup) and the decisions in §7; nothing below has started.

_Experiment plan, 7 Dec 2026. Nothing here is built or approved. It traces where a quote's words go today, proposes how emphasis would travel with them, and lists the owner's decisions. Per the R114 UX gate, no implementation starts before a mockup is reviewed and approved; and this is a new feature in the reliability phase, so its timing is the owner's call too._

## 1. The ask

A researcher selects words in a quote and makes them **bold**, _italic_ or highlighted, and that emphasis shows wherever the quote shows: the Quotes card, the other lenses, the Notebook, the exported report, and the files and boards a quote is sent to.

## 2. What already exists to copy

Three precedents settle most of the design before any new decision is needed.

1. **Paragraph breaks are a presentation overlay** (`docs/design-quote-anchor.md` §3.4 and §8; `docs/design-quote-editing.md` §12a; shipped 0.48.0). The owner ruled on 3 Nov 2026 that breaks are "presentation, not wording", so they are stored apart from the words: `quote_breaks` holds word positions in the quote's resolved wording plus a `verify` hash of that wording. When the wording changes, the row is kept and not shown. Nothing downstream sees a `\n`: search, chat and MCP grounding, AutoCode, CSV and the gutter matcher read plain text untouched. Emphasis is presentation in exactly the same sense, so it should be the same shape.
2. **The Notebook already has the vocabulary and the controls** (branch `notebook-lens`, not merged). Its schema (`bristlenose/data/notebook-schema.json`) has the marks `bold`, `italic`, `highlight` and `link`; the editor has a format bar over a selection (B, I, H), a Format menu on the Mac (Bold ⌘B, Italic ⌘I, Highlight ⇧⌘H), a highlight drawn as `<mark>` on `--bn-colour-highlight`, and an output engine (`notebook_render.py`) that turns inline runs into Markdown and a page. Quotes in the Notebook are `evidence` atoms drawn by the resolver, so a quote's own words cannot be formatted there today: they would show the quote's emphasis if the quote had any.
3. **The quote editor already refuses formatting on purpose.** `design-quote-editing.md` §12a lists ⌘B and ⌘I among the inputs refused on `beforeinput`, and paste is plain text. The editing model (`utils/quoteEditSurface.ts`) reads the editable host back into **words plus break positions**; emphasis would make that **words plus breaks plus marks**.

## 3. Recommended data model: a third overlay

```
quote_marks              -- one row per quote that has emphasis; absent means none
  id
  quote_id     FK UNIQUE
  marks        TEXT (JSON)  -- [{"kind": "highlight", "start": 12, "end": 31, "text": "the delivery slot"}, ...]
                            --   half-open, UTF-16 code units of the resolved wording; kind in bold|italic|highlight
  verify       TEXT         -- hash of the exact resolved wording the marks were made against
  created_at
```

### 3.1 Character ranges, not word ranges (revised 7 Dec 2026)

The first draft used word positions, to match the paragraph overlay. It is a real choice, and characters win:

| | Word ranges | Character ranges |
|---|---|---|
| Japanese, Chinese, Thai (no spaces between words) | The whole quote is one "word": emphasis covers all of it or nothing. A locale we ship in cannot highlight a phrase | Works |
| Part of a word, punctuation | Never (bolding "really," bolds the comma) | Either; the UI decides |
| What it plugs into | Breaks and the crop model (both word-based) | Search marks (`searchMatch.ts` `markRanges`), the Signals pointer span (`intervention_fragment`), FigJam's range API, XLSX rich-text runs, Miro's HTML, the Notebook's ProseMirror marks: every renderer and sink downstream is character-based |
| Platform stability | Depends on one tokeniser; Python `str.split()` and the browser's `/\s+/` already differ on a few characters (§12a known limits) | Depends on one counting unit, which is fixed |
| Trim and edit in the card | Intersect and re-index words | The text is the kept words joined by single spaces (`useCropEdit.ts` `kept.join(" ")`), so a word range converts to a character range exactly; the editor reads marks back from the DOM in characters |

**The unit is UTF-16 code units,** the house precedent: the Signals pointer span is stored that way because the SPA slices by it, and `elaboration.py` `_utf16_offset` converts from Python's code points. Swift has `String.utf16` if it ever needs them. Breaks stay as shipped (word positions); the drawing primitive converts both to character runs, which it has to do anyway to lay search marks over them.

**Snapping is a UI rule, never a storage rule.** Whether a drag snaps to whole words is decided at the gesture with `Intl.Segmenter` (granularity `word`), which segments Japanese and Chinese too, and the result is stored as characters. Storing segmenter word indices would break invariant I4 of `design-quote-anchor.md` (a tokenisation must mean the same on every platform and ICU version); storing characters doesn't depend on it.

**Each mark carries its own text,** as the Signals span does (the SPA checks `text.slice(start, end) === fragment.text` before drawing). Two uses: a mark whose text no longer sits at its offsets is not drawn (refuse, never guess), and when the whole-quote `verify` fails because the wording changed elsewhere, a mark whose exact text occurs **once** in the new wording can be re-placed there. This is the W3C Web Annotation pair of selectors (position plus exact quote; Hypothesis anchors the same way), and `elaboration.py` already re-places a span by a unique exact match. Whether to re-place or simply hide is decision D9.

- **Overlapping kinds are allowed** (bold and highlight on the same words); ranges of one kind are merged on save, so the JSON stays canonical and one gesture compares equal to another.
- **Served beside `researcher_breaks`** on `GET /projects/{id}/quotes` as `researcher_marks`, set by `PATCH …/quote-marks` (the `quote-breaks` route's twin). Because it rides an existing embedded GET, the HTML export carries it with no new route, and `tests/test_serve_export_coverage.py` has nothing new to classify.
- **Never in `Quote.text`, `QuoteEdit.edited_text` or `frozen_form`.** No asterisks, no HTML, nothing to sanitise (Notebook N13: no rich text is stored server-side for quotes, and this keeps it so).

### Why not markup in the text

Storing `**word**` or `<b>word</b>` in the edit is the obvious alternative and the wrong one, for the reasons the breaks decision gave:

1. **Every plain-text reader would see the markup**: search, the chat lens and MCP grounding, AutoCode and Signals prompts, CSV, the clipboard, word counts, the breaks tokeniser and `verify` hash, the transcript gutter's matcher. Each would need a strip step, and the one that is missed leaks asterisks into a deliverable or a prompt.
2. **It would be an edit.** A `QuoteEdit` shows the Revert arrow and claims the words were changed; emphasis does not change a word.
3. **It would put HTML in the database**, the first rich text stored for a quote, with a sanitiser to own forever and the embed's XSS escaping to re-prove.

### Wording changes

- **Edit in the card:** the editor carries marks through the edit, as it carries breaks; a retyped word inside a bold run stays bold, new words typed at a run's edge follow the browser's own rule (inherit from the left), and the commit writes the marks against the new wording.
- **Trim:** marks are intersected with the kept text and shifted; marks on trimmed words go, as trimmed paragraphs do.
- **Re-analysis rewords the quote:** `verify` no longer matches; each mark is re-placed by its unique exact text or not shown (D9), and the row is kept, logged as `quote_marks_not_shown` (ids only), the same as breaks. Whether emphasis should **pin** the quote so this cannot happen is decision D3 below.
- **Revert:** follows the paragraph precedent (v1, owner 21 Nov 2026): back to the pipeline's words, and the marks go with the edit. Decision D4 asks whether that is right for emphasis, which is more work to redo than paragraphs.

## 4. Where the words go today, and what each surface would do

Swept 7 Dec 2026 against `7209828c5`. **Today nothing treats a quote's text as HTML:** every renderer escapes it or hands it to React as text, and no `dangerouslySetInnerHTML` touches it. The edit endpoints (`PUT`/`PATCH …/edits`, `routes/data.py`) store any string as-is, and that is safe only because of this. The overlay keeps it true. **No native Swift view shows or copies quote text**: every copy and export on the Mac is a menu action handed to the web side, so the Mac needs only the Format menu.

**Draw the emphasis** (one primitive, phase 2):

| Surface | Where | Today reads | With emphasis |
|---|---|---|---|
| Quote card: Quotes, Discussion, Screens lenses | `QuoteCard.tsx`, `QuoteGroup.tsx`, `quoteCardHost.tsx` | resolved | Draws it; the main surface |
| Card editor | `utils/quoteEditSurface.ts`, `hooks/useCropEdit.ts` | words + breaks | Carries words + breaks + marks |
| Uncategorised floor | `UncategorisedFloor.tsx` | resolved | Draws it |
| Sessions timeline popover | `SessionTapestry.tsx` (`routes/tapestry.py` cuts at 400 characters) | resolved | Draws it, clipped with the words |
| HTML export | `routes/export.py` embeds `/quotes` | resolved | Free: same JSON, same React |
| Notebook evidence blocks and its outputs | `notebook-lens` branch, `notebook_render.py` | resolver | Draws it; Markdown gets `**` and `*`, the page gets `<strong>`, `<em>`, `<mark>` |
| Hidden-quotes menu preview | `Counter.tsx` (50 characters, also the `aria-label`) | resolved | Plain; too short to matter |

**Show the pipeline's words, so marks apply only to an unedited quote.** These ignore researcher edits today, a separate inconsistency (`design-quote-anchor.md` §15 already notes Signals). The `verify` hash handles it without special code: marks made on an unedited quote match the raw text and show; marks on an edited quote do not match and stay hidden. Fixing these to read the resolved wording is its own small piece of work and would make emphasis show there too.

| Surface | Where |
|---|---|
| Dashboard featured quotes | `routes/dashboard.py` sends `text=q.text`; `Dashboard.tsx` |
| Signals evidence and tooltip | `routes/signals.py`, `signal_snapshots.py`; `SignalsPage.tsx` |
| AutoCode proposals | `routes/autocode.py` `quote_text`; `ProposalZoneList.tsx` |
| Codebook builder candidates | `routes/codebook_builder.py` |

**Files and boards** (phase 3, per sink):

| Sink | Where | Carries formatting today? | With emphasis |
|---|---|---|---|
| FigJam | `figjam-plugin/src/plan.ts`, `draw.ts`; board JSON from `routes/figjam.py` | Yes: `bold` and `italic` ranges, applied with `setRangeFontName` | Bold and italic map straight onto the existing ranges; highlight needs a range fill or falls back to bold |
| Miro stickies (and Screens → Miro) | `miro_export.py` `_sticky_content`, `board_layout.py`, `screens_export.py` | The sticky is HTML; the words are escaped and the code adds `<strong>`, `<i>`, `<a>` | `<strong>` and `<em>` around the marked words; Miro's content allows no highlight, so it becomes bold. `fit_miro_sticky` measures the words and the split-by-pause logic (`load_pauses`) must keep marks on the right part |
| XLSX | `routes/quotes_export.py` | Plain cell | openpyxl rich-text runs (`CellRichText`) for bold and italic; a cell cannot highlight part of its text, so highlight becomes bold |
| CSV, Copy Quotes (TSV), Copy as CSV | `quotes_export.py`; `utils/exportActions.ts`; `AppLayout.tsx` | Plain | Stay plain. No markup in a cell |
| Clip subtitles (VTT, ASS, SRT) | `clip_subtitles.py` | Markup neutralised on purpose | Stay plain |
| Clip filenames | `clip_manifest.py` `extract_gist` | raw | Stay plain |

**Read as plain text and must stay plain** (the reason for the overlay): search and suggestions (`filter.ts`, `searchSuggest.ts`, `highlight.tsx`, the Mac search field), the chat lens and its support check (`grounding.py`, `chat_lens.py`), MCP `search_quotes` and `get_signals` (`mcp_server.py`), AutoCode, codebook builder and signal elaboration prompts, Screens OCR matching (`routes/screens.py`), Discussion's text match (`routes/discussion.py`), the subtitle correction diff (`clips_export.py`), featured-quote scoring (`export_core.py`), and the paragraph overlay's own `verify` (`quote_breaks.py`). With markup in the text, every one of these would need a strip step.

**Out of scope:** the sealed static render (`stages/s12_render/`) and its frozen JS, and the pipeline's Markdown report (`utils/markdown.py`), which only ever has the pipeline's words. The transcript's `bn-cited` mark reads `verbatim_excerpt`, not the quote (decision D7).

## 5. The interaction

Drawn from the Notebook so the same keys do the same thing in both places (one family), and from the quote card so nothing about editing changes for a researcher who never formats.

1. **In edit mode** (click the quote, as today): select words, then ⌘B, ⌘I or ⇧⌘H toggles that kind over the selection, snapped to whole words. Toggling follows Pages and Notes: if every selected word already has the kind, it is removed, else it is added to all. The format bar from the Notebook appears over the selection (pointer only, the Notebook's accessibility decision). Format ▸ Bold / Italic / Highlight light up on the Mac while a quote card is being edited, as they do on the Notebook lens. The `beforeinput` refusal of `formatBold` / `formatItalic` becomes a handled command that edits the model, never the browser's own `execCommand` markup.
2. **At rest, a click edits and a drag selects.** Today any click on an idle quote's text enters edit mode (`QuoteCard.tsx` `handleQuoteTextClick`; a modifier-click does not), and a drag-select ends in a click, so it enters edit mode too and the selection is lost. For anything to be offered at rest, a drag must leave the card idle with its selection, and a plain click keep entering edit mode. That is a change to the card's most-used gesture, so it needs the mockup and a test in both engines.
3. **At rest, highlight only, as a reading gesture** (proposal, decision D5): select words in a quote that is not being edited and press ⇧⌘H, or use the format bar, to highlight without entering edit mode. This is the highlighter-pen pass a researcher makes while reading; requiring click-into-edit first makes it a two-step chore. Bold and italic stay in edit mode.
4. **One commit, one undo.** Formatting is part of the edit gesture: Return commits words, paragraphs and marks; Escape cancels all three; the card's undo after saving restores the previous set. The writes follow the paragraphs' order (words first, then the overlays), each rolled back on its own if it fails (§12a's sequencing).
5. **No new idle affordance.** The idle card shows the emphasis itself and nothing else, which keeps §1 of the quote-editing doc ("nothing interactive is visible until the user clicks").

### Colour (owner, 7 Dec 2026: a mockup detail)

Yellow stays with what it means now, the edit-mode fill and search hits, made more of a pastel primrose if anything. The researcher's highlight gets its own colour, a pink, so it never reads as a search hit and still shows on the edit fill. One highlight colour, not a palette. The mockup settles the exact tokens per palette (default, Catppuccin, Edo), dark mode, forced colours (`Mark` / `MarkText`), and that a search hit inside a highlight stays visible.

### Meaning: whose emphasis is it?

A quote is a participant's words. Bold or a highlight added by the researcher is the researcher's pointer, not the participant's stress, and research writing marks that difference ("emphasis added"). Italic has a second, legitimate meaning in a transcript: the speaker stressed a word. The plan does not settle this; decision D1 does. Its answer decides whether exports say "emphasis added" and whether italic belongs in the set at all.

## 6. Phasing

Each phase is complete without the next, the house pattern from `design-quote-anchor.md` §15.

| Phase | What | Proves |
|---|---|---|
| **0. Mockup** | A bn-accurate mockup of the card at rest, in edit with a selection and the format bar, a highlight under a search hit, a highlight in edit mode's fill, the Signals bullet, dark mode; the at-rest highlighter gesture if D5 is yes. Owner review | the colour treatment and the gesture, before any code (R114 gate) |
| **1. Overlay and the card** | `quote_marks` (migration), `PATCH`, `researcher_marks` on the quotes GET, the edit model carrying marks (`quoteEditSurface.ts`, `useCropEdit.ts`), keys, format bar, Format menu on the Mac, undo, trim and edit re-indexing | that the editor can carry a third layer without the regressions the paragraphs work found (a review log past 40 findings) |
| **2. One drawing primitive** | Build the `QuoteText` primitive §8 of the anchor note proposed and never built: resolved wording + breaks + marks + search ranges in, runs out. Migrate the card, Signals evidence and the Uncategorised floor onto it | that every lens draws the same quote the same way; it also finishes the paragraphs' own unfinished phase 3 |
| **3. Exports and files** | Per sink, as §4 says: FigJam first (ranges already exist), then Miro, XLSX rich text, the Notebook's evidence and outputs. CSV, clipboard, subtitles stay plain on purpose. Optionally move Dashboard, Signals and AutoCode proposals to the resolved wording | the same quote reads the same everywhere it can |
| **4. Optional: emphasis as data** | A "Highlighted" filter beside Starred; the highlighted words given to Ask and MCP as a field, so "what did I highlight about checkout?" works | only if researchers use highlight as a pointer at scale |

**Cost, compared with paragraphs:** the paragraphs feature took six days (21 to 26 Nov 2026) and seven commits, its review log ran past 40 findings, and it still has its own phases 3 and 4 unbuilt. Emphasis reuses its server shape almost line for line (`quote_breaks.py` is 93 lines), so the server is small. The cost is in the editor (`quoteEditSurface.ts`, 633 lines; `useCropEdit.ts`, 491) and in the drawing primitive. Building phase 2 for both overlays at once is cheaper than doing paragraphs' phase 3 and emphasis's separately.

## 7. Decisions for the owner

- **D1. Vocabulary.** All three (bold, italic, highlight), matching the Notebook's marks and keys, or highlight alone (the researcher's pointer) with italic kept for the speaker's stress, or another set. Recommendation: match the Notebook, because the same ⌘B, ⌘I and ⇧⌘H doing different things in two lenses is worse than a slightly larger set.
- **D2. "Emphasis added".** Do exports and the Notebook's outputs say so when a quote carries researcher emphasis? Recommendation: no automatic label in v1; researchers' own deliverables decide their conventions.
- **D3. Does emphasis pin the quote?** Star, edit and a human tag pin today; paragraphs do not. Recommendation: yes. Emphasis is interpretive work, pinning freezes the wording, and frozen wording keeps `verify` matching, so emphasis cannot be silently dropped by a re-analysis.
- **D4. Does Revert clear emphasis?** The paragraph precedent says yes. Recommendation: yes for v1, for consistency, with the card's undo as the way back; revisit with paragraphs' own "v1, to revisit" item.
- **D5. Highlight at rest** without entering edit mode. Recommendation: yes, mocked in phase 0.
- **D6. Signals evidence.** Signals shows the pipeline's words today, so emphasis would show there only on unedited quotes (§4). The model's pointer highlight sits on its bullet, not on the quote, so the two never overlap, but a card could carry both. Does a researcher's highlight show in Signals evidence at all? Recommendation: decide from the phase 0 mockup, against the card's colour budget.
- **D7. Transcript.** Invariant I8 says raw stays raw: the transcript never shows a quote's breaks or tidying. Recommendation: emphasis stays off the transcript too.
- **D8. Timing.** This is a new feature in the reliability phase ("beta means almost no new features"). Phase 0 is cheap and answers the colour question; phases 1 onward wait for the owner's go.
- **D9. Re-placing a mark after the wording changes.** When a re-analysis rewords a quote, re-place each mark whose exact text occurs once in the new wording, or hide every mark until the researcher redoes them? Recommendation: re-place, as the Signals span does; it is exact, not a guess. Moot if D3 pins the quote.
