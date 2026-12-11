---
status: partial
last-trued: 2026-10-04
trued-against: HEAD@main on 2026-10-04
---

# Away with Undo Debt

> **Superseded as the living record, 11 Dec 2026.** Principles, the inventory of every act on every surface, the ⌘Z routing table and the gaps now live in [`design-undo.md`](design-undo.md); record new undo decisions there. This doc is kept as history and is not updated further.

> _Trued 2026-09-12_ — the **Reorder** row said the gesture was inert and therefore
> carried no debt, citing two line anchors that had both moved. Drag-to-reorder
> shipped in `bbda9a6a` (1 Aug 2026), so that row is live debt, and **Move project**
> no longer under-specifies its inverse. See
> [`design-desktop-sidebar-appkit.md`](design-desktop-sidebar-appkit.md) §3.3.

_A running register of desktop actions that mutate state and **should** be undoable —
and which of them already are. The goal, in one line: **nothing confirms, everything
⌘Z's.** Append to the register as undo gaps surface; the systematic pass is tracked in
the private planning backlog._

Surfaced 23 Jun 2026 during folder-delete QA (the AppKit context menu): folder Delete
is immediate + irreversible, while project Remove is toast-undoable — a half-undo-story
that made the gap obvious.

> **Scope note (28 Jul 2026).** This doc's register covers the *sidebar* actions
> (`ProjectIndex` / `projects.json`) and deliberately excludes the report's own
> domain. [`design-undo-catalog.md`](design-undo-catalog.md) is the companion that
> catalogues the excluded half — all five ownership domains, ~50 mutations, ten
> candidate history stacks, and the Swift↔Python boundary problems. It also flags
> **two unreconciled contradictions in this doc** that want settling before anyone
> builds: (1) §Mechanism names `NSUndoManager`, but the shipped `UndoableRemovalStore`
> explicitly rejected it; (2) §Corollaries bans undo toasts, but the one shipped undo
> affordance *is* a toast (and three other design docs propose more).

> **Forward pointer (25 Aug 2026).** [`design-people.md`](design-people.md) draws
> every person action — name, role, "that's me", quote re-attribution, moderator
> renumber — with an Undo, and prices the bridge accordingly: its §D makes the undo
> contract a **step-1 gate** rather than parallel work, because the most frequent
> and cheapest person edits are the ones drawn with it while §D records `canUndo`
> hard-coded false and `NSUndoManager` used nowhere. Those verbs are report-domain,
> so they sit outside the register below by the scope note above; they want adding
> to whichever register survives the merge with
> [`design-undo-catalog.md`](design-undo-catalog.md), which §H4 of that doc expects
> a cross-note in. One correction to the scope note itself: of its two
> contradictions, (2) was **closed 19 Aug 2026** in favour of the ban (see the note
> under §Corollaries); (1) remains open, and §Mechanism's 2026-07-28 supersession
> note is the thing to read before quoting `NSUndoManager` as the target.

> **Update (4 Oct 2026).** The report's half is built: one page-scoped stack
> carrying speaker names, star/hide, tags and text edits, over the `undo-state`
> bridge — `canUndo` is no longer hard-coded false
> ([`design-people.md`](design-people.md) §B10,
> [`design-undo-catalog.md`](design-undo-catalog.md) "What exists today"). For the
> report domain that settles contradiction (1) as the bridge, not `NSUndoManager`;
> the register below — the sidebar's own mechanism — is unchanged. One new
> interaction between the two halves, recorded in the catalog's divide point 2:
> `UndoableRemovalStore`'s pending removal outranked the report stack in Edit ▸ Undo
> and, with no expiry, shadowed it until undone or superseded. Fixed the same day:
> a new act on the report now settles the pending removal, so the removal is only
> ever first when it is the newer act.

## Principle

Destructive and mutating actions should be **immediate + undoable**, not gated behind a
confirmation dialog. A dialog taxes *every* invocation to catch the rare misfire; undo
lets the action stay instant and just *reverses* the misfire. This is the native macOS
pattern, and it's on the project's no-confirm grain (memory
`feedback_dont_invent_confirm_steps` — "the user already chose; the action just happens").

Two corollaries:

- **No confirm dialogs** for reversible actions. Keep a dialog only where an action is
  genuinely irreversible *and* high-stakes — and prefer making it reversible first.
- **No undo toasts.** Toasts are banned (`feedback_toasts_are_morally_bankrupt`). The
  undo affordance is the standard responder-chain `NSUndoManager` → **⌘Z**, plus the
  Edit menu's "Undo &lt;action&gt;". Discoverable, no arbitrary time window, consistent
  app-wide, zero attention-theft.

  > **Resolved 19 Aug 2026 — in favour of the ban.** The contradiction flagged
  > on 28 Jul is closed: `RemoveToast.swift` is deleted, `undoWindow` is gone,
  > and with it every other `desktop.toast.*` message in the app (six in total —
  > four drop refusals, an Add-Files scold, and this one). The 8s fuse mattered
  > more than the toast did: ⌘Z routes through the same store, so **the keyboard
  > shortcut expired too**. Remove is non-destructive, so the window bought
  > nothing and cost the one thing a Mac user can assume about undo.
  >
  > **One deviation from the mechanism this ban names, deliberately.** The undo
  > is *not* on `NSUndoManager`. `UndoRedoMenuContent` gates the whole Edit ▸
  > Undo item behind `!bridgeHandler.isEditing` because the report's WKWebView
  > owns text-editing undo; adopting the system manager would braid removal-undo
  > back into that responder chain, which is why the custom route exists. With
  > the fuse gone it delivers what the ban actually asks for — an undo that names
  > its action, appears in the Edit menu, and waits. If the WKWebView ever stops
  > owning that chain, this is the first thing to revisit.
  >
  > **Still outstanding: the three docs that propose toast-based undo**
  > (`design-project-sidebar.md`, `design-sidebar-tag-assign.md`,
  > `design-quote-triage.md`). The posture is no longer four-way inconsistent —
  > it is banned here, absent from the code, and still *proposed* in those three.
  > They want the same sweep, and none of them has been built.
  >
  > _Changed 15 Oct 2026:_ checked against each doc. No undo toast has been built
  > for any of them, and only one still lists it as open work.
  > `design-sidebar-tag-assign.md` struck its toast through as banned on 20 Sep
  > 2026, and sidebar assign has been undoable with ⌘Z since 4 Oct 2026 (commit
  > "quotes: star, unstar, hide, unhide and tags are undoable (edit > undo,
  > cmd-z)"). That is report-domain undo, outside this register's scope.
  > `design-project-sidebar.md` keeps the toast "with Undo button" only in its
  > original drop table, under that doc's own 23 Apr 2026 superseded banner, which
  > records the shipped toast as having none. `design-quote-triage.md` lists
  > "Bulk-close undo threshold + toast" among items left to the Figma iteration;
  > hide itself is ⌘Z-undoable since the same 4 Oct commit.

**"Undo debt"** = the set of mutating actions not yet wired into that single ⌘Z story.

## The mechanism (one decision, then it's mechanical)

Target: one `NSUndoManager` on the window / responder chain; every `ProjectIndex`
mutation registers its inverse, so ⌘Z (and the Edit menu) restore it. The existing
project-remove **toast retires into it**.

> **Superseded by the implementation as of 2026-07-28 — plan preserved above.**
> `NSUndoManager` was **explicitly rejected** when removal-undo shipped. The sole
> repo-wide mention of it is the rejection itself, `UndoableRemovalStore.swift:23`:
> *"Wired via the Edit menu's `keyboardShortcut("z")` … **Not** via `NSUndoManager`
> — the SwiftUI menu interception is sufficient for the sidebar scope and avoids
> braiding removal-undo with whatever responder chain happens to hold focus."*
> That invariant lived only in a code comment; promoted here so a contributor
> reading the design doc doesn't reach for `NSUndoManager` and regress it. Any
> revival of the plan above must answer the focus-braiding objection first.

**Open scope call (the user's):** ~~bite off the `NSUndoManager` infrastructure pre-TF
vs. match the toast for the few cases now~~ — _restated 2026-07-28: that fork no longer
describes reality. The toast path **shipped**, and ⌘Z routing shipped **without**
`NSUndoManager`. The live question is now: retire the toast into a unified ⌘Z, or accept
toast-plus-⌘Z as the permanent shape? The full surface that decision must cover is
catalogued in [`design-undo-catalog.md`](design-undo-catalog.md)._ Original framing: A *half* undo-story (toast here, nothing there, ⌘Z
nowhere) is worse than either pure option — so the choice is "do it right now" or "stay
fully toast-consistent until the migration," not a mix.

## Register

Sidebar / `ProjectIndex` mutations (desktop chrome). Append as new ones surface.

| Action | Mutates | Undoable today | ⌘Z should restore | Notes |
|---|---|---|---|---|
| **Delete folder** | folder removed; contained projects orphaned to root (`folderId = nil`) | ❌ none (immediate) | the folder + each project's prior `folderId` | the trigger for this doc; non-destructive but silently scatters an organised folder |
| **Remove project from sidebar** | project removed from sidebar (on-disk folder untouched) | ✅ **⌘Z, no time limit** | the project row | _Closed 19 Aug 2026 (`5598bd39`): toast deleted, 8s fuse deleted. A pending removal now survives until the next one supersedes it — one level of undo, which is what an undo stack does. The vanishing row gets `NSAnimationEffect.poof`, the idiom the drag-and-drop HIG names. Not on `NSUndoManager` — see the note above._ |
| **Move project** (to folder / to root) | project `folderId` **and** `position` | ❌ none | prior `folderId` **and** prior `position` in the source scope | `moveProject` routes through `ProjectIndex.apply(_:)` since `bbda9a6a`, so it renumbers both scopes — the forward action is now fully specified, and so is the inverse. It appends (Move-To names a destination, not a slot), so restoring means putting the project back at its recorded index, not at the end. |
| **Rename** project / folder | `name` | ❌ field-local only (while the NSTextField edits) | prior name | the *committed* rename should ⌘Z, not just the edit-in-progress. _Corrected 25 Oct 2026 (N140): "field-local" was an assumption, not a behaviour. Edit ▸ Undo is our own item (`CommandGroup(replacing: .undoRedo)`) and a menu key equivalent is matched before the field editor, so ⌘Z in a rename field undid the report or restored a removed study instead. It now defers to the focused native field (`TextEditingFocus`), so field-local undo is real from that date._ |
| **Choose Icon** (set / clear) | project `icon` | ❌ none | prior icon | |
| **Reorder** project / folder (drag) | `position` across the affected scope (root, or one folder's contents) | ❌ none — **live debt since `bbda9a6a`** (1 Aug 2026) | the prior `position` of **every** item in that scope — a reorder renumbers the whole sequence, so the inverse is a snapshot of the order, not one field | **Was** *"a pre-condition on the reorder work, not existing debt … zero-debt today only because the gesture is inert"* — the gesture shipped, so this is now ordinary debt and the largest unclaimed row here. Folders are draggable (`OutlineNode.dragItem`), `DropPlan.atIndex` is consumed by `ProjectIndex.apply(_:)`, and a drop renumbers every affected scope. The two invariants written for whoever builds the undo still stand, and the second is now load-bearing rather than anticipatory: a multi-select drag is **one** undo step, not N; and the snapshot must cover the source scope as well as the target, because a drag crossing a folder boundary renumbers both. |
| **New Folder** | folder added | ❌ none | remove the folder | low-stakes (empty), included for completeness |

### Out of register (separate domains / genuinely tricky)

- **Project create** (drag-import / + New Project) and **add files to project** (drop)
  touch disk and may start analysis — "undo" would mean deleting copied files or
  cancelling a run. Treat separately: the practical undo is "Remove from Sidebar," not
  a true inverse.
- **React report edits** (hide / edit quote, edit heading, tag ops) live in the SPA —
  the report's **own** undo domain, not this `NSUndoManager`. Don't conflate the two.

## Sweep

A one-pass audit — grep every `ProjectIndex` / state mutation, classify undo-able-ness,
wire the inverses, retire the toast — is tracked in the private planning backlog (the
undo sweep + audit item). This register is the **input list** for that pass; keep
appending here as actions surface so the sweep starts from a real inventory, not a blank
grep.
