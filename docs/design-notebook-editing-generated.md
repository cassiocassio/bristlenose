---
status: built 8 Dec 2026 on notebook-lens (§0, §6); a Fable review fixed (§6.4)
date: 2026-12-08
---

# The Notebook: editing what the researcher did not write

_Proposal of 8 Dec 2026, ruled and built the same day on the `notebook-lens` branch (§0, §6). §1–§5 are the proposal as written, kept for its reasoning; where they differ from §0 and §6, those win. Read with `docs/design-notebook.md` (the plan), `docs/design-quote-editing.md` (§12a, §13, §14) and the mockup `docs/mockups/notebook-editing-generated.html`._

**The owner's words (8 Dec 2026):** «editability of the non-user-created content … this is the moment where the human in the loop makes a readable usable product. They are not going to accept a researcher's notebook where the key findings from the helpful robot are not editable. We should re-use the revert mechanisms - that you can get back to the original - but all that signal stuff is just something you want to tweak. You also might want to completely remove an element, e.g. the surtitle three-word intro».

## 0. Owner rulings, 8 Dec 2026 (they override §3 where they differ)

1. **Signal cards first.**
2. **D1, scope: this notebook only.** «this is the version in the notebook that's being shared - they're not editing the OG artifcat they are making their version for the world, in their own words - for v1 writing that back into the mix is too much.» A signal card's words, as the researcher changes them, live on the notebook block's own row, beside its title, note and open clip, and save with the page. The Signals lens, Export Report and Ask keep the generated card. So `/edits` and `HeadingEdit` are **not** used (§2's "useful fact" is moot); the sibling is the block's title and note.
3. **D2: one Revert, top right**, takes the whole card back to the generated one. **Undo works per element**: each removal and each field's edit is one step.
4. **D3: removing is per block.** The × shows on mouseover of **one piece at a time** (a span, a div, a sub-component), never all at once. A click on it blows the piece away with **a version of Safari's Hide Distracting Items** animation.
5. **Editing: click into any field and it is editable**, with no form-field surround: «the more it's just yours to edit».
6. **The place moves inside the card**, joined to the short finding: «"Payment details: Bank details too early" woudl be find for a v1». The line above the card goes. A line break follows the colon: the place on its own line, the finding under it (owner, 8 Dec).
7. **Quotes: the simplest thing in v1.** The owner is undecided whether a quote in a notebook is «a special version again» (not changing the transcript nor the Quotes page). v1 leaves quote cards exactly as shipped: their edit, trim and Revert already work in the notebook, and remain the quote's everywhere (3 Dec ruling).
8. **D5, the lost trim ellipsis: not in v1** («drop the elipsis complexity - too much for v1»). The gap below stays known and unfixed.
9. **D7 yes:** after a codebook re-run the notebook keeps the researcher's words, and Revert shows the new generated card.

Still open: whether the place in the headline is editable (drawn fixed); D6 (quotes inside a signal card showing quote edits). The mockup is redrawn to these rulings, with one live frame.

**What was built** is in §6.

## 1. What exists (read from the branch, 8 Dec 2026)

### 1.1 Quote cards: already editable in the notebook, and globally

- The notebook draws a quote with the Quotes lens's own card: `EvidenceView` in `frontend/src/islands/notebook/NotebookLens.tsx` calls `renderCard` from one `useQuoteCards(useReportQuotes("Notebook"))` host (`frontend/src/islands/quoteCardHost.tsx`). Nothing there turns editing off.
- So **edit, trim, Shift-Return paragraphs and Revert already work on a quote in the notebook**: click the words (`useCropEdit.ts`, `quoteEditSurface.ts`), drag the brackets, Return to commit; the Revert arrow (`.action-btn.undo-btn`, "Revert to original") shows on hover once the quote is edited (`QuoteCard.tsx`).
- **An edit is global.** It is one `QuoteEdit` row per quote (`server/models.py`), written by `PATCH /edits` (`routes/data.py` `patch_edits`, key `q-…`); Revert is the same PATCH with `null`, which clears the edit rather than storing the pipeline's words, so it does not pin the quote (`design-quote-editing.md` §12a). The owner ruled this on 3 Dec: «Notebook quotes are ordinary quotes. Edit, trim and tags work on them and show in Quotes too. Edits are always restorable» (`design-notebook.md` §1, ruling 3).
- Revert is all-or-nothing: words, trim and the researcher's own paragraphs together (`design-quote-editing.md` §13).
- **What is fixed on a quote card:** the participant code and name (the people file's, renamed in Sessions), the timecode (the identity anchor: «Cropping does NOT change the quote's `start_timecode`», `design-quote-editing.md` §Timecode identity), the link to the transcript.
- **The tags row** is curated globally: a sentiment badge has a hover ×, and the revert-icon "Restore tags" button brings deleted badges back (`DeletedBadge`, `PATCH /deleted-badges`). Notebook outputs leave tags out already (`notebook_render.py`, the `evidence` block carries title, note, quote, code, name, timecode, clip).

### 1.2 Signal cards: nothing is editable

A signal block draws the Signals lens's own `SignalCard` (`frontend/src/islands/SignalsPage.tsx`) inside `SignalEvidence` (`NotebookLens.tsx`). Reading top to bottom:

| Piece | Class | Where it comes from | Generated? |
|---|---|---|---|
| Place line | `.bn-nb-signal-place` | the card's `location`: the section, theme or screen it is about. The notebook adds it because the lens heads its page with it | No: the study's structure |
| Chip: "Problem: Frustration 1.00" and its working | `.signal-card-hero`, `.signal-card-metrics` | the codebook's group and tag, and computed metrics | No: the codebook's words and arithmetic |
| **The surtitle** (2–4 words, e.g. "Stock clarity arrives late") | `.signal-card-location` inside `.signal-card-identity` | `signal_name`, written by the model (`llm/prompts/signal-elaboration.md`: «Signal name MUST be 2–4 words») | **Yes** |
| **The claim** (bold lead) | `.bn-lead-claim` | the lead of `elaboration` («claim \|\| evidence»), written by the model | **Yes** |
| **Evidence bullets** (each with a highlighted phrase that flashes its quote) | `.signal-evidence-assertions` | `evidence_assertions`, written by the model | **Yes** |
| Four quotes | `blockquote` in `.signal-card-quotes` | the participants' words, chosen by `selectQuotes` | No: the participants' (and the choice is the lens's) |
| Footer: "Show all N quotes", contribution cells | `.signal-card-footer` | computed | No |

- The generated text lives in `ElaborationCache` (`signal_name`, `elaboration`, `evidence_assertions`) and is read through `SignalSnapshot`, the whole Signals payload frozen after a codebook run (`server/models.py`). There is no store for a researcher's change to any of it.
- **The quotes inside a signal card ignore the researcher's quote edits**, live and stored (`design-signals-follow-hide.md`, open decision D2). So a quote trimmed in the notebook still reads untrimmed inside a signal card.
- Notebook outputs carry a signal card as "label · place", the surtitle (`finding`), and the claim (`narrative`, as the lens shows it), with the researcher's title and note; the quotes are left out (`notebook_render.py`).
- The signal-elaboration plan already names this as wanted: «Editable elaborations — let the researcher edit the generated signal name and elaboration (same inline-edit pattern as quote text)» (`design-signal-elaboration.md` §Backlog).

### 1.3 Other generated copy that can land in a notebook

None today. The insert menu offers Heading, People, Tag, Divider and Signals ›; Screens › is not built (`design-notebook.md` §9.2). Section and theme headings and descriptions never enter a notebook; they are edited in Quotes (§2 below).

## 2. The nearest siblings (is-this-bristlenosey)

**Kind:** an edit to researcher data on a generated object, with a way back to the generated original.

| Sibling | Mechanism | Governing doc |
|---|---|---|
| **Quote text** | Click the words; Return commits; `PATCH /edits {"q-…": text}`; the Revert arrow on hover clears it with `null`; one ⌘Z; global | `design-quote-editing.md` §12a, §13 |
| **Section and theme headings and descriptions** (also model-written) | Pencil opens `EditableText`; `PATCH /edits` with any non-`q-` key lands in `HeadingEdit` (`heading_key`, e.g. `theme-group-{id}:desc`); a committed edit is marked by a dashed underline (`.editable-text.edited`); no Revert button; global | `design-undo-catalog.md` group 6 |
| **A removed sentiment badge** (model-assigned) | Hover × on the badge; the revert-icon "Restore tags" brings them all back; global | `design-undo-catalog.md` (R10) |
| **A block's open clip** | A per-block presentation choice stored on the `NotebookBlock` row (`clip_open`), not on the quote | `design-notebook.md` §4.2 |

**The useful fact:** `patch_edits` already sends every key that does not start `q-` to `HeadingEdit`. A signal's surtitle, claim or bullet can be stored as a heading edit with no new table, no new route, and the shipped undo (`setEdit` → `recordGesture` in `QuotesContext.tsx`).

| Part of the proposal | Sibling | Verdict |
|---|---|---|
| Edit a signal's surtitle, claim, bullets | Quote text and headings | **follows** (`/edits`, `HeadingEdit`, `null` reverts, one ⌘Z) |
| Enter editing by clicking the words, Revert arrow on hover | Quote text | **follows** quote text; **departs** from headings (pencil, dashed underline, no Revert). Open call A |
| Global scope | Quote text, headings, badges | **follows** |
| Remove a piece of a card from this block, with a way back | Badge × and Restore (way back); `clip_open` (per block) | **follows** both, combined: the badge's affordance, the clip's scope |
| One Revert for words and removed pieces | Quote Revert (words, trim and paragraphs at once) | **follows** the all-or-nothing rule; **departs** in mixing a global and a per-block undo behind one button. Open call B |
| A signal key as the edit's key | Headings moved from label slugs to durable ids so a rename survives drift | **departs**: a signal has no durable id; its key is `source\|location\|group` everywhere (`design-notebook.md` §20, signal question 5). Accepted, not new |

**Verdict: mostly Bristlenosey.** Nothing is invented except the per-block hidden-parts list (one column beside `clip_open`) and its strings.

## 3. Decisions for the owner

Each with a recommendation. The mockup draws the recommended answers.

### D1. Scope of an edit: everywhere, or this notebook only?

_Ruled 8 Dec: this notebook only (§0). The recommendation below was not taken._

- **Recommended: everywhere**, as quotes already are (ruling 3, 3 Dec). A surtitle or claim edited in the notebook reads the same in the Signals lens, Export Report and the notebook's outputs. One signal, not a copy; no second store; Revert restores the model's text everywhere.
- The alternative, a per-block override, would make the notebook's card and the lens's card disagree about the same finding, and add a store, a route and an undo path that exist nowhere else.
- **What follows from it:** the Signals lens draws the edit too (it reads `/edits`); the server's `grounding.signal_cards` applies it, so `notebook_render.py`, the in-app agent and MCP see the researcher's words, not the model's (one grounding core). Open sub-call: should an agent see the model's original too? Recommended no.

### D2. What Revert restores

_Ruled 8 Dec: yes, one Revert, top right; undo per element (§0)._

- **Words:** Revert clears the edit (`null`), so the card shows the generated text again, as it stands now (after a codebook re-run, the new text).
- **Removed pieces (D3):** the same Revert brings them back. **One Revert per card, all-or-nothing**, as on a quote: «I cropped too aggressively, give me the original back» (`design-quote-editing.md` §13).
- Open call B: one button reverts a global thing (words) and a per-block thing (pieces). The alternative is the badge row's pattern, a second revert-icon button "Restore" for pieces only. Recommended: one Revert; a researcher thinks "the card as it came", not "the scope of my change".

### D3. Removing a piece: per block, hidden, never deleted

_Ruled 8 Dec: yes, per block; one × at a time on mouseover; a Safari-style dissolve (§0)._

- **Recommended: per block.** Hiding the surtitle is a choice about this notebook's page (as an open clip is), not about the finding. The Signals lens keeps every piece, so the working surface is never stripped. Stored as a list on the `NotebookBlock` row beside `clip_open` (e.g. `hidden_parts: ["place", "chip", "assertions", "q-p1-170"]`); nothing is deleted.
- **The affordance is the badge's:** a hover × on each removable piece (`.badge-delete`'s glyph and size), shown only with the block under the pointer or focus in it, never in an output.
- **Removable on a signal card:** the place line, the chip (with its working), the surtitle, the claim, the evidence bullets (as one), each quote, the footer (as one). **Not** the last piece showing: a card with nothing in it is removed as a block (Delete, `n`).
- **On a quote card: nothing new.** Its generated part, the tags row, is already curated by the badge × globally and left out of every output.
- A removed piece is left out of every output too: a notebook with the surtitle removed exports with no surtitle line.

### D4. What stays fixed, and why

| Fixed | Why |
|---|---|
| A quote's participant code and timecode | Evidential: they say who and when, and the timecode is the quote's identity. Removing them would make a quote unattributable to the reader |
| A quote's words **inside a signal card** | They are the participant's, and they are a quote: edit them as a quote, in a quote card. (Then D6.) |
| The chip's codebook words and score | The codebook's terms and arithmetic, not the model's prose; «A codebook name was never the model's to override» (`theme/molecules/editable-text.css`). Removable, not editable |
| The place line | It names where in the study; rename the section or theme in Quotes. Removable, not editable |
| The contribution cells | Computed. Removable with the footer |

### D5. Exports must read honestly as edited

_Ruled 8 Dec: the ellipsis fix is not in v1 (§0). The finding stands as a known gap._

- **Quote words:** an edit is not marked anywhere today, in the app or in an export; the researcher's square brackets are the convention for an insertion. Recommended: keep it so (research convention, not a new mark).
- **A trim:** the design says the ellipsis is «a persistent "this was trimmed" indicator» (`design-quote-editing.md` §14). **The code does not persist it.** `hasLeftCrop` and `hasRightCrop` are React state in `useCropEdit.ts`, set on commit and never derived from the stored text, and the stored edit is the trimmed words with no ellipsis («the trimmed text (no ellipsis)», `useCropEdit.ts`). Read from the code, not yet seen in the running app: after a reload, in another window, in Export Report and in every notebook output, a trimmed quote reads as if it were whole. **For a stakeholder deliverable this is the dishonest case.** Recommended fix, as a separate change before this one: derive the ellipsis on read by comparing the edit with the pipeline's words (it is cut from the start, the end or both when the edit is a contiguous run of the original's words), so the card, the Quotes lens, Export Report and the notebook's Markdown, Word and page all show `…` where words were cut. This is `design-quote-editing.md`'s "Option 2" without a schema change.
- **Signal text:** once edited it is the researcher's words, as a renamed theme is; no mark in an output (the heading sibling marks an edit only in the app, with its dashed underline).

### D6. A quote edited elsewhere, shown inside a signal card

The quotes in a signal card ignore quote edits (`design-signals-follow-hide.md` D2, open). In a notebook that means a quote trimmed for stakeholders shows trimmed in its own card and whole in the signal card two paragraphs down. **Recommended: settle D2 as yes**, the edit drawn as an overlay on read (the follow-hide doc's own wording), in the lens and the notebook alike. Its own change.

### D7. Re-analyse and codebook re-runs

_Ruled 8 Dec: yes (§0)._

- **Re-analyse:** discards the notebook and every edit with it (the 23 Oct and 3 Dec rulings). No change.
- **A codebook re-run** writes a new snapshot under the same keys, so the model's text can change under an edit. Recommended: **the edit stays** (as a heading rename survives a re-run), and Revert shows the new generated text. This is the "live or frozen" question already open (`design-notebook.md` §20, signal question 1); this proposal answers it for the words only.
- An edited evidence bullet loses its highlighted phrase: the card already draws a bullet whose fragment no longer matches its text as plain text (`hasValidFragment` in `SignalsPage.tsx`). Its quote is still on the card.

## 4. Strings

New keys, all in `notebook` except the Signals lens's own (21 locales each):

| Key | English | Where |
|---|---|---|
| `notebook.removePart` | Remove from This Card | The × on each removable piece (label and tooltip) |
| `signals.editFinding` / `signals.editClaim` | Edit Finding Name / Edit Claim | VoiceOver names of the editable words (no visible text) |

Reused: `quotes.revertToOriginal` ("Revert to original") for the card's Revert. **Undo names:** `editAction` in `QuotesContext.tsx` names a `/edits` gesture by its key (`editDescription`, `renameTheme`, `renameSection`, else `editQuote`); a signal key would fall through to "Edit Quote", which is wrong. It needs one new name, `editFinding` ("Edit Finding"), and one for a removed piece, `removeFromCard`, in the notebook's own undo names (`undoNames.ts`).

## 5. Not in this proposal

- Rewriting a whole signal card with the model ("make it shorter"): Ask's territory, not this.
- Per-notebook copies of a finding (D1's alternative).
- Hiding pieces on the Signals lens itself.

## 6. As built, 8 Dec 2026

### 6.1 A kit, not a signal feature

The owner asked for the behaviour to be abstracted so the next generated card (a discussion item: every answer to one question) and cards not yet designed reuse it «trivially». So nothing below knows what a signal is except the signal card's own ids.

| Layer | Where | What it is |
|---|---|---|
| Storage | `notebook_blocks.card` (migration 031), `notebook.normalise_card` | `{"text": {piece id: words}, "hidden": [piece ids]}`, canonical JSON, NULL for "as generated". Ids are any short `[A-Za-z0-9:_.-]` string the card kind chooses; words are plain text within the title/note limit; blank words are no edit. A quote block keeps none (v1: a quote is edited as a quote, everywhere). |
| Version logic | `frontend/src/islands/notebook/cardVersion.ts` | `withText`, `withHidden`, `textOf`, `isHidden`, `tidy`, `sameVersion`. Words equal to the generated ones (spacing aside) or empty are no edit. |
| Behaviour | `frontend/src/islands/notebook/CardPieces.tsx` | `<CardPieces version onChange readOnly>` round a card; `<Piece id>` round each removable piece; `<PieceText id generated>` round each run of editable words (with the rich generated drawing as children). One Revert in the top right once anything differs. Each removal, edit and Revert is one `UndoStore` step, which the notebook's one undo timeline already reads. |
| The going | `frontend/src/utils/dissolve.ts` | Dust in the piece's own ink drifting off, swept left to right, while the piece fades and blurs; then the card closes over the gap. Any element can go this way. Reduced motion: a short fade and the close, no dust. |
| The look | `bristlenose/theme/molecules/editable-piece.css` | `.bn-pieces`, `.bn-piece`, `.bn-piece-remove` (the badge's ×), `.bn-piece-text`, `.bn-piece-going` / `-closing` / `-arriving`, `.bn-piece-revert`. Its timing is the molecule's own tokens on `.bn-pieces`, which `dissolve.ts` reads, so CSS and script have one source. |
| Outputs | `notebook_render._signal_block`, `_card_words_out` | Each card kind maps its ids to what an output carries; the name check reads the researcher's words that go out. |

**Adding the next kind** (a discussion item): give its component an optional `pieces` prop as `SignalCard` has (`SignalCardPieces` in `SignalsPage.tsx`: `piece(id, node)`, `text(id, generated, rich)`), wrap its view in `<CardPieces>` where the notebook draws it, and teach the renderer which ids reach an output. No storage, route, CSS or undo work.

### 6.2 The signal card's ids

`chip` (classification and score, with its working), `headline` (the place, a colon, a line break, the finding: owner, 8 Dec), `finding` (words), `claim` (words), `rest` (words: the elaboration's second half, on a card with no evidence assertions, as the lens shows it), `b:<assertion id>` (a bullet: removable, its words editable, the participant's badge fixed), `q:<quote id>` (a quote: removable only; its words are the participant's), `footer`. Outputs carry `chip` (label), `headline` (place and finding), `claim` and `rest`.

### 6.3 Behaviour

- **One × at a time:** the piece under the pointer is outlined (innermost only) and shows the badge's ×; pointing at the × tints the piece red. The last piece left has no ×: the block itself is removed with Delete or `n`.
- **Words:** a click places the caret where it was clicked, in the words as they stand, with no field drawn. Return keeps (and keeps the focus there), Escape puts the words back, leaving keeps. Paste is plain text on one line. Return confirming an input method's word is the input method's.
- **Undo:** one step per act, on the notebook's timeline; labels are the notebook's own strings (`notebook:undo.undo.removePiece` / `editPiece` / `revertCard`), so first paint pays nothing.
- **Windows:** the block's version travels in the editing window's snapshot to the windows following it (§4.5.1 of the notebook plan), and saves with the page.
- **Touch screens:** with no hover, the × and Revert stay shown while the card can be changed.

### 6.4 Review on Fable, 8 Dec 2026; all fixed and pinned

1. Rich words drew twice, or typed words were left behind, after an edit that was not kept: the editing and resting elements are now different elements (React keys).
2. A removal applied the version it computed at the click, ~0.5 s later, erasing anything kept meanwhile (a second removal, an edit): it is now computed from the current version as it lands.
3. Two quick removals could empty a card: pieces on their way out count as gone.
4. **The name check did not read edited card words**, so a name typed into a finding went out unchecked in an anonymised output: it now reads every word of the researcher's that an output carries (`place: "card"`, with the piece).
5. Return confirming a Japanese, Chinese or Korean word committed the edit in WebKit (keyCode 229, as `QuoteCard.tsx` already handles).
6. A removal still landed after the card went away or read-only: it now lands only on a card that can still be changed.
7. The exported page drew an empty quote, and Markdown blank lines, for a card with every output piece removed.
8. Accessibility: each × is described by its piece; focus stays on the words after Return and moves to the card after a removal; Space starts an edit as Return does.
9. Undo steps reach the block through the lens's block-keyed setter, so they survive the card being drawn again.
10. A card sent on a quote block broke the save's replay check.

Also from the review: blank words are stored as no edit; the timing became tokens; a no-hover fallback; the reduced-motion set; comment drift.

### 6.5 Open for the owner (from the review)

1. **What the last-piece rule protects.** It keeps a piece on screen, but only the chip, headline, claim and rest reach an output: a card kept to a quote alone exports as its title and note only. Is that the researcher's choice, or should the rule be "at least one piece that goes out"?
2. **Words whose piece no longer exists.** After a codebook re-run, a card may lose its `rest`; words the researcher put there still go out, but cannot be seen or edited on the card. Keep them (ruling 9's spirit), or drop them when the piece is gone?
3. **Emptying a field** gives back the generated words (as a quote edit does). Or should it remove the piece?
4. **Tab stops.** Each piece adds a × and each run of words a stop: a card with four bullets and four quotes has about twenty. One stop per card with arrows between pieces would be closer to the notebook's block selection, and more to build.

