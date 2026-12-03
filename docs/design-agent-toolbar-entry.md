---
status: plan
updated: 3 Dec 2026
---

# The agent's toolbar entry: a Search + Agent pair

Plan, 3 Dec 2026. Nothing built and no code written. This is a plan for the experimental agent spike branch (`docs/design-agent-spike-brief.md`), not for `main`. It needs the owner's approval, and a review, before any code.

## The owner's idea

> "make a pair of the Apple Intelligence with the search icon. they are two ways of querying the data, and this pair-group would go naturally together and take the far right (trailing) space of the toolbar" (owner, 3 Dec 2026, with a screenshot of Xcode 27's trailing pair: a list icon and a sparkle-on-lines icon in one glass capsule).

The owner's warning, which governs everything below: the toolbar "is the most fragile part of the whole app and you must not break it adding a single icon in a poorly considered way… measure twice, cut once. spike the whole toolbar … to be sure even this trivial-seeming change breaks nothing".

## What we learned first

**The history** (rearrangement doc; `docs/design-desktop-toolbar-appkit.md`; `desktop/gotchas.md` §Sidebar, toolbar and window layout; git log). The toolbar has been rebuilt at least seven times since March 2026.
- **3 Oct:** native `.searchable` was adopted and rejected the same afternoon. It gave the detail column a hidden 938 pt minimum, and the window overflowed.
- **3 Oct:** Search got its own glass capsule and a hand-made priority probe, `ToolbarItemPriority` (`QuotesToolbarControls.swift`), which finds its `NSToolbarItem` and sets `visibilityPriority = .user`. The probe has a filed, unexplained bug: "Search sometimes loses the toolbar fold" (100days P3, 3 Nov).
- **3 Oct:** the move to an AppKit-owned `NSToolbar` was written up and parked.
- **3 Nov:** a DEBUG-only item broke the Release build (an empty builder). The owner's rule "toolbar hacks must be revertable" dates from then.
- **3 Dec, uncommitted, another session:** the Search magnifier is dimmed off Quotes "so the toolbar never changes shape".

**Today's structure** (`ContentView.swift:3111-3403`).
- The `.toolbar` sits on the detail column.
- Leading: the Sessions switcher or the web left-panel toggle, then back and forward.
- Trailing, all `.primaryAction`: Export, the per-lens items (Starred, Display "AA" and Tags `sidebar.right` on Quotes; Library; Heatmap), then a `ToolbarSpacer(.fixed)` on macOS 26+, then Search, shown on Quotes, Sessions, Codebook and Signals, but **not on Project**.
- Search is a hand-made SwiftUI control: a magnifier that expands into a field with tokens. It is not `.searchable`.
- The `.status` pills are separate, each with its background removed.

**Nothing automated guards the toolbar.** No test pins item order, capsules, priority or folding. The evidence has been `SidebarFitTrace.noteToolbar` (launch with `-BristlenoseDebugSidebarFit YES`), the manual checklist in rearrangement doc §6.4, and the owner's eye.

**Apple** (HIG JSON; the macOS 27.2 SDK read locally).
- The HIG: trailing-edge items "remain visible at all window sizes"; the trailing edge is for "buttons that open nearby inspectors, an optional search field"; "group toolbar items logically by function"; "make every toolbar item available as a command in the menu bar"; avoid tint.
- **New since the 3 Oct gotcha:** `ToolbarContent.visibilityPriority(_:)` is in SwiftUI from **macOS 26.1**, and `ToolbarItemVisibilityPriority(higherThan:)` arrives in macOS 27. The gotcha "SwiftUI exposes nothing" is out of date for 26.1+. What `.high` maps to in AppKit (1000, or `.user` at 2000) is **unmeasured**.
- `ToolbarItemGroup` (macOS 11) groups items. On 26+ adjacency fuses capsules and `ToolbarSpacer` splits them, so a group has no shared-capsule API of its own: subitems share one by inference. A `.prominent` item breaks out of its group.
- `searchToolbarBehavior(.minimize)` is unavailable on macOS.
- `.inspector(isPresented:)` exists from macOS 14 and adds a trailing column.
- **Symbols:** `apple.intelligence` is restricted to Apple Intelligence itself, so it can't stand for an agent that may run on Claude. Xcode's lines-plus-sparkle glyph is a private symbol. Public candidates:
  - `text.bubble.badge.sparkles` (2026), a chat bubble with sparkles: the closest to "talk to your data";
  - `sparkles` (2019);
  - `bubbles.and.sparkles` (2022);
  - `sparkle.magnifyingglass` (2021).
- **Xcode 27's pair:** how Xcode builds it is unverified, and for SwiftUI it doesn't matter: see "Measured" below.

## Measured, 3 Dec 2026 (review probes)

Two scratch probes, compiled with the macOS 27.2 SDK and run off-screen on macOS 27.0. They used a toy `NavigationSplitView`, not the app.
- **`ToolbarItemGroup` is not a group in AppKit.** A `ToolbarItemGroup { Search; Agent }` and two adjacent `ToolbarItem`s produce the same `toolbar.items`: two separate items, no `NSToolbarItemGroup`. So a group does **not** fold as one unit, and the pair can split in `»`. The Search probe still finds Search's own item.
- **`.visibilityPriority(.high)` maps to AppKit 1000**, and `ToolbarItemVisibilityPriority(higherThan: .high)` maps to 1001. Neither is the probe's `.user` (2000), but either is enough to order the agent item on macOS 27 without a second probe.
- **An open `.inspector` raises the window's `contentMinSize`**, from 220 to 780 pt when attached to the detail column and to 900 when attached to the split view. A window asked to be 720 came back at 780 or 900. The app pins 700 (`windowMinWidth`): the "two floors disagree" trap (`desktop/gotchas.md:87`).
- **Trailing items do not move when the inspector opens**, so the pair would sit over the inspector column, and Search would expand there, not over the report.
- Scripts: `p.swift` and `q.swift` in the session scratchpad (`tbcheck-rv7`), not kept in the repo.

## The risks, in order

1. **The inspector, which is a plan of its own, not part of "one toolbar item".**
   - It raises the window minimum above the app's pinned 700 pt (measured above).
   - `SidebarAutoCollapse.decide` computes `windowWidth - sidebarWidth` with no inspector term (`DetailFloor.swift:83-84`), so with a 340 pt inspector open the report can sit 340 pt below its floor while the sidebar never collapses.
   - It also shares the right edge with the web Tags panel, which already owns `sidebar.right`.
2. **Fold order.** The agent item folds independently of Search. Unless it gets its own priority it sits at 0 against Search's 2000, so it folds into `»` before Export. Decide which of the two should fold last.
3. **Search changes width.** As the field expands, the agent button slides. When the window is tight, the expanded field and its neighbour compete.
4. **Shape across lenses.** Search is absent on Project, and when a lens isn't available. If the agent shows there, the pair becomes one button. The rule is that the toolbar changes shape as little as possible between lenses (owner, 3 Dec 2026: "it's not perfect but it's trying to not bounce around between lenses"), so a pair that splits on some lenses is a cost to weigh, not a broken rule. Note that showing Search dimmed on Project would add an item on 15 and 26 too, which is a change to Search.
5. **The concurrent edit.** Another session's uncommitted change touches the exact Search item the pair sits next to.

## The plan (revised after review)

**0. Before anything (no code)**
- Wait for the other session's Search-dimming change to be committed on `main`, then create the spike branch from that.
- Owner decisions, asked up front:
  - **(a) The symbol:** settled (owner, 3 Dec 2026): `text.bubble.badge.sparkles`.
  - **(b) The name:** settled (owner, 3 Dec 2026): **"Ask"**, for the tooltip, the menu command and the accessibility label. Never "Apple Intelligence" and never a provider's name.
  - **(c) Search on Project:** leave it absent, so the agent stands alone there (no change to Search on any OS), or show it dimmed so the pair stays put between lenses (a change to 15 and 26 as well).
  - **(d) Fold order:** when the window narrows, should Search or the agent stay on the bar longer?
  - **(e) The agent and the web Tags panel:** can both be open at once on the right?

**1. Fix the trace, then take the baseline.** The existing trace can't serve as the oracle as it stands. `noteToolbar` has one caller, the Search probe (`QuotesToolbarControls.swift:77`), so Project and unavailable lenses emit nothing. Items are named by a per-launch UUID (`SidebarFitTrace.swift:99`), so launches can't be diffed. It doesn't see capsules.
- First commit on the branch, debug-only: print each item's `label` and class (an `NSToolbarSpaceItem` marks the capsule split), and call the trace from a place that exists on every lens.
- Then record the baseline: every lens (Project, Sessions, Quotes, Codebook, Signals); four widths (wide, the screen floor of 1440 pt, tight, the window's minimum); Search collapsed and expanded as separate columns; macOS 15, 26 and 27 (the Tart guests on Iona cover 15 and 26).
- Save the trace lines and a screenshot of each cell. Capsules are judged from the screenshots only.

**2. One seam, default off, revertable** (owner rule, 3 Nov). Behind one DEBUG-only switch, default off, in one commit that a single `git revert` undoes. `docs/design-feature-flags.md:171` says `#if DEBUG` is not for parking a user feature; it is used here only because this is an experimental branch. Build Release and Debug, both, before every commit.

**3. The agent item** (macOS 27+).
- **One adjacent `ToolbarItem` after Search, no `ToolbarItemGroup`.** Search's declaration stays byte-identical, which is the only way "15 and 26 untouched" is literally true. Define the item in a DEBUG-gated `@ToolbarContentBuilder` shaped like `trailingPill` (`ContentView.swift:3234-3247`), so Release never meets an empty builder.
- Adjacency on macOS 26+ puts the two in one glass capsule. Confirm that from screenshots.
- The toggle is a plain `Toggle(.button)` with a `Label` carrying a real title (so it reads properly in `»`), `.help`, the symbol from (a), and no tint or `.prominent`.
- **Fold order:** keep the probe on Search (2000). Give the agent `.visibilityPriority(.high)` (1000), which puts it above Export (0) and below Search, or else the order the owner chooses in (d). Don't add a second probe.
- **Menu parity:** a View menu command with the same name and a shortcut, per the HIG. Check `MenuCommands.swift` for a free shortcut, and route it through the menu-action cookbook (`docs/design-desktop-menu-actions.md`).

**4. Proof before the owner looks**
- The baseline grid repeated with the change, as a diff: only the new item differs, by label.
- The expanded-Search column at tight widths, with the agent button in view.
- `»` contents at the minimum width on every lens.
- VoiceOver reads both items by name.
- Dark and light.
- Release and Debug both build.
- `desktop/scripts/test-swift.sh` stays green.

Then the owner judges it on screen on 15 (unchanged), 26 (unchanged) and 27.

**5. The inspector is a separate plan.** Not part of this change. That plan must:
- add an inspector term to `SidebarAutoCollapse.decide`;
- reconcile `contentMinSize` with the pinned 700 pt;
- measure both attach points in the real window;
- settle the right edge with the web Tags panel.
If the column won't fit at the screen floor, the fallback (a floating panel, or an overlay on the detail column) is an owner decision, because it changes the mockup. Until that plan exists, the toggle may open a placeholder.

**Cut after review:** the `ToolbarItemGroup`; the regression test, because the app-hosted test window has no project and so no trailing items (`SidebarRealWindowProbeTests.swift:7-11`), and a harness would need `toolbarTrailing` lifted out of `ContentView`, which is itself a refactor of the fragile part, so the improved trace is the oracle instead; and the Accessibility Inspector look at Xcode, which is moot for SwiftUI.

## What this plan does not do

- No AppKit `NSToolbar` migration. That is thought through separately in `docs/design-toolbar-appkit-and-search.md`.
- No change on `main`.
- No change to Search's declaration.

## Open questions for the owner

1. ~~The symbol~~ Settled 3 Dec 2026: `text.bubble.badge.sparkles`.
2. ~~The name~~ Settled 3 Dec 2026: "Ask".
3. Search on Project: absent (no change to Search), or dimmed (a change on 15 and 26 too)?
4. Fold order: does Search or the agent stay on the bar longer?
5. The agent panel and the web Tags panel: both open at once, or one at a time?
