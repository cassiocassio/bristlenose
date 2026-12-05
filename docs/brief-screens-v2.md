# Brief: Screens lens v2 — the screengrab's size, a quote grid, and a density of its own

Written 5 Dec 2026, for the session that builds it on a branch of its own. The design is decided and
recorded in `docs/design-screens.md` §2 (the bullet "The screengrab's size: a guess from its text,
then the researcher's drag", and its "density control" sub-bullet); the playable mockup is
`docs/mockups/screens-shot-zoom-grid.html`. This brief is the build plan and the context the design
doc does not carry. Read the design bullet and open the mockup before anything else.

## What ships first, on `main`, and is not this work

The owner, 5 Dec 2026: the next shipping version carries the stacking fix; everything below
("v2") goes to a branch.

- `c443f3fe6` — floating cards carry their own paper (Focus Mode's dissolve could make stacked
  cards see-through), **and** spill is the default layout: a full column keeps what fits beside the
  screengrab and sends the farthest cards to the band below, so no card covers another. The four
  older layouts (cascade, cascade with strip leaders, run long, beside the list) stay for a debug
  build only, behind a Layout menu (`isDebugBuild()`, `frontend/src/utils/debugBuild.ts`;
  `WebView.swift` injects `__BRISTLENOSE_DEBUG_BUILD__` under `#if DEBUG`).
- `54fc92175` — the review's fixes to spill (a low card rises instead of spilling, the spill holds
  while a margin card is being edited, wrapped band leaders route round the cards above).
- `83fb73e6f` — the owner: the four debug layouts stay for good.
- Open and not v2's to settle: `COLUMN_W` still reserves `MAX_STAGGER` (24px) per column for the
  cascade's offset. v2 redefines the column unit anyway (below), so settle it there.

## The problem v2 solves

A screen with no linked quote has no side column, so the screengrab takes the whole stage width and
every quote drops into the list underneath. On a big window that is an over-zoomed screengrab and
quotes nowhere near it (the owner's IKEA screenshot in the Mac app, 5 Dec: "over-zoomed into and
quotes underneath and not around the side"). Today the screengrab's width is simply what the
columns leave (`.screens-shot img { width: 100% }` in a `minmax(0, 1fr)` track); nothing caps it,
and the lens does not know the recording's size at all.

## What v2 builds (decided; numbers in the design doc)

1. **A body-text measurement per screen version, from the OCR the index already holds.** No device
   detection: a recording's pixels cannot tell a 2× Mac from a 3× iPhone, Windows at 150% or a
   Teams call that resampled any of them into 1080p, and the researcher may analyse on another
   screen. The character-weighted median OCR line height, as a fraction of the frame height,
   anchored on the recording and moved by a screen with ten or more lines by at most a third; too
   few lines takes the recording's figure; no text means at most one recording pixel per CSS pixel.
2. **The quote grid and the first guess.** A column is a card plus a gutter. The screengrab's
   width is the stage less 0–3 columns; the first guess picks the fewest columns that hold every
   quote while keeping the page's body text between **8.5 and 14px** on the researcher's screen
   (8.5 is the legibility limit; the owner chose it over 11 because the screengrab is usually a
   reminder and reading every word is the exception). Spare room above 14px becomes quote
   columns. If even one column takes body text under 8.5, no columns: full width, quotes underneath.
3. **A corner drag** on the screengrab that snaps to whole columns, with **no** text-size limit in
   either direction (an aide-memoire of a site open on another monitor, or the only copy of a
   participant's SQL). Kept until the screen is returned to automatic.
4. **A Screens density of its own**, as the Quotes lens has in its Display menu but with its own
   value and numbers: quote text 11–15px, today's 13 in the middle. The card widens with its text
   to keep about eight English words a line. A density change keeps the researcher's column count
   and the screengrab gives or takes the difference; the corner then snaps to the new column width.

## Decide with the owner before building (each is open in the design doc)

1. **Which corner carries the grip.** The mockup uses bottom-right (the columns' side, so the edge
   the columns hang from is the one that moves). The owner first said bottom-left.
2. **Where a drag is remembered.** The mockup's guess: per screen, on the server. Not
   `localStorage`: the Mac app clears it at quit (`frontend/CLAUDE.md`, persistence gotchas).
   Per screen or per screen version; and whether it joins the existing arrangement store
   (`PUT …/screens/arrangement`), which today means "custom" for the whole board, or a field of
   its own (likely: the size is not a card arrangement).
3. **Cards for lines on the left half of the page.** Today `lr` mode puts them in a left column.
   If every column is on the right, their leaders cross the screengrab.
4. **Where the density control lives.** The Quotes lens's Display menu is web (`DisplayMenu.tsx`)
   plus a native Mac popover (`desktop/…/QuotesToolbarControls.swift`, `DisplayPrefs.swift`). The
   Screens lens has no Display menu yet. Mockup first (`/bn-mockup`, bn-accurate), owner approval
   before building any new UI (`docs/design-control-labels.md` applies).
5. **How the debug layouts relate to the new grid.** They were kept for good as a comparison bench;
   decide whether they take the new screengrab sizing too, or keep today's.

## Measurements already made (don't redo; extend if needed)

- **Recordings in the trial runs** (ffprobe): Mac Screen Recording 3456×2234 (16" retina);
  Teams/Zoom 1920×1080; older Zoom 1280×720; phone clips 640×360. The screen index stores frames
  scaled to at most 1920 wide (`screen_text/index.py` `MAX_WIDTH`, `scaled_size`), and its `size`
  field is the scaled size, not the source.
- **OCR line heights** (character-weighted p50, as % of frame height): Teams/Zoom 1080p 1.6–1.9%
  (17–20px of 1080); Mac retina 1.4–1.6% (35px of 2234). Per screen within one recording, p10–p90
  within about ±15% (project-ikea s2 17.1/19.5/20.0px; again s2 16.7/17.1/19.8; again s3
  18.4/20.0/23.5, in index pixels). Unweighted, one IKEA hero screen read 42px against 21.6px
  weighted. Episodes are in `<output>/.bristlenose/intermediate/screen-text/s<N>.json`: each has
  `text`, `box` [x, y, w, h] as fractions of the frame, and `runs` [[t0, t1], …]; `moments` are
  the times the screen changed.
- **Words per line** (100 English trial-study quotes, the Mac's system font, line-height 1.45):
  today's Screens card holds 7.5 at 13px in a ~243px text column; the Quotes lens card 9.2. Eight
  words a line needs a text column of 19.8 × the text size (224px at 11, 258 at 13, 292 at 15);
  the card adds 96px (padding 12 + 32, timecode 46, gap 6). The mockup's `cardW(px)` encodes it.

## Code map

- `frontend/src/islands/screens/layout.ts` — `CARD_W`, `COLUMN_GUTTER`, `MAX_STAGGER`, `COLUMN_W`,
  `MIN_SHOT_W`, `WIDE_STAGE`, `ONE_COLUMN_STAGE` (all derive from `CARD_W`; density makes it a
  variable), `stageMode` (hysteresis), `edgeFor`, `boardColumns`, `placeColumn`, `composeBoard`
  (spill, `hold`), `BoardLayout`, the arrangement intents (`Intent`, `intentFromRect`,
  `rectFromIntent`: relative to the screengrab, so they scale with it), `placeLanes`.
- `frontend/src/islands/screens/ScreensLens.tsx` — `measure()` (stage and shot geometry, `geo`),
  the after-every-render layout effect that must settle (`setLaid` only on change), `autoSpots`
  (Tidy), the custom arrangement (`arrangementFor`, `write`, undo), live-resize scaling
  (`utils/liveResize.ts`), the debug Layout menu in `.screens-sub`.
- `frontend/src/islands/screens/screens.css` — the board grid (`cols-r`, `cols-lr`, with
  `--screens-col-w`), `.screens-shot`, the card typography (`.screens-stage .screens-card
  .quote-body` at `--bn-text-label`), `.screens-loose` (the list).
- `frontend/src/islands/screens/screenModel.ts` — `stillUrl` (the still is fetched at a width,
  capped at 1600 by the server).
- `bristlenose/server/routes/screens.py` — `ScreenTab` (add the measurement here), `render_still`,
  `_STILL_MAX_W`, the arrangement routes. The export classifies `/screens/arrangements` as
  lens-only (`routes/export.py`): check what an export of the Screens lens needs, and that
  `tests/test_serve_export_coverage.py` still passes.
- `bristlenose/screen_text/index.py` — where the episodes come from; `probe_size`.
- The Quotes density, the pattern to follow: `frontend/src/contexts/DisplayPrefsStore.ts` (a
  continuous 0–1 value, `storePref` mirrored to the Mac), `bristlenose/theme/organisms/display-prefs.css`.

## Rules that bite here

- New UI waits for a mockup the owner approves; reuse existing patterns (feature-flags doc,
  control-labels doc). New strings go into all 21 locales (`bristlenose/locales/`); the debug
  Layout menu's English-only labels are the exception, because no researcher sees it.
- jsdom lays nothing out: put the arithmetic (the estimator, snap widths, the first guess, the
  card width for a density) in pure functions in `layout.ts` and test them there; the lens tests
  can only check wiring. Mutation-prove each fix (`CLAUDE.md`, tests section).
- Never use the preview tools to QA Bristlenose. Human QA is `serve --dev` in the owner's browser
  and the Mac app's debug build (the bundled sidecar must be rebuilt to show frontend changes).
- Commit only owned paths (`git commit -F- -- <paths>`): other sessions share the checkout.

## State of `main` when this was written (5 Dec 2026, about 23:10)

- HEAD includes the shipping work above and the design commits `e37b973bb`, `a4a2ad674`,
  `7a2959999`. Not behind `origin/main`; 16 commits not pushed (several from other sessions).
- Gates at HEAD (with other sessions' uncommitted work in the tree): ruff, mypy and `tsc -b`
  clean; pytest 11,806 passed, 5 skipped, 10 xfailed; vitest 4,442 of 4,444 passed on a quiet
  machine, the one failure `TranscriptPage.test.tsx`, which passes alone (twice) and was last
  changed 2 Dec: load-dependent, not this work. Run alongside pytest, vitest failed 5 files,
  `ScreensLens.test.tsx` among them, all passing alone: don't run the two suites at once.
- The working tree holds other sessions' uncommitted work (desktop Swift, `DiscussionLens`,
  `TODO.md`, `.claude/launch.json`, untracked mockups and `experiments/spy/`). Branch from a
  commit, never carry the working tree over.

## What done looks like

The four parts built behind the owner's answers to the five questions; the pure functions tested
and mutation-proved; the lens wiring tested; the design doc updated from "decided, not yet built"
to what shipped; a human-QA list for the owner (several window sizes, a Teams capture, a Mac
retina capture, a phone capture, a code-heavy screen, a screen with one quote and one with sixty).
