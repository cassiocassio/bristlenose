# CSS Component Reference

Per-component documentation for the theme CSS files. Read this when modifying specific CSS components. For the overall design system architecture (tokens, dark mode, atomic layers), see `CLAUDE.md` in this directory.

## Toolbar button styling

All toolbar controls use the shared `.toolbar-btn` round-rect atom from `atoms/button.css`. Controls with additional behaviour (dropdowns, toggles) use dual classes:

- Codebook: `class="toolbar-btn"` (plain)
- Tag filter: `class="toolbar-btn tag-filter-btn"` (dropdown)
- View switcher: `class="toolbar-btn view-switcher-btn"` (dropdown)
- Copy CSV: `class="toolbar-btn"` (plain)

Shared child elements: `.toolbar-icon-svg` (SVG icon), `.toolbar-arrow` (dropdown chevron). Three-state border: rest (`--bn-colour-border`) → hover (`--bn-colour-border-hover`) → active (`--bn-colour-accent`).

**Design rationale**: the dual-class pattern keeps the base button visual consistent across all toolbar controls while allowing dropdown-specific overrides (arrow positioning, active states) without class name collisions.

## search.css (molecule)

Collapsible search filter in the toolbar. Designed to be unobtrusive when inactive (just a magnifying glass icon) and expand inline when clicked, keeping the researcher's focus on the report content.

`.search-container` (flex, `margin-right: auto` for left alignment), `.search-toggle` (muted icon, accent on hover), `.search-field` (relative wrapper, hidden until `.expanded`), `.search-input` (right padding for clear button), `.search-clear` (absolute right inside field, hidden until `.has-query`, muted ×, accent on hover). `.search-mark` (highlight background via `--bn-colour-highlight`, 2px radius).

## tag-filter.css (molecule)

Dropdown filter for quotes by user tag. Lets researchers focus on specific tags they've applied, filtering the report to show only quotes with those tags. Essential for iterative analysis — researchers tag quotes across sessions, then filter to see all quotes for a given tag.

`.tag-filter` (relative wrapper). The tag filter button uses dual classes `toolbar-btn tag-filter-btn` — shared round-rect from `atoms/button.css`, dropdown-specific overrides in this file. SVG icons use `.toolbar-icon-svg` and `.toolbar-arrow` (shared toolbar classes). `.tag-filter-label` (inline-block, text-align right, min-width set by JS for layout stability). `.tag-filter-menu` (absolute dropdown, right-aligned, `z-index: 200`, `max-height: 32rem`, width locked by JS on open). `.tag-filter-actions` (Select all · Clear row), `.tag-filter-search` / `.tag-filter-search-input` (search field, only shown for 8+ tags, placeholder "Search tags and groups…"). `.tag-filter-group` (tinted background container for codebook groups, `border-radius: var(--bn-radius-sm)`, background set inline via `var(--bn-group-{set})`). `.tag-filter-group-header` (uppercase group name label inside tinted container). `.tag-filter-item` (flex row: checkbox + badge + count), `.tag-filter-badge` (design-system `.badge .badge-user` with ellipsis truncation at `max-width: 16rem`, codebook colour applied inline), `.tag-filter-item-muted` (italic for "(No tags)"), `.tag-filter-count` (right-aligned, muted, tabular-nums). `.tag-filter-divider` between "(No tags)" and user tags. Ungrouped tags appear first as flat items; codebook groups follow with tinted containers. Search matches both tag names and group names.

## tag-overview.css (molecule)

The tag sidebar's summary line and the AutoCode overview it opens (`TagOverview.tsx`; `docs/design-autocode-landing-plan.md` Phase 6, D17; mockup `docs/mockups/tag-sidebar-autocode-histogram.html`). A researcher sees at a glance how a codebook's proposals sit against its lines, and reaches Review without leaving Quotes.

`.tag-sidebar-subtitle.tag-overview-line` (running text, not flex: the translation's own spaces separate its words, so a particle such as Korean 의 is never split from its count; two classes to win over `sidebar.css`'s subtitle, keeping its 0.85rem left inset, which lines up with the chart and the codebook chevrons). `.tag-overview-summary` (the disclosure: chevron and words, a 24px-tall hit box by padding and matching negative margin, no sideways margin), `.tag-overview-chevron` (rotates when `aria-expanded="true"`), `.tag-overview-after` (the words after the link, a pointer-only second target), `.tag-overview-split` (the codebook count, a `.tag-filter-action`), `.tag-overview-review` (`| Review`; `aria-disabled="true"` while a first apply codes draws it muted). `.tag-overview-body`, `.tag-overview-book` / `.tag-overview-book-name` (split view). `.threshold-histogram--overview` (`ZoneHistogram`: 34px, bands stacked excluded · tentative · accepted from the bottom, bars only, height transition for the one rescale at a run's end, off under reduced motion) with `.threshold-histogram-tick` scoped under it. `.tag-overview-tally` with `.tag-overview-n--acc` / `--ten` / `--exc` (numbers in `--bn-colour-positive-text`, `--bn-colour-warning-text`, muted: 4.5:1 as small text). Under `.tag-solo-active` the body dims with the line.

## editable-piece.css (molecule)

A generated card made the researcher's own, in the notebook (owner, 8 Dec 2026; `docs/design-notebook-editing-generated.md` §0, §6). Any card opts in: the signal card first, a discussion item next.

`.bn-pieces` (the card's container; `.bn-pieces-editable` when the notebook can be written), `.bn-piece` (one removable piece: under the pointer it is outlined, innermost only), `.bn-piece-remove` (its ×: the badge's own glyph, size, red and corner, one piece at a time; pointing at it tints the piece), `.bn-piece-text` (words editable where they stand on a click, no field drawn round them), `.bn-piece-going` then `.bn-piece-closing` (the dissolve: fade and blur while `frontend/src/utils/dissolve.ts` draws the dust, then the card closes over the gap), `.bn-piece-arriving` (a piece put back by undo or Revert), `.bn-piece-revert` (the card's one Revert, the quote card's `.undo-btn` in the top right corner). Reduced motion: no dust, a short fade, an instant close. Behaviour: `frontend/src/islands/notebook/CardPieces.tsx` (`CardPieces`, `Piece`, `PieceText`); the block's version: `cardVersion.ts`, stored as `notebook_blocks.card`.

## block-frame.css (molecule)

**Role:** shows which blocks of writing are selected (the Notebook lens: a card picked by its grip, or blocks selected together with Shift-arrows), and is what that selection looks like while it is dragged, so a drag never starts with a change of look. **Purpose:** a block can hold a quote card, which must keep looking like a quote card, so the frame is drawn as its own element behind the block, never as a style on it. Owner, 6 Dec 2026.

`.bn-block-frame-host` (positioned and isolated: its frame layer sits behind its text, above the page), `.bn-block-frame-layer` (made by the drawing code, `aria-hidden`), `.bn-block-frame` (one per block: the selection fill, a 1px hairline, the smallest radius, standing off the text by the bleed). `[data-joined-start]` / `[data-joined-end]`: the frame meets its neighbour half way across the gap between their blocks, with square corners and one shared hairline, so in a run of three the middle frame has four square corners. `.bn-window-inactive` swaps in the inactive fill. `.bn-block-frame--lifted` adds only the lift.

Placed by `frontend/src/utils/blockFrames.ts` (`frameBoxes`, `drawBlockFrames`), because a frame has to reach across its block's margins, which CSS cannot read; the notebook calls it from `blockSelection.ts`. Tokens: `--bn-block-frame-fill`, `-fill-inactive`, `-keyline` (the dialogs' hairline), `-radius` (`--bn-radius-sm`), `-bleed` (`--bn-space-sm`), `-lift` (the dialogs' drop shadow), all aliases of existing tokens. The grip lab (`docs/mockups/notebook-grip-lab.html`) compiles the same placement code in, and its lifted card wears the same tokens; `experiments/notebook-grip-lab-checks/frames.cjs` measures both.

## badge.css (atom)

Badge base, sentiment variants, AI/user badge variants, animations.

- **`.badge`** — base: inline-block, mono font, small padding, neutral background. Weight `--bn-weight-mono-tag`: 460 in the light appearance, 400 in dark, the same for every tag (`docs/design-monospace-roles.md`)
- **Sentiment variants** (`.badge-frustration` … `.badge-confidence`) — 7 research-backed sentiments with distinct bg/text colours from tokens
- **`.badge-ai`** — AI-assigned badges. Hover reveals `::after` delete circle (red `×` on white chip, `var(--bn-colour-danger)`). `body.hide-ai-tags .badge-ai { display: none }`
- **`.badge-user`** — user tags. Dark-on-light (light mode), white-on-saturated (dark mode). Codebook colour via inline style. `.badge-delete` positioned same as AI `::after`, red `×` (`var(--bn-colour-danger)`)
- **`.badge-add`** — dashed ghost button for adding tags. Accent on hover
- **`.badge-proposed`** — autocode-proposed tags. Dotted border, still at opacity 72% at rest; pulses (`bn-proposed-breathe`, 3s, opacity 50–78%); line, opacity and pulse are the `--bn-tentative-*` tokens in `tokens.css`, shared with the review dialog's tentative counter and row tag, tuned at `/report/keyline-lab` only while `:root[data-autocode-tentative="pulse"]`, then calms to the still outline over 30 s under `"calm"` (D8 of `docs/design-autocode-landing-plan.md`; the playback store sets the attribute). No pulse under reduced motion or `data-analysis-animation="off"`. Opacity 100% on hover. `position: relative` for pill positioning
- **`.badge-action-pill`** — floating `[✗ | ✓]` pill above proposed badge. Absolute positioned at delete-circle location (`top: calc(-0.3rem - 1px)`), `✗` aligns with delete `×`, `✓` hangs right past badge edge. 16px compartments, `border-radius: 8px`. `opacity: 0` → `1` on badge hover. Shadow matches delete circles
- **`.badge-action-deny`** — pill left compartment (`✗`). Red (`var(--bn-colour-danger)`), `#fef2f2` bg on hover
- **`.badge-action-accept`** — pill right compartment (`✓`). Green (`var(--bn-colour-success)`), `#dcfce7` bg on hover, `border-left` divider
- **`.badge-accept-flash`** — 0.4s brightness burst (`filter: brightness(1.35)` → `1`) on newly accepted badge. Applied by React `QuoteCard`
- **`.badge-removing`** — fade-out + scale-down (0.15s). Used by `animateBadgeRemoval()` in `badge-utils.js`
- **`.badge-appearing`** — fade-in + scale-up (0.15s). Opt-in by callers
- **`.bn-new-badge`** — the "New" marker after a new section/theme heading (React `NewBadge`). A chisel-tip highlighter drawn as a clipped `::before` behind the word (`--bn-colour-new-ink`, `-ink-pool`, `-ink-streak`); the word is `--bn-colour-new-highlight-text`. The stroke's ends are `--bn-new-from` / `--bn-new-to` (0..1), written inline by `NewBadge` from the scroll position (`inkStroke()` in `utils/newMaterialBadge.ts`); unset, the stroke is whole. `[data-dismissing]` plays `bn-new-discharge` (`--bn-new-discharge-duration`, 277 ms), the RC-through-an-LED curve shared with the Contents dot. The dot itself is in `organisms/sidebar.css`: `.toc-new-dot` (7 px, `--bn-new-dot-size`, inside the row on the right, inset `--bn-space-sm`; `[data-state="out"]` plays `bn-new-dot-discharge`) on a `.toc-link.toc-link-new` row, which reserves the dot's room. Decisions: `docs/design-curation-persistence-plan.md` §3c
- **`.badge-bulk-flash`** — blue `box-shadow` ring pulse (0.8s, asymmetric: 0.2s in / 0.6s out). Applied by `closeTagInput()` in `tags.js` during bulk tag commit. Uses `--bn-selection-border` token for consistent selection-associated colour in both themes
- **Colour unification** — all delete/deny `×` circles use `var(--bn-colour-danger)` (red). This applies to `.badge-ai::after`, `.badge-user .badge-delete`, and `.badge-action-deny`. Previously delete circles were grey (`--bn-colour-muted`)

## toggle.css (atom)

On/off icon buttons extracted from `button.css` and `hidden-quotes.css` (Round 2 CSS refactoring). Groups all toggle-style buttons together — star, hide, and toolbar toggle.

- **`.star-btn`** — absolute positioned (top-right, `right: 0.65rem`), icon-idle colour, accent on hover. React: `Toggle` component with `className="star-btn"`
- **`.hide-btn`** — absolute positioned at `right: 2rem` (between star at `0.65rem` and pencil at `3.35rem`), eye-slash SVG icon, `opacity: 0` by default → 1 on `blockquote:hover` / `.bn-focused`. React: `Toggle` component with `className="hide-btn"`
- **`.toolbar-btn-toggle`** — binary active/inactive state for toolbar buttons (AI tag visibility). `.active` class adds accent border + colour; `:not(.active)` shows muted. React: `Toggle` component with `className="toolbar-btn toolbar-btn-toggle"` and `activeClassName="active"`

## editable-text.css (molecule)

Shared editing and committed states for inline contenteditable fields. Extracted from `quote-actions.css` and the since-deleted `name-edit.css` (Round 2 CSS refactoring). Groups all editing visual patterns together — including the crop bracket handles for trim editing.

- **Editing state** — the house inline-edit field, driven entirely by the `--bn-field-edit-*` set. **Read the inline-edit block in `tokens.css` before styling a new one**: there are two treatments and the choice is mechanical, decided by the ground the field sits on. On page background it tints up (`--bn-field-edit-fill-on-page`); on a tinted surface it blanks to neutral (`--bn-field-edit-fill-on-tint`). Both carry `--bn-field-edit-edge` at 1px. Applied here to `.editable-text[contenteditable="true"]` and `.bn-speaker-editable-name[contenteditable="true"]`; the tinted-ground half lives on `.group-title-text` / `.group-subtitle` (`organisms/codebook-panel.css`) and `.tag-input-box` (`atoms/input.css`)
- **Keyed on the attribute, not a class** — `.editable-text.editing` is retained in the same selector for the frozen vanilla renderer, which is the *only* thing that writes `.editing` (`theme/js/editing.js`, `names.js`). `EditableText` never has. A rule keyed on `.editing` alone therefore could not fire in the SPA at all, which is how theme headings shipped with no editing treatment. Don't reintroduce a class for this state
- **Yellow is crop, and only crop** — `--bn-colour-editing-bg` survives on `.crop-editable` and `.crop-included-region`. That is a different verb ("move this boundary", not "retype this string") and it was designed as one signal with the burnt-amber brackets. Don't borrow it, and don't restyle crop to match the field set. `--bn-colour-editing-border` now has no consumers at all
- **`blockquote.editing .edit-pencil`** — pencil turns accent colour during edit
- **`blockquote.editing .smart-quote`** — `display: none`. Smart quotes (`"` `"`) hide when editing — bracket handles `[` `]` replace them visually in the same position, preventing reflow
- **Committed state** — deliberately NOT shared, unlike the editing state. `.editable-text.edited` is a dashed `--bn-colour-muted` underline; the speaker name marks the same fact in italic (`person-badge.css`); the codebook marks it not at all, because a codebook name was never the model's to override. One editing signal, three committed ones, on purpose
- **Side-by-side comparison** — `docs/mockups/edit-field-idioms.html` renders every scenario in both treatments with live CSS, plus the two exemptions (crop; real `<input>` controls, which have a box at rest and so only promote their resting border)
- **React**: `EditableText` component with `committedClassName="edited"` (default)

### Crop bracket handles (trim editing)

Bracket handles `[` `]` let researchers drag-to-crop quote boundaries. Part of the editing apparatus visual set — the burnt amber bracket colour and yellow `editing-bg` are designed to read as a single "this is the live edit" signal. Colour explored in `docs/mockups/bracket-colour-explore.html`.

- **`.crop-handle`** — inline bracket styling: `--bn-crop-handle-colour` (burnt amber light / bright amber dark), `font-size: 1.15em`, `font-weight: 700`, `cursor: col-resize`, `padding: 0 1px`. Hover darkens to `--bn-crop-handle-hover`
- **`.crop-handle.dragging`** — accent colour while actively dragging
- **`.crop-handle.bracket-delayed`** — `opacity: 0; visibility: hidden` (initial state, brackets appear with 250ms delay)
- **`.crop-handle.bracket-visible`** — `opacity: 1` with `bracket-fade-in` 0.15s ease animation
- **`.crop-editable`** — the typed run in hybrid editing mode, one per paragraph (`.bn-block`) inside one contenteditable host (`.quote-text`): yellow `editing-bg`, no horizontal padding, rounded corners. The engines remove it once its last letter is deleted; `quoteEditSurface.ts` `typedPlace` treats the emptied paragraph as typed text (`frontend/gotchas.md`)
- **`.bn-mark`** — a quote mark kept as a `contenteditable="false"` island while editing (`molecules/editable-text.css`): `.quote-card.editing .bn-mark .smart-quote` hides the glyph but keeps its box, so the first and last lines do not move, and the bracket (`.crop-handle`) is laid over it, centred, `position: absolute`
- **`.bn-anchor`, `.bn-anchor-start`, `.bn-anchor-end`** — a bracket moved into the text in trimming: a zero-width island in the gap between two words; its handle hangs `0.12em` into the gap (`right` for start, `left` for end), so dragging a bracket recolours words and never reflows the line. Both islands carry `aria-hidden` in text editing
- **`.crop-included-region`** — continuous yellow background wrapper around included words in crop mode (prevents white gaps between individual word spans)
- **`.crop-word`** — inline word span for drag hit detection
- **`.crop-word.excluded`** — grey strikethrough for words outside brackets: `--bn-colour-muted`, `text-decoration: line-through`
- **`.crop-ellipsis`** — muted `…` character shown after commit when text was cropped
- **`.undo-btn`** — absolute positioned at `right: 3.35rem; top: 0.65rem` (between hide and star buttons), `opacity: 0` by default → `1` on `blockquote:hover .undo-btn.visible`. Accent on hover. React: shown when `isEdited` is true

## hidden-quotes.css (molecule)

Styles for hidden quotes feature. Researchers often encounter "volume quotes" — repetitive or low-value quotes that clutter the report. The hide feature lets them suppress these while keeping them recoverable via per-subsection badges with dropdown previews. (`.hide-btn` rules moved to `atoms/toggle.css` in Round 2.)

- **`blockquote.bn-hidden`** — `display: none !important` (defence-in-depth; JS also sets `style.display = 'none'`)
- **`blockquote.bn-hiding`** — CSS collapse transition for React hide animation: `max-height: 0`, `opacity: 0`, zero margins/padding/border, `transition: all 300ms ease`. Applied by React `QuoteGroup` during the 300ms before setting `isHidden: true`
- **`.bn-hidden-badge`** — lives inside `.bn-group-header` (flex row alongside the h3 heading), right-aligned via `justify-content: space-between` on the parent. Contains toggle button + dropdown
- **`.bn-hidden-toggle`** — accent-coloured text button ("3 hidden quotes ▾"), underline on hover
- **`.bn-hidden-dropdown`** — absolute below badge, `z-index: 200`, card styling (border, shadow, radius), scrollable
- **`.bn-hidden-header`** — flex row: "Unhide:" label + "Unhide all" link (when 2+ hidden). `justify-content: space-between`
- **`.bn-unhide-all`** — accent link in dropdown header, underline on hover
- **`.bn-hidden-item`** — flex row: timecode | preview (ellipsis-truncated) | participant code, border-bottom separator
- **`.bn-hidden-preview`** — clickable text to unhide, cursor pointer, underline on hover, `title="Unhide"`

## quote-actions.css (molecule) — bulk preview classes

Hover preview feedback for selection-aware bulk star/hide operations. Applied by `starred.js` and `hidden.js` when hovering action buttons on a selected quote with 2+ quotes in the selection.

- **`blockquote.bn-preview-star .star-btn`** — accent colour at `opacity: 0.6`, signals "will be starred"
- **`blockquote.bn-preview-unstar .star-btn`** — accent colour at `opacity: 0.35`, signals "will be unstarred". Overrides `.starred` star colour
- **`blockquote.bn-preview-hide`** — `opacity: 0.85` with fast transition, signals "will be hidden"
- **`blockquote.bn-preview-hide .hide-btn`** — forced `opacity: 1` + accent colour (makes eye icon visible even without hover)

## modal.css (atom)

Shared base styles for overlay modal dialogs, used by help-overlay, feedback, and confirmation modals. Provides a consistent modal pattern across the app — any new modal should build on these base classes rather than creating custom overlay/card styles.

`.bn-overlay` (fixed fullscreen backdrop, `z-index: 1000`, opacity/visibility transition), `.bn-modal` (centred card, relative position, `--bn-colour-bg` background, `--bn-radius-lg`, shadow, `max-width: 24rem` default — override per-modal for wider content), `.bn-modal-close` (absolute top-right × button, muted → text on hover), `.bn-modal-footer` (centred footer text, small muted), `.bn-btn-primary` (accent-coloured action button). Each modal adds its own content-specific classes on top (e.g. `.help-modal { max-width: 600px }`, `.feedback-modal { max-width: 420px }`).

## feedback.css (molecule)

Feedback modal content styles, extends `.bn-modal` from `modal.css`. `.feedback-modal` (max-width), `.feedback-sentiments` (flex row of emoji buttons), `.feedback-sentiment` (column layout, border highlight on `.selected`), `.feedback-label` (above textarea), `.feedback-textarea` (accent border on focus), `.feedback-actions` (Cancel + Send buttons), `.feedback-btn-send:disabled` (dimmed).

Footer link visibility: `.feedback-links` is hidden by default. Legacy static path enables it via `body.feedback-enabled .feedback-links`; React serve/export path enables it via `.feedback-links.feedback-links-visible`.

## coverage.css (organism)

Styles for the transcript coverage section at the end of the report. This section addresses a key researcher concern: "did the AI silently drop important material?" It shows what percentage of participant speech made it into quotes and lets researchers triage omitted segments.

- **`.coverage-summary`** — percentages line below heading (muted colour)
- **`.coverage-details`** — `<details>` element for session list with custom disclosure triangle (▶/▼ via `::before` pseudo-element)
- **`.coverage-details summary`** — clickable "Show omitted segments" text, styled with custom list-style-none and `::before` for arrow
- **`.coverage-body`** — inner content wrapper
- **`.coverage-session`** — per-session group
- **`.coverage-session-title`** — "Session 1" heading (emphasis weight)
- **`.coverage-segment`** — omitted segment text (muted colour, left padding); timecode links to transcript page
- **`.coverage-fragments`** — summary line for short fragments (`.label` italic, `.verbatim` roman)
- **`.coverage-empty`** — "Nothing omitted" message (muted, italic)

## codebook-panel.css (organism)

Codebook page grid layout and interactive components. The codebook gives researchers a visual way to organise their tags into meaningful groups (similar to a coding scheme in qualitative research). The masonry layout lets researchers see all their tag groups at a glance.

Uses a `repeat(auto-fill, minmax(240px, 1fr))` grid, progressively enhanced to native CSS masonry (`display: grid-lanes`) where the engine supports it. All values via design tokens — no hard-coded colours/spacing. Dark mode handled automatically via `light-dark()` tokens.

- **`.codebook-grid`** — grid container; under grid-lanes the full-span `.framework-section-header` rows reset all lanes, so packing stays within each codebook section
- **`.codebook-group`** — group card with rounded corners, transparent border (accent on `.drag-over`), coloured background via `--bn-group-*` tokens
- **`.group-header`** — flex row: title area + close button (close fades in on group hover)
- **`.group-title-text`** / **`.group-subtitle`** — click-to-edit text with hover highlight
- **`.group-title-input`** / **`.group-subtitle-input`** — inline edit inputs with focus ring
- **`.group-total-row`** — tag count + total quote count summary
- **`.tag-row`** — grid row: badge + bar area, `cursor: grab`, drag states (`.dragging`, `.merge-target`)
- **`.tag-bar-area`** / **`.tag-micro-bar`** / **`.tag-count`** — micro histogram with bar colours from `--bn-bar-*` tokens
- **`.tag-bar-track`** — the bar's fixed-width track (2rem), so the longest bar fills it and every row's bar ends at one edge; **`.tag-count`** is `--bn-count-digits` × 1.1ch wide, set on the list by `utils/countColumn.ts` from its widest count (tag sidebar root, Codebook lens `.v2-groups`), so the numbers and bars share one column down the whole list
- **`.tag-add-row`** / **`.tag-add-badge`** / **`.tag-add-input`** — dashed "+" button → inline input
- **`.new-group-placeholder`** — dashed border card for creating new groups, also a drop target
- **`.drag-ghost`** — fixed-position ghost element during drag
- **`.tag-preview`** — inline badge in merge confirmation modal

## Session table (report.css + molecules/person-badge.css)

The sessions grid in the Sessions tab, and the (still tabular) session list on the Project tab. Shows per-session metadata: speaker badges, user journey paths, video thumbnails, and sentiment sparklines.

**Trued 6 Aug 2026 — this is no longer a `<table>`.** The Sessions lens is a CSS grid with container queries, in `organisms/sessions-grid.css`; `templates/report.css` keeps only the legacy `.bn-session-table tr/td` rules that the sealed static render and the Project-tab list still use. Speaker/badge classes below are unchanged and shared by both.

### Structure

- **`.bn-session-table`** — `<section>` wrapper. Also the **container-query container**
  (`container-type: inline-size; container-name: bn-sessions`) — every threshold below is measured
  against this box, i.e. usable content width, not viewport width
- **`.bn-session-moderators`** — paragraph above the grid: "Sessions moderated by [m1] Rachel and [m2] Kerry". Uses `.bn-person-badge` molecule for badge+name pairs. Names are regular weight (not semibold) in the header
- **`.bn-sessions-grid`** — `role="table"`. The parent grid; owns the tracks
- **`.bn-sessions-row`** — `role="row"`, `grid-column: 1 / -1`, `grid-template-columns: subgrid`.
  **Subgrid is load-bearing:** per-row grids resolve content-sized tracks *per row*, so columns stop
  lining up. One parent grid + subgrid keeps rows real boxes (so `:hover` works) while tracks stay
  shared and content-sized, as a table's are
- **`.bn-sessions-cell`** — `role="cell"`/`columnheader`. `min-width: 0` is load-bearing: without it
  an `fr` track cannot shrink below its content and the row overflows instead of wrapping
- **`.bn-sessions-head`**, **`.bn-sessions-h1`/`.bn-sessions-h2`** — header row and the stacked
  double-header (Start / User journey; Duration / Interviews when merged). The second line takes the
  colour of the thing it labels, so the header reads as a legend for its cell
- **`.bn-cell-{id,thumb,speakers,start,sentiment,duration,file}`** — per-column hooks. Column order is
  held at every width; breakpoints only *subtract*
- **Legacy (static render + Project tab only):** `.bn-session-table tr` carries `border-bottom` on
  `<tr>` not `<td>`; `.bn-session-table td` resets it

### Columns

- **`.bn-session-id`** — `#N` link, accent colour, `white-space: nowrap`. Links to inline transcript via `data-session-link`
- **`.bn-session-speakers`** — `display: flex; flex-direction: column; gap: 0.35rem`. Contains one `.bn-session-speaker-entry` per speaker (vertically stacked)
- **`.bn-session-speaker-entry`** — `inline-flex, align-items: center, gap: 0.35rem`. Decomposed layout for serve mode: code-only `PersonBadge` + editable name text + pencil icon. Replaces the unified two-tone pill in the sessions grid only (other surfaces still use the full `PersonBadge` pill)
- **`.bn-speaker-editable-name`** — editable name text beside the code badge. Matches badge name typography (`0.72rem`, emphasis weight, body font). Hover: subtle `quote-bg` background. Active: the shared field rule in `molecules/editable-text.css` names this class alongside `.editable-text`, so the sessions grid and the quotes lens cannot drift apart — only the metrics and the committed italic are local here. Committed (`.edited`): italic. Uses `EditableText` component with `trigger="external"`. Full name shown as `title` tooltip when it differs from short_name
- **`.bn-name-pencil`** — pencil edit affordance (✎). `opacity: 0` default → `0.4` on `.bn-session-speaker-entry:hover` → `0.8` on pencil hover. **Hidden during editing** (conditionally rendered: `{!isEditing && <button>}`). Follows the pencil-hide convention (see theme `CLAUDE.md` Gotchas)
- **`.bn-person-badge`** (molecule) — two-tone split speaker badge. `inline-flex, align-items: center, gap: 0, white-space: nowrap`. Contains `.bn-speaker-badge--split` wrapper with `.bn-speaker-badge-code` (left half: mono font, badge-bg, bordered) + optional `.bn-speaker-badge-name` (right half: body font, quote-bg, bordered). When code-only, CSS `:last-child` gives full border-radius. Hover on linked badges lightens name bg → `--bn-colour-bg`, darkens code text → `--bn-colour-text`. Display toggle: `[data-person-display="code"]` hides names via CSS. In the sessions grid, PersonBadge is rendered code-only (no `name` prop); the name is a separate `EditableText` beside it. Settings stored via `createStore("bristlenose-person-display")` in `person-display.js`. Variants (18 Oct 2026): `.bn-person-badge-compact` — the code half alone with `line-height: 1` and `var(--bn-space-xs)` vertical padding, keyline and badge type size kept (Discussion lens grid heads); `.bn-person-badge-absent` — transparent fill, `--bn-colour-muted` ink, keyline kept (never opacity); no live user since 19 Oct 2026, when Discussion dropped "Not asked in" — kept for the compact badge proposed for Signals' chips
- **`.bn-session-meta`** — legacy Start-date cell (static render / Project tab). Carries the old
  `min-width: 12rem` stopgap. **The Sessions lens deliberately does NOT use it** — it lives in the
  templates layer, which concatenates after organisms, so it would beat `.bn-sessions-cell`'s
  `min-width: 0` and reinstate the rigidity the shrink pair removes. The lens uses `.bn-cell-start`
- **`.bn-session-journey`** — user journey path below start date. `font-size: 0.82rem`, `color: var(--bn-colour-muted)`, `white-space: normal` (wraps). Content: "Homepage → Tropical Fish → Equipment → …"
- **`.bn-session-duration`** — `text-align: right`. **The two surfaces sharing this class put different
  text in it, on purpose.** The React SPA renders `formatDurationHuman` (`26m` / `1h 3m` — matching the
  native sessions popover and the `duration_human` API field); the sealed static render still emits
  `MM:SS` / `HH:MM:SS` via `_session_duration` → `format_timecode`, and stays that way because it is a
  frozen byproduct. Changed 22 Aug 2026: a colon-separated duration sat in a column beside dates and
  start times read as a time of day. In the Sessions
  lens the duration flips to left-aligned once it stacks above the filename, via
  `.bn-sessions-row .bn-cell-duration` — **0-2-0 on purpose**, because this rule sits in the later
  templates layer and a bare `.bn-cell-duration` ties on specificity and loses on source order
- **Interviews column** — source filename. Header uses `.bn-interviews-link` with `.bn-folder-icon` SVG (legacy: `file://` link to input folder; React island: copies `file://` URI to clipboard). Cell shows truncated filename (via `format_finder_filename()`) with `title` for full name on hover. Media sessions (video/audio) render the filename as `<a class="timecode">` — `player.js` event delegation opens the popout player at 0:00. Non-media sessions show plain `<span>` text
- **`.bn-session-thumb`** — thumbnail cell. `.bn-video-thumb`: `width: 96px; height: 54px` (16:9 HD), `background: var(--bn-colour-border)`, `border-radius: var(--bn-radius-sm)`, flex-centred `.bn-play-icon` (▶ triangle, 1.2rem, muted)
- **`.bn-session-sentiment`** — sentiment sparkline cell. `.bn-sparkline` container: `display: inline-flex; align-items: flex-end; height: 54px` (matches thumbnail height so baselines align). `.bn-sparkline-bar` spans: height set inline (normalised), colour via `--bn-sentiment-{name}` tokens, `border-radius` on top corners

### Feature flag

`BRISTLENOSE_FAKE_THUMBNAILS=1` env var shows thumbnail placeholders for all sessions (even VTT-only). For layout testing only — the shipped version uses real `video_map` logic.

## display-prefs.css (organism)

The Display menu's three quote-content settings (docs/design-display-preferences.md). `DisplayPrefsStore.ts` sets `data-bn-layout` (`columns`|`single`), `data-bn-density` (`normal`|`custom`, plus `--bn-density-s`; see Density below) and `data-bn-breaks` (`on`|`off`) on `<html>`; Layout and Density rules are scoped to the Quotes lens's groups (the card list, and for Single column the heading and description above it), so the chrome never changes size. The Uncategorised floor is a `<section>` with the same children, so it takes Layout and Density too. Break is not scoped: `.quote-text .bn-block` applies wherever a quote draws blocks, which is `QuoteCard` (the Quotes, Screens and Discussion lenses), the Uncategorised floor (`UncategorisedFloor.tsx`) and Signals evidence (`SignalsPage.tsx` `QuoteBlock`). Registered in `_THEME_FILES` straight after `responsive-grid.css`.

- **Single column** — the whole group (heading with its hidden-quotes control, description, cards) is held to `--bn-max-width` (52rem, the width Discussion already uses; there is no second Single-column token). `html[data-bn-layout="single"] section:has(> .quote-group) > :is(.bn-group-header, .description, .quote-group)` caps it (`QuoteGroup` draws them as direct children of the lens's `<section>`), so the control sits at the cards' right edge; the page-level title and rule stay full width. The card list sets only the track (`minmax(0, 1fr)`) and **never `display`**: where the engine draws the quote grid as masonry (`grid-lanes`) it stays masonry with one lane. Switching `display` from `grid-lanes` to `grid` over laid-out `content-visibility: auto` cards left their contents unpainted in the Mac app (3 Nov 2026; not reproduced in Playwright's WebKit 26.4, fixed by not switching).
- **Density** — continuous, not three modes. `DisplayPrefsStore` sets `data-bn-density="normal"` at exactly Normal (no rule applies: today's screen) and `"custom"` anywhere else, with `--bn-density-s` on `<html>` as the signed distance from Normal, -1 (tightest) to 1 (roomiest). `min(s,0)` and `max(s,0)` pick the tighter and roomier halves, so each property runs linearly from Normal to the old Compact or Spacious end value: `--bn-grid-gap` on `.quote-group` (not `<html>`: other grids use it), the card's vertical padding, and `.quote-body`'s size and leading (relative to `--bn-text-body-lh`, which is 1.5 on the web and 1.4 on the Mac). The ends are a rough first pass, not a design.
- **`.bn-block`** — one thought of a long quote, drawn when Break long paragraphs is on, by `QuoteCard`, `UncategorisedFloor` and Signals `QuoteBlock`; `QuoteCard` also draws a researcher's own paragraphs (`quote_breaks`) with the setting off, and keeps the same blocks in its edit and trim modes (`utils/quoteEditSurface.ts`, `docs/design-quote-editing.md` §12a). `display: block` with a half-line `margin-bottom`; the **last** block is `display: inline` so the closing quote and the speaker chip share its last line (an inline box ignores vertical margins, which is why the gap sits on the block before).

## signals.css (organism)

Analysis page signal cards and heatmap table. The analysis page presents statistical patterns detected across sections/themes and sentiments, helping researchers identify where sentiment is concentrated.

### Signal cards

- **`.signal-cards`** — flex column container for all cards
- **`.signal-card`** — bordered card. `--card-accent` custom property set inline (maps to sentiment colour), used by participant grid highlight. Hover adds box-shadow. `.expanded` class triggers quote list expansion
- **`.signal-card-top`** — flex row: identity (location + sentiment) left, metrics right
- **`.signal-card-identity`** — location name, source type label (section/theme), sentiment badge
- **`.signal-card-metrics`** — 3-column grid: label | value | visualisation (concentration bar, Neff, intensity dots)
- **`.conc-bar-track`** / **`.conc-bar-fill`** — horizontal bar showing concentration ratio (0–100% of track width)
- **`.intensity-dots-svg`** — inline container for 1–5 dot SVGs
- **`.signal-card-quotes`** — expandable quote list with `--bn-colour-quote-bg` background. Blockquotes use hanging-indent layout (timecode | body | intensity dots). Consecutive quotes from the same session get `.seq-first`/`.seq-middle`/`.seq-last` classes (tighter spacing, dimmed timecodes)
- **`.signal-card-expansion`** — max-height/opacity transition for expand/collapse animation (max-height set by JS)
- **`.signal-card-footer`** — participant count + link back to report section
- **`.participant-grid`** — flex-wrap row of `.p-box` participant code chips. `.p-present` gets accent-tinted background via `color-mix()`

### Confidence badges (hidden from UI, preserved for future)

- **`.confidence-badge`** — base: small uppercase label
- **`.confidence-strong`** / **`.confidence-moderate`** / **`.confidence-emerging`** — colour variants using `light-dark()` for dark mode

### Heatmap

- **`.analysis-heatmap`** — full-width collapsed-border table
- **`.analysis-heatmap th`** — column headers (sentiment names with badge), first column left-aligned (row labels)
- **`.heatmap-cell`** — data cell with OKLCH background set inline by JS. Clickable cells (`.has-card`) scroll to matching signal card. `.heat-strong` class inverts text colour for readability on dark backgrounds using `light-dark(#fff, #111)`
- **`.heatmap-cell[data-count="0"]`** — zero cells: muted colour, no cursor, no hover outline
- **`.heatmap-total`** — row/column total cells: transparent background, no interaction

## Span Bar Atom — REMOVED (Jul 2026)

The vertical quote-extent bars never read well and were removed. The SPA
(`TranscriptPage.tsx`) no longer renders them; `atoms/span-bar.css` and the
`--bn-span-bar-*` tokens are deleted. Quote extent is now conveyed by
first-occurrence-per-run suppression of section/theme/sentiment/tag repeats (see
Transcript Annotations Molecule). The frozen static-render script
`js/transcript-annotations.js` still emits `.span-bar` divs, but with no CSS they
render nothing (retired with the static byproduct).

## Transcript Annotations Molecule

Right-margin annotation layout for transcript pages. Shows section/theme labels, tag badges, and span bars alongside quoted segments. This helps researchers see at a glance which parts of a transcript contributed to which report sections.

- **CSS**: `molecules/transcript-annotations.css`
- **`.segment-margin`** — annotation container. Wide viewports: absolute-positioned in right margin (`right: -13.5rem`, `width: 12.5rem`). Narrow viewports: inline below the segment text (`margin-left: 3.5rem` to align past timecode column)
- **`.transcript-body`** — gets `padding-right: 14rem` on wide viewports to make room for the margin column
- **`.margin-annotation`** — one per quote in a segment, flex column with 2px gap
- **`.margin-label`** — section/theme label, accent colour, truncated with ellipsis, links to report quote
- **`.margin-tags`** — flex row of badge elements, `overflow: visible` to allow delete × circles to protrude
- **Breakpoint**: 1100px — below this, annotations are inline and span bars are hidden

## Jinja2 Templates

14 HTML templates in `templates/` (alongside CSS template files). All use `autoescape=False` — escape in Python with `_esc()` before passing to template. Jinja2 environment: `_jinja_env` at module level in `render/theme_assets.py`.

| Template | Parameters | Used by |
|----------|------------|---------|
| `document_shell_open.html` | `color_scheme`, `title`, `css_href` | Report, transcript, codebook |
| `report_header.html` | `assets_prefix`, `has_logo`, `has_dark_logo`, `project_name`, `doc_title`, `meta_right` | Report, transcript, codebook |
| `footer.html` | `version`, `assets_prefix` | Report, transcript, codebook |
| `quote_card.html` | `q` (quote context dict) | Report |
| `toolbar.html` | (none — static) | Report |
| `session_table.html` | `rows` (list of dicts), `moderator_header` (str) | Report |
| `toc.html` | `section_toc`, `theme_toc`, `chart_toc` | Report |
| `content_section.html` | `heading`, `item_type`, `groups` | Report (sections + themes). `h2` has `id="{{ heading \| lower }}"` for anchor navigation from dashboard |
| `sentiment_chart.html` | `max_count`, `pos_bars`, `surprise_bar`, `neg_bars` | Report |
| `friction_points.html` | `groups` (list of dicts with `pid`, `entries`) | Report |
| `user_journeys.html` | `rows` (list of dicts) | Report |
| `coverage.html` | `summary`, `pct_omitted`, `sessions` | Report |
| `player.html` | (none — static) | Separate player file |
| `analysis.html` | (none — structural only, JS populates) | Analysis page. `h2` has `id="section-x-sentiment"` for anchor navigation from dashboard |
