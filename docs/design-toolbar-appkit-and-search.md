---
status: decision memo, for the owner
updated: 3 Dec 2026
---

# The AppKit toolbar move and faceted search: together, or not at all?

A thinking memo, 3 Dec 2026. Nothing is built and no code is written. **Question:** should the Mac app's toolbar move to an AppKit-owned `NSToolbar` (parked since 3 Oct, `docs/design-desktop-toolbar-appkit.md`), and should the move go with the real faceted-search work rather than happen piecemeal? Facts carry a file:line or SDK reference; **(inference)** marks the rest. SDK: MacOSX27.2.

## Short answer

**Yes, the two go together: do the move as step 0 of faceted search v2, or not at all. Never inside the agent spike, and never piecemeal.** But the move's best feature has a cost the 3 Oct brief did not record: AppKit's search field has no tokens. So it should be gated by three short spikes, and a fallback is planned in case they fail.

## 1. What the move buys

- **The search item Photos and NetNewsWire use.** `NSSearchToolbarItem` (AppKit `NSSearchToolbarItem.h:22`, macOS 11) sits after the `»` chevron and collapses to a button when space is short, both by itself. It also provides `beginSearchInteraction` (`:56`) for ⌘F and `preferredWidthForSearchField` (`:50`). That covers properties 3 and 4 of the parked brief (`design-desktop-toolbar-appkit.md:19-24`). Property 3, the chevron's position, cannot be done in SwiftUI (`:46-48`).
- **Priorities as a plain property.** `visibilityPriority` (`NSToolbarItem.h:197`) is set on any item. That retires the runtime probe (`QuotesToolbarControls.swift:35-78`), and with it the P3 "Search sometimes loses the toolbar fold" (100days, filed 3 Nov), whose likely cause is the probe's re-apply timing.
- **Separators that follow the split.** `NSToolbarSidebarTrackingSeparatorItemIdentifier` (macOS 11) and `NSToolbarInspectorTrackingSeparatorItemIdentifier` (macOS 14) are at `NSToolbarItem.h:304,311`.
- **The split's minimums, declared rather than inferred.** This is the larger half of option F (`docs/sidebar-column-diagnosis.md:406-426`): the window's minimum follows the columns. An AppKit inspector is explicit: `inspectorWithViewController:` uses a 270 pt standard thickness and `canCollapse` YES (`NSSplitViewItem.h:81-88`), and `canCollapseFromWindowResize` defaults to NO for inspectors (`:126`). That is the opposite of the hidden column minimum that sank `.searchable` (`desktop/gotchas.md:89`), and it is the agent plan's risk 1 (`design-agent-toolbar-entry.md:49`).
- **One code path from 15 to 27.** Every API above is available at the 15.0 floor. The SwiftUI alternative is split by OS version (§3).

## 2. What it costs, and the risks

- **It rewrites the most-rebuilt surface again.** The toolbar has been rebuilt about seven times since March (`design-agent-toolbar-entry.md:18`), and 18 `ContentView.swift` commits since 1 Mar mention it. Rehoming means everything in `ContentView.swift:3111-3403`, the `.status` pills, the sidebar `+⌄` (`:811-826`), the `focusedSceneValue` plumbing, and both sidebar-fit harnesses (`design-desktop-toolbar-appkit.md:78`). The owner's rule applies: one revertable seam, Release built, judged on screen (`feedback_toolbar_hacks_must_be_revertable`).
- **The field has no tokens (newly found).** Neither `NSSearchField.h` nor `NSSearchFieldCell.h` mentions tokens (0 matches). The shipped chips are SwiftUI views with real `NSMenu`s (`SearchFieldViews.swift:211-310`; agent row A1, Built). The suggestions list is a child window anchored under the field (`design-search.md` §7). The header also says "field properties and layout constraints are managed by the item" (`NSSearchToolbarItem.h:26-30`). Putting chips inside an `NSSearchField` subclass without breaking the item's collapse is **unmeasured, and the decisive risk**. If it fails, the move can only offer a plain `NSToolbarItem` hosting today's control, which gets priorities but **not** property 3. Without property 3, the toolbar half of the move buys little that §3 does not.
- **Who owns the window.** The main window is a SwiftUI `WindowGroup(id: "main", for: WindowSeed.self)` (`BristlenoseApp.swift:187`), and SwiftUI owns `window.toolbar`. Giving the toolbar to AppKit probably means an AppKit window controller, which loses or replaces the scene's restoration, `openWindow` and focused values. Setting `window.toolbar` underneath SwiftUI would fight it **(inference; unmeasured)**. This cost is missing from option F's list.
- **Glass grouping.** Today `ToolbarSpacer(.fixed)` gives Search a capsule of its own on 26 and later (`ContentView.swift:3224-3232`). How AppKit decides capsules is unmeasured. The 26/27 AppKit additions are `style` (`NSToolbarItem.h:152`) and `NSToolbarItemGroup.role` (`NSToolbarItemGroup.h:84`, macOS 27). None of them is an explicit capsule split.
- **Option F's two unmeasured questions still stand** (`design-desktop-toolbar-appkit.md:80`): does a resize-collapsed sidebar re-expand by itself, and does a minimum change without a resize collapse or overflow?

## 3. Do the SwiftUI 26.1/27 priority APIs shrink the case?

**Yes, for priorities, and only from 26.1.** `ToolbarContent.visibilityPriority(_:)` and `ToolbarItemVisibilityPriority` `.automatic/.low/.high` are macOS 26.1 (SwiftUI `.swiftinterface:13584-13597,13617-13620`). `init(higherThan:)`/`init(lowerThan:)` are macOS 27 (`:13598-13606`), and so is `Comparable` (`:13613`). On 15 and 26.0 the probe stays, so the app would carry **two mechanisms** for one rule. Which AppKit value `.high` maps to is unmeasured. AppKit's own header suggests ".high is the intended one": to keep an item visible, give it more than Standard but **less than User** (`NSToolbarItem.h:192-194`). The probe sets `.user` (2000, `:39`), above that range. **(Inference:)** that may play a part in the P3 fold bug.

**No, for everything else.** Nothing in the 27.2 SDK places a SwiftUI item after `»` or reaches `NSSearchToolbarItem` other than through `.searchable`, which stays rejected (`gotchas.md:89`). `searchToolbarBehavior(.minimize)` is unavailable on macOS (`.swiftinterface:26343-26349`). `DefaultToolbarItem` kinds are `sidebarToggle` and `title`, with no search kind (`:22667-22672`). So the SwiftUI APIs remove the *probe* argument for 26.1 and later. They do not remove the chevron, inspector or window-minimum arguments.

## 4. Which work needs it

Ideas are numbered as in `docs/mockups/search-ideas.html`, rows as in `docs/design-agent-app-changes.md` §A.

| | Search ideas / agent rows | Why |
|---|---|---|
| **Needs the move** | None, strictly. | Every search idea can ship in today's SwiftUI control. What only the move delivers is Photos' chevron order and the native collapse. |
| **Costs more, the later the move** | A1 (built), A2 group/OR chips, A3 section, A4 session, A5 sentiment, A6 timecode, A17 meaning chip; ideas 02, 03 | Every new chip kind is more chip code to rehome into an `NSSearchField` if the move comes later. The width maths grows too (`fieldWidth`/`chipsWidth`, `QuotesToolbarControls.swift:148-149,287-292`). |
| **Benefits** | Idea 14 / A7 (one search on every lens: a field on every lens folds the same way); Project's global field and ⌥⌘F (`design-search.md` D8; `toolbar-search.html` Part 1, the Project row); idea 11 recent searches (`NSSearchField.recentSearches`, `NSSearchField.h:37-49`); A14 filter menu (one more actions item that should fold before Search); the agent panel's inspector (the split half, §1) | |
| **Indifferent** (web-side or results-side) | Ideas 04–10, 12, 13, 15; A8–A13, A15, A16 | They render in the SPA, not in the toolbar. |

## 5. Recommended sequence

1. **Now, in the agent spike:** no move. If the Search + Agent pair needs a fold order on 27, use `.visibilityPriority` **on the spike branch only**, as the agent plan already says (`design-agent-toolbar-entry.md:81,106`). Its measurement of `.high` feeds step 3.
2. **First step of faceted search v2 (before any new chip kind):** build the toolbar regression test that the agent plan proposes (`:102`). It pins trailing order and Search's priority, and works as the oracle for either path.
3. **Then three spikes, a day or less each, in the test host:** (a) F's two split questions; (b) chips and the suggestions window inside an `NSSearchToolbarItem`'s field, collapse still working, on 15 and 27; (c) the main window under AppKit ownership, with restoration, `openWindow` and the Commands' focused values intact.
4. **Decide on evidence.** If all three are green: move first, toolbar and split together, as one revertable seam, before A2–A6 and A17 are built. If (b) fails: stay in SwiftUI, use `.visibilityPriority(.high)` on 26.1 and later, keep the probe on 15 and 26.0 (lowered to `.high` if (2) shows `.user` is the fold bug), and accept the chevron deviation for good. If (a) or (c) fails, the move is off.

**Why together:** faceted search rewrites the search control anyway, chip cost grows with each facet, and one rebuild beats two on the surface the owner calls the most fragile. **Why not piecemeal:** half an AppKit toolbar under a SwiftUI window is the probe's fragility made larger **(inference)**.

## 6. Open questions for the owner

1. Is Photos' chevron order (search after `»`) worth an AppKit window? It is the one property that only the move delivers.
2. If spike (b) fails, are you content to stay in SwiftUI for good, with priorities via the 26.1 API?
3. Does the agent panel come to `main` before faceted search v2? If it does, the split half of the move (the inspector) gains urgency over the toolbar half, and they could be sequenced apart.
4. Lower the probe from `.user` to `.high` now, as a cheap test of the P3 fold bug, or leave it until the spikes report?
