---
status: partial
last-trued: 2026-12-08
trued-against: HEAD@notebook-lens on 2026-12-08
---

# Notebook margin controls: data structures and state machines

_6 Dec 2026. The margin's +, its grip, dragging blocks, the selection of blocks and the insert menu the + opens, each as a state machine with its data, so the backport from the grip lab (`docs/mockups/notebook-grip-lab.html`) builds every cell on purpose. Companion to `docs/design-notebook.md` §7.3, §9.2 and §9.4._

**How to read the tables.** Columns are states, rows are events. A cell is `→ Next · what it does`. `—` means the event is ignored in that state, on purpose. A cell marked **F** or **L** was a finding: the product or the lab did something else, listed under "Findings" with what it did and the fix.

**What is built and what is proposed.** "As built" means the branch at `0c1cd1302` (`GutterPlus.tsx`, `evidence.ts`, `blockSelection.ts`, `insertMenu.tsx`). Everything else is the lab's proposal, waiting on the owner's choices in the lab (the + position, the grip, the drag presets). The machines don't depend on those choices: a preset changes how a state is drawn, never which states there are.

**Since then (trued 8 Dec 2026).** Built on the branch, each recorded where it is specified: picking blocks with gaps by ⌘-click (Ctrl-click off the Mac) and the grip beside a text block (§5); Move Up/Down gathering a selection with gaps, the owner's (a) of 7 Dec, and the block menu on a right-click, drawn natively on the Mac (§9). Shift-click on a grip extends the selection (§5, ruled and built 8 Dec). **The grip and the + as the owner set them in the lab, built 8 Dec:** grip A's fine dots (0.75 px, 1.25 px under the pointer after an 80 ms intent, a 4 px pitch, two columns) the full depth of the block, in a 24 px target 8 px off the page and widened across that strip; the + 8 px further out, round, on the seam below the block, with the drop line on the seam while it is under the pointer (`notebook.css` `.bn-nb-grip`, `.bn-nb-plus`, `.bn-nb-plus-cue`; `GutterPlus.tsx`; `tests/test_notebook_plus_size.py` holds the numbers equal). The lab stays as the place to tune them, its "As built" preset kept equal to the product. Still the lab's proposal: the drag presets (Sortable ruled 6 Dec, its values set 8 Dec, not built), and the drop on the sidebar row (§4, not built).

## 1. Data structures

```ts
/** A top-level block, by position. Indices go stale when the page changes, so
 *  every holder of one also holds the document it was read from. */
interface BlockAt {
  index: number;     // 0 is the title; it has no + above it and no grip
  doc: PMNode;       // the document the index belongs to
}

/** A run of whole blocks, lo..hi inclusive (a selection, or what a drag carries). */
interface BlockRange { lo: number; hi: number; doc: PMNode }

/** One gap a carried block can land in: before block `gap` (0..childCount).
 *  Its catchment runs from the middle of the block above to the middle of the
 *  block below, read once when the block lifts (§4: frozen targets). */
interface Catchment { gap: number; top: number; bottom: number; seamY: number }

/** House timings (docs/design-motion.md). Reduced motion sets every
 *  duration to 0 and keeps both delays: they stop flicker, they don't move. */
const TIMING = {
  revealIn: { ms: 100, easing: "ease-out", delay: 0 },      // controls appear
  revealOut: { ms: 100, easing: "ease-in", delay: 100 },    // 100ms leave grace
  gripIntent: 80,                                           // dots grow after this
  gripGrow: { ms: 150, easing: "ease-out" },
  liftThreshold: 4,                                         // px before a press becomes a drag
  makeRoom: { ms: 150, easing: "ease-out" },                // blocks part (lab presets)
  settle: { ms: 150, easing: "ease-out" },                  // pointer drag only (§4)
  goHome: { ms: 200, easing: "ease-out" },                  // pointer drag only
} as const;

/** Hit areas (lab, 6 Dec): three zones, not one. */
interface Zones {
  reveal: Rect;   // margin column + block, bridged half-way into the gaps above and below
  plus: Rect;     // the glyph and 4px round it: 32 x 32
  grip: Rect;     // the block's full depth, widened toward the page across the edge strip
}
```

The state of each machine, as a discriminated union:

```ts
type Reveal =
  | { s: "hidden" }
  | { s: "shown"; block: BlockAt }
  | { s: "leaving"; block: BlockAt; timer: number }               // the 100ms grace
  | { s: "suppressed"; why: "carrying" | "readOnly" | "typing" };

type Plus = { s: "rest" } | { s: "hot" } | { s: "pressed"; block: BlockAt };

type Grip =
  | { s: "rest" }
  | { s: "intent"; timer: number }                                // cursor already "grab"
  | { s: "hot" }                                                  // dots at --dot-hover
  | { s: "pressed"; x0: number; y0: number; shift: boolean };

type Carry =
  | { s: "idle" }
  | { s: "carrying"; range: BlockRange; evidence: boolean;
      targets: Catchment[]; gap: number | null; own: number }    // own = the gap it came from
  | { s: "settling"; anim: Animation }                             // pointer drag only
  | { s: "goingHome"; anim: Animation };                          // pointer drag only

type Selection =
  | { s: "text" }                                                 // a caret or a text range
  | { s: "node"; block: BlockAt }                                 // one evidence block (NodeSelection)
  | { s: "blocks"; anchor: number; head: number; doc: PMNode };  // BlockSelection

type InsertMenu =
  | { s: "closed" }
  | { s: "opened"; at: number; active: number | null }            // from the +: no row until an arrow
  | { s: "typed"; kind: "/" | "@" | "#"; from: number; query: string; active: number }
  | { s: "sub"; from: number; list: "signals" | "@" | "#"; active: number }
  | { s: "dismissed"; at: number };                               // Escape: shut until the caret leaves that word
```

The machines touch in four places:
- a press on the grip ends Plus and starts Grip;
- `Carry` leaving `idle` suppresses `Reveal`;
- a press on the + opens `InsertMenu` (`OPEN_MENU`);
- a drop sets `Selection` to the moved blocks.

## 2. Reveal: which block shows its controls

One block at a time, per page. The zone is the bridged reveal zone (§1), so moving down the margin passes from one block's zone straight into the next.

| Event ↓ / State → | hidden | shown(b) | leaving(b) | suppressed |
|---|---|---|---|---|
| pointer enters zone(b) | → shown(b) · fade in | — | → shown(b) · cancel timer | — |
| pointer moves to zone(b′) | → shown(b′) | → shown(b′) · move, no fade | → shown(b′) · cancel timer | — |
| pointer enters the title's zone | — | → hidden | → hidden | — |
| pointer leaves every zone | — | → leaving(b) · start 100ms | — | — |
| grace timer fires | — | — | → hidden · fade out | — |
| a button is held (text selection) | — | → hidden | → hidden | — |
| local edit (typing) | → suppressed(typing) | → suppressed(typing) | → suppressed(typing) | — |
| remote change (server) | — | → shown(b mapped) or hidden if b went · **F3** | → hidden | — |
| scroll | — | → hidden (as built) | → hidden | — |
| resize | — | → hidden | → hidden | — |
| pointer leaves the window | — | → leaving(b) | — | — |
| carry starts | → suppressed(carrying) | → suppressed(carrying) | → suppressed(carrying) | — |
| carry ends | — | — | — | → hidden (the next move re-shows) |
| page becomes read-only | → suppressed(readOnly) | → suppressed(readOnly) | → suppressed(readOnly) | → suppressed(readOnly) |
| page becomes editable | — | — | — | (readOnly) → hidden |
| pointer moves, after typing | — | — | — | (typing) → as "pointer enters zone" |
| + pressed | — | → hidden · menu opens | — | — |

Invariants:
- never more than one block shows controls;
- never shown while read-only;
- a block that no longer exists never shows (an index is checked against its document before use).

## 3. The + and the grip

Both live inside `Reveal = shown(b)`; leaving that state returns both to `rest`.

**Plus** (a point target, 32 × 32):

| Event ↓ / State → | rest | hot | pressed(b) |
|---|---|---|---|
| pointer enters target | → hot · fill, text colour (150ms) | — | — |
| pointer leaves target | — | → rest | → rest · nothing added (a press dragged off is cancelled) |
| press | — | → pressed(b) · keep the editor's focus (preventDefault) | — |
| release inside target | — | — | → rest · if editable and b still exists: empty line below b, menu opened · **F4** |
| page becomes read-only | → rest | → rest | → rest · nothing added |

**Grip** (a strip as deep as its block):

| Event ↓ / State → | rest | intent | hot | pressed |
|---|---|---|---|---|
| pointer enters strip | → intent · cursor "grab" at once, start 80ms | — | — | — |
| pointer leaves strip | — | → rest · cancel timer | → rest · dots shrink (100ms ease-in) | (pointer captured) — |
| intent timer fires | — | → hot · dots grow (150ms ease-out) | — | — |
| press | → pressed | → pressed | → pressed | — |
| move under 4px | — | — | — | — |
| move 4px or more | — | — | — | → rest · Carry starts |
| release without moving | — | — | — | → hot · select b (Shift: extend) · **F5** |
| page becomes read-only | → rest | → rest | → rest | → rest · nothing selected |

## 4. Carry: dragging blocks by the grip

**What carries.** The selection of blocks, when the grip belongs to it. Otherwise the grip's own block, and a heading with its section if the owner chooses that toggle.

**Built 8 Dec 2026, as the owner set the lab (Sortable, card opacity 0.86; `carryLook.ts`).** The drag stays the browser's own, so blocks can still be dropped outside the page. A heading's grip carries its section; a heading picked first moves alone (a selection beats the section), in place of the owner's suggested Option-drag, which already copies; the grip's tooltip says which ("Drag to move. Click to select." / "Drag to move with its section. Click to select, then drag to move the heading alone.", `notebook.grip.*`, 21 locales). The picture is made once as the drag starts: a lifted card (the selection's frame, lifted, at most 8rem, fading), or for blocks picked apart or a run taller than 40% of the window a stack of up to 10 first lines, fading down; more than one block carries a count. Where it was closes up (a decoration, so the text never changes) and the page keeps its height; the + and grips go until the drag ends. The page is measured once the blocks have closed up, and the room opens at the gap under the pointer by those measurements, so the opening room never moves a target: all the room when the next block's first two lines still show, else as much as leaves them in view, never less than the stack. On drop the blocks glide from the picture into place and the page round them glides; let go anywhere else, everything glides back (Web Animations, never styles the editor reads; reduced motion: at once). **Not built:** the lab's "they fly to the pointer", because the browser's drag picture is one still image. Pinned by `GutterPlus.test.tsx` (the section, the tooltips, the picture, the close-up, the room, the measured gap, the cancel; each shown to fail with its rule broken) and `e2e/tests/notebook-drag.spec.ts` (Chromium and WebKit). Not checked by hand: the picture itself on the Mac, which only the operating system draws.

**Targets.** The targets are frozen at the lift. A gap that opens must not move the targets under the pointer: with live targets, the gap lagged the pointer by 45–57px in both engines.

The product drags natively (HTML drag and drop), because only a native drag leaves the page. So it has no `settling` or `goingHome` states: the browser drops its picture at the drop, and macOS takes a cancelled one home. Those two columns are the lab's.

| Event ↓ / State → | idle | carrying | settling | goingHome |
|---|---|---|---|---|
| grip moves 4px (native: dragstart) | → carrying · range, frozen targets, own gap; fade/outline/collapse the source | — | — | — |
| over gap k (native: dragover) | — | gap = k · draw the line or make room (none at `own`) | — | — |
| leaves the page or the drop zone | — | gap = null · no line, no room | — | — |
| release over gap k | — | k = own: → idle · nothing moves. Otherwise → settling (lab) or idle (native) · move the range before k, select it | — | — |
| release outside the page | — | → goingHome (lab) or idle · nothing moves (native: dragend) | — | — |
| drop on the sidebar Notebook row (native, §13, not built) | — | → idle · append to the end, flash the row | — | — |
| Escape | — | → goingHome (lab) or idle (native cancels) | — | — |
| pointer capture lost, window loses focus | — | → goingHome · **L1** | — | — |
| resize | — | → goingHome · the frozen targets are stale · **L3** | — | — |
| remote change to the page | — | map the range and targets through the change; if a carried block went: → idle, nothing moves, say so · **F2** | — | — |
| page becomes read-only (lease lost) | — | → idle · clear the line, the fade and the room · **F1** | — | — |
| animation ends | — | — | → idle · show the blocks | → idle · show the blocks |
| a new press on any grip | — | — | → idle · finish the animation first, then the press · **L2** | → idle · the same |

Invariants:
- after `idle`, nothing the drag drew is left (line, slot, bands, fade, room, the page's held height);
- a drop never makes a second copy of evidence (`dragCopies` false);
- a drop at its own gap changes nothing and is not an undo step;
- one drop is one undo step that puts back both the order and the selection (as built).

## 5. Selection of blocks

As built in `blockSelection.ts`. **Ruled and built 8 Dec 2026 (owner):** Shift-↑/↓ extends the selection, and blocks picked apart from the run stay picked (§9's "Shift-click after ⌘-clicks", (b): the run from the anchor is replaced, so it can shrink); Shift-click on a grip extends it the same way (F5 closed, `extendPick`); ↑ and ↓ alone move the picked blocks as ⌥⌘↑/↓ does, **to try**: if it feels wrong, the arrows go back to moving the selection, as in the Quotes lens, and a drag or Cut and Paste moves blocks. "Picked" is a block selection, or a card picked by its grip or ⌘-click (a `bnPicked` flag); a card the caret only arrived on is not, so arrowing through the page never moves a card. **Picking with gaps is built (8 Dec):** ⌘-click on a card (Ctrl-click off the Mac), on its grip or its body but not its fields, picks it or lets it go, and joins a run picked by Shift-↓. A text block has a grip in the gutter (8 Dec), drawn with the + beside the block under the pointer, where a card's grip sits: a click picks the block, ⌘-click adds it or takes it out, and a drag moves it, or every picked block when it is one of them (`GutterPlus.tsx`, `startCarry`). Each run of neighbours is one ProseMirror selection range, so Delete, Cut and Copy act on every picked block in page order; a drag from one carries them all; one undo restores the page and the gaps. Shift-↑/↓ on a pick with gaps goes on from its anchor as a run.

**Scattered selections are wanted (owner, 6 Dec 2026).** Researchers treat quotes, headings and notes as raw material they put in order to tell a story. They send a batch of candidate quotes in without much thought, then pick scattered ones to delete ("not that good now I see them") or to drag under a new heading ("that's the start of a chapter"). So a selection of blocks may have holes. The move rule: the selected blocks land together at the drop gap in their old order, and the blocks left behind close up in theirs (A, C, E among A–F dropped after F give B D F A C E). Cut and paste give the same result, and undo is one step. A selection beats "a heading carries its section": only what is selected moves. The table below is the run-only machine as built. The lab draws the scattered one (`notebook-grip-lab.html`, **Several**, 6 Dec), and its rows follow the table.

**Scattered selection, as the lab draws it.** State `picked(set, anchor)`: any set of blocks, not the title.

| Event | → |
|---|---|
| click on b's grip | picked({b}, b) |
| Cmd-click on b's grip, or on a card's body | b added or taken away · anchor b |
| Shift-click on b's grip, or on a card's body | the run anchor..b added |
| a drag from a picked block's grip | carries the whole set, in page order |
| a drag from an unpicked grip, Cmd held | b joins the set, then as above |
| drop at gap k | the set lands together at k in page order; the rest close up in theirs; the set stays picked |
| Delete, Backspace | the set removed (one undo step) |
| Escape | picked(∅) |

What follows the pointer: the blocks themselves when they are one run no taller than a set share of the window; otherwise a stack of first lines (at most ten rows, fading out, with a count badge) that the lines fly into on lift. The room a gap opens is full size while the first two lines of the block after the gap stay in the window (the join between the last block carried and what follows can be read before letting go); otherwise as much as keeps them in view, never less than the stack, and the rest opens on landing (owner, 6 Dec). Sizing it needs real heights: the shipped card's `content-visibility: auto` gives a card not yet drawn a placeholder height (WebKit: 352 px for 148), so the backport must measure drawn cards. The fallback ("Finder: stays, marked") leaves the originals in place in the selection colour and shows only a line.

| Event ↓ / State → | text | node(b) | blocks(a, h) |
|---|---|---|---|
| click on b's grip | → node(b) (a card, as built); blocks(b, b) for a text block's grip (lab) | → node(b′) | → node(b′) |
| Shift-click on b's grip (lab) | → blocks(caret's block, b) | → blocks(b, b′) | → blocks(a, b′) |
| Shift-↑ / Shift-↓ | at the edge of a block's text, toward a card: → blocks(here, card); otherwise the browser's | → blocks(b, b±1) | → blocks(a, h±1); back onto a: → node(a) for a card, blocks(a, a) for text |
| ⌥⌘↑ / ⌥⌘↓ | moves the caret's block (a heading with its section) | moves b | moves the range, selection follows |
| click in text | — | → text | → text |
| typing, dictation, input method | (types) | evidence guard: refused | refused (a selection of blocks is never typed over) |
| Delete, Backspace | (edits) | → text · block removed (deliberate) | → text · blocks removed (deliberate) |
| drop | — | → the moved block | → the moved range |
| remote change | — | mapped, or → text if b went | mapped, survives edits around it |
| Escape inside a card | → node(card) (§7.3) | — | — |

## 6. Insert menu (as built, `f80e19406`)

| Event ↓ / State → | closed | opened(at) | typed | sub | dismissed(at) |
|---|---|---|---|---|---|
| + pressed | → opened(empty line) · grey "/" hint, no row active | — | — | — | — |
| type "/", "@" or "#" at a word start | → typed | → typed | (filters) | → typed (sub ends) | if another word: → typed |
| type other text | — | → closed · it is body text | (filters) | (filters) | — |
| ↑ / ↓ | — | active row = first / last | moves active | moves active | — |
| Return or Tab | — | no row: → closed, the editor's own key. A row: run it | runs the active row | runs the active row | — |
| choose @ or # | — | → sub(list) · nothing typed | → typed(@ or #) · the "/" retyped as that mark | — | — |
| choose Signals | — | → sub(signals) | → sub(signals) | — | — |
| choose Heading or another block kind | — | → closed · line becomes it | → closed · trigger text replaced | → closed | — |
| Escape | — | → closed (a "/" typed there still opens it: the dismissal maps past it) | → dismissed(at) | → dismissed(at) | — |
| caret leaves the line or word | — | → closed | → closed | → closed | → closed |
| page becomes read-only | — | → closed (the menu draws nothing) | → closed | → closed | — |

## 7. Findings

From building the tables, 6 Dec 2026. **F** findings are in the product; **L** findings are in the lab, fixed in the lab the same day.

**Fixed 6 Dec:** F1–F4 in the product, and L1–L3 in the lab. Each fix has a test for its cell, and each test fails with that fix undone (Chromium and WebKit for the lab; vitest for the product). F5 waits on the owner.

- **F1. Lease lost mid-drag: the line keeps promising a drop.** _Fixed: on a page that is only reading, the drag-over handler puts the line and the fade away and marks the carry dead, so its drop moves nothing even if the page is editable again by then (`blockSelection.ts`). The first fix ended the carry outright; a review on 6 Dec showed ProseMirror's own move then ran once the page was editable again (a paused save resuming), taking a carried card out and putting nothing back. A drop of cards with no carry left (a key or a press ended it) is refused as well._ ProseMirror runs the page's own `dragover` handler whether or not the view is editable, but skips its drop handling when it is not (`prosemirror-view` `dist/index.js:3270`, `4081–4082`). So after another window takes the lease, `setGap` still draws the line. The browser refuses the drop, nothing moves, and the line gives no word why. Fix: `dragover` checks `view.editable` and ends the carry.
- **F2. A remote change mid-drag makes the drop move nothing, silently.** `handleDrop` compares the document at the lift with the current one and does nothing if they differ (`blockSelection.ts`, `was.doc !== view.state.doc`). Any server merge during a drag cancels it, with no message. Fix: map the carried range through the transactions since the lift. Only when a carried block itself went should the drop do nothing and say so, which needs one new string. _Fixed: the carry keeps the range's span mapped through every change, and checks the blocks there are still the ones it picked up (type, and the block id for evidence); when one went, the status region says "The page changed while you were dragging, so nothing was moved." (`notMoved`, 21 locales). This covers the server's targeted changes: blocks it dropped, a withdrawal's marker, evidence it put at the end. A whole-document replace (another window's writing read back) maps the span to nothing, so that drop is refused, which is the right outcome. The fix's commit said it survives "a server merge"; it survives the targeted ones only (review, 6 Dec)._
- **F3. The + vanishes under a resting pointer on any transaction.** `GutterPlus` hides on every editor transaction, including the server's and the drop line's own meta transactions. It comes back only on the next mouse move. Fix: hide on local edits (typing) only, and re-place on others. _Fixed: the + keeps the pointer's last position and places itself again from it on any change but typing (`GutterPlus.tsx`)._
- **F4. The + acts on press.** `onMouseDown` adds the line at once, so a press can't be cancelled by moving off, and Mac buttons act on release. Fix: keep the `preventDefault` on press (focus stays in the editor), and act on a release inside the target. _Fixed: it acts on click; while its press is held the + stays, and a release elsewhere adds nothing._
- **F5. Shift-click on a grip is not a block selection in the product.** ProseMirror treats it as a text selection. The lab extends the block selection; the keyboard has Shift-↑/↓. Owner's choice. _Ruled 8 Dec 2026: it extends the selection; built (§5)._
- **L1. A drag lost its pointer.** Losing focus or pointer capture mid-drag left the lab stuck mid-carry. Now it goes home.
- **L2. A press during the glide was broken.** A new press during the glide copied a block still hidden for the glide, so the picture was blank. The glide now finishes first.
- **L3. A resize mid-drag left the frozen targets stale.** It now cancels the drag.

## 8. What the backport keeps

- The machines, as above, not the lab's code: the lab drives a pointer drag, and the product keeps the native one.
- Reveal, Plus and Grip as one small reducer per page (`GutterPlus` already holds the page's one + by position). The grip moves into it, out of `.bn-nb-evidence:hover`, so text blocks can get one and the reveal zone is the same for both.
- F1–F4 are fixed in the product already (6 Dec), each with a test that drives the event in the state; the port keeps those tests.
- From the Mac-feel review of the lab (6 Dec), for the product:
  - **Picking as the Finder does:** a plain press on a block not picked picks it alone, at once; Shift on the press extends from the anchor, so a Shift-drag carries the run; a press inside the selection waits for the release, so the whole selection can still be dragged; a ⌘- or Shift-click in text leaves the picked blocks. ⌘ toggles on the Mac and Ctrl elsewhere, and on the Mac a Control-click is the context click and picks nothing. ⌘A with blocks picked picks every block. Undo restores what was picked. The lab does all of these (`experiments/notebook-grip-lab-checks/macfeel.cjs`).
  - **Edge autoscroll** while dragging: native drag should get WebKit's own; check it, and that the drop targets hold while the page scrolls.
  - **The flight on the native drag:** WebKit shows the `setDragImage` picture at the pointer from `dragstart`, so page-drawn lines flying into it may show two of everything for a moment. Try it in the drag probe before keeping the flight; if it doubles, ship the stack without it.
  - **A drag that leaves the page** (to the sidebar, or another app) must never remove its blocks, and holes closed for it should reopen while the pointer is off the page: a drop between apps is a copy (HIG).
  - **No copy promise:** set `effectAllowed = 'move'`, so Option never shows the copy pointer for a drag of blocks the page keeps once.
  - **Sizing the room needs drawn cards:** the shipped card's `content-visibility: auto` gives an undrawn card a placeholder height.
  - **Open, for the owner:** whether Shift-click can shrink a range (check the Finder by hand), a plain click selecting a card (it clashes with click-to-edit), the badge's colour, a 3-point drag start, marking a heading's section on press, ⌘X/⌘V on a scattered selection (Move Up/Down gathers it: §9, ruled 7 Dec), VoiceOver announcements (new strings), and a context menu on the grip.
- From the accessibility review (6 Dec). **Done in the product:** a repeated message is announced again (each a new node in its own visually hidden live region); routine "Saving…" and "Saved" are shown, not said, and a save that went wrong is said; Format ▸ Insert… starts a line below a selected card or blocks, as the +; the editor is `aria-multiline`; selected blocks carry the shipped selection edge (4.02:1 light, 4.67:1 dark, where the fill alone is 1.11:1 and 1.14:1). **Not done, with what each needs:**
  - **Announcements, proposed for the owner to approve** (new keys in `notebook.json`, all 21 locales; plain words, no em dash). Said through the same live region:

    | Key (proposed) | English | When |
    |---|---|---|
    | `announce.movedUp` / `announce.movedDown` | Moved up. / Moved down. | ⌥⌘↑/↓ or the menu moved one block |
    | `announce.movedBlocks` | {{count}} blocks moved. | a move or drop of several (CLDR plural) |
    | `announce.atTop` / `announce.atBottom` | Already at the top. / Already at the bottom. | ⌥⌘↑/↓ at an end, where the key is taken and nothing moves |
    | `announce.selected` | {{count}} blocks selected. | Shift-↑/↓ or a click makes a block selection (plural) |
    | `announce.selectedWithQuote` | {{count}} blocks selected, with a quote. | …when it holds a card, so Delete is not a surprise |
    | `announce.removed` | Quote taken out of the notebook. Undo puts it back. | Delete, `n`, or the card menu's Remove |
    | `plusLabel` | Add Below | the +'s name for VoiceOver's mouse tracking (it stays out of the tab order) |
  - **Grey Move Block Up/Down at the ends:** done (6 Dec). The page posts `notebook-move-state` beside `notebook-undo-state`; `BridgeHandler` keeps `notebookCanMoveUp`/`notebookCanMoveDown` (cleared on reset); `MenuCommands` greys each item by it. Tested on both sides (`NotebookLens.test.tsx`, `NotebookMoveStateTests.swift`), each test red with its part undone.
  - **Targets under 24 px:** the + is 24 px (6 Dec) and the grip's target 24 px wide and as deep as its block (8 Dec); `tests/test_notebook_plus_size.py` holds code and stylesheet equal. None is under 24 px now.
  - **A single-pointer move in the browser** (2.5.7): the Mac has Format ▸ Move Block; the browser has no menu bar. A click on the grip opening Move Up, Move Down, Remove from Notebook is new UI, the owner's call.
  - **Typing over a text-only block selection** is swallowed silently: it wants a message, as the card guard's.

## 9. Decisions waiting on the owner (6 Dec)

Each with what it would change, so an answer is enough to build it.

| Decision | Options | What each changes |
|---|---|---|
| **The + after typing** | (a) as now: the + comes back on the next change that is not typing (a caret move, the server's), under a still pointer. (b) As Notion: it stays away until the mouse moves. | (a) nothing. (b) `GutterPlus.tsx`'s `changed` stops re-placing after a typed change until a `mousemove`; one test flips. |
| **A drop onto another project** | (a) a copy there: the words, speaker code and timecode, with the study it came from noted, and no live link. (b) Not allowed: no highlight on another project's row. | (a) a new block kind or a pasted snapshot, a consent note (participants consented to one study; `docs/methodology/consent-gradient.md`), and the sidebar's spring-loading (filed in the launch inventory). (b) nothing beyond the sidebar drop on this project's rows. |
| **The grip's menu** (the lab switch) | (a) build it: a click on the grip opens Move Block Up, Move Block Down, Remove. (b) leave the click as select only. | (a) the browser gets a way to move a block without dragging (WCAG 2.5.7); shipped strings; the lab's `gripmenu.cjs` is the behaviour spec. (b) the browser still lacks one; the Mac has Format ▸ Move Block. |
| **Announcements** | approve, reword or drop the wording in §8 | approved keys go into all 21 locales, then into the live region. |
| **One step for a selection with gaps** — **ruled 7 Dec: (a), built 8 Dec** | (a) Move Up/Down gathers it, as a drop does. (b) Each block steps past its neighbour, gaps kept. (c) Greyed, as now. | (a), in `moveBlockBy`: Up lands the picked blocks, in page order, above the block before the first of them, Down below the block after the last; at the page's end they gather there, and only a run already at the end stays put. ⌥⌘↑/↓, the Format menu and the block menu all go through it. The lab still greys it. ⌘X/⌘V gathers either way. |
| **The grip and its target** | the lab's presets A–E | the grip's size, and with it the last target under 24 px. _Ruled 8 Dec 2026: A, at 24 px wide, 8 px from the + and 8 px off the page; the + round on the seam below. Built the same day; the lab's "As built" preset is the product, for further tuning._ |
| **Shift-click after ⌘-clicks** | (a) adds the run, as now. (b) replaces the last Shift range, so it can shrink (what the Finder probably does; check by hand: list view, click A, ⌘-click D, Shift-click F, then Shift-click E). | `select()` in the lab, and the product's port. |
| **Smaller choices** | the badge's colour (the Finder's red or the accent); a 3-point drag start (the HIG) or the house's 4 px; marking a heading's whole section on press | each is one line in the lab. |

**The right-click menu on blocks (ruled 7 Dec).** The proposal is drawn word by word in `docs/mockups/notebook-block-menus.html`: one menu per kind of selection (a text block, a quote, a signal, several quotes, mixed, mixed with gaps), Finder-style targeting, one fixed group order with groups that don't apply left out, counted items in a mixed selection, and one list drawn natively on the Mac and as the grip's menu in the browser. The owner took the proposal's picks on its four open choices:

- **Move with gaps:** (a), above.
- **Delete is not counted** ("Delete", not "Delete 4 Blocks"), as the Finder's Move to Trash; Undo is there. Remove from Notebook still counts when only quotes are picked.
- **Gather Under New Heading is left out.** With Move gathering, it saves one step for a new string and a new feature; revisit if researchers ask.
- **Paste never replaces, as in Notes** (the owner's check: a right-click on an unselected item in Notes selects it, and Paste appends after it). On words with nothing picked, it goes where a click would leave the caret (WebKit's menu, as today). On a block, after that block. Inside a picked run, after the run's last block, so the paste never splits it. Inside a scattered pick, after the run clicked in. The last two extend what was checked in Notes, which may differ for a right-click inside an existing selection. ⌘V still replaces a block selection; Notes splits the same way.

**Built 8 Dec.** `blockMenu.ts` builds the list from the picked blocks; the Mac app draws it from the right-click message (`blocks` on the context target, `ReportContextMenu.blockItem`), a browser draws it in the page (`BlockMenuPanel.tsx`, the insert menu's panel, the house menu keys). Each item carries its words' key, so the two draw the same words; the shared contract (`tests/fixtures/context-target-contract.json`, `blockMenus`) is checked from both languages. Cut and Copy go through the page on both platforms: it writes out the picked blocks as the editor's own copy would (HTML and text). On the Mac the app puts them on the pasteboard and only then tells the page to remove a Cut's blocks; in a browser the page writes its clipboard and a Cut removes the blocks only once the clipboard holds them whole. Either way a Cut removes only what it copied, while it is still what is picked. **Ruled and built 8 Dec 2026: blocks are ours, words are the system's.** A right-click on words not picked keeps WebKit's own menu (spelling, Look Up, Translate, Writing Tools). On picked blocks the block menu replaces it, but keeps the spelling of a misspelled word under the pointer on top, as Pages does: WebKit draws its guesses and Ignore/Learn Spelling without an identifier, and every other item with one (`ReportContextMenu.spellingItems`). Writing Tools stays off the block menu: it works on words, not blocks. Not yet checked by hand: whether a right-click on a misspelled word inside picked blocks keeps the pick (WebKit may select the word first), and Writing Tools' rewrite through the editor. Paste on the Mac is the web view's own `paste:`, sent only when the page answers that it has a place; in a browser the page reads the clipboard (the browser may ask) and hands it to the editor's own paste. A drag from a grip may be dropped in the gutter beside the blocks as well as on them. New strings, all 21 locales, under `notebook.blockMenu`: Cut, Copy, Paste, Delete, Move Blocks Up / Down, Remove {count} Quotes from Notebook, plus each language's own Star, Copy Quote, the transcript pair and Show in Quotes (a browser never loads the Mac's `desktop` strings). Show in Signals opens Signals and lands on the card by the id Signals gives it (`signalDomId`), through the reveal that brings a reopened study back to its card (decision #182). Shift-click on a grip is still the lab's alone (F5, the owner's call).

**From the security review of the Notebook's export and share (6 Dec), for the owner.** Fixed already: the share download hands over only the export just made (b44bb7e20); the writers check a stored link again (e7b40d7da). Waiting on a ruling, because each changes what Bristlenose deletes, checks or promises:

| Decision | Options | What each changes |
|---|---|---|
| **A withdrawal and the export folder** | (a) a purge that removes an attached quote with an open clip also deletes the files the last export recorded in `<output>/notebook/` (and any half-built folder), and marks that export stale. (b) Leave the folder, and say in SECURITY.md that a withdrawal does not reach it. | (a) `purge_quotes` calls a share cleanup; the folder is Bristlenose's own record, so deleting what it wrote is in reach. (b) a sentence in SECURITY.md and the design doc §4.6. |
| **Names spoken in clip subtitles under Anonymise** | (a) run the name check over the cue text, and add hits to what the export sheet reports. (b) refuse an anonymised share when an edited quote's wording cannot be placed word by word (the original wording, with a name the researcher removed, would return). (c) say it in the export sheet only. | (a) and (b) in `notebook_share.py`; each needs a string. |
| **SECURITY.md's Notebook paragraph** | approve a paragraph covering: the notebook tables in `bristlenose.db`; the `<output>/notebook/` folder; what a withdrawal reaches; that Anonymise blanks participant names only (clips keep faces and voices; subtitles and quote words are not name-checked). | public text: the owner's words. |

**From the server review of 6 Dec (blocks, lease, import), for the owner.** Fixed already: every write route answers 503 busy on a held lock (76379d987). Waiting on a ruling:

| Decision | Options | What each changes |
|---|---|---|
| **A withdrawn participant's "@p3" in the writing** | see design-notebook.md §20, open item (1): refuse (as now: every save after the import is refused), drop the chip, or draw it as removed. | (b) or (c) lets the notebook keep saving after a withdrawal; (b) loses the mention silently. |
| **A note on a quote that had drifted away** | (a) as now: a detached block whose quote drifted on an earlier import keeps its title and note until the 30-day sweep, even after that participant withdraws (no session id on the row). (b) Add a `session_id` to the block row (a schema change, §4.2 "not built") so a withdrawal reaches it. (c) Delete a detached block when its quote drifts away. | (b) keeps §4.6's promise exactly; (c) is simpler and loses the "gone" card's note for undo. |
| **An Add to Notebook click from a card drawn before a Re-analyse** | (a) as now: the toggle reads the analysis id from its own notebook load, so after a Re-analyse a stale card's click can attach whichever new quote now has that id, and on `stale_reference` it re-reads and retries. (b) The quotes load carries its analysis id and the card sends that one, never retrying; a stale card says the study changed. | (b) is an API field and one new string. |
| **The captions track's name on an exported page** | (a) as now: WebKit's captions menu lists the clip's subtitles as "Captions", in English, whatever the export's language. (b) A new `notebook` string, translated, sent with the export's locale resources. (c) Name the track by the interview's spoken language, which would have to reach the export first. | (b) is one string in 21 locales; (c) is a pipeline field. Found by the i18n review of 6 Dec. |
