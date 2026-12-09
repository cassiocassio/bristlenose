---
status: building (on the notebook-lens branch; see §20)
date: 2026-12-03
revised: 2026-12-03 (two adversarial reviews, then a ten-reviewer pass); build notes to 2026-12-04; later pieces recorded in their own sections and docs (status at a glance)
last-trued: 2026-12-08
trued-against: HEAD@notebook-lens on 2026-12-08
---

# The Notebook: engineering plan

## Changelog

- _2026-12-08_ — status at a glance trued: the pen and live windows (§4.5.1), the block menu and picking with gaps, the row's pulse, and editing generated content added as built; the Playwright test struck from owed (two specs now); the hand checks and the merge conditions listed; §15's status updated. Anchors: commits "notebook: the pen moves to the window you work in; no banner, no Edit Here", "notebook: the Notebook row gulps when something is added to it", "notebook: removable pieces, words edited in place, one Revert, as a reusable kit".
- _2026-12-06_ — trued up against the branch: status at a glance added; spec sections marked where the build differs or nothing was built; "Include the open clips" text marked superseded by decision 2; §15, §16 and §17 given statuses; §20's early "not built" lines pointed at the entries that built them. Anchors: commits "notebook: open clips travel with every export; names asked once, first", "notebook: signal cards as evidence, from the insert menu's Signals ›", "notebook: ⌘Z undoes the newest act, the page's own or a card's (§13)".
- _2026-12-03_ — plan written, then reviewed twice.

_Plan of 3 Dec 2026, being built on the `notebook-lens` branch since that day (not merged; both notebook flags are on there). **§20's build notes say what exists, what was reviewed, and what is still owed**; the plan's sections below are the spec it is built against. This is the plan to build the Notebook lens the owner designed on 3 Dec 2026 in the playable mockup `docs/mockups/notebook-lens.html` (generator beside it; its commentary lists every ruling). Read with:_
- _`docs/design-agent-reference-format.md`: the notebook's blocks hold references in that format (§10 there);_
- _`docs/design-notebook-slack.md`: posting a notebook to Slack;_
- _`docs/research/notebook-video-slack-teams-2026-12.md`: clips into Slack and Teams._

**Status at a glance (trued 8 Dec 2026 against the branch; §20 is the record to 4 Dec, and each later piece's record is named below):**
- **Built:** storage, write paths, pinning, purge and the resolver (P2); the lens, editor, evidence guard, saver and read-only states (P3, less the items below); Add to Notebook from quote cards and `n`, and the Quotes and Format menus (P4, less drop and the Signals button); the outputs engine, Export Notebook… and Save Notebook As, clips that travel, the share zip (P5, less the Publish sheets); video in place (P6); Re-analyse's count (P7); on the Mac, the rail row, the menus, Edit ▸ Undo on one timeline, and the save on quit, close and study switch; block selection and moves; the format bar; the insert menu with people, tags and Signals ›; signal cards.
- **Built 7–8 Dec:**
  - **The window you type in is the editor** (§4.5.1): every window of a notebook follows the editing one live; the pen moves to the window you click or type in, and back, with no banner and no Edit Here; a window that leaves frees it. Reviewed three times on Fable; proven in two windows in both engines (`e2e/tests/notebook-two-windows.spec.ts`) and, on the Mac, by `CrossWindowChannelTests`.
  - **The block menu, picking with gaps, and the grip beside text** (`docs/design-notebook-margin-states.md` §5 and §9): a right-click on picked blocks draws the page's own menu (Move, Cut, Copy, Paste, Delete), the Mac app draws it natively; ⌘-click (Ctrl-click off the Mac) picks blocks apart, and Move gathers them. Proven in both engines (`e2e/tests/notebook-block-menu.spec.ts`).
  - **The Notebook row acknowledges an add** (the "gulp", `docs/design-motion.md` §4.2.1): the Notebook tab and the Mac's rail row grow a little and settle when a quote is added to the notebook from where the researcher is working.
  - **Editing what the researcher did not write** (`docs/design-notebook-editing-generated.md`): pieces of a signal card can be removed and its words edited in place, with one Revert; a block keeps its own version of its card, and the outputs carry it.
- **Drawn, awaiting the owner's yes:** Add Link… (`docs/mockups/notebook-add-link.html`); Add to Notebook on Signals cards (`docs/mockups/notebook-signal-add.html`). **The drag the owner chose in the grip lab is built (8 Dec):** Sortable, a lifted card at 0.86, the page closing up behind it and making room ahead, a glide into place; several as a stack; a heading carries its section unless picked first (`docs/design-notebook-margin-states.md` §4, `carryLook.ts`). **The margin's + and grip are built as the owner set them in the lab (8 Dec):** grip A, 24 px wide and as deep as its block, the + round on the seam below (`docs/design-notebook-margin-states.md`, "Since then"); the lab (`docs/mockups/notebook-grip-lab.html`) stays for tuning, its "As built" preset equal to the product.
- **Not built:** the floating outline and fading chrome (§8); a drag source on quote cards and the drop on the sidebar row (§13); pasting a reference from another study (§9.5); the `t` key; Unhide and Remove on hidden and gone blocks (§6.2); a newer schema opening read-only (§5.4); Screens › and screen cards; the Publish sheets; Slack (P8).
- **Built 8 Dec, the word count:** "1,240 words · 5 min read", and while something is selected "120 of 1,240 words" (owner, 8 Dec). **In the Mac app it is the window's subtitle, not the page's** (owner, 8 Dec: "belong in the mac app title bar subtitle and not in the body of the notebook"), sent as the other lenses' counts are (`lens-subtitle`; the route-to-tab names and the lenses that send a count are held to `tests/fixtures/lens-subtitle-contract.json` from both languages); in a browser, which has no title bar, it stays under the title. What counts is what Export Notebook writes as Markdown, the owner's "good enough for v1": the writing with its chips, and each card's words as its block puts them out (a quote's block title, words, who said it and note; a signal card's pieces less those removed), not timecodes or clip paths. Words by `Intl.Segmenter`, so Japanese and Chinese count by word; 238 words a minute (Brysbaert 2019), never under a minute; nothing on an empty page. Drawn from an attribute on the title, so it is never written, saved, copied or exported (`wordCount.ts`; `notebook_render.py` `_md_blocks` points back to it). Strings `notebook.words.*`, 21 locales.
- **Owed:** the drag probe on macOS 15 (`experiments/notebook-drag-probe/`; macOS 27 was answered by the spike below); SECURITY.md's notebook account; a two-connection locking test; the glossary rows (§14); a lazy-chunk size cap (§5.1). By hand, on the Mac: the block menu's Cut, Copy and Paste through the pasteboard, Safari's clipboard prompt, and the row's pulse watched in the app.
- **Before merging to `main`:** both notebook flags off (`notebook` in `frontend/src/utils/featureFlags.ts`, `notebookLensDefault` in `BristlenoseFlags.swift`). The first-paint budget was raised to 229 kB on this branch (`scripts/check-bundle-budget.py`, owner, 8 Dec).
- **Margin controls, from the lab:** their data structures and state machines are in `docs/design-notebook-margin-states.md`. Owner rulings in the lab, 6 Dec: the Sortable drag (a lifted card, the page makes room) is the default; a heading carries its section; a selection of blocks may have holes, and it drops gathered in page order; a long or scattered selection drags as a stack of first lines with a count; the room a gap opens keeps the next block's first lines in view. A spike (`experiments/native-drag-spike/`, on `main`) found a page drag can leave the Mac app's web view and drop on native sidebar rows, with its drag picture following. The lab's look is not ported yet.
- **Under revision:** the page's geometry and voices (§1 ruling 9, §8), by the owner's ruling of 6 Dec (frame B of `docs/mockups/notebook-page-geometry.html`). Its CSS sits uncommitted on the branch (`notebook.css`, `notebookPage.css`) and its mockup uncommitted in the main checkout, from a session outside this one.

_**Notation.** A cell that cites a file leans on shipped behaviour, read from `main` on 3 Dec 2026. Everything else is a proposal, as written on 3 Dec; §2 is `main` on that day, not the branch, and the branch's state is in §20 and the status above. "Owner" marks a ruling the owner made in the mockup session; "open" marks a question still theirs._

_**Owner, 3 Dec 2026: the notebook does not survive Re-analyse.** The ruling of 23 Oct 2026 stands: Re-analyse means "throw it all away and start again", and carrying curation across it was rejected because "a fresh start must be fresh". The notebook is curation like stars and tags. The carry this plan recommended is removed, with the snapshot that existed only to draw carried quotes. The Re-analyse confirmation names the notebook among what will be discarded; no Save Notebook As… button there (owner)._

_**Reviewed twice the same day.** First, two adversarial reviews (correctness; security and privacy). Then ten reviewers in parallel, each checking against the code: correctness, silent failures, security, UX, accessibility, Mac, performance, testing, i18n, and a reader given no project context. §19 lists what each pass changed. The raw findings are kept in the maintainer's private review log._

## 1. What it is

One editable page per project, a lens beside Quotes, Signals and the rest. The researcher writes their synthesis in it, and evidence sits between the paragraphs as **live references**: quote cards and signal cards (and, in the app only, screens), each drawn by the shipped component on the live data. A correction made in Quotes shows in the notebook, and one made in the notebook shows in Quotes, because there is one quote, not a copy. It exports to a self-contained HTML folder, Markdown and Word. It hands off to Slack, Teams, email and documents (copy the text, drag the clips). Later it posts to Slack directly.

**Owner rulings this plan builds on** (3 Dec 2026, from the mockup session):
1. **Name and place.** Called "Notebook" (Jupyter is the model). One per project, as a lens. Glyph: SF Symbol `text.book.closed`, web twin Lucide `book-text`.
2. **Identical rendering.** Each object renders through its shipped component with identical CSS, plus an optional researcher title and note. One implementation, not two.
3. **Notebook quotes are ordinary quotes.** Edit, trim and tags work on them and show in Quotes too. Edits are always restorable.
4. **Adding a quote pins it.**
5. **A quote is in the notebook at most once.** Its card button is a toggle, like the star. Remove needs no confirmation; Undo restores it.
6. **Ways in:**
   - the card's button, the right-click menu, the `n` key;
   - drag _(not built: no quote card is a drag source yet, 6 Dec)_;
   - the block's + (adds below only).
7. **Editing borrows from Notion, Medium and Paper:**
   - the first line is always the title;
   - `# ` makes a heading;
   - `@` is people, and the menu's Tag row offers tags;
   - `/` opens the insert menu, provisional;
   - selection runs across blocks; Delete removes a selected block;
   - hover never shifts the page;
   - typing hides the chrome _(not built, 6 Dec)_.
8. **A floating outline** in the right margin, at three widths, with drag reordering and a pale × per row. _Not built (6 Dec)._
9. **Two voices, A + B for now (provisional).** _Under revision: the owner's ruling of 6 Dec retires the evidence indent and sets a new writing column (being built; see "Status at a glance")._
10. **Video travels.** Open a quote's clip in place, and only open clips travel in an export.
11. **Export rows on the Notebook lens:**
    - Export Notebook… (Self contained HTML);
    - Publish › Slack, Teams, Email, Google Docs or Word, Notion (a hand-off in v1);
    - Save Notebook As… › Markdown, Word.

    Export Report… is not on this popover.
12. **Build both the web and the Mac app.** Whether any channel gets it later is undecided; if so, it would be a gate, never a fork.

## 2. Shipped facts it leans on

| # | Fact | Where |
|---|---|---|
| N1 | One SQLite database per project, SQLAlchemy 2.0, `create_all` then Alembic.<ul><li>Every revision's `upgrade()` also runs on a fresh database.</li><li>A newer database refuses to open (`StudyIsNewerError`).</li><li>The connect hook sets WAL, `busy_timeout=5000`, `wal_autocheckpoint=1` and `foreign_keys=ON`. **No `secure_delete`, and no `BEGIN IMMEDIATE`.**</li></ul> | `server/db.py:204-216,234,280,304` |
| N2 | Every state table carries `project_id`. | `server/CLAUDE.md` |
| N3 | Quote identity:<ul><li>The report id and the row's unique key come from the same fields, and the importer never re-ranks an ordinal, so a matched quote keeps its row across a re-import.</li><li>`durable_id` and `frozen_form` are minted on first human touch (`_mint_pin`).</li><li>Pinning is computed per import from four arms, read before the stale-quote delete.</li><li>A removed session deletes its quotes, pinned or not.</li></ul> | `grounding.py:166`; `models.py:452-487`; `routes/data.py:249`; `importer.py:2660,2791-2846,2975+` |
| N4 | `frozen_form` is never displayed or exported. It is a re-identification key. | `models.py:462-472` |
| N5 | Quote edits:<ul><li>Revert is PATCH `/edits` with `null`.</li><li>Undo is client-side (`UndoStore.ts`).</li><li>On the Mac, Edit ▸ Undo is built only while the web layer is not editing (`EditUndoRoute`).</li></ul> | `UndoStore.ts`; `MenuCommands.swift:785-830` |
| N6 | Writes and polling:<ul><li>`queuedPatch` sends PATCH only.</li><li>No optimistic concurrency exists.</li><li>`/condition` polls every 3 s. A moving `data_version` refetches every lens, fetch errors are swallowed, and polling stops while the page is hidden.</li></ul> | `utils/api.ts:353-390`; `ConditionStore.ts:104` |
| N7 | Auth:<ul><li>Bearer token on `/api/*` and `/mcp`.</li><li>**`/media/*` is unauthenticated on purpose** (`<video>` cannot send a header). It serves recordings only through `_contained_path`, with no `Cross-Origin-Resource-Policy` header.</li><li>Loopback-host gate on every route.</li><li>serve moves to the next free port when the default is taken (`_find_open_port`).</li></ul> | `middleware.py:31-39,158`; `app.py:81-84,701-819`; `cli.py:2323` |
| N8 | Export:<ul><li>Every project GET is `EMBED` or `SERVER_ONLY` (`test_serve_export_coverage.py`).</li><li>`export_report`'s filters know only the shapes they were written for.</li><li>The export build inlines dynamic imports (`inlineDynamicImports: true`), so anything the export renders is in the file.</li></ul> | `routes/export.py:55-137,572-759`; `frontend/vite.export.config.ts:54` |
| N9 | Anonymise exists in four forms, **all of them structured name fields only**. No form touches free text. | `routes/export.py:145`; `exportActions.ts:65`; `clip_manifest.py:126`; `grounding.py:489` |
| N10 | Clips:<ul><li>One job per project. A second start is a 409, and a failed cut is skipped while the job still ends `completed`.</li><li>Adjacent clips merge.</li><li>The WebVTT and ASS writers escape their syntax.</li></ul> | `routes/clips_export.py:77,630,649,734`; `clip_subtitles.py:734` |
| N11 | A signal card is recomputed, not stored (key `source\|location\|group`). Computing signals is project-wide, and `latest_completed_snapshot` exists. | `signals/elaboration.py:84`; `routes/signals.py:409,775` |
| N12 | A screen key is a participant's URL path or tab title. Screen data is server-only, and the reference format allows a screen only as a digest. | `screen_text/screens.py`; reference format R9 |
| N13 | No rich text is stored and nothing sanitises HTML. `safe_url` allowlists schemes only. | `utils/safe_url.py` |
| N14 | Lenses:<ul><li>Route, `TAB_ROUTES`, `LENS_IDS`, and Swift `Tab` with its parity test; `LensItem` order sets ⌘1–7.</li><li>Two sidebars.</li><li>**No lens row has a count.**</li><li>**There is no Format menu** in `MenuCommands.swift`.</li></ul> | `router.tsx`; `Tab.swift`; `LensItem.swift:72`; `MenuCommands.swift` |
| N15 | Stores are module-level with `useSyncExternalStore`. Parked features use `featureFlags.ts` and `BristlenoseFlags.swift`. **Python has no parked-feature flag.** | `QuotesContext.tsx`; `docs/design-feature-flags.md` |
| N16 | Components:<ul><li>`QuoteCard` is a plain function with about 33 hooks and no `memo`.</li><li>`useQuoteCards(host, scope)` rebuilds `renderCard` on any change to the store or the selection.</li><li>`SignalCard` is exported; there is no screen card.</li><li>`TagInput`'s suggestion list is inline.</li></ul> | `QuoteCard.tsx:164`; `quoteCardHost.tsx:83,162`; `SignalsPage.tsx:481` |
| N17 | No rich-text editor is a dependency. The first-paint budget is 226 kB gzipped, and lazy chunks are not measured. | `package.json`; `check-bundle-budget.py:71` |
| N18 | Editing state:<ul><li>`isEditing()` is true in any contenteditable, which silences bare keys.</li><li>`editing-started` makes the Mac leave ⌘Z to WebKit.</li><li>`isEditing` empties the app's own context-menu groups.</li></ul> | `editing.ts:13`; `useKeyboardShortcuts.ts:486,944`; `WebView.swift:81`; `ReportContextMenu.swift:114` |
| N19 | The Mac web view's data store is **`nonPersistent()`** and dies with the project's windows. | `SharedConfigStore.swift:57-74`; `WebView.swift:209` |
| N20 | Re-analyse:<ul><li>The CLI stashes the old output **before** the run, and already carries the study id and the session start times (`starts_by_content`) at that moment.</li><li>`run_completed` is appended and the PID file removed when the run lifecycle exits.</li><li>serve imports on that event, under `import_overlay["importing"]`.</li><li>`settle()` runs after, in the CLI's `finally`, and discards the backup.</li></ul> | `cli.py:1820-1845,1879,1913-1931`; `run_lifecycle.py:554,1322,1368`; `app.py:1440-1456`; `output_backup.py:851` |
| N21 | `run_in_progress()` means a PID file naming a live process. That does not cover the stash before it or the import after. | `run_lifecycle.py:554` |
| N22 | `importer._CURATION_TABLES` is hand-written. A forked row holding none is deleted. | `importer.py:280-298` |
| N23 | The shipped copy "An analysis is running" / "Try again when it finishes." | `locales/en/common.json:826` |
| N24 | Drag:<ul><li>There is no quote-card drag source.</li><li>Lens rows reject drops.</li><li>A `public.url` once lit every drop target (`ProjectDragID`).</li></ul> | `ProjectSidebarOutline.swift:42`; `ProjectDragID.swift` |
| N25 | No inline player exists; a pop-out loads `/media/…`. | `TimecodeLink.tsx:17`; `PlayerContext.tsx:445` |
| N26 | Locales: 21 full locales plus `zh-Hant-HK` overrides. No RTL locale is enrolled. `I18n.plural` handles CLDR categories on the Mac. `vendor-terms.json` holds only `claude` and `chatgpt`. | `bristlenose/locales/`; `I18n.swift`; `docs/i18n-vendor-terms.md` |
| N27 | The `/mcp` credential cannot open `/api/*`. | `middleware.py`; `server/CLAUDE.md` MCP rules |

## 3. Shape

```
SPA (one implementation, Mac web view and browser)
  NotebookLens ─ TipTap editor (lazy chunk) ─ node views (memoised) ─▶ shipped components
     the document: prose + block ids only     one lens-level quote host, by context
     saver: one in flight, BEGIN IMMEDIATE server-side, lease held by one editor
  Quotes / Signals ─ Add to Notebook (button, n, menus, drag) ─▶ POST /notebook/blocks   [plan of 3 Dec; see §20]
serve (Python)
  notebooks (doc, revision, lineage, lease)   notebook_blocks (ref, title, note, clip…)
  _set_attached() — the one place that attaches, detaches and mints the pin
  grounding.resolve_refs — statuses, live labels, signals computed once
  notebook_render.py — one IR ─▶ HTML folder · Markdown · Word · clipboard · Slack
  anonymise.py — one name rule  (names.py, the name check, withdrawn 8 Dec 2026)
  importer — fifth arm · consent purge (secure_delete on every connection)
Mac — Tab.notebook · menus (File, Quotes, a new Format) · undo arm · close and quit flush · sheets
```

## 4. Storage

### 4.1 The rule: evidence lives in rows, the document holds block ids

**The document is the researcher's.** It holds:
- the title, headings, paragraphs and lists;
- mentions by code and tags by id;
- one `evidence` node per block, holding **only a `blockId`**.

**Everything about the evidence lives in its row:**
- the reference;
- the researcher's title and note;
- whether its clip is open.

**Why.** With the evidence in rows, withdrawing consent deletes rows, saving never re-validates old evidence, and evidence has one writer.

### 4.2 Tables (Alembic 030)

**`notebooks`**: one row per project for now.

| Column | Notes |
|---|---|
| `id`, `project_id` (unique) | N2 |
| `doc` | JSON. Prose and block ids only. Loaded with `deferred()` so a poll or the pin arm never reads it. |
| `schema_version` | §5.4 |
| `revision` | Bumped by every accepted write |
| `lineage` | A uuid minted with the notebook. An editor whose notebook has been discarded by a Re-analyse gets `notebook_replaced`, never writes its old document into the fresh study (§4.5, §4.7). |
| `lease_holder`, `lease_expires` | The single editor (§4.5) |
| `removed_notice` | Evidence removed with a session, not yet acknowledged |
| `updated_at` | |

**`notebook_blocks`**: one row per evidence block.

| Column | Notes |
|---|---|
| `id`, `notebook_id`, `project_id` | |
| `block_id` | A uuid, **minted by the server** |
| `kind` | `quote`, `signal`; `screen` in the app only (§5.2) |
| `ref` | The reference object, validated on creation, never rewritten by the client |
| `quote_id` | Foreign key `ON DELETE SET NULL` |
| `session_id` | Foreign key `ON DELETE CASCADE`. For quotes only: a signal spans sessions and has none. _Not built: migration 030 has no `session_id`; a quote's session is reached through its quote (§20)._ |
| `analysis_gen` | §6.3 |
| `title`, `note` | The researcher's |
| `clip_open` | |
| `attached`, `detached_at` | |
| unique | (`notebook_id`, `block_id`); partial (`notebook_id`, `quote_id`) where `attached` and `quote_id` is not null |

**Housekeeping:**
- Add both tables to `_CURATION_TABLES` (N22). _As built, only `notebook_blocks` is a curation table (§20)._
- Migration 030 backfills `projects.analysis_gen` for existing projects (§6.3).

### 4.3 Write paths

Every write path runs in **`BEGIN IMMEDIATE`** (N1). _As built, the lock is taken by an `INSERT … ON CONFLICT DO NOTHING` on the notebook row, not `BEGIN IMMEDIATE` (§20)._ Under WAL, a read inside a deferred transaction followed by a write fails at once with `SQLITE_BUSY_SNAPSHOT` when another connection commits in between, and `busy_timeout` doesn't help. The whole transaction is retried, never one statement.

1. **`POST /notebook/blocks` `{ref, place}`** is the only creator of evidence. `place` is `"end"` (from another lens) or `"detached"` (from inside the editor).
   - It validates membership (§5.3).
   - **For a quote with a detached row in this notebook, it re-attaches that row**, so the researcher's title and note come back.
   - **For a quote already attached**, it answers 409 `already_in_notebook` with that block's id. The editor moves the block; the card shows it as in.
2. **`POST /notebook/blocks/remove` `{quoteId | blockId}`** removes the node and detaches the row. It is the Quotes card's toggle-off and the outline's ×.
3. **`PUT /notebook` `{doc, blocks: {blockId: {title, note, clipOpen}}, base_revision, lineage, lease}`** is the editor's save. _As built, the field is `client`, not `lease`._
   - **A `blockId` with no row is dropped and listed in `dropped: [...]`.** The editor removes those nodes and says so. It is never a 422: that wedged the saver after an undo restored a node whose row an import had swept.
   - Rows are attached or detached to match the document. Detaches run before attaches, so a re-added quote never collides with its old block.
   - A partial-unique conflict keeps the attached sibling and lists the loser in `dropped`.
   - An existing row's reference is never re-checked.

**The 409s carry a `reason`**, named in the contract fixture (§5.2):
- `revision_conflict` (with the current document);
- `run_in_progress` (the reason the SPA already reads for a running analysis);
- `already_in_notebook`;
- `lease_held`;
- `notebook_replaced` (the lineage the editor holds no longer exists: a Re-analyse discarded it).

A saver that meets a reason it doesn't know never merges and never clears its dirty flag.

### 4.4 Attaching and pinning

`_set_attached(db, row, attached)` is called by every path and nowhere else.
- **Attaching a quote row** calls `_mint_pin(quote)`.
- **The fifth pin arm** counts rows that are `attached`, have a quote, and carry the current `analysis_gen`.
- **Detached rows** are swept by age (`detached_at` older than 30 days), never per import. Undo keeps working across an Analyse.
- **Mutation proofs:**
  - delete the fifth arm, and a notebook-only quote must fail to survive a re-import;
  - move the mint out of `_set_attached`, and a block attached by PUT, and one by POST `"end"`, must fail to carry a `durable_id`.

  Each pins its caller.

### 4.5 One editor at a time, saving, and runs

**A lease, not a merge.** ProseMirror merges nothing without OT or CRDT, and only evidence nodes have ids, so "merge by block" would silently let one window overwrite another's paragraphs.
- The first editor to open takes a lease, renewed with each save and each poll; it expires after 60 s without either. _As built, a timer renews it (`POST …/lease`), §20._
- A second window, or a browser on `serve`, opens the notebook **read-only**, with "Being edited in another window." and an **Edit Here** button that takes the lease.
- A taken-over editor goes read-only and keeps its unsaved text in the page until it is copied or discarded. Its next save is refused with `lease_held`.

_Ruled 8 Dec 2026: the banner and **Edit Here** go. The window you type in is the editor, and every other window shows the writing as it happens (§4.5.1, not built yet). The lease stays underneath, out of sight. As built the same day, a window that is only reading catches up as soon as another window of the project writes or it comes forward, not on the next 3-second check (§4.5.1, "Already built")._

#### 4.5.1 The window you type in is the editor (ruled 8 Dec 2026)

**Why.** "Being edited in another window." asks the researcher to manage a lock the app should manage. Worse, the window that is only reading showed older text as if it were current: it caught up only after the editor's 800 ms save and its own next 3-second check, and the check stops while the page is hidden. Notes keeps one note live in two windows, and that is the bar.

**What makes it simple.** One person has one keyboard, so only one window is ever typed in at a time. Nothing has to merge two people's writing. What is needed is a fast, invisible handover, and every window kept up to date.

**Reviewed before any code (8 Dec 2026).** The first draft sent each edit's ProseMirror steps with a running version. A design review against the code found eight blockers, all from one root: a window's document, and every block's title and note, change outside any step stream today (server sync, dropped blocks, evidence changes, React state for titles and notes), so "same version" did not mean "same document". The draft is replaced by the one below. Raw findings: the private review notes, round 5.

**The pen.**
- One window of the project holds the pen. It alone edits, saves (snapshots, 800 ms, at least every 5 s) and holds the server's lease. It alone applies the server's evidence changes (removals from the Quotes card, the consent purge, adds from other lenses), so they still have exactly one author.
- **The pen follows focus.** On the Mac, a window that becomes key and shows the notebook asks for it (the app already watches the key window: `KeyWindowWatcher`, `WebView.swift`); in a browser, on window `focus`. Focus coming back to the holder (after a menu or a sheet) does nothing. A window on another lens never asks.
- Until the pen arrives the window stays read-only, so a keystroke in it is dropped. Focus comes before typing by human time, and the handover is one save on this machine, so this is the guarantee stated plainly, not a promise that the first key is kept.
- The holder saves when its window loses focus, as well as on its timer.

**Every window is live, by snapshot.**
- The holder posts its saver's own snapshot (`{doc, blocks}`: the document and every block's title, note and clip state, exactly what it saves) at most once per frame after any change to either, whether it was typed, came from the server or was a dropped block.
- It posts on its own channel, `bn-notebook:<project>`, opened by the lazy notebook chunk. The write announcement on `bn-condition` stays for pages the notebook channel does not serve, and steps never touch the first-paint module.
- A window that is following applies the difference: the changed range of top-level blocks, replaced in one transaction marked as coming from outside (not undoable, not saved, let past the evidence guard), and the block fields set. Each snapshot is whole, so a missed one heals with the next: there are no versions to fall out of step.
- While a holder is live on the channel, a following window takes its document only from the channel. Its own server sync, the condition check and its save path are off.
- A block it has no row for (a signal card added in the holder) makes it fetch the rows again.
- Its scroll is kept by measuring the first visible block before and after and correcting `scrollTop` (WebKit has no scroll anchoring). Its caret and any block selection are mapped through the replace.
- A window opening loads from the server as now and, at the same time, says "hello" on the channel. The holder answers with its snapshot, applied the same way. A snapshot never replaces carried or unsent text (the existing guard).

**Every message carries** the notebook's lineage, the holder's client id and the pen's epoch, a number that only rises. A window ignores a message of another lineage or an older epoch. A holder that hears a higher epoch stops being the holder.

**The handover saves first.**
1. The researcher clicks or types in window B, which posts "pen?". Bringing B forward does not ask: it only gets the handover ready, as A saves when its window loses focus (owner, 8 Dec 2026).
2. The holder, A, posts "wait" at once, lets any input-method composition finish, and saves.
3. Once the save lands, A posts "pen" with the next epoch, the revision it saved and the lineage, stops taking input and follows. B's document now equals the server's: no unsaved text crosses windows.
4. B becomes the holder the moment "pen" arrives (a ref, not React state, so a third window's "pen?" is answered by B). It sets its saver's revision and its record of what it agreed with the server from A's message, takes the lease in the background, and posts "taken".
5. If A's save is refused (a run, a conflict, a held state), A posts "no" and keeps the pen; B keeps following. Nothing moves until A can save.
6. No "wait" within 300 ms means A has gone (closed or crashed). B takes the lease from the server. It keeps its live document, which may hold A's last unsaved snapshot, and saves it as its own.
7. A window that leaves the lens or closes saves and posts "free" with the revision. If its save cannot land yet (an import), the saver that outlives the editor answers "no" until it does, then posts "free".

**Held windows stay silent.** A window replaced by Re-analyse, or holding writing the server has moved past, or refused during a run, neither answers "hello" nor hands the pen over, and gives it up only when it can save. During a run nobody types, so the pen stays where it is.

**The states and events**, settled before code:

| | "pen?" from another | "pen" | "no" | 300 ms silence | focus | blur | `lease_held` on save |
|---|---|---|---|---|---|---|---|
| **Holder** | post "wait", save, then "pen" (→ Following) or "no" | — (only after asking) | — | — | nothing | save | off the channel's reach: the existing rule (read-only; held text under "Another window changed…") |
| **Saving to hand over** | "wait" again | — | — | — | nothing | — | post "no", stay Holder |
| **Following** | — | — | — | — | post "pen?" → Asking | — | — (does not save) |
| **Asking** | — | → Holder (sync), take lease, post "taken" | → Following | take the lease, keep live document, → Holder | — | → Following | — |
| **Held** (replaced, diverged, run) | "no" | — | — | — | nothing | — | — |

**Where the channel does not reach.** Pages in different browsers, or the Mac app and a browser tab on the same `serve`, do not share a channel. They follow through the server: the 3-second check catches them up. Typing in one takes the lease silently, and the existing rule guards the overlap: a window whose unsaved text the server has moved past keeps it read-only under "Another window changed this notebook…" with **Discard Mine** (§20, P3). Because a holder saves when its window loses focus, that needs typing in two apps before the first one's save lands: a fallback, not a screen anyone meets in use.

**What does not change.** Saving and its refusals, the read-only states during a run, newer versions and Re-analyse, and the flush on close and quit. The guard against two writers is the server's `base_revision` and each window's record of the prose it agreed with the server; the lease decides only who may try.

**What changes in the saver.** A quiet apply for a following window, a revision and baseline set from the handover message, and a save on blur.

**Undo.** Each window keeps its own history, as in Notes. A window that takes the pen over writing it did not make starts with that history emptied, so ⌘Z never undoes its own older act under someone else's newer one. _Owner to confirm._

**What goes.** "Being edited in another window.", **Edit Here** and their strings in all 21 locales (`check-locales.py --strict`), once the handover is built. The 60-second lease kept on a lens switch (§20, P3) gives way to "free".

**Already built (8 Dec 2026).** The write announcement: after any notebook write except the lease timer's renewal, the page posts on `bn-condition:<project>`, and the project's other pages check the condition at once (one more check if one was in flight). A window also checks when it gets focus, since a Mac window sitting behind another is not "hidden". In the Mac app, windows on one serve session share one data store, so the channel reaches them (`CrossWindowChannelTests`); a view on another store hears nothing. Pinned by `ConditionStore.test.ts` and `notebookApi.test.ts`.

**Built, phase 1 (8 Dec 2026): every window is live.** The window that edits posts its snapshot on `bn-notebook:<project>` (`liveChannel.ts`) 50 ms after any change to the document or a block's fields; a following window applies the changed run of blocks (`liveReplace`, which `takeServerDoc` now uses too, so a server change also keeps the reader's place), takes the fields, fetches rows it lacks, holds off its own server sync for 10 s after the last snapshot, and asks with "hello" when it opens. It never replaces unsent text of its own. Not yet: the pen moving on focus, so **Edit Here** and the banner still stand (phase 2), and epochs. Pinned by `liveChannel.test.ts` and `NotebookLive.test.tsx` (two lenses in one page, each its own window), each piece shown to fail without its code.

**Phase 1, after review (8 Dec 2026).** An editor now claims the lease as it opens (two windows opened within one renewal both took themselves for the editor; found by the two-window e2e). Then a code review, every finding fixed or deferred to phase 2 by name: a following window checks the server once the channel has been quiet for 10 s whether or not the revision moved, so a holder that went without saving its last words is not shown as saved (it reverts to what is saved; phase 2's pen saves it instead); a server read in flight never lands over a newer snapshot; a window that stops holding says "hello"; a notebook with no lineage yet follows, and a real lineage change makes the follower ask the server (Re-analyse); a reader's open clip stays open unless the editing window itself opened or closed it; a window paused by a run or refused stays silent; the reading place holds even when the change covers the block being read. Left for phase 2: clearing the undo history when a window takes the pen, epochs (three windows can flicker between two holders until a stale holder learns it lost), and posting only once someone has said hello (cost at the 512 kB bound). Place-keeping is not pinned by a test (jsdom lays nothing out).

**Built, phase 2 (8 Dec 2026): the pen.** The messages are those above ("pen?", "wait", "pen" with the last snapshot, the epoch and the saved revision, "no", "taken"), and every snapshot carries the epoch. A following window asks when its window gets focus and on a mouse press or key in the page; the editing window waits out a composition, saves, then hands over, or answers "no" if the save does not land. The taker applies the snapshot, sets its saver's revision and its agreed baselines from it, takes the lease in the background, and gets the keyboard. Silence for 300 ms after asking (or 8 s after a "wait") takes the lease from the server by Edit Here's old path, which keeps and checks unsent text; a window with unsent text of its own always goes that way. A holder that hears a newer epoch stands down. "Being edited in another window." and **Edit Here** are gone, with their two strings in all 21 locales; "Another window changed this notebook…" stays for writing the server has moved past. Pinned by `NotebookLive.test.tsx` (a click moves the pen and back with no banner, the save comes first, a window that cannot save keeps it, silence takes it from the server, a newer epoch stands a holder down; each shown to fail without its code) and the e2e `the pen moves to the page you click in, and back, with no banner` in Chromium and WebKit. Not yet: "free" when the editing window leaves the lens (a window that wants the pen after that asks, hears nothing, and takes it from the server, which needs the leaving window's last save to have landed), clearing the undo history when a window takes the pen, the Mac key-window test (the page's own `focus` event is relied on), posting only once someone has said hello.

**Phase 2, after review (8 Dec 2026).** The epoch is now kept per page (by the window's client id), not per editor, so a lens switch or reload no longer drops a window back to 0, and it is time-based (`nextEpoch`: above every epoch seen and above the clock), so a window that reloaded never comes in under one that stood down. A take from the server announces itself ("taken" with a new epoch). A pen whose snapshot this window cannot show (its own unsent text, a composition) is not edited from: the window takes the notebook by Edit Here's path, which checks its text against the server. The lease take after a handover is retried and, still refused, the window stands down; the renew timer's "no" is ignored while that take is out. The editing window saves on window blur, and a window still asking stops on blur; a pen that arrives when the window is no longer asking goes "back" to the giver, which also takes it back if no "taken" comes within 1.5 s. A window with unsent text asks on the channel first, so the editing window saves. A right-click no longer asks (it is for the menu), keys anywhere in the notebook ask, and the keyboard is not pulled out of a menu the same click opened. The fake server in the tests now refuses a stale base, which pins the handover's revision. Held windows answer "pen?" with silence rather than "no" (the asker then takes from the server after 300 ms), a deliberate departure from the table. **Owner to rule:** whether bringing a window forward should only prepare a handover, with the first click or key taking the pen (as built, focus alone takes it).

**Phase 2, the rest (8 Dec 2026).** "free": an editing window that leaves the notebook (another lens, or closed) posts it once its last save has landed, on a channel of its own; the next click or key in a following window takes the pen from the server at once, with no one left to ask (`penFree`). On the Mac, a page hears `focus` when its window becomes key with the web view as first responder (`CrossWindowChannelTests.aPageHearsFocusWhenItsWindowBecomesKey`, shown to fail when the window never becomes key). Place-keeping, checked in Chromium and WebKit with forty lines and three written above the reader: the reader does not move, but it passes with `dispatchKeepingPlace` turned off too, because both engines anchor scrolling themselves; the correction is kept for engines that do not, and does not double theirs. Left: clearing the undo history when a window takes the pen (owner to confirm), posting only once someone has said hello.

**Ruled 8 Dec 2026: coming forward prepares, a click or key takes.** "Should bringing a window forward only prepare the handover, with your first click or key in it taking the pen?" Owner: yes. Built the same day: the window's `focus` no longer asks for the pen; a press (left button) or a key in the notebook does; "free" no longer makes the window in front take it. The cost, accepted: a key that takes the pen arrives before the page is editable, so that first key is lost; a click places nothing either, so on the Mac the first click into a reading window brings it forward and asks, and the next one writes. Pinned by `NotebookLive.test.tsx` ("bringing a window forward takes nothing…", and "…nothing takes the pen until a click, which takes it at once"), each shown to fail with the old behaviour put back.

**How it is proven.**
- Two editors in one test, each on its own channel: a snapshot reaches the other with titles and notes; a missed one heals; a following window's server sync stays off; the handover saves first, a refused save keeps the pen, silence takes it, a higher epoch stands a holder down, a replaced window stays silent; evidence changes are applied once.
- Two pages in a real browser (Chromium and WebKit), the pen moved by dispatching focus: each change appears in the other before any save, and typing carries on in the other page with no banner. Playwright focuses every page at once, so it cannot prove real focus.
- On the Mac, a test with two web views that a key window asks for the pen.

**Option 2, if it is ever needed.** Two people, or two apps typing at once, need real co-editing. The next step is ProseMirror's own collaboration module (`prosemirror-collab`), with the server as the authority: it works with our block types. Snapshots are not its format, so Option 2 would add steps then. Yjs or TipTap's collaboration add-on would change how the document is stored, for a problem we do not have.

**Server-made evidence changes reach the lease holder as transactions, not merges:**
- removals from the Quotes card;
- the consent purge;
- adds from other lenses.

The holder sees `revision` move on the poll, fetches the evidence changes, and applies them to its live document: removals win, adds append. It defers them while an input-method composition is in progress. Prose is never merged.

**The saver.**
- One save in flight; always the latest document; `base_revision` from the last answer.
- 800 ms after the last change.
- No PUT when the serialised document is unchanged (selection-only transactions).
- `toWellFormed()` on every string, because a lone surrogate would fail the save for good.
- "Pending" comes from the saver's own failures, never from `/condition`, which swallows errors and stops while the page is hidden (N6).

**Flushing on close, honestly.**
- **On the Mac**, `windowShouldClose`, `applicationShouldTerminate` (`.terminateLater`, the `APIKeyQuitSave` precedent) and a project switch each ask the page to flush, and wait for `saved` or `unsaved`.
  - On `unsaved`, or no answer within 2 s, the close is held with a sheet: "The notebook has unsaved changes." with **Cancel** (default) and **Close Anyway**. _As built, no button is the default (house rule: Return must not lose the writing)._
  - There is no `sessionStorage` fallback. It lives in a non-persistent store that dies with the window (N19), so promising it would be false.
- **In a browser**, flush on `visibilitychange`. `beforeunload` asks when there are unsaved changes; a `keepalive` fetch caps at 64 KiB, so `pagehide` is best effort only.

**During a run.**
- Notebook writes are refused (`run_in_progress`) from **the stash of a fresh run until its import commits**, and **during any import**.
- They are not refused during an ordinary run, where stars and tags are accepted too.
- The predicate is new: `run_in_progress()` does not cover the stash before it or the import after (N21).
- While refused, the editor **does not accept typing**. It shows the shipped "An analysis is running" (N23) as an in-page banner, the cards' controls dim, and Add to Notebook dims in the other lenses. _Not built: a refusal toast says it instead._
- Text typed before an ordinary import's refusal is held in the page and saved when the import ends. Across a Re-analyse there is nothing to save it into: the editor gets `notebook_replaced` and says "This notebook was discarded by Re-analyse.", keeping the old text in the page, read-only, until the researcher copies it or closes it.

**Size limits**, checked before parsing (413):
- the document at most 512 kB until measured;
- nesting 16;
- 1,000 evidence blocks;
- a text node 20,000 characters, a title or note 2,000.

### 4.6 Consent withdrawal

**`PRAGMA secure_delete=ON` on every serve connection**, in the connect hook (N1), not only during the purge. Each PUT rewrites `title`, `note` and `doc`, and SQLite zeroes freed space only if the pragma was on when it was freed, so earlier wordings would otherwise stay in free pages.

The importer's stale-session block then:
1. deletes the session's `notebook_blocks` rows explicitly (the cascade is the second line of defence);
2. removes those nodes from the document, adds them to `removed_notice`, and bumps `revision`;
3. runs `wal_checkpoint(TRUNCATE)`, **reads its busy column**, and retries until it is 0.

**The test:**
- Plant unique ASCII sentinels in a block's title and note.
- Edit the note twice, then withdraw the session.
- Grep the raw `.db` and `-wal` bytes.
- **Negative controls:** the same sweep must find the sentinels before the purge, and with `secure_delete` off.

**What withdrawal cannot reach**, said plainly in SECURITY.md:
- exports and posts already made;
- a stashed backup still in flight;
- copies made by hand;
- the researcher's own prose.

### 4.7 Re-analyse discards it

**Owner, 3 Dec 2026, under the ruling of 23 Oct 2026:** Re-analyse is the deliberate fresh start, and the notebook goes with the rest of the curation. Its database is stashed with the old output and discarded when the run settles, as the stars, tags and edits are. Nothing is carried.

- **The confirmation names it.** Re-analyse's confirmation already lists what will be discarded and counts it. The notebook joins that list ("Your notebook: 5 quotes, about 400 words"). _As built: "1 quote in the notebook" and "The notebook's writing", counted as `notebook_quotes` and `notebook_writing` (§20)._ It is a real loss, so a study whose only curation is a notebook still confirms. `CurationCountsReader` counts `notebooks` (any document with text) and `notebook_blocks`.
- **No export button on the confirmation** (owner). A researcher who wants to keep their writing exports it from the Notebook lens first.
- **An open editor** across a Re-analyse gets `notebook_replaced` on its next save (§4.3) and keeps its text in the page, read-only.
- **A failed Re-analyse** puts the old output back (`restore`), notebook included, because it never left its database.

## 5. The document

### 5.1 Editor

- **TipTap on ProseMirror**, imported extension by extension (never `StarterKit`), pinned exactly.
- Loaded as the lens's lazy chunk, estimated at 95–115 kB gzipped; probe 3 measures it.
- A hard cap, defined as "the notebook route's dynamic-import closure" in `check-bundle-budget.py`, which does not measure lazy chunks today (N17), set at the measured size plus 10%. _Not built (owed): the script still measures first paint only._
- `SuggestList` (§7.4) does the positioning: no Tippy, no floating-ui. _As built, there is no `SuggestList`: `insertMenu.tsx` positions itself; still no Tippy or floating-ui._

### 5.2 Schema

**One source, in package data:** `bristlenose/data/notebook-schema.json`, from which the validator and the editor's schema are generated.

_Not built as written: there is no `notebook-schema-contract.json`; vitest reads `bristlenose/data/notebook-schema.json` itself (`notebook.test.ts`), and the 409 reasons, hostile strings and name cases are not shared with it (owed)._ **The contract fixture** `tests/fixtures/notebook-schema-contract.json` holds accept and reject cases that pytest and vitest both run, as `safe-url-contract.json` does. It also holds:
- the 409 reasons;
- the hostile strings;
- the name-check cases (§12.2).

| Node | Content | Attributes |
|---|---|---|
| `doc` | `title block*` | none |
| `title`, `heading` (level 2), `paragraph` | `inline*` | none |
| `bulletList`, `orderedList`, `listItem`, `horizontalRule` | standard | none |
| `evidence` | atom | `blockId` (uuid), nothing else |
| `removedEvidence` | atom | **none**: a marker where withdrawn evidence was, until the notice is dismissed (§6.2) |

**Inline:**
- `text`, with `bold`, `italic`, `highlight`, `link` (`safe_url`);
- `mention` (`code`, checked against the roster);
- `tag` (`tagId`, checked against the project's codebooks).

**Screens** (`kind=screen`) are in the app only:
- referenced by digest;
- drawn while Read shared screens is on;
- never in any output;
- behind their own flag (owner's screen policy).

### 5.3 Validation

**`POST /notebook/blocks`** checks:
- membership: a quote present, not hidden or set aside; a signal the Signals view shows; a screen present with screens on;
- `study_id` matches;
- `analysis_gen` is current.

`study_id` is a confusion guard, not an authenticator: any app can forge a pasteboard reference, so the worst a forged one does is attach and pin a real quote of this study.

**`PUT /notebook`** checks the schema, mentions and tags. Unknown types and attributes, a first node that is not `title`, and nested atoms are 422s naming the path. Unknown block ids are dropped, not refused (§4.3).

### 5.4 Versions

- A document from a newer schema opens read-only: "Made by a newer Bristlenose. Update to edit it." _Not built: `schemaVersion` is read but not gated, and the string does not exist._
- An unknown reference kind in a row is kept and drawn as "(can't be shown in this version of Bristlenose)".

## 6. Resolving evidence

### 6.1 One resolver

`grounding.resolve_refs(db, project_id, rows)` returns status, reason and live display fields. Names come only through `resolve_speaker_names` (none under Anonymise).

**If not in Quotes, not shared** (agreed with the agent design, 3 Dec 2026). For a block that is `hidden`, `set_aside`, `gone` or `unavailable`, `resolve_refs` returns the status and reason only: no quote text, no speaker code, no timecode. This holds for every caller, the notebook's own GET and any model: the in-app agent and MCP. The agent will adopt this resolver in place of its own lookup, so the rule is written once, here.
- **`quote`:** by `quote_id` only. A null `quote_id` is `gone`. The report id is used only to turn a pasted reference into a new row, and that reference must carry the current `analysis_gen`, so one copied before a Re-analyse cannot come back as current evidence.
- **`signal`:** **signals are computed once per call** (or read from `latest_completed_snapshot`) and every signal block is looked up by its key. Never one computation per block (N11).
- **`screen`:** by digest, while screens are on.

### 6.2 How each status draws

| Status | In the page | In outputs |
|---|---|---|
| `ok` | The shipped component, with its title and note | Included |
| `hidden` | Dimmed, "Hidden in Quotes.", with Unhide _(Unhide not built)_ | Left out |
| `set_aside` | Dimmed, "No longer a participant quote." | Left out |
| `gone` | Rare: a notebook quote is pinned, and a removed session takes its block with it. The title and note with "No longer in the project." and **Remove** _(Remove not built; the block is deleted as text is)_. | Left out, counted in the sheet |
| Removed with a session | A `removedEvidence` marker where each was, plus a notice at the top: "2 pieces of evidence were removed with a session. Check what you wrote around them." Dismiss removes the markers. | Nothing |
| `unavailable` | The reason, and where to change it | Left out |

### 6.3 `analysis_gen`

- The importer mints it when it creates the project row in a fresh database. A fresh database has no project row until the import (N20), so "when the database is created" was not a place.
- Migration 030 backfills existing projects, so nothing reads null as "another analysis".
- A restored backup keeps its own, because the value lives in the database.

## 7. Components

### 7.1 Node views and rendering cost

- **One quote host for the whole lens:** `useReportQuotes("notebook")` and `useQuoteCards` are called once, at lens level, and passed by context.
- **Each node view is wrapped in `memo`**, keyed on its quote object and its own flags, so a star re-renders one card, not all of them. `QuoteCard` has no `memo` today (N16). _Not built, nor `content-visibility` below; probe 1 (1,000 blocks) was not recorded as run. `shouldRerenderOnTransaction: false` is built._
- The editor is created with `shouldRerenderOnTransaction: false`, so typing doesn't re-render the host.
- Node-view wrappers get `content-visibility: auto` with `contain-intrinsic-size`, as Quotes does.
- Each node view has `stopEvent` true inside the card and `ignoreMutation: () => true`, so ProseMirror never re-reads the card's own editing surface and never steals its caret.
- **Probe 1's pass criteria:**
  - edit, trim and undo inside a card;
  - a Japanese input method inside a card and in prose;
  - 200 and 1,000 blocks;
  - keystroke to paint under 16 ms;
  - star toggle under 50 ms.

### 7.2 Evidence is never typed over

A `filterTransaction` refuses any transaction that removes an `evidence` node unless the transaction carries an explicit removal flag. The flag is set by Delete or Backspace on a selection, `n`, the outline's ×, Cut and the Format menu. This blocks:
- an input method or dictation on a NodeSelection, which arrives as composition, not keys;
- a spelling replacement across a range;
- typing over a text selection that spans evidence.

`beforeinput` and `compositionstart` on a NodeSelection are prevented. Typing over such a range says, in the status region: "Evidence can't be typed over. Press Delete to remove it."

**Keys on a selected evidence block:**
- `s` stars;
- `t` tags _(not built)_;
- `n` removes from the notebook;
- Enter enters the block (§7.3);
- other printable keys are swallowed.

**There is no `h`**: hiding a quote from inside the notebook would remove it from every output with no visible cause. The mockup offers no hide there either.

### 7.3 Keyboard and assistive technology

- **Into a block:**
  - Enter on a selected block moves focus to its first control;
  - Tab moves within the block;
  - Escape returns to the block's selection.
- **Semantics:** a node view is `role="group"`, labelled by kind, speaker code, timecode and title.
- **The insert menu** has a command independent of `/`: Format ▸ Insert… at the caret (its ⌘⇧I removed for now, owner 8 Dec 2026). Without `/`, Divider and Signals would have had no keyboard path.
- **Hidden chrome returns** when focus leaves the editor, on Tab, and on Escape, not only on a mouse move.
- **One `role="status"` region** outside the fading chrome carries:
  - save pending and save failed;
  - the run banner;
  - the removed notice when it arrives mid-session;
  - paste refusals;
  - "Evidence can't be typed over".
- Sheet errors are `role="alert"`, and the name-check panel takes focus.
- **Read-only** keeps `role="textbox"` with `aria-readonly="true"`, and never moves focus when it flips.
- **Menus:** the insert and `@` menus are a `listbox` with `aria-activedescendant`, and announce the match count.
- **The outline** is a list of buttons. Delete on a focused row removes it, and its width has a toggle button as well as the grip.
- **Single-pointer alternatives to drag:** Move Up and Move Down in the block's context menu and the Format menu (⌥⌘↑ and ⌥⌘↓).
- **Contrast:** controls drawn in the idle-icon grey (×, the clip triangle, the gutter's + and grip) use `--bn-colour-muted` at full opacity while visible, for 3:1.
- **Hit areas** are at least 24 × 24, using padding where the drawn control is smaller.
- **Reduced motion** covers the spinner, the clip triangle and the outline row slide too.

### 7.4 Refactors owed (each its own commit, its lens's tests green and unchanged)

1. Move `SignalCard` into `components/`. _Not done: the notebook lazily imports it from `SignalsPage.tsx`, and its data adapter moved to `utils/signalAdapt.ts`, which the lens uses too._
2. Extract `ScreenCard`. _Not done (screens are not built)._
3. Lift `SuggestList` out of `TagInput`. _Not done: the insert menu draws its own list._
4. Add the video row slot to `QuoteCard`. _Not done: the lens's node view draws `ClipPlayer` beside the card._
5. Make the read-only walker (§12.1). _Done: `islands/notebookPage/NotebookPage.tsx`._

## 8. The lens

**Registration:**
- the route and its lazy wrapper;
- `TAB_ROUTES`, `LENS_IDS`;
- `Tab.notebook`, `LensItem`, `shims/navigation.ts`.

The existing `TabTests`, `LensItemTests` and `test_tab_route_parity.py` must go red on their own when a lens is added. If they don't, that is a finding about them.

**Gate:** `featureFlags.notebook` and `BristlenoseFlags.notebook` (as built, `BristlenoseFlags.notebookLens`; both on, on the branch only). Python has no flag (N15), so its parts are **inert until used**:
- the tables stay empty;
- the fifth arm and the purge find no rows;
- `GET /notebook` returns an empty notebook.

**The sidebar count is open** (§17). Both the Mac and the UX reviews doubt it: no other lens row has a count, and a lone number reads as unread. The proposal: no count in v1. If the owner keeps it, it counts `ok` blocks, and VoiceOver reads it as "12 items".

**The outline, two voices and fading chrome** as in the mockup, with §7.3's keyboard rules. _The outline and fading chrome are not built; the voices are under revision (6 Dec ruling)._

## 9. Editing behaviour

### 9.1 Title and headings

- The first node is the title.
- Return after a title or heading starts a paragraph.
- The placeholder is `t("notebook.titlePlaceholder")`, "Your research findings notebook" (owner). It wraps, never clips, and never reaches an output.

### 9.2 Insert menu

- The + adds an empty paragraph below and opens the menu.
- `/` (provisional) and Format ▸ Insert… open it too.
- Rows: # Heading, @ People ›, Tag, Divider, Signals ›, and Screens › in the app. _As built (6 Dec): Heading, People, Tag, Divider and Signals; Screens › is not built (§17 question 3)._
- No quotes are offered as you type (owner).
- Signals and screens go through `POST … "detached"`.

### 9.3 `@` and tags

`SuggestList` grouped by role, rows drawn as `PersonBadge`. _As built, the insert menu's own list (no `SuggestList`), grouped by role, rows drawn as the shipped `PersonBadge`._

**`#` means two things (investigated 8 Dec 2026; owner: "obviously a nightmare").** `# ` at a line's start makes a heading, and `#` then a letter opens the tag list. Probed in Chromium and WebKit, which agree: `#` then Return also makes a heading (TipTap runs input rules on Return, and the rule's `\s` matches it), a bare `#` at a line's start shows no list while mid-sentence it lists every tag, and the `/` menu draws Heading and Tag with the same `#`. Five options, the prior art and where `#` sits on Mac keyboards: `docs/mockups/notebook-hash-options.html`. **Recommended:** `#` is for tags only, and headings come from Format ▸ Heading, the format bar's H and `/` (Apple Notes' way; `#` is ⌥3 on a British Mac). No new strings. Awaiting the owner; nothing is changed.

### 9.4 Selection and copy

- A selected quote draws with `.bn-selected`; several blocks selected together draw with `.bn-nb-in-selection`, the same fill.
- **Shift-↑ and Shift-↓ extend a selection of blocks** (owner, 4 Dec 2026), a block at a time from its anchor, as Finder and Notion do: the far end moves, and coming back past the anchor shrinks it. From a selected quote they start one. In text they are the browser's (a text selection crosses paragraphs on its own) until the next block is one the caret can't enter, a quote or a rule; there the selection becomes this block and the next. The title is never in a selection of blocks.
- **One grip moves the whole selection** (owner, 4 Dec 2026). Dragging the grip of a block in a selection of several moves all of it, in reading order, to the gap nearest the pointer, and it stays selected there. A grip outside the selection moves its own block. A line shows where it will land; when it carries several, they fade while it moves. A click on the grip without a drag selects that block alone.
- **Copying** (built 8 Dec 2026; owner: "copy to clipboard from notebook selections in all sane formats", reusing the export). Any selection (words inside a paragraph, picked blocks, cards, ⌘A) puts two flavours on the clipboard:
  - **`text/html`: the export's rich text** (`to_rich_html`'s rules), so Word, Pages, Google Docs, Mail, Notion and Slack get headings, bold, italic, highlight, links, lists, each quote as a block quote with "— p3, Ana Pérez, 00:12", and signal cards as the lens heads them. **It carries the references too**: each card wrapped in `div[data-bn-evidence]` with its block id, each chip in a span with its code or tag id, the title's class. They are only wrappers and attributes, so a paste elsewhere reads as the export, and a paste into a notebook brings live cards and chips back (the §9.5 dedupe still applies). The block id is the reference; the `study_id` the plan named waits for the cross-study paste (§9.5).
  - **`text/plain`**: the writing as typed, and each quote as Copy Quotes' line (words ⇥ code ⇥ name ⇥ timecode, `leanQuoteRow`, shared with `buildLeanQuotesText`).
  - **Left out as the export leaves them out:** a hidden, set-aside or gone card writes no words, only its empty wrapper, so a Cut and Paste inside the notebook still carries it. Names are as the page shows them, with no name check and no warning (owner, 8 Dec 2026: no name checks anywhere). If a copy ever removes names, it reads the Export popover's sticky Anonymise switch, the one names choice (§12.3), never a control of its own. No clip links: a copy has no files beside it.
- **Copy as Markdown** (owner, 8 Dec 2026: "1 as built", the plain text stays as above and Markdown is its own command; `docs/mockups/notebook-copy-as-markdown.html`). A web page cannot put a Markdown type where other apps read it, so Markdown is a command: the block menu's row after Copy (both platforms, a page only being read included), and on the Mac **Edit ▸ Copy as Markdown**, dimmed off the lens, with nothing selected (`notebook-copy-state`) and while a native field has the keyboard. It writes what Save Notebook As ▸ Markdown… writes for the selection (`clipboardMarkdown`, the contract's Markdown writer): as plain text, and on the Mac under `net.daringfireball.markdown` too (`NotebookFormat.writeMarkdown`). **A departure from the mockup:** the Edit item sits after Select All, not between Copy and Paste, because the system's own pasteboard group is never replaced in our Commands. One string, `notebook.blockMenu.copyAsMarkdown`, in 21 locales after each language's own "Copy as CSV".
- **Where it runs: in the page, by the export's rules, held to them by a contract.** ⌘C fills the clipboard inside the browser's copy event, which the Mac's Edit ▸ Copy sends too, so nothing may wait on a request; the selection is the editor's live state (half a paragraph, typing not yet saved), which the server doesn't hold. So `notebookWriters.ts` builds `build()`'s intermediate form from the selection and writes it with ports of `_md_blocks` and `_html_blocks`, and `tests/fixtures/notebook-writers-contract.json` (document + block rows → Markdown and HTML) is asserted by pytest against the server's `build`/`to_markdown`/`to_rich_html` and by vitest against the page's. A rule changed on one side fails the other's suite (ten single-rule mutations, each killed). The contract found one drift on its first run: the page's `safeUrlOrNull` rewrites a link ("https://Example.com" → "https://example.com/"), the server's keeps it as stored, so the writers carry the server's form.
- **One serialiser for every way out:** ProseMirror's own `clipboardSerializer` and `clipboardTextSerializer` props (`notebookClipboard.ts`), so ⌘C, Cut, a drag to another app and the block menu's Copy and Cut (Mac and browser, through `serializeForClipboard`) write the same thing. ProseMirror's slice depths stay on the first element, so half a paragraph pastes into the line it lands in. Because it is synchronous, no `ClipboardItem` promise is needed: the block menu's browser write already happens inside the click with ready blobs.
- **Proven** in Chromium and WebKit (`e2e/tests/notebook-copy.spec.ts`: ⌘A ⌘C read back from the copy event; ⌘X on a card and ⌘V bring it back live; the block menu's Copy as Markdown read back in Chromium, whose clipboard a test may read). Swift: `NotebookCopyAsMarkdownTests`. **Needs hands:** pasting into Word, Pages, Google Docs, Slack and Mail, and ⌘C/⌘V in the Mac app (WKWebView, after a sidecar rebuild).

### 9.5 Paste

- **HTML** goes through the schema, and nothing pasted is stored as HTML.
- **Evidence nodes:**
  - one with this notebook's detached row is kept (a cut and paste);
  - one with an attached row is re-created from that row's reference (a quote already in the notebook moves);
  - otherwise the pasteboard's reference is used, if its `study_id` is this study's and it resolves `ok`.

  All go through `POST /notebook/blocks`.
- **A reference that doesn't resolve inserts nothing:** "That evidence isn't in this project." It never inserts the reference's text.
- **Plain text** the researcher pastes is their prose.

### 9.6 Format bar and the Format menu

- A selection shows B, I, H, the highlighter and link. **Built (4 Dec 2026) without the link button**: neither this spec nor the mockup draws a link field yet. _A link field is now drawn as a proposal (`docs/mockups/notebook-add-link.html`, 4 Dec), awaiting the owner's yes._
- The Format menu (§13) is the menu path for each, and the editor's keys; the bar is pointer only.

### 9.7 Capitals as you type

_Built 8 Dec 2026 (owner: "Auto capitalise headings / AutoCap sentences"; the MVP agreed the same day). Code and its reasons: `frontend/src/islands/notebook/autoCapital.ts`._

- **What:** the first letter of the title, a heading, a paragraph or a list item, and the first letter after `.`, `!` or `?` and a space, becomes a capital. Headings get sentence case, never title case. This follows Word's "Capitalize first letter of sentences" and Google Docs' "Automatically capitalize words".
- **When:** on the space, punctuation or Return that finishes the word. That lets it leave alone:
  - "iPhone" and "eBay";
  - web and email addresses;
  - the word after an abbreviation (from a short list per language), a single letter or number with a full stop, or an ellipsis.
- **Only typing:** never a paste, text from another window, a link or a chip.
- **The escape:** the capital is its own history step, so ⌘Z straight after it (by the keys or Edit ▸ Undo) undoes just the capital, and Backspace straight after it does the same. The menu reads "Undo Typing"; no new strings.
- **On or off:** the Mac app follows the system's "Capitalize words automatically" (Keyboard ▸ Text Input), told to the page as `window.__BRISTLENOSE_AUTOCAPITALISE__` when a report opens. A change to it reaches the next report opened, not an open one. A browser has no such setting, so it is on there. Probed 8 Dec 2026: the Mac's web view does not capitalise sentence starts itself, so ours never doubles one. With "Correct spelling automatically" on, the web view does turn a lone "i" into "I".
- **Languages:** the capital is the app language's own (Turkish i → İ, Dutch ij → IJ). A letter with no capital (Japanese, Chinese, Korean) is left alone. The abbreviations are the app language's.
- **Not built:** adding the full stop itself, the Mac's double-space full stop, a lone "i" → "I" in a browser, and smart quotes in a browser.

## 10. Video in place

The first inline player (N25). No new route.
- **`ClipPlayer`** is a `<video>` on `/media/…`, the pop-out player's own URL.
- **Load little.** `preload="none"`, with the session's thumbnail as the poster. `src` is set on Play, and **only one player is live at a time**: starting one releases the others with `removeAttribute('src'); load()`.
- **The window** is the quote's live start and end plus the clip export's padding.
  - It seeks to the start and stops at the end with `requestVideoFrameCallback`, or a timer, never `timeupdate`, which overshoots by up to 250 ms into the next speaker. _As built, a timer always runs: WebKit never called the frame callback (§20)._
  - The window is the quote's recorded times. A trim edits a quote's words, not its times, so it does not move the window, as it doesn't the clip export's.
- _As built, captions are the session's own WebVTT, fetched (§20), not cues built here._ **Captions** cover the whole padded window: cues are built from the transcript's segments across it, from the live text, as a WebVTT Blob track with `kind="captions"`, `srclang` and `default`, and the clip writer's escaping (N10). Native `controls`.
- **`Cross-Origin-Resource-Policy: same-origin`** on `/media` (N7), as general hardening of the route the player now leans on more.
- `clip_open` is written to the row. Audio-only sessions have no triangle.
- **Probe 5:** a 2 GB recording with 20 clips open, timing click to first frame, measuring web-process memory, and checking range requests come back 206.

## 11. Privacy and security

| Threat | Defence |
|---|---|
| **Stored script** | <ul><li>No HTML stored; schema-only (§5.2).</li><li>Validated on every write, with sizes and depth checked before parsing.</li><li>React and ProseMirror rendering only.</li><li>`safe_url` on both sides; export JSON escaping kept.</li></ul> |
| **Our writers** | <ul><li>Every text run escaped; attributes escaped with quotes.</li><li>Markdown link targets percent-encoded for `()<>` and spaces, and text backslash-escaped.</li><li>The hostile strings run through every writer.</li></ul> |
| **Invented, foreign or stale evidence** | <ul><li>One creator, with membership, `study_id` and `analysis_gen` checks.</li><li>A PUT cannot name a block the server didn't mint.</li><li>`project_id` on every query.</li></ul> |
| **Consent** | <ul><li>Evidence rows deleted, and the document's nodes removed.</li><li>`secure_delete` on every connection, and a checked checkpoint (§4.6).</li><li>Pastes never insert reference text.</li><li>No participant text is stored for a block: its words are drawn live.</li></ul> |
| **Names in the researcher's own words** | <ul><li>Anonymise covers structured fields only (N9).</li><li>~~**The name check** (§12.2) runs before any export or hand-off with names removed, and **before every direct Slack post, always**.~~ _Withdrawn 8 Dec 2026 (§12.2)._</li><li>Bristlenose never sends a name field to a third party itself. What the researcher wrote is sent as written, and the check is how they find out first. SECURITY.md says it that way.</li></ul> |
| **Faces and voices** | _Superseded by §17 decision 2 (3 Dec): open clips always travel; there is no "Include the open clips" control. Kept as the plan read._ Clips are a separate choice from names, everywhere (§12.2). Every sheet that carries clips says so. Clip file names are `{n} {code} {timecode}.mp4`, never a block title. |
| **Screens** | In the app only, by digest, flagged |
| **Hidden quotes** | Every output goes through the renderer, which keeps only `ok` evidence |
| **The report export** | **Does not embed the notebook** (§12.6). `GET /notebook` is SERVER_ONLY, and the lens is hidden under `isExportMode()`. |
| **Bridge** | `flush-notebook` answers `saved` or `unsaved`. Origin-checked (N19). |
| **Logs** | No document text, titles, notes, names or tokens. Counts and ids only. |
| **Supply chain** | TipTap and ProseMirror pinned and size-capped. Procurement will ask about the first rich-text dependency. |
| **An agent (later)** | <ul><li>MCP is read-only.</li><li>**Owner, 6 Dec 2026:** an agent asking about the project should get answers that agree with the notebook as it is now, since it is the researcher's record of what mattered ("the research notebook shows that…"). No MCP tool reads the notebook yet (the four tools are overview, quotes, signals and framework); the same "not in Quotes, not shared" rule would apply.</li><li>Agent blocks would carry an agent-voice mark and not pin until accepted.</li><li>**Quotes enter only as references, never as typed text.** An agent adds a quote as a structured reference through `POST /notebook/blocks`. Any prose an agent writes into the notebook goes through the agent's verbatim guard, which removes quoted spans that are not in a cited quote. The agent spike saw a model write 17 quote openings from memory, so a model's typed "quote" is never trusted.</li><li>Adds are previewed, undone in one step, and never edit the researcher's own text (the agent standing orders).</li></ul> |

## 12. Outputs

### 12.1 One renderer, one read-only walker

**`notebook_render.py`** resolves, keeps only `ok` evidence, leaves out screens, and applies the names and clips choices. It numbers the open clips in a **frozen manifest**.

**Writers:**
- `markdown`;
- `rich` (clipboard HTML);
- `docx`;
- `slack_blocks`;
- `html` _(as built, the HTML page is the read-only walker, not a writer)_.

**The HTML writer, and Export Notebook…'s page, use a plain read-only React walker over the IR**, about 100 lines with no ProseMirror. A test asserts the export bundle contains no `prosemirror` string.

**One list of formats for every surface** (8 Dec 2026, owner: the notebook sessions share parts): each output's id, route, extension, MIME type, UTType and words are `notebookFormats.ts` on the page and `NotebookFormat` on the Mac, held to `tests/fixtures/notebook-formats-contract.json` by vitest, Swift and pytest (the routes answer with the listed type and extension, and no export route is missing from the list). The web Export menu and dialog, the Mac's File menu and Export popover, a save panel's Format pop-up and a copy's pasteboard types read it.

**Server-made chrome is codes, localised by the client.** That covers job progress, the error table and gone reasons. The renderer's own words in an output (the file name, left-out lines) use the UI locale at export time, through `bristlenose/i18n.py`.

### 12.2 Names and clips: two choices, one rule

**Names.** `bristlenose/server/anonymise.py`: participants' names blank, codes kept, moderators' and observers' names kept.
- `_anonymise_data`, the clip export and the renderer call it.
- `buildLeanQuotesText` is pinned to it by a contract case.
- MCP's stricter rule (all names blank) is the documented exception.
- Lands first, alone, with the existing tests unchanged.

_Withdrawn 8 Dec 2026 and removed from the code (owner: "the researcher is a grown up, and knows their relationship with the participants … they know the consent form and you don't, they know their org/s compliance policies and you don't, stop assuming context and making 'helpful' interventions"). Names are removed or kept as the Export switch says, and nothing reads the writing for them. Kept below as the plan read._

**The name check**, `bristlenose/server/names.py`, one Python matcher:
- **Folding:** NFKC on both sides; Turkish dotted and dotless i folded together.
- **Which names:** each name token of the roster's full and short names.
- **Latin, Cyrillic and Greek:** a match is a capitalised or all-caps form at a letter boundary (it does not flood on "will", "may" or "mark"). In inflecting languages it also matches by prefix, and the copy says inflected forms may be missed.
- **Han, Kana, Hangul and Thai:** substring matching, since these scripts have no word boundaries.
- **What it reads:** each block's text across marks, plus titles and notes.
- **What it returns:** hits with their places, or `not_checked` when the roster has no names to match. Never "clean" by default.
- **The wording is "found none"**, never "no names".
- **What it does not read**, said in the sheet: quote text, which is the participants' own words and the pipeline's redaction's job.

**Show** marks every hit in the page, selects the first, and keeps the sheet's choice for when the researcher comes back.

_Superseded by §17 decision 2 (3 Dec): open clips always travel; there is no "Include the open clips" control. Kept as the plan read._ **Clips** are their own control, "Include the open clips", in every sheet:
- **Anonymise presets it off**, because removing a name hides neither a face nor a voice. The researcher can still tick it on, so codes with clips for an internal team stays possible.
- Wherever clips are left out, the sheet says "Clips left out".
- The Slack post has the same control. Its names are always removed (§11).

### 12.3 Export Notebook…

- A folder: `<project> notebook.html`, plus `clips/` if clips are included.
- The page is the read-only walker in the export build.
- The save panel's accessory has Anonymise and Include the open clips.
- The name check runs **before** the save panel, as an alert, when names are removed.

_As built (3–4 Dec): on the Mac, the web page's Export dialog (`NotebookExportDialog.tsx`) shows first, then an app-modal save panel (`runModal()` in `WebView.swift`) with no accessory. With open clips it downloads a zip._

**Proposal, 8 Dec 2026, round 3: Save Notebook As…, then the system's save panel** (owner: "propose native macOS save as dialogs for the save notebook as, using modals, follow the HIG"). Mockup with commentary and the owner's questions: `docs/mockups/notebook-save-panel.html`. Not built; it waits on the owner's answers.
- **Owner rulings, 8 Dec (rounds 1 and 2 overturned):**
  - **No new pattern.** The toolbar's Export popover is how every lens exports, shares, sends and saves.
  - **Names: one switch.** The names choice is the popover's Anonymise switch, kept per study, as settled on 10 Jul 2026. Every surface, the File menu included, inherits it. It is never a checkbox in the save panel.
  - **No long hint in any dialog, and no name check** ("the researcher is a grown up … stop assuming context and making 'helpful' interventions"). The check is removed from the code (§12.2).
  - **Save As is the system's panel**, as Preview, Pixelmator Pro and Notes draw it: an `NSSavePanel` sheet whose accessory is one Format pop-up (Web Page, Markdown, Word Document), drawn by AppKit in its standard place. "It's not clear from the File menu you need to offer the format, because the dialog has a place for that."
  - **Design effort goes to Slack, Teams, sign-ins and images** (§12.5), not here.
- **What it changes:**
  - one row, **Save Notebook As…**, replaces Export Notebook… and Save Notebook As ▸ Markdown…, Word…, in the popover and the File menu;
  - on the Mac the web dialog no longer shows;
  - the panel is attached like Send to FigJam's and New Project's (`beginSheetModal(for:)`), with the notebook's title as the name;
  - with open clips, the saved item is a folder holding `notebook.html` and `clips/` (the sandbox grants only the place chosen);
  - "Exporting…" shows on the sidebar row.
- **Open for the owner:** Export Report the same way (its checkbox and hint go, and it becomes a sheet), the clips folder, the row's subtitle, and the file's name.

**Built 9 Dec 2026, on the Mac (owner: "build for save as"):**
- **One row, Save Notebook As…** (subtitle "Web page, Markdown or Word"), on the Notebook lens only. It replaces Export Notebook… and Save Notebook As ▸ Markdown…, Word… in the Export popover and the File menu. Its order among the lens's rows may move with the owner's export-menu rethink. The popover passes its Anonymise switch; the File menu row exports with names shown, as before.
- **The flow** (`desktop/.../NotebookSaveAs.swift`, `WindowCommand.saveNotebookAs`):
  1. The page saves what is on screen and answers with the title and the open clips (`prepareNotebookSave`, `notebookSavePrepare.ts`).
  2. The system's `NSSavePanel` opens as a sheet on the window. Its accessory is "Format:" with Web Page, Markdown and Word Document, from the shared format list's `name` keys (`notebook-formats-contract.json`). The group sits centred in the panel at any width, as Preview's and Pixelmator Pro's do (owner, 9 Dec; AppKit stretches an accessory to the panel's width, so it is in the stack view's centre gravity). Choosing a format sets the panel's one type, which swaps the extension. Hide Extension is applied to the written file.
  3. **No open clips:** the export route's bytes are written as one file.
  4. **Open clips:** the share job runs; `GET …/notebook/share/files` and `share/file` hand over that job's files, one at a time and downloaded to disk. They are tied to it by `job` (409 `another_export` for any other). The folder is built beside the place chosen, then swapped in whole, so a Replace replaces and a failure part-way leaves what was there. Clips that could not be made: one informational alert, OK or Reveal in Finder.
- **Kept between saves:** the last format, and the last folder per format (and once for a folder of clips).
- **Nothing about names** in the panel or after it, and no check.
- **Failures:** the page didn't answer, the writing isn't all saved, or the server refused: one alert each, in the shipped strings.
- **Progress while the clips are made (built 9 Dec, owner: "Yes, build it"; mockup `docs/mockups/notebook-save-progress.html`).** On the study's sidebar row, as copying into a project shows:
  - "Clipping clips · n of m" (`desktop.chrome.pipeline.clippingClips`, in the Screens line's shape; owner, 9 Dec: "still makes me smile". The play survives in Swedish, Danish and Norwegian, "Klipper klipp", and Dutch has "Clips knippen"; elsewhere it is a plain "cutting clips". It replaced the shipped "Making the clips (n of m)…", which a narrow sidebar cut before the count; the web dialog keeps that one) with the copy's ring, a spinner until the first clip is made, filled from the job's own count;
  - the ring's × and a right-click **Cancel Save** (`desktop.menu.project.cancelSave`, the one new string) stop it. "Cancelling…" shows until the job stops between clips; nothing is written, and nothing is said;
  - done: the row goes back to how it was, silently;
  - a second Save Notebook As… dims for that study, in the popover and the File menu, while one runs;
  - Finder is told the folder is in progress (a published `Progress` with its own stop, unpublished at the end). An empty placeholder folder stands at the place chosen while the clips are made, so Finder has an item to draw on, as Safari's download placeholder does. The content is still built aside and swapped in whole, and a placeholder this save made is removed if the save ends any other way.
  - **The study's server is kept until the save ends.** The clip job counts as busy work (`@tracked("notebook-share")`), the reaper treats a saving study as shown, and a window's last-study stop waits for the save. A cancel reads "Cancelling…" until the job has really stopped (`stopping` on `GET …/notebook/share`), so a second save never meets a stopping job.
  - **Reviewed (code-review agent, 9 Dec; raw notes kept privately):** seven findings, all fixed, with tests where the code allows. The ring's gating and the server keep-alive are AppKit and fleet wiring, so they are hand checks.
  - **The owner's rule:** the ring means "this project is busy, you can still browse other projects"; a sheet means "you can't do other work here". Network sends (Miro, a future Slack post) keep their sheets; local file work gets the ring.
  - **Code:** `NotebookSaveProgress` (`NotebookSaveAs.swift`) holds each study's count for the row (`SubtitleVariant.savingNotebook`, `ProjectSubtitle.resolve`'s idle tier just below Exporting…).
  - The browser's Export menu and dialog are unchanged; the web dialog keeps its in-place "Making the clips…".
- **Reviewed (code-review agent, 9 Dec; raw notes kept privately):** eight findings. Seven are fixed with tests: the build-aside folder (its test also found that every new folder save failed), the job id, downloading to disk, the window the command came from, the panel's folder set once, a page answer on a throwing save, and a page missing only failing a web-page save. Progress and Cancel while clips are made are owed: they are new UI.
- **Tested:** pytest for the two routes (only listed names, never an earlier export, never a link, never an export missing its page); vitest for the page's answer; Swift for the model with a fake server and panel; mutation checks on each guard.

### 12.4 Clips for sharing

**The share encode:**
- H.264/AAC, `yuv420p`, `+faststart`;
- at most 1920 px and 30 fps, about 2.5 Mbit/s;
- subtitles burned in from the live text at cut time.

**Rules:**
- One clip per block, with merging off.
- Its own job queue, never Extract Video Clips' `_jobs`.
- The job takes the renderer's frozen manifest, and **the text and the HTML are written after the cuts, from the same manifest.**
- **"Done" requires every manifest file to exist and be non-empty.** Otherwise the sheet names the missing clips and does not tick.

### 12.5 Publish (the v1 hand-off)

As the mockup's sheet, with:
- Include the open clips _(superseded: §17 decision 2)_;
- the name check inline when names are removed (Show is the default, Copy Anyway is not);
- the left-out counts.

On the Mac it follows `FigJamSheet`'s pattern; in the browser it is the web modal.

**Brought up to date, 8 Dec 2026 (proposal, not built):** `docs/mockups/notebook-publish-slack-teams.html` (generator beside it).
- **The way in:** **Send to Slack…** and **Send to Teams…** rows beside Send to Miro and Send to FigJam, rather than a Publish › group.
- **Slack:** one sheet with Send to Miro's two routes. **Copy and Paste** works today, needs no sign-in, and is built first. **Post as You** is the direct post, after the probe.
- **Teams:** a hand-off on Send to FigJam's layout.
- **Taken out under the 8 Dec rulings:** the name check, the names and clips checkboxes, the reach notice, and the long-text advice.
- **Open questions:** six for the owner in the mockup, among them whether a direct Slack post follows the Anonymise switch rather than always sending codes.

### 12.6 Not in Export Report

Owner ruling 11 gives the notebook its own door, Export Notebook…, and the reviews showed that embedding it in every report would:
- export the researcher's working draft without asking;
- inline the editor into every report file (N8).

So `GET /notebook` is **SERVER_ONLY**, and the lens is hidden under `isExportMode()`. If the owner wants the notebook inside the report later, it goes in through the read-only walker and an explicit choice in the export accessory.

## 13. Mac native surfaces

| Surface | What |
|---|---|
| **Sidebar row** | `text.book.closed`, "Notebook". The count is open (§8). |
| **Drop on the row** | <ul><li>_Not built (6 Dec): no quote card is a drag source, and the row takes no drop; the drag probe comes first._</li><li>**v1: appends to the end and flashes the row, with no lens switch.**</li><li>Spring-loading would unmount the drag's own source, a DOM node in the same web view, so it is parked behind the probe.</li><li>Accepts only the reference type and `bristlenose://` URLs carrying this study's id. Project rows keep refusing.</li></ul> |
| **Right-click on a card** | Add to Notebook / Remove from Notebook, Show in Notebook. **A right-click on an evidence node selects it first** (posting `editing-ended`), so the app's items appear (N18). In text, WebKit's own menu (Services, Look Up, spelling) is kept. |
| **File menu** | Export Notebook…, Publish Notebook ▸, Save Notebook As ▸, beside Export Report…, dimmed off the lens |
| **Quotes menu** | Add to Notebook / Remove from Notebook (the title flips), Show in Notebook, `n` |
| **Format menu (new)** | Between Edit and View: Bold, Italic, Highlight, Add Link…, Heading, Insert…, Move Block Up (⌥⌘↑), Move Block Down (⌥⌘↓); then Font ▸ and Text Size ▸ (`design-notebook-type-menu.md`). Heading and Insert… have no keys for now (owner, 8 Dec 2026). The plan's earlier "Format and Edit cover the editor" assumed a menu that does not exist (N14). |
| **Edit ▸ Undo** | <ul><li>A notebook arm in `EditUndoRoute`, fed by the editor's `undo-state` (label and whether it can undo), so the item stays while writing and reads "Undo Typing" or "Undo Remove from Notebook" (N5).</li><li>**Newest act wins:** star, hide, tag and edit done on a notebook card are recorded in the notebook's timeline beside its own transactions. ⌘Z undoes whichever is newest, whatever is selected. Routing by selection type would have let a deletion leave the next block selected, so that ⌘Z unstarred an old quote and the block stayed gone.</li><li>The Quotes card's toggle-off registers in the app's `UndoStore` as "Remove from Notebook", and its undo re-attaches the detached row (§4.3).</li></ul> |
| **Close, quit, switch** | The flush and the unsaved-changes sheet (§4.5) |
| **Sheets** | <ul><li>Publish and Post to Slack (one size, steps).</li><li>Posting: **Continue in Background** is the default (Return and Escape), with **Stop Posting** beside it, dimmed once the post can't be stopped. "Open in Slack" has no ellipsis, since it asks nothing more.</li><li>A button naming a channel uses `ViewThatFits`, never a character count.</li></ul> |

**Drag from the web view: a probe first.**
- On macOS 27 and 15, record which pasteboard types arrive.
- Assert that a `bristlenose://` URL lights no project row (N24).
- If `text/uri-list` doesn't arrive, the native side builds the drag from a bridge message.

## 14. i18n

- **Names of things are glossary rows first**, before any key is written, in `bristlenose/locales/glossary.csv`, all 21 locales.
  - **"Notebook":** the local word, not a Jupyter loan. Apple ships de `Notizbuch`, fr `Carnet`, es `Libreta`, ru `Блокнот`. German "Notebook" and Korean `노트북` mean a laptop. Japanese `ノートブック` and Korean `노트북` sit one glyph-run from the shipped `コードブック` / `코드북` in the same sidebar, so `ノート` / `노트` are candidates.
  - **"Publish"** (open, §17). In fr, es and ru it is the same word as "Post", and in de and ja it reads as "make public".
- **Vendor labels:** a `slack` row in `vendor-terms.json` for "channel" and "post", in Slack's own localisations, English where Slack isn't localised. Teams and Notion likewise for the hand-off's steps, or the steps are written without naming the other app's controls.
- **No concatenated sentences.** One key with interpolation each for:
  - "Post to {{channel}}";
  - the reach notice (`<Trans>` and AttributedString);
  - the name list (`Intl.ListFormat` and `ListFormatter`);
  - the summary line.
- **Plurals by CLDR**, with `t(key, count)` and `I18n.plural`, for:
  - evidence removed;
  - "{{name}} ({{count}} times)";
  - open clips;
  - clips ready;
  - "Preparing clip {{n}} of {{total}}";
  - left-out counts;
  - the count, if kept.

  Sizes use the shared byte format (`design-shared-formats.md`).
- **Word counts** use `Intl.Segmenter`, or the figure is dropped, since Japanese has no spaces.
- **Right to left:** none is enrolled (N26), but content can be RTL. `dir="auto"` on text blocks, titles and outline rows, and logical CSS properties in all new notebook CSS.
- `zh-Hant-HK` gets overrides only.

## 15. Tests (the ones that matter, in order)

1. **Consent purge, byte sweep:**
   - sentinels in a block's title and note;
   - the note edited twice;
   - negative controls before the purge and with `secure_delete` off;
   - the WAL state built by the test, every connection closed.
2. **The fifth pin arm across a re-import**, parametrised over the three write paths, with the two mutation proofs (§4.4).
3. **Saving:**
   - with `gone` blocks;
   - an unknown `blockId` dropped, not refused;
   - each 409 reason with its body;
   - a stale `base_revision`.

   No threaded race tests: the conditional UPDATE makes a stale base sufficient.
4. **Re-analyse:** the confirmation counts a notebook-only study (Python count and `CurationCountsReader`); an editor open across it gets `notebook_replaced` and never writes its document into the fresh study.
5. **One fixture notebook holding one of each bad thing** (hidden, gone, screen, a typed name), swept through every writer, plus hostile-string escaping per writer. Not a writer-by-case matrix.
6. **The name check's contract cases:**
   - NFD against NFC;
   - Japanese inside a sentence;
   - Turkish i;
   - possessives and the curly apostrophe;
   - a name split by a bold mark;
   - an empty roster returning `not_checked`.
7. **vitest:**
   - the contract documents round-trip;
   - the saver (one in flight, latest document, the 409 reasons, dropped ids);
   - the evidence filter (an IME or a range typed over refuses);
   - the selected-block keymap;
   - `editing-ended` on a NodeSelection.
8. **Swift:**
   - `CurationCountsReader` counts `notebook_blocks` (`ProjectDBReadersTests`, and a row in `tests/test_curation_counts_kinds.py`);
   - the drop decision (reference accepted, foreign `study_id` refused, project rows refuse), in the `DropRoutingTests` style;
   - the flush-wait helper (saved, unsaved, timeout), factored as a pure function.
9. **One Playwright test:** add from Quotes, type, switch lens, reload, both there.

**Not tested here:**
- the refactors (their lenses' unchanged tests are the test);
- size limits beyond one over-limit case each;
- the count slot.

Drag, video and sheet feel are a documented walk.

**Status (8 Dec, branch):** 1 built (`test_notebook_api.py`), without the `secure_delete`-off control; 2 built, not parametrised over the three paths; 3 built, less a `run_in_progress` case; 4 built (`test_curation_counts_kinds.py`, `ProjectDBReadersTests`); 6 built in Python only; 7 built (`notebook.test.ts` and the lens's tests); 8a and 8c built (`NotebookQuitFlushTests`, `NotebookCloseGuardTests`); 8b not built (there is no drop); 9 built 8 Dec, as two specs (`e2e/tests/notebook-block-menu.spec.ts`, `e2e/tests/notebook-two-windows.spec.ts`), Chromium and WebKit.

## 16. Phases

| Phase | What | Rough size |
|---|---|---|
| **P0 Probes** | <ol><li>TipTap with live `QuoteCard`s at 200 and 1,000 blocks, IME, undo.</li><li>Drag types on macOS 27 and 15.</li><li>The chunk's size.</li><li>WebKit context-menu alternates.</li><li>Inline `/media` video at scale.</li><li>(promoted to a test) the Mac's Re-analyse path.</li></ol> | 3 days |
| **P1 Refactors and rules** | Names rule and name check; `secure_delete` on every connection and `/media` CORP (both shipped hardening); `SignalCard`, `ScreenCard`, `SuggestList`, video slot, read-only walker | 1 week |
| **P2 Storage** | Migration 030 with backfill; schema source and contract; three write paths with `BEGIN IMMEDIATE`; lease; `_set_attached` and the fifth arm; `analysis_gen`; `resolve_refs`; purge; `_CURATION_TABLES` | 2 weeks |
| **P3 Lens** | Route, flag, editor, node views with memo, evidence filter and keymap, keyboard and assistive tech, outline, menus, paste, saver, read-only and run states | 3 weeks |
| **P4 Ways in** | Card toggle and undo, `n`, `in_notebook` (one set query per `/quotes`), menus including Format, context menu, drop on the row, signal adds | 1.5 weeks |
| **P5 Outputs** | Renderer and writers, frozen manifest, Export Notebook…, Save As, the hand-off sheets (Mac and web), share encode and queue | 1.5 weeks |
| **P6 Video in place** | `ClipPlayer` | 4 days |
| **P7 Re-analyse** | The confirmation's notebook line and count, `notebook_replaced` | 1 day |
| **P8 Slack** | `design-notebook-slack.md` | 2 weeks |

**Status (6 Dec, branch):** P0: probe 3 measured, probe 2 ready but not run, probes 1, 4 and 5 not recorded. P1: names rule, `secure_delete`, CORP and the walker done; `SignalCard`, `ScreenCard`, `SuggestList` and the video slot not (§7.4). P2: done. P3: done, less the outline and fading chrome. P4: done, less drop on the row and Add to Notebook on Signals cards (drawn). P5: done, less the Publish sheets. P6: done, probe 5 owed. P7: done. P8: not started.

**Before P3, under the UX gate,** the mockup draws each new state with its exact words: _not met — P3 was built without these states in the mockup (owner to note)._
- read-only during a run;
- being edited in another window;
- the unsaved-changes sheet;
- the removed-with-a-session notice and markers;
- the discarded-by-Re-analyse editor;
- hidden and unavailable blocks;
- newer version.

**Glossary rows (§14) come before any key.** SECURITY.md and the website's privacy pages change with P5 and P8.

## 17. Open decisions for the owner

1. ~~Does the notebook survive Re-analyse?~~ **Decided 3 Dec 2026: no** (the 23 Oct ruling); no Save Notebook As… on the confirmation (§4.7).
2. ~~**Clips:** a separate "Include the open clips" control, preset off by Anonymise?~~ **Decided 3 Dec 2026: neither.** "If the user put the clip in open, they want them to travel with the published artefact." An open clip goes with every export and every hand-off, whatever names says; there is no box to leave clips out. Built: Export Notebook… and Save Notebook As download the file with `clips/` beside it as one zip.
3. **Screens:** app only (proposed), none, or in outputs?
4. **`/` in the notebook**, or + and Format ▸ Insert… only? _Built on `/` (4 Dec), awaiting a ruling._
5. ~~**The name check:** a list with Show (default) and Copy Anyway (proposed).~~ **Decided 8 Dec 2026: no name check at all** (§12.2). _Built as a count with Export Anyway, without Show (3 Dec), awaiting a ruling._ For the direct Slack post, also per-hit confirmation?
6. **The removed-with-a-session notice and markers (§6.2)** as proposed, or silent? _Built as proposed, awaiting a ruling._
7. **The sidebar count:** none in v1 (proposed), or `ok` blocks? _Built: none._
8. ~~**"Publish" as the group name?**~~ **Decided 3 Dec 2026: "Publish" for the moment**; the whole Export menu probably needs refactoring later.
9. **"Notebook" in each language:** the local word (proposed) or the Jupyter loan? _Built on the local word, awaiting a ruling._
10. **Which channels get it**, if gated at all. _In part (4 Dec): the branch only, for a beta build at most; nothing to the store or the regular installs for a while._
11. **Does a quote inside an embedded signal card count as "in the notebook"?** Proposed no. _Built on no (4 Dec), awaiting a ruling._

**Also ruled on 3 Dec 2026 (owner):**
- **Names are asked once, first, in the Export menu**: "Remove participant names from labels" is its first row, a switch seen before any format is chosen. The dialogs and sheets that follow ask only format questions. Built in the web menu; the mockup's sheets no longer carry the checkbox.
- **Slack's post sheet** does not say "The text leaves out hidden quotes."
- **The Email hand-off names the mail app** that opens `mailto:` links where the Mac can tell, or says "your email app"; never assumes Mail.
- **The page's size** (about 1.9 MB however small the notebook) goes to 100days to shrink and minify.

## 18. Slack

`design-notebook-slack.md` is revised to match:
- the callback is off `/api/`, with `127.0.0.1` among the probe's redirects;
- sign-in is refused when serve is off its registered port;
- the callback page is static and never reflects Slack's `error`;
- codes always, the name check always, and Include the open clips _(superseded: §17 decision 2)_;
- the grant is a non-synchronizing Keychain item (single-use refresh tokens would revoke each other across Macs), never in `.env`;
- every file is polled, with three ending states;
- the posting step's buttons as §13.

## 19. What the reviews changed

**Pass 1** (correctness, and security and privacy):
- evidence moved into server-minted rows;
- one creator and one attach-and-mint function;
- a null row is `gone`;
- consent traces closed;
- the name check;
- clip names without titles;
- `/media` playback instead of a clip cache;
- the export pass;
- the keymap;
- the dedicated saver;
- screens by digest;
- the Slack callback and names.

**Pass 2** (ten reviewers):
1. **The carry moved again,** to stash time (and then, by the owner's ruling below, was removed altogether). Pass 1's fix still ran after serve had imported. The carry is now atomic, idempotent, filters a withdrawn recording before writing, and keeps block ids, revision and lineage (§4.7).
2. **Writes are refused across the whole fresh-run window and any import, not only while a PID exists.** And not during ordinary runs. While refused, typing stops rather than being accepted unsaved (§4.5).
3. **A single-writer lease replaced "merge by block"**, which could not merge prose (§4.5).
4. **No more false promises about local copies.** The Mac's web storage is not persistent, so close and quit hold on unsaved changes instead (§4.5).
5. **Saving can't be wedged:**
   - unknown block ids are dropped, not refused;
   - detached rows are swept by age;
   - the partial-unique conflict is handled;
   - every write path runs `BEGIN IMMEDIATE`;
   - 409s carry reasons (§4.3).
6. **`secure_delete` on every connection, with a checked checkpoint, and a purge test that can fail** (§4.6).
7. **Evidence can't be typed over** by an input method, dictation or a range (§7.2). **`h` is gone from the notebook.**
8. **Undo:** newest act wins; Edit ▸ Undo keeps its item while writing; the card toggle is undoable (§13).
9. **Menus:** every command has a menu path, including a new Format menu (§13).
10. **The name check:**
    - always runs before a direct Slack post;
    - matches across scripts and normalisation;
    - returns `not_checked` rather than "clean";
    - Show marks every hit (§12.2).
11. **Names and clips are two controls everywhere** (§12.2).
12. **The report export no longer embeds the notebook** (§12.6).
13. **Performance:**
    - one lens-level host and memoised node views;
    - signals computed once;
    - one live player, with `preload="none"`;
    - a read-only walker without ProseMirror for exports;
    - a 512 kB document cap;
    - no unchanged PUTs (§7.1, §10, §12.1).
14. **Accessibility:** keyboard into and out of blocks; Insert… without `/`; one status region; contrast; targets; drag alternatives; full-window captions (§7.3, §10).
15. **i18n:** glossary and vendor rows first; no concatenation; CLDR plurals; segmenter word counts; RTL-safe CSS (§14).
16. **Tests cut to the ones that guard silent loss,** with the schema source moved into package data (§15).
17. **Drop on the sidebar row appends without switching lens in v1** (§13).

**Owner, after pass 2:** the notebook does not survive Re-analyse (the 23 Oct 2026 ruling). Removed: the carry and its file, `carry_token`, the snapshot column, the from-an-earlier-analysis state and Find in Quotes, and most of P7. Kept: `lineage` (now for `notebook_replaced`), pausing during imports, and `analysis_gen` on pasted references.

## 20. Build notes, 3–4 Dec 2026

_Written as the work landed; an early entry's "not built" is often built by a later one, and each such line now says where._

### P2 (storage), 3 Dec 2026

P2 (storage) is built on the `notebook-lens` branch: `bristlenose/server/notebook.py`, `notebook_schema.py`, `routes/notebook.py`, `data/notebook-schema.json`, migration 030, the fifth pin arm and the purge in the importer, `grounding.resolve_refs`, `secure_delete` on every connection, and `notebook_revision` on `/condition`. It was reviewed on Fable (code review and a security challenge), and every finding is fixed. Where the build differs from the text above:

- **The lock is taken by an insert, not `BEGIN IMMEDIATE`.** Every write path's first statement is an `INSERT … ON CONFLICT DO NOTHING` on the notebook row, which takes the SQLite write lock even when it inserts nothing. The review confirmed this under real contention on a file database. It rests on pysqlite's default of opening no transaction for a SELECT: moving the engine to `autocommit=False`, or adding a BEGIN hook, would change it.
- **No `session_id` column.** A notebook quote is pinned, so only a withdrawn session deletes it. The importer purges by the quote ids of withdrawn sessions, which it already knows, and the `SET NULL` foreign key covers any other path, where the block draws as gone.
- **The purge leaves a `removedEvidence` marker in place** of each withdrawn block. The marker carries nothing. Dismissing the notice removes the markers and zeroes the count.
- **After any withdrawal the WAL is truncated**, not only when the notebook is involved, because the quotes' own words leave WAL residue too. A truncate that stays busy leaves a `wal-truncate-owed` marker beside the database, and the next import pays it off.
- **The lease is renewed by a timer call** (`POST …/lease` with `take: false`) and by every save, not by the condition poll, which writes nothing.
- **Every reference must carry the analysis id** once the study has one. `GET /notebook` returns `analysisGen` for clients to send.
- **A block row that is re-added has its undo window restarted**, so a sweep cannot take it in the middle of an add.
- **An empty notebook is not curation.** `notebooks` left `_CURATION_TABLES`; `notebook_has_writing` counts text or evidence instead.
- **The save does its database work in a worker thread**, so a save waiting on the lock never stalls other requests. A locked database answers 503 `busy`, which the saver retries.
- **Owed before shipping:**
  - SECURITY.md's account of the notebook and `secure_delete`;
  - the Mac's `CurationCountsReader` counting notebook blocks _(done, P7 below)_;
  - a two-connection test that pins the locking claim (today only the review's probe shows it).

### P3 and P4 (the editor and the Quotes button), 3 Dec 2026

The lens (`frontend/src/islands/notebook/`) and the Add to Notebook button on quote cards are built behind `featureFlags.notebook`, which is off. They had a Fable code review and a silent-failure review; a second Fable review then found holes in the first round's fixes, which are fixed too (below). It was exercised in a browser against a copied study: reload, a change from another lens, a paste, Backspace next to a block, Escape out of a block, and leaving the lens while saves fail. Where the build differs from the text above:

- **TipTap's packages are pinned one by one at 3.35.1, in a lazy chunk** (132 kB gz). The lens's strings are a lazy `notebook` namespace with their own locale glob. The first-paint budget rose by 1 kB, to 227 kB, for the lens's route and nav entry (reason recorded in `check-bundle-budget.py`).
- **Enter on a selected block moves into its first control; Escape there comes back** with the block selected. Backspace at the start of the line after a block, or Delete at the end of the line before one, selects the block rather than being refused.
- **A paste never adds a second copy of evidence already in the document**, because the server keeps one block per id. When the server drops a duplicate anyway, the editor removes only the extra copy.
- **A refused document stays editable.** The next edit tries the save again. A 413 or a schema refusal is not retried until something changes. An ordered list's first number is clamped into the server's range, so typing "0. " cannot stop saving.
- **Leaving the lens never discards unsent text.** The saver freezes what was on screen and keeps retrying after the editor has gone. If the text still has not landed when the lens reopens, it is carried into the new editor, merged with the server's evidence changes, and saved. A load that fails keeps it for the next try. While it waits with no editor open, closing the page asks first.
- **A window never sends its writing over another window's.** Each editor remembers the prose it last agreed with the server on. If the server's prose has moved past that while this window holds unsaved text (Edit Here after another window wrote, or carried text after a takeover), nothing is sent. The text stays on screen, read-only, to copy, under "Another window changed this notebook…", with **Discard Mine**. With nothing unsaved, the window simply takes the server's notebook.
- **A window that is only reading never sends.** It takes the server's document whole, except when it holds unsaved text of its own, which Edit Here keeps.
- **One client id per window.** A reload keeps its id. A duplicated tab, which copies sessionStorage, takes a new one. The page marks itself live at load (`main.tsx`, behind the flag), so a tab duplicated before the notebook was first used is caught too.
- **Saves happen at least every 5 s while typing continues**, as well as after an 800 ms pause.
- **Withdrawal markers follow the server.** A sync turns removed evidence into a marker when the server holds new ones, and removes the markers when the notice is dismissed. Markers carry no id, so they fill the first removals in order.
- **The Quotes button is lazy**, with its small store, and costs nothing while the flag is off. Its two icons are concepts in `Icon.tsx` (`notebookAdd`, `inNotebook`), as the icon rule requires. With the load-time window mark, first paint is at 226.9 of 227 kB.
- **The button says what a press does** ("Add to Notebook" / "Remove from Notebook"); it is not also a pressed toggle. While a write is out it is `aria-disabled`, not `disabled`, so WebKit keeps keyboard focus. Its target is 24 px. It is hidden in a report export and in print, and the export leaves out each quote's `in_notebook`.
- **Card adds and removes are on Edit ▸ Undo** ("Undo Add to Notebook"), as the star is. A selection is sent one quote at a time, in order. A refusal is said in a toast; a hidden quote has its own message. After a Re-analyse the analysis id is read again, once.
- **A card follows the editor:** a block the editor removes stops showing as in on its card. A click's answer otherwise stands until the quotes load says something new.
- **Kept on purpose:** switching lens keeps the lease until it expires (60 s), so a quick return keeps editing. Another window can take it at once with Edit Here.
- **Not built yet:** the `t` key, dimming Add to Notebook during a run (a refusal toast says it instead), the Mac's native surfaces (the tab, the menus, the Format menu, undo, the flush on close), and P5's sheets. _The Mac's surfaces were built 3–4 Dec (below); the `t` key, the dimming and the Publish sheets are still not._
- **For the owner** (from the review): whether the card button should show on cards drawn inside the notebook, where it is a second way to remove that bypasses the editor's undo; and whether `n` on a selection that is all in should remove titled, annotated blocks without confirming, as the star does. A re-add brings the title and note back, but at the end.

### P5, first half (the engine), 3 Dec 2026

Built with no new UI: the names rule, the name check, the renderer and four writers, and two read-only routes. The sheets that use them (Export Notebook…, Copy as…, the hand-off) wait on open decisions 2, 5 and 8 (§17). The share encode is not built yet. _Decisions 2 and 8 were ruled; the share encode and Export Notebook…'s dialogs were built (below)._

- **`anonymise.py` holds the rule** (participants unnamed, codes kept, moderators and observers named), and the report export's `_anonymise_data` now calls it. Its tests are unchanged and pass. `buildLeanQuotesText` is not pinned to it yet. It is stricter (it drops the name column for every row when anonymised), so it never names a participant the rule would hide.
- **`names.py` is the name check**, as §12.2 describes, with one refinement. A name of four letters or more that ends in a vowel also matches with that vowel replaced ("Анны" for "Анна", "Kowalskiej" for "Kowalska"). A name ending in a consonant does not, so "March" does not match "Mark". Known false positive: "Annual" at a sentence start matches "Anna". The answer gives each hit's place and offsets and **not the name itself**, so the response is not one more copy of the roster.
- **`notebook_render.py`** builds one intermediate form from `notebook.read` (the one resolver). It keeps only `ok` evidence and counts the rest by status, with withdrawal markers counted as `removed`. Open clips are numbered in a frozen manifest, and a link always uses the manifest's path. Writers: Markdown, rich HTML, Word (python-docx, built-in styles only; a link is written as its text with the address after it) and Slack Block Kit (split to 50 blocks a message and 3,000 characters a section). The renderer adds no words of its own.
- **Routes:** `GET …/notebook/render?format=markdown|rich|slack&anonymise=&clips=` returns the output, the manifest, the left-out counts and, when names are removed, the name check. A Slack render is always anonymised. `GET …/notebook/export.docx?anonymise=` downloads the document, without clips. Both are SERVER_ONLY in the HTML export.
- **The Word file is named `<project>-notebook.docx`**, following the quotes CSV's `-quotes.csv`, not a localised word.

### P5 share encode and P7 count, 3 Dec 2026

Reviewed on Fable; every finding below is fixed, and each fix is pinned by a test that was shown to fail without it.

- **The share export** is `notebook_share.py`, with `POST/GET …/notebook/share` and `…/share/cancel`. It encodes each open clip in the frozen manifest in **one pass from the source** (`FFmpegBackend.share_encode`): H.264 and AAC, `yuv420p`, `+faststart`, about 2.5 Mbit/s.
  - **Size and rate:** the longest side is at most 1920 px, so a portrait phone recording is capped too. A source faster than 30 fps is slowed with `-r 30`; a slower one keeps its rate. (`-fpsmax` is not used: an ffmpeg before 4.4 doesn't know it.)
  - **Encoders:** VideoToolbox falls back to Apple's software encoder.
  - **Sound only:** a source with no video stream (WAV, MP3, an `.mp4` holding only sound) becomes AAC in `.m4a`. A stream-copy cut first could not do WAV or MP3 at all.
  - **Subtitles:** burned from the live transcript where the ffmpeg can (libass); the job reports `subtitlesBurned`. Homebrew's ffmpeg cannot; the Mac's bundled one can.
  - **Its own job dict**, never Extract Video Clips'.
  - **The start route** reads, renders and builds subtitles in a worker thread. It is refused with `run_in_progress` while a fresh run has stashed the output, and carries the name check when names are removed.
- **The folder** is `<output>/notebook/`, holding `notebook.md` and `clips/`.
  - **Built aside:** each export is built in a hidden `.building-*` folder and swapped in whole, so a cancelled, failed or killed run leaves the last export as it was. A half-written clip never reaches `clips/`.
  - **"Done":** the text is written from the manifest and links only clips found on disk and non-empty. The job ends `completed`, or `incomplete` with the manifest numbers it could not make (`missing`; `noMedia` for those without a recording), or `cancelled` or `failed`.
  - **Clean-up:** it removes only names the last export recorded in `.notebook-export.json`, and only names of a known-good shape (`^(clips/)?[^/\\:.][^/\\:]*$`) inside the folder, a link itself and never what it points to. It refuses to run (`unsafe_folder`) when the folder or `clips/` is a link, as in a study folder received from someone else.
  - Exercised on a synthetic 2560×1440, 60 fps recording, which gave 1920×1080, 30 fps, and a researcher's own file in `clips/` survived.
- **The page beside the clips** is `notebook.md` for now _(later `notebook.html`, the walker; below)_. The HTML page (the read-only walker in the export build) comes with Export Notebook…'s sheet.
- **P7: Re-analyse counts the notebook.** `curation_counts.py` (the CLI's `run --clean`) and `CurationCountsReader.swift` (the Mac sheet) count:
  - `notebook_quotes`: attached blocks.
  - `notebook_writing`: 1 if the notebook holds any of the researcher's writing. That is a text node, a person or tag chip, or a title or note on a quote in it, so a notebook of chips or annotated quotes still confirms.
  - Both queries are held word for word across Python and Swift by a test. The sheet's lines are "1 quote in the notebook" and "The notebook's writing", not §4.7's "about 400 words": a word count can't be taken in SQL from the stored JSON on both sides alike.
  - Swift was typechecked with `swiftc -typecheck` and its test cases are added, but the suite was not run.
- **Fixed in the writers and the check:**
  - A name in a Markdown attribution is escaped: it can come from a meeting label its owner typed.
  - A title or quote is drawn on one line, so a line break can't start a heading.
  - A tag in Slack is escaped.
  - Slack text is split at a space between lines where it can be, never inside an entity or a `<…>` link, and is measured in UTF-16 units. A split quote keeps its `> `.
  - Word drops the control characters its XML can't hold.
  - The name check folds accents and decomposed forms ("Perez" finds "Pérez"), writes a few letters plainly ("Soren" finds "Søren"), and skips the capital test for scripts with none (Arabic, Hebrew, Devanagari). Not folded: a spelled-out umlaut ("Mueller").
- **Left as is, for the owner:**
  - Word continues a second numbered list's numbers and ignores its start.
  - The name check does not read link addresses (a `mailto:` can carry a name) or tag names.
  - Extract Video Clips does not call `anonymise.py` (its own flag blanks every speaker's name, which is stricter).
  - The importer's `notebook_has_writing` (any text or any block) and the count's `notebook_writing` answer different questions on purpose: curation to keep versus writing to warn about.

### P6 video in place, 3 Dec 2026

Reviewed on Fable. It was exercised in Chromium and in WebKit (the Mac app's engine, headless through the repo's Playwright), and each review finding is fixed and pinned by a test shown to fail without it.

- **`ClipPlayer`** (`frontend/src/islands/notebook/ClipPlayer.tsx`, lazy, in the lens's chunk) plays the quote's moment under its card, on the pop-out player's `/media/…` URL. No new route.
- **Where clips show:** each evidence block from a session with a video recording gets a Show Clip / Hide Clip disclosure. The server says which sessions are sound only (`audio_only` on `/video-map`, from the file's recorded type); a client list of audio extensions had already drifted, missing `.caf`.
  - Opening a clip is saved as `clipOpen` by the window that edits. In a window that only reads, it is a view and is not saved.
  - The label says the state, and the arrow is drawn but not read.
- **Loading:**
  - **Before Play:** nothing loads, and the poster is the session's thumbnail.
  - **Play is called inside the click:** with `preload="none"`, a `src` alone loads no metadata, so waiting for it first never played. The seek happens when the metadata arrives, and native controls and focus move to the video.
  - **One recording at a time:** starting another clip releases it (`removeAttribute("src")`, `load()`), and so does leaving the clip (Hide Clip, a removed block, another lens). A release before playback began is not reported as a failure.
- **The window** is the quote's recorded start and end, padded as the clip export pads (3 s before, 2 s after). A quote with no recorded end gets a window from its start.
  - **Held:** a seek outside it comes back to it (the scrubber spans the whole recording; the whole recording is the pop-out's).
  - **The stop:** a timer from the playhead always runs, re-armed on every play and seek; the frame callback adds precision where the browser runs one. WebKit offers `requestVideoFrameCallback` but never called it, so a stop that relied on it ran on.
  - **Measured:** it stopped 4–10 ms from the end in Chromium, and at 192.00 for a window ending at 192 in WebKit.
- **Captions** are the session's own WebVTT (the pop-out's: the live transcript, the clip writer's escaping), fetched with the token and given to the player as a Blob track labelled with the response's `Content-Language`.
  - **Switched on directly:** WebKit leaves a swapped-in track `disabled`, and a disabled track never loads.
  - **Clean-up:** a Blob that arrives after the clip has closed is revoked.
- **Keys:** the player's own keys stay with it, so none reaches the report's single-key shortcuts.
- **`/media/` sends `Cross-Origin-Resource-Policy: same-origin`** (§10, N7). Nothing in the repo loads `/media` cross-origin: the review checked the SPA, the pop-out, `serve --dev`, the Mac app's pages and the export. A seek comes back as a range (206), pinned by `tests/test_media_headers.py`.
- **Not done:**
  - §10's probe 5 (a 2 GB recording with 20 clips open, click-to-frame time, web-process memory) needs a real study with video; the exercise used a synthetic 4-minute recording.
  - A check in the Mac app's own WKWebView.
- **For the owner:**
  - Captions are always on in place; the pop-out has its own on/off setting. Should the two share it?
  - Each played clip fetches its session's whole WebVTT; a per-session cache would go stale after a transcript edit.

### The report export without the notebook, and Export Notebook…'s page, 3 Dec 2026

- **The report export no longer carries the notebook.** The single-file export build inlines every lazy import, so the editor (TipTap and ProseMirror) and every language's notebook strings had ridden inside each exported report since P3: 1.74 MB against `main`'s 1.22 MB, about 164 kB more compressed. No review caught it; truing §12.1 against the export bundle did.
  - **The fix:** `vite.export.config.ts` aliases the lens's and the Quotes button's import sites to `islands/notebook/notebook.export.tsx`. The bundle is back to 1.227 MB.
  - **The guard:** `src/exportBundle.guard.test.ts` fails if any notebook module, any `@tiptap` or `prosemirror` module, or the string "prosemirror" reaches it, and was shown to fail without the alias.
- **Export Notebook…'s page** is §12.1's read-only walker (`islands/notebookPage/NotebookPage.tsx`: no editor, no strings of its own) over the renderer's intermediate form (`notebook_render.to_ir`). It is drawn from the same single-file export bundle with only the notebook's data embedded: `endpoints` is empty, so nothing of the report rides along.
  - **Boot:** `notebookPageBoot.ts` is a no-op in serve (first paint unchanged at 226.9 kB); the export build aliases it to the real boot.
  - **Two doors:**
    - `GET …/notebook/export.html?anonymise=` downloads the page alone, as `<project>-notebook.html`.
    - The share export writes it as `notebook.html` beside `notebook.md` and `clips/`, from the same manifest, so its videos are the clips beside it.
    - Naming: §12.3's `<project> notebook.html` is the folder's name to come, from the sheet's save panel. Inside `<output>/notebook/` the page is `notebook.html`.
  - **The page is the export (§12.3).** With no export bundle built (a development checkout), the job still writes the text and clips, then ends `incomplete` with `pageMissing`. Any other error building the page fails the job.
  - **Cancel:** a cancel that arrives while the page is being built is honoured; the last export stays.
  - **Captions travel in the page's data.** A page opened from disk may not fetch a `.vtt` beside it: Chromium refuses it as unsafe, and WebKit never loads it. So a clip's cues, when they were not burned in, are in the page's data and added with `addTextTrack` and `VTTCue`. The `.vtt` stays beside the clip for other players.
  - **Clip names** are percent-encoded in the page, so a `#` or `%xx` can't cut or change the path.
  - **Players:** a sound-only clip gets an `<audio>` player. A video starts at `#t=0.001` so WebKit draws a first frame rather than a blank box.
  - **A blank line** the researcher left stays a line.
  - **Title:** an untitled notebook's page takes the project's name.
  - **Checked:** opened from disk in Chromium and WebKit with no console errors. Both showed the captions (6 cues). WebKit played a clip; Playwright's bundled Chromium has no H.264 decoder.
  - **Reviewed on Fable:** no XSS through any field (a hostile page ran nothing in either engine), and nothing of the report, a hidden quote or a withdrawn name in the page. The review's findings are fixed above.
  - **For the owner:** the page is the whole export bundle with the router unmounted, about 1.9 MB for any notebook. A second, tiny entry would make it small, at the cost of a second build and guard.
- **The Swift suite was run** (`desktop/scripts/test-swift.sh`): 3,923 passed, including the Re-analyse count's cases. One failed: `SidebarOutlineDropAndRevealTests/theNewStudysIconIsVisibleWhileItsNameIsTyped`, a 47 s real-window timing test of sidebar code this branch does not touch.

### The Export menu on the Notebook lens, 3 Dec 2026

- **As the owner ruled on 3 Dec** (recorded in the mockup): on the Notebook lens the toolbar's Export menu shows **Export Notebook…** ("Self-contained HTML") first, then **Save Notebook As** ▸ Markdown…, Word…. It drops Export Report…, which stays in File. Send to Miro and Send to FigJam stay. The rows are a lazy component behind `featureFlags.notebook`.
- **Each opens one dialog** in the Export Report dialog's shape, reusing its words for what is the same thing (Remove participant names from labels, Cancel, Export). _Superseded the same day: names are the Export menu's first row, and open clips travel (commit "notebook: open clips travel with every export; names asked once, first")._
  - **Saves first:** what is on screen is saved (`notebookFlush.ts`, registered by the open lens), so an export never carries an older draft. If it can't save, it says so and exports nothing.
  - _Withdrawn 8 Dec 2026 (§12.2): the check below is gone from the dialog, the routes and `names.py`._ **The name check runs first** when names are removed, for every format. A hit stops it with "Your writing may name a participant (n places). Removing names covers labels, not what you wrote." and **Export Anyway**. It never says "clean"; a study with no names to look for is simply exported.
  - **Downloads** are plain links, as the report's: `…/notebook/export.html`, `export.md` (new) and `export.docx`.
- **Exercised in a browser with the real roster, by real pointer clicks:** typing "María" into the notebook stopped the export with the warning. Save Anyway downloaded the file, which held the sentence just typed, so the save-first ran.
- **Fixed after a Fable review:**
  - **The dialog was unusable with a mouse.** It was drawn inside the menu, and the menu closes on any press outside itself; a portalled dialog counts as outside. The first check used synthetic clicks, which send no `mousedown`. The dropdown now closes the menu on a choice and draws the dialog outside it, and a test presses inside the dialog.
  - **Cancel now cancels:** nothing downloads after a Cancel during the save or the check.
  - **The override is never the default:** after the warning, Cancel is the primary button and Export Anyway / Save Anyway sits beside it, so a double click or Return can't skip the warning.
  - **Unsent text blocks an export:** while the lens is reloading, while a failed load holds carried text, while a closed editor's text is still retrying, and while carried text is not yet merged, an export says "Your latest changes aren't saved." instead of exporting the server copy.
  - **Save Notebook As says Save:** Save, Save Anyway, "couldn't be saved".
  - **The dialog explains what it leaves out:** it carries the report's own hint (names inside quotes are not removed) and says "Clips left out" _(superseded: clips travel)_.
  - **zh-Hant** uses 匯出, as the SPA's Export button does.
  - **Small fixes:** the menu's rows load before it first opens, so keyboard focus lands on Export Notebook…; "Save Notebook As" is a group label read with its rows.
- **For the owner, from the review:**
  - **Mac parity:** the native toolbar's Export popover (`ContentView.swift`) has no notebook rows. If the Mac app hides the web toolbar, these rows are not reachable there yet. This belongs with §13's native surfaces. _Resolved 3 Dec: the popover has the rows (below)._
  - **A narrow race:** the check and the download read the saved notebook moments apart, so another window's save in between could add an unchecked name.
  - **A failed download is invisible,** as it is for the report's export.
- **Provisional, for the owner:**
  - Decision 5's answer is the plan's proposal, a hit list with Export Anyway. **Show**, marking each hit in the page, is not built: the dialog gives only the count.
  - Decision 2 (clips) does not arise here: these downloads carry no clips _(superseded: open clips now travel, as a zip)_. The share export (clips beside the page) has no sheet yet.
  - Decision 8 ("Publish") is not drawn: no Publish rows.
- **First paint** was raised 227 → 228 kB for the notebook's doors, with the measurement and reason recorded in `scripts/check-bundle-budget.py`.

### The Mac's Notebook lens row, and the branch switched on, 3–4 Dec 2026

- **Owner, 4 Dec 2026:** "if we're in a branch let's just stay there for the moment." This branch is for a beta (a `.dmg` on a beta link, or TestFlight) with the agent and the notebook on and rough, never the store or the CLI installs for now. So on this branch both flags default **on**: the SPA's `featureFlags.notebook` and the Mac's `BristlenoseFlags.notebookLens`. **Turn both off before any merge to main.**
- **The Mac rail** gains `Tab.notebook`, last after Screens (`text.book.closed`, ⌘8, or ⌘7 with Screens off), the same shape as the Discussion lens's flagged row (`f7721fa1`). Diagnostics ▸ Notebook Lens (In Progress), in the section every channel shows, lets a tester switch it off. A window showing the lens when it is switched off moves to the dashboard, as one on an unusable Screens lens does.
- **During a first analysis** the lens waits for quotes (`lens_readiness.py`, following Quotes): there is nothing to put in it before then, and its writes wait out the run anyway.
- **The route map** (`frontend/src/shims/navigation.ts`) gains `notebook`; `tests/test_tab_route_parity.py` caught its absence.
- **Checked:**
  - **Swift:** the lens suites, and the two sidebar harness tests that failed under full-suite load, all pass alone (103). Both full Swift runs had one sidebar-harness failure, a different test each time, in code this branch does not touch.
  - **Python:** 11,584 passed.
  - **Reviewed on Fable.** Its main finding (only the switch, not the lens, was limited to developer builds) is moot under the owner's ruling; the others are fixed above.
- **Not done:**
  - Running the Mac app (the owner's Cmd+R).
  - §13's menus, Format menu, Undo routing, close flush, drag probe and the native Export popover's notebook rows. _All but the drag probe built later (below)._
- **The native Export popover** (Mac toolbar) on the Notebook lens shows Export Notebook… and Save Notebook As ▸ Markdown, Word in place of Export Report…, under its own names switch, which already sat first (4 Dec 2026). It sends `exportNotebook` with the format and the names choice; the SPA opens the same dialog the web menu does. The Mac now loads the `notebook` locale namespace for these rows, so they use the web menu's own strings. Built and tested (Swift build, I18n tests, a web test of the action); not yet run in the app.

### Blocks selected and moved together, 4 Dec 2026

- **The owner's two rules** (§9.4): Shift-↑/↓ extend a selection of blocks, and one grip drags every selected block. The mockup has both (`docs/mockups/notebook-lens.gen.py`, on main).
- **A selection of blocks** is its own ProseMirror selection (`blockSelection.ts`), whole top-level blocks from an anchor to a head, as BlockNote and prosemirror-tables do it. It draws each block with the report's selection fill, survives edits around it, and one undo puts back both the order and the selection.
- **Found while building it: no grip drag had ever moved a quote.** Two faults, each enough on its own:
  - The press on a grip makes the whole card draggable, so the browser starts the drag on the card, not the grip, and the card's event filter swallowed it (measured in Chromium).
  - A drop runs the paste guard, which takes out any quote the page already holds, so a moved quote would have been inserted as nothing.

  Both are fixed. A drag over a card now reaches the page, and a drag that moves evidence always moves it (⌥ can't make a second card for one block).
- **Checked:**
  - **Chromium, a real pointer:** two selected quotes dragged by one grip land together and stay selected; a single quote moves; a drop onto the selection itself does nothing; a grip click selects its block alone; Shift-↑/↓ from a quote and from text; the order survives a reload.
  - **WebKit:** Playwright's WebKit accepts every dragover but never delivers the drop, so WebKit ran the same path with dispatched events: single and multiple moves and their undo all work. **A real drag in the Mac app is owed** (the drag probe, §13).
  - **Tests:** 9 in `blockSelection.test.ts`, one through the real lens in `NotebookLens.test.tsx`; each of the 11 fixes was undone alone and a test failed.
- **The mockup's grip moves blocks of every kind; the built editor's grips are on quotes only**, as before. A selection of blocks that holds text moves with it when its quote's grip is dragged.
- **Reviewed on Fable; fixed:**
  - **A drag that lost its card** (the server took it out mid-drag) never ended, and a later paste of a quote the page held went in as a second card. The next press, key or paste now ends it, and the paste guard stands down only for a drag that is still under way.
  - **A drag begun in a card's own text** (its title, a link) stays the card's; only a press on the grip, dragging the card, moves blocks.
  - **A window that is only reading** no longer shows the drop line or the fade.
  - **Dictation or an input method** can't replace a selection of blocks (typing already couldn't).
- **Found by that review, outside this change, and fixed:**
  - **Another window's removal of a quote never reached this one.** The lens took the server's page with a plain `setContent`, which the evidence guard refused, and then recorded the stale page as agreed. It now applies the server's page as a server change.
  - **For 800 ms after every load, and on every read-only flip, the page counted as unsaved**, because TipTap announces `setEditable` as an edit. A change from another window in that time was let go by. `setEditable` no longer announces.
  - The first commit of this work broke the type check (`affinity` on a test stub); fixed.
- **Not pinned by a test:** that ⌥ can't copy a quote by dragging (the browser drag modifiers don't reach jsdom), and the edge-of-line rule in text (jsdom draws no lines).

### The Mac's notebook menus, 4 Dec 2026 (§13)

- **Quotes menu:** Add to Notebook, which reads Remove from Notebook when every quote it acts on is in (as Star reads Unstar), and Show in Notebook, live when the focused quote is in it. They act as `n` does, on the selection or the focused quote, on the lenses of quote cards. The SPA tells the menu which (`notebook-action-state`, from a lazy `NotebookMenuState` in the notebook's own chunk, so first paint pays only its stub). No `n` key equivalent in the menu: the Quotes menu shows none for `s` either.
- **Show in Notebook** opens the lens with the quote's block selected and in view (`/report/notebook/#quote=<id>`; the hash then goes, so a reload doesn't select it again).
- **A card's right-click** gains the same two items (D12's card menu). The page reports them from each card's own notebook button, so a change made a moment ago counts.
- **File menu:** Export Notebook… and Save Notebook As ▸ Markdown…, Word…, dimmed off the lens, as the Screens rows are. **Names from here are shown**: the names question is the Export popover's (asked first, owner 3 Dec), and the dialog's name check stops before anything leaves. **For the owner:** should the File menu items ask too?
- **Format menu** (`CommandGroup(after: .textFormatting)`): Bold ⌘B, Italic ⌘I, Highlight ⇧⌘H, Heading ⌥⌘2, Move Block Up ⌥⌘↑, Move Block Down ⌥⌘↓, live on the lens. The shortcuts are the editor's own, so a key the page takes never reaches the menu twice; while a quote card's title or note has the keyboard, the menu leaves it alone. **Not built:** Add Link… and Insert… (⌘⇧I), which wait for the editor's own link and insert surfaces. _Insert… was built with the insert menu (below); Add Link… is a proposal._ _(8 Dec 2026: Heading's ⌥⌘2 and Insert…'s ⇧⌘I removed for now, with TipTap's own ⌥⌘1–6.)_
- **Move Block Up / Down** now exist in the editor (⌥⌘↑/↓, the §7.3 alternative to a drag), as the mockup has them: the selected blocks one place, or the caret's block, a heading with its section and past the neighbouring section, the caret staying where it was.
- **Strings:** `notebook.showInNotebook` and `notebook.format.*` in all 21 locales, written here from each locale's own words for "notebook" and the platforms' usual formatting terms. Worth a native read before any release.
- **Checked:** the Swift suite (3,931, with the card menu's notebook items); the menu actions, the menu state, the reveal and the Format actions in vitest, each rule mutated alone (one equivalent mutant: off a quote lens there is no focused quote, so the lens gate never changes the outcome); ⌥⌘↑/↓ and the reveal with real keys in Chromium and WebKit. **Not checked:** the menus in the running app (owner's ⌘R): that the Format menu sits between Edit and View, and that ⌘B in a quote's text on the Quotes lens still does what it did.
- **Reviewed on Fable; fixed:** a selection reaching into another block made ⌥⌘↑ throw (only its moving end is kept now); the Format menu showed empty with the lens off (the group is gated) and fired while a native field had the keyboard (its items dim then); the right-click label read an unseen selected quote as out while the action read it as in (both read the quotes load now); a Swift test depended on the machine's defaults; Turkish capitalisation, and Swedish, Russian and Ukrainian "Highlight", which read as "Select". **Open for the owner, from the review:** the two flags (the Mac's default and the SPA's build constant) must flip together, or Add to Notebook lights and does nothing; the notebook items carry no count over a selection, as Star's do; a caret in a heading moves its section, a selection of blocks moves only what it holds.
- **Quit (§4.5):** ⌘Q now asks every report page to save its notebook (`window.bnFlushNotebook`, `NotebookQuitFlush.swift`), waits at most 2 s, and asks "The notebook has unsaved changes." when one can't say saved, with Quit Anyway and Cancel. **No button is the default**, against §4.5's "Cancel (default)": the house rule (22 Aug 2026, `docs/design-decisions.md`) never puts the default on Cancel, and gives no button the default when Return must not lose work. Escape cancels. Then the API-key save runs as before. Swift tests drive real web views: a page that saves, one that says unsaved, one that never answers (the timeout decides). **Not built:** the same on closing a window (⌘W) and on switching study. _Both built 4 Dec (below)._
- **Python suite in this worktree:** 21 failures, all in `test_apple_speech.py`, `test_acceptance_matrix_synthetic.py` and one `test_preflight_whisper.py` case, from this worktree's path: its name has a space, and the tests' fake helpers start with a `#!` line naming the venv's Python, which can't hold one. Not this work: in the main checkout those 20 pass (checked 4 Dec), and the Whisper preflight case fails there too, where `ffmpeg` exits 254 on its fixture.
- **Superseded 8 Dec 2026 by the block menu:** a right-click on the page's blocks now gets one menu built by the page from what is picked (quotes, signal cards, text, several, with gaps), drawn natively on the Mac and in the page in a browser. The rules, the menus and what is built are in docs/design-notebook-margin-states.md §9 ("The right-click menu on blocks"), drawn in docs/mockups/notebook-block-menus.html. The N18 entry below is how the card menu worked before; its keyboard rule stands (the page is not told editing ended, so ⌘Z stays the page's).
- **Right-click on a quote in the page (N18):** it selects the quote's block, and the app's menu offers Star, Copy Quote, Remove from Notebook and the transcript pair (Show in Transcript, Open Transcript in New Window); Hide and Add Tag act on Quotes' cards, so they are not offered there. **A departure from N18's wording:** the page does not post `editing-ended`. The card says it is the notebook's (`inNotebookLens`, in the shared context-target contract), and the app keeps its card items for such a card although the page has the keyboard. Posting "editing ended" (the first build, reviewed on Fable) outlived the menu: ⌘Z then ran the report's undo instead of the page's, Reload Report was offered mid-edit, and the message could lose a race with the menu. Now ⌘Z is the page's however the block was selected. A quote's own fields (title, note, its words being edited) keep WebKit's text menu; a second right-click on a selected quote keeps its menu; a window only reading the notebook offers no Remove. **Not covered:** a block that is loading, hidden or gone draws no quote card, so its right-click has no card items (the grip and `n` remove it). **Needs hands:** whether WebKit's own right-click word selection hides the card items in the app.
- **Edit ▸ Undo and Redo while writing in the notebook:** the Edit menu used to drop both while report text had the keyboard. On the Notebook lens they now stay, run the editor's own history (`notebook-undo-state`, `notebookUndo`/`notebookRedo`), and dim while a quote's title or note has the keyboard (its own undo). They name the step (4 Dec 2026, `undoNames.ts`): Undo Typing, Move Block, Paste, Cut, Formatting, Remove from Notebook, in each language's own undo phrasing (`common:undo.undo.*`, 21 locales), one name per history event beside the editor's history, the first act of an event naming it (typing then a paste within half a second is one event, "Undo Typing", undoing both); where it can't be sure it reads plain Undo. Reviewed on Fable; fixed: Enter, joins and deletions were named Formatting (now only marks, attributes and wraps are), the names shifted by one each time the history hit its depth limit, an undo that undid nothing left a false Redo name, and three labels (French Couper, German Eingabe, Norwegian innliming). The newest-act-wins timeline was built later the same day (below). **First paint is now at its budget (228.0 of 228 kB):** the English undo names ship with the first page, so the next string or byte there trips the gate.
- **The format bar (§9.6),** as the mockup's `#mkFmt` draws it: a dark bar over a selection of the page's words with B, I, H and the highlighter, not in the title, not while the page is only being read. Above the selection, below it when the line is at the top of the window, over the sticky toolbar; it waits for the mouse to come up after a drag-select and follows resizes. **Pointer only:** out of the tab order and hidden from assistive technology, since Format ▸ and the keys are the keyboard path (a focusable bar took the focus from the page and vanished with it). Its colour is a new theme token, `--bn-format-bar-bg` in `tokens.css`: Vite's CSS build rewrites a `light-dark()` in bundled CSS into variables no page sets, and the bar came out transparent. Reviewed on Fable; fixed: the focus trap, the highlighter swatch's letter in dark (2.3:1), the top edge, the toolbar overlap, showing mid-drag, acting on a page that had just gone read-only, staleness on resize, pressed and hover looking alike. **Open, from the review:** H on a word in a list lifts that item out of the list into a heading (as Format ▸ Heading does); the faces B, I, H, A are the mockup's English letters in every language; the `light-dark()` rewrite will bite the next bundled stylesheet that writes one (a lint, or a build target that leaves it alone, would settle it once).
- **The insert menu (§9.2, §9.3), 4 Dec 2026,** as the mockup's popover: `/`, `@` or `#` starting a word in the page's text (never the title; a lone `#` at the start of a line waits, since "# " makes a heading). `/` offers Heading, People ›, Tag ›, Divider, matched by a word's start ("di" is Divider); People and Tag turn it into the `@` and `#` menus. `@` lists the study's people (participants, moderators, observers) and puts a person chip in; `#` lists the codebook's tags and puts a tag chip in. ↑/↓, Return or Tab, Escape (shut for that word); the editor keeps the keyboard and names the row with `aria-activedescendant`. Format ▸ Insert… (⇧⌘I) types the `/`. **Chips are drawn live** (`chips.ts`): the document keeps a speaker code and a tag id, and the editor shows the current name, so a rename reads right at once. **Not built:** Screens › (the app for screens; §17 question 3 is open). Signals › was built later the same day (below). The match count is read out once typing settles (500 ms), in Quotes search's words (`toolbar.matching`, "4 matching") through the app's one live region; "0 matching" is said too, since the menu itself then shows nothing. Strings: `insert.tag`, `insert.divider`, `insert.label`, `insert.menuItem` in 21 locales; People, Participants, Moderators, Observers and Heading reuse keys that mean the same.
  - **Reviewed on Fable; fixed:** a chip lost its code or id in a cut and paste (its attributes were never read back from the drawn chip), and the server then refused every save — a fault in the schema since chips were declared, first reachable now; chips copied as nothing in plain text (now `@name`, `#tag`); the menu opened when the caret merely landed after an old `@p` or an undo brought one back, and took Return; no flip at the window's foot, no scroll tracking, the active row out of view in a long list; Escape also ran the report's Escape; Insert… acted while a card's field had the keyboard; VoiceOver never heard a speaker's code; names loaded once (now again on a tag change and when the window comes back); people grouped by `/people`'s job title instead of the code; "# " made no heading (Heading's own rule wants "## "; a "# " rule is added, as the `#` glyph teaches); French "Étiquette".
  - **Open for the owner, from the review:** (1) a chip whose tag or speaker later goes (a deleted or merged tag, a recoded moderator) makes the server refuse every save, as evidence never does: refuse, drop it, or draw it as removed? _The server review of 6 Dec adds the likeliest case: withdrawing a participant's session leaves "@p3" in the writing, and every save after the import is refused until the chip is found and deleted._ (2) In exports a person chip reads as the code ("p2"), where the editor shows the name: right for anonymised exports, a surprise in a names-kept one. (3) A moderator's code can move when the speaker map changes, so `m2` may come to mean someone else; a person id would be stable but is new in the schema, and no chip has shipped yet. (4) Heading from "some text /" turns the whole line into a heading. (5) Tags are one flat list, so two codebooks' "trust" read alike.
- **Menu polish (§9.2, §9.3), 4 Dec 2026:** the `@` rows draw the shipped person badge, grouped by role as list groups VoiceOver names; the `#` rows and the tag chips are the shipped researcher-tag pill (`badge badge-user`) coloured as Quotes colours a tag (its group's tint, the plain badge for Uncategorised), and a tag the codebook no longer has reads "#". Full-width `／＠＃` open the menu after any character, since Chinese and Japanese are written without spaces, but mid-sentence only once a word follows and only while something matches (a full-width slash is ordinary punctuation there: "男性／" then Return is a new line); `＃` then a space makes a heading. **The gutter `+`** (`GutterPlus.tsx`): beside the block at the pointer's height, left of the evidence grip (mirrored for right-to-left), not beside the title or while a button is held; a click starts a line below holding `/`, so the menu opens there _(changed 6 Dec, below: no `/` in the text)_. It is pointer only (out of the tab order, hidden from VoiceOver), as the format bar is.
  - **Reviewed on Fable; fixed:** the `+` could not be reached at a normal pointer speed (it went when the pointer left the page, and it is drawn outside the page; a probe that jumped the pointer in one step had hidden this). It now follows the pointer across the page and a 60 px gutter, found by height, and was checked with a 30-step move in Chromium and WebKit. Also: tag pills now use the shipped class and Quotes' colouring, the menu flips above with an honest height for badge rows and group headings, and the tag chip no longer depends on stylesheet order.
  - **Second Fable pass; fixed:** a `+` could survive a read-only spell (another window's lease, a paused run) and then insert at an index the page no longer had; it went stale when the page moved under a still pointer (a clip opening above); it could sit under the sticky toolbar or over a sidebar in a narrow window (it now shows only where its block's first line can be seen, inside the centre column, and not at all when there is no room); it blinked off in the margins between blocks (a margin now belongs to the block above). The match count said "0 matching" at every pause through a CJK paragraph after one mid-sentence full-width mark, now silent. Checked in Chromium and WebKit at 1280 and 820 px.
  - **Not ours:** WebKit logs "ResizeObserver loop completed with undelivered notifications" when Edit Here takes the lease: the report layout's own observer (`SidebarLayout.tsx`) re-measures as the banner goes. Harmless (delivered a frame later) and app-wide.
  - **Open for the owner:** ~~a `+` whose menu is dismissed leaves its `/` on the line (Notion leaves it too)~~ _(ruled 6 Dec, below)_; the `+` on list items starts a paragraph below the whole list, not a new item.
- **The `+` types nothing (owner, 6 Dec 2026):** "if you just type you would expect the normal behaviour to just add body copy text, but you keep the / as a prefix". The `+` now starts an empty line with the menu open on it and a grey `/` drawn as a hint, never text (`insert-menu.css`, a class from the menu's plugin). Typing writes ordinary text and closes the menu; typing `/` opens it as usual. No row is chosen until an arrow is pressed, so Return there is a new line, as on any empty line. From that line People, Tag and Signals open their lists in place, with nothing typed, so closing one leaves the line empty (Tag used to type a `#` at the start of a line, which waits for "# ", and showed no list). The menu stays open only while the line is an empty plain paragraph: Heading turns it into a heading and closes it.
  - **Reviewed on Fable; fixed:** Heading left the menu open on the empty heading; Signals › still typed a `/` that Escape left behind; Tag from the line was a dead end; Return on the untouched line took Heading. Checked in Chromium and WebKit.
- **Newest act wins (§13), 4 Dec 2026** (`undoTimeline.ts`, `undoClock.ts`): one counter stamps every act in both histories as it happens. The page's events are stamped in `undoNames.ts` (made, undone, redone). The report's `UndoStore` acts are stamped when pushed while the notebook is open, and when ⌘Z here undoes or redoes them, with "done" and "undone" kept apart (`undoTops()` is the store's one new export, read-only). A card act, and its undo or redo from here, closes the page's current history event, so typing never runs on into one event across it. ⌘Z undoes the higher stamp and ⇧⌘Z redoes whichever was undone last, wherever the focus is:
  - **Page focused** (browser or Mac): `NewestUndoKeys`, ahead of the history's own keys.
  - **A card's button focused, in a browser:** a capture listener on the lens, which claims the key before `UndoSync` would take it for the report's stack alone.
  - **On the Mac:** the Edit menu's Undo belongs to the notebook on its lens whether or not the page is being written in (`notebookOwnsUndo` in `MenuCommands.swift`), and names the act from whichever history holds it ("Undo Star", "Undo Typing"). A native field being edited, or a sidebar removal waiting, keeps the report's items.
  - **Ordering rules:** only acts made on this page are on its timeline (§13 names the cards here). An act from before the page opened (a rename, a hide on Quotes) is not undone from it, where nothing would be seen to change; leave the lens to undo it. A page only being read takes no undo of its own text, but its card acts still undo. A card's title, note and quote words keep their own undo.
  - **Reviewed on Fable; fixed:**
    - A card undo whose write failed came back as the newest act, ahead of typing done meanwhile; stamps are now taken where ⌘Z runs, not read from the store's moves.
    - Going read-only left Edit ▸ Undo naming the typing while it would undo a star.
    - A card's quote words, being edited, did not count as a field.
    - The menu was dimmed while the page loaded although an act from another lens was undoable there; settled by the rule above, so the lens is consistent.
    - Typing within half a second either side of a star was one event.
  - **Checked:** 11 timeline tests and three through the lens; every mutant killed but one equivalent (`>=` for `>`: stamps are unique, so no tie can occur); the real browsers in both orders (type then star, star then type) from the button and from the page; the Swift suite (3946).
  - **Open for the owner:** the two histories keep their own redo rule. A new card act ends the report's redo branch, but not the page's, and typing ends neither the other's. One timeline could mean any new act ends all redo.
  - **First paint is at 227,970 of 228,000 bytes:** the next byte there trips the gate. Moving the page's own undo names (Typing, Move Block, Paste, Cut, Formatting) out of `common` into `notebook` would give back a little.
- **Signal cards (§5.2, §6.1, §9.2), 4 Dec 2026,** on the proposed answer to §17 question 11 (a quote on a signal card is not thereby "in the notebook"):
  - **Reference and creation:** `{kind: "signal", codebook, key}`, the key being the lens's own `source|location|group`; a key alone repeats across codebooks. `POST /notebook/blocks` makes one only for a card the Signals lens shows now (`no_signals` before the study has a report, `not_found` otherwise). A second add is `already_in_notebook`, and a removed card comes back with its title and note. The block has no quote row, so Quotes' Add to Notebook stays truthful.
  - **Resolving:** `grounding.signal_cards` reads the last completed snapshot once per call, less what no longer counts (`filter_snapshot_to_counted`, as the lens reads it), and calculates nothing. A card gone since (recoded, or every quote on it hidden) is `gone` (`signal_gone`); no report is `unavailable` (`no_signals`); a hidden quote leaves the card, as in the lens.
  - **In the page:** the lens's own `SignalCard`, loaded when a notebook first shows one, on the lens's own data through one shared adapter (`utils/signalAdapt.ts`, which the lens now uses too). The card's place sits above it, because the lens heads its page with the place, not the card; the mockup draws it inside the card, so this wants your eye.
  - **The way in:** the insert menu's Signals › (the row is the lens's own name), listing the study's cards by place and label. Choosing one makes a detached block and puts it where the trigger was, in place of the empty line or after the line, mapped through any typing meanwhile, and selected. A card already in the page moves there instead.
  - **Outputs:** Markdown, Word, rich text, Slack and the page carry the card as the lens heads it ("label · place"), its finding's title, and its narrative **as the lens shows it**: the model writes "claim || evidence", and once a card has evidence assertions (or had them before a hide) the lens shows the claim alone, because the evidence half was written over every quote, a hidden one included. With the researcher's title and note. The quotes are left out: which four a card shows is the lens's editorial choice (`selectQuotes`), not repeated in Python. The name check stays on the researcher's own words, as it does for quote text.
  - **Reviewed on Fable; fixed:**
    - Exports carried the whole narrative, with its `||`, where the lens shows the claim alone.
    - A card removed and added again lost its title and note: the page drew blanks and the next save wrote them (the server's answer now carries both).
    - A sync whose read was in flight dropped a card placed meanwhile.
    - Going read-only during the add, an unexpected failure, or a re-analyse since the page opened failed silently; now it is said, or the analysis id is read again once.
    - Duplicate row keys when two places share a label.
  - **Open for the owner, from the review:**
    1. **Live or frozen:** a re-apply of a codebook stores a new report under the same key, so a card's finding and quotes can change under the title and note written about the old one, with no notice. Live, as the lens is, or should the block record its report and say when it moved?
    2. **Names in outputs:** the finding and narrative are the model's prose over transcripts, outside the name check and `shown_name`, as quote text is. Check the claim at least?
    3. **Cost:** each read of a notebook with a signal decodes the snapshot and walks the study's quotes. That is fine at 10 to 20 interviews; a cache keyed on the report and the hides could follow.
    4. **One disclosure for both:** the card's working (its metrics) opens on every card of that signal, in the lens and the page alike. Is that one card, or a leak?
    5. **Keys on labels:** two places sharing a label in a codebook share a key, in the lens and here alike.
  - **Not built:** Add to Notebook on the Signals lens's own cards. **Drawn as a proposal** (`docs/mockups/notebook-signal-add.html`, 4 Dec 2026), on the lens's own card captured from the running app. It is the quote card's button, beside the chip in the gutter the chip's float already keeps, so the card does not reflow; an alternative in the footer. Its frames cover the card at rest, under the pointer, in the notebook, open, narrow, right to left and dark. Reviewed on Fable and redrawn: the first draft moved the card's working beside the chip, reflowed every headline, indented a narrow card's chip, and claimed an `n` key Signals does not have. It waits for your yes, with four questions.
  - **New strings:** `blockLabelSignal` (VoiceOver's name for the block) and `signalNotAdded`, in 21 locales, each with that locale's own word for Signal from the app.
- **Closing a window (⌘W, the red button), 4 Dec 2026** (§4.5): `NotebookCloseGuard` stands in front of SwiftUI's window delegate and holds a close only when the notebook may have unsaved text: the page says so (`notebook-save-state`, the same answer ⌘Q's flush gives, so text still retrying after a lens switch counts), or the window is on the Notebook lens, where the last keystroke can beat that message. Then the page saves (2 s at most) and the window closes, or an alert asks ("The notebook has unsaved changes." · Close Anyway · Cancel; no default button, by the house rule). Every other close is untouched, and every other delegate message passes to SwiftUI's own; on close the guard hands the delegate back. Reviewed on Fable, with a SwiftUI probe on macOS 27 showing SwiftUI tolerates the wrap; fixed: the unsaved signal was narrower than ⌘Q's (lost retrying text), a held close kept the window alive and could reach a gone delegate (a crash), two ⌘Ws stacked alerts, a close that never reached the guard waved the next one through. **A study switch** (4 Dec 2026): a new study builds a new web view, so the page being left, when its notebook may have unsaved text, is kept alive until it has saved (2 s at most), asked at the very start of the switch, before the window's mirror of what the page said is cleared; if the switch would stop that study's serve (leaving for a folder or nothing), the stop waits for the save; a quit in the meantime asks that page too. A failure is logged, not asked: the window has already moved on (an owner question: should the switch wait, as a close does, so there is a window to ask in?). Reviewed on Fable with a SwiftUI probe; the first build of this never ran on a real switch (the mirror was cleared before the old page was torn down) and would have saved to a stopped serve. A language change reloads the same page: the notebook saves first there too. **Known:** a page whose save never answers keeps its web view until it does (WebKit can't cancel the call). **Not covered:** closes made by code (`dismissWindow`, removing a project), which never ask the delegate; the page's own save as it unloads is all they get. **Needs hands:** full screen, tabs, macOS 15. The notebook's three bridge messages moved into its own lazy chunk (`notebookBridge.ts`): the first-paint budget was reached.
- **Still owed in §13:** the drag probe, the Publish sheets, Add Link… (the link field). **Add Link… is drawn as a proposal** (`docs/mockups/notebook-add-link.html`, 4 Dec 2026): the format bar's link button and Format ▸ Add Link… (⌘K) open one field under the selected words, with a focus contract, the strings to write and four questions. It was reviewed on Fable and fixed: the row wraps in long locales, the focus contract was written out, and Remove Link is in the menu. Nothing is built until you say yes. **The drag probe is ready to run** (`experiments/notebook-drag-probe/`): a standalone app with its own bundle id, built and launched on macOS 27 on 4 Dec 2026. A pointer drag needs a hand, or a computer-use grant for the probe; the README has the minute's steps.
- **Mac walk after ⌘R** (this branch, default scheme; the flags are on). What to try, and what should happen:
  1. **Notebook tab:** type a line. Edit ▸ Undo reads "Undo Typing". Format ▸ Bold (⌘B) and Heading (no key since 8 Dec) act on it.
  2. **Newest act wins:** star a quote card in the page; Edit ▸ Undo reads "Undo Star". ⌘Z unstars it and keeps the line, the next ⌘Z takes the line. Do it again with the caret in the page and with nothing focused: the same.
  3. **A card's title:** type in it. Edit ▸ Undo dims, and ⌘Z undoes the title's own text.
  4. **Moving blocks:** drag a quote by its grip, and it lands. Select two blocks with ⇧↓ and drag the one grip: both move. ⌘Z reads "Undo Move Block" and puts them back. ⌥⌘↑ and ⌥⌘↓ do the same without a drag.
  5. **Insert:** `/`, `@` and `#` open the menu; VoiceOver says "N matching"; the gutter's `+` starts a line with the menu open; Format ▸ Insert… types the `/` (no key since 8 Dec).
  6. **Right-click a quote in the page:** Star, Copy Quote, Remove from Notebook, and the transcript pair.
  7. **Quotes lens:** Quotes ▸ Add to Notebook on a selection, then Show in Notebook. The block is selected and in view.
  8. **Leaving with unsaved text:** type and at once press ⌘W, then (in a new window) ⌘Q, then switch study. Each time the line is there when you come back, with no question asked.
  9. **File ▸ Export Notebook…** on the lens, dimmed off it.
