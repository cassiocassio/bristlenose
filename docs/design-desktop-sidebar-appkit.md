---
status: partial
last-trued: 2026-11-16
trued-against: working tree on main, 2026-11-16 (status-line slice)
last-trued-sections: [rename slice (2026-07-28), §3.3 reorder slice (2026-09-12), folder-expansion slice (2026-09-26), top-edge slice (2026-09-29), new-item slice (2026-10-03), status-line slice (2026-11-16)]
---

# Desktop sidebar — native AppKit source list (`NSOutlineView`)

## Changelog

- _2026-11-16_ — **status-line slice trued** (`/true-the-docs --topic` sidebar status line). §item 6 said no SwiftUI island belongs in the cell; one has been there since July (the shimmering status line). Recorded as the single exception, with the rule it must follow. The status line is now built in one place, `ProjectStatusLine.make(text:kind:)`.
- _2026-10-03_ — **new-item slice trued** (`/true-the-docs --topic toolbar`). New Project now opens for inline rename on this path too (it set only the SwiftUI path's `renamingProjectID` until 3 Oct). The New-Project affordance is a `+⌄` plain menu on the sidebar column — it is not part of the outline, which never had the SwiftUI path's grey in-list row. §2.6 and §3.4 trued; old text kept inline.

- _2026-09-29_ — **top-edge slice trued** (`/true-the-docs --topic sidebar top edge`, after *"sidebar top edge: the list runs under the toolbar and headings scroll away, as in photos and notes"*). The doc said `floatsGroupRows = true` in three places (§1.3, §2 recipe, §2.1) and nothing about the column's top edge. Scrolled, that pinning stuck the **blank** lens heading under the toolbar as a 32 pt frosted band with a 0.5 pt line, and the hosted outline stopped at the toolbar's bottom edge, so there was a hard clip and no soft scroll edge. Photos and Notes on the same OS pin nothing and let rows fade under the traffic lights. Shipped: headings scroll, the outline runs under the toolbar. §1.4 gains the top-edge paragraph, §3.1 the blank-heading note, §5 the Sidebar Lab, §6 the top-edge QA points and a retired seam risk. The old text stays inline as the delta. The Lab's fixed-lens layouts were explored and not chosen, so §4 decision 1 stands.
- _2026-09-26_ — **folder-expansion slice trued** (`/true-the-docs`, after the fix in *"sidebar folders stay collapsed: the AppKit outline persists expand/collapse"*). §3.4's *"`outlineView(shouldExpandItem:)` + persist on expand/collapse"* row described a port that never happened: the outline **read** `Folder.collapsed` on every `reloadAndRestore()` and **nothing wrote it**, so a triangle click collapsed the view only and the next `update()` — a selection change, a run's progress tick — sprang every folder open. The SwiftUI path's `DisclosureGroup` binding had been the only writer; the port carried the read and lost the write. Both rows (§2.5's reload table, §3.4) now record the as-built, original text kept as the delta. §5 gains the controller harness that pins it.
- _2026-09-12_ — **reorder slice trued** (`/true-the-docs --topic desktop-bridge-and-menu-gating`). §3.3's *"Within-scope manual reorder — DEFERRED future enhancement"* had been false since `bbda9a6a` (1 Aug 2026); the deferral text is preserved inline as the delta. Dropped the same claim from the header's **What remains** list. The three artefacts carrying it moved together — this doc, `design-undo-debt.md` (whose Reorder row read *"not yet reachable"*, with both its line anchors stale), and `design-sidebar-drop-v2.md` (whose 18 Jun banner still called drag-out-of-folder structurally broken). **Still stale and out of this mode's scope:** `desktop/CLAUDE.md`'s *"Scoped 18 Jun 2026 — READ BEFORE re-deriving the drag-drop limits"* gotcha says out-of-folder and between-folder drag don't work; on the AppKit path they do.
- _2026-07-28_ — **rename slice trued** (`/true-the-docs --topic sidebar-rename`). Flipped the header's *"Inline rename DEFERRED — explicitly not built this pass"* to shipped, and retired the "one remaining controller-track item" framing it cited (the `ProjectSidebarOutline.swift` header comment carrying that claim was corrected in the same pass — three artefacts, one sweep). Folder context menu **2 → 3** items; project menu gained **Rename** (and **Analyse**, shipped earlier, previously unrecorded). Closed §6's "Context-menu demux (when menus land)". Added **§2.6** — rename + the reload contract: the four guard-rails share one framing (a per-tick `reloadData` table hosting a live field editor), so they earn a section, not table rows; three invariants promoted from code comments. Added a **"What remains"** statement to replace the retired single-item claim. Line refs in §2.5/§3.4 outside the rename slice still trail (~1,425 → ~1,765 lines) — flagged in the header, not swept this pass. Anchors are `file:line`, not SHAs — the work was uncommitted at truing time.

**Status:** Active · **Alpha / TestFlight** — AppKit ships behind the opt-in `BristlenoseAppKitSidebar` flag, **default-off** through soak (`BristlenoseFlags.swift:11` — a plain `UserDefaults.bool`, no registered default). The cutover — AppKit → default, SwiftUI path deleted — is the **confirmed direction** (22 Jun, supersedes the original Post-TestFlight scoping) but **not yet done**. Note the flag default is *not* a statement of direction: the maintainer runs flag-on, all new sidebar work lands on the AppKit path, and `desktop/CLAUDE.md` already calls AppKit "the shipped source-list sidebar". Build new sidebar features on AppKit; the SwiftUI `List` is the being-deleted path. · updated 29 Sep 2026
**Extends / closes:** `design-desktop-nav-toolbar-rearrangement.md` §2.2 (the parked "AppKit `NSOutlineView` rewrite") · the drag-drop "sidebar apocalypse" forensic (commit `7bf0e96`; gitignored handoff notes)
**Scope:** the macOS desktop **sidebar** — the project list **and** the lens rail (folded into the same `NSOutlineView` as group rows, §3.1). The toolbar (nav/toolbar spec) is untouched. **This is a framework switch, not a redesign:** every existing affordance is rescued verbatim — no UX is rethought.

**Shipped since (23 Jun 2026, `mac-app-layout-reorg`; rename slice 28 Jul 2026).** The body below predates these commits — its `*.swift:NN` line refs trail badly now (`ProjectSidebarOutline.swift` has grown ~1,425 → ~1,765 lines), but the architecture in §2.5 / §3.1 / §6 is still accurate verbatim. What landed:

- **Cell port (Phase 4) complete** — `ProjectRow` ported to an AppKit cell verbatim (`28dae0d`, `52768b1`).
- **Context menus** (project + folder) shipped via `NSMenuDelegate.menuNeedsUpdate` per `clickedRow` — **not** the speculative `menu(for:)` §2.2/§6 anticipated. Project menu is conditional (Stop Analysis · Cancel Copy · Show Diagnostics · Analyse · Locate, all state-gated · Show in Finder · **Rename** · Choose Icon · Move to → · Remove from Sidebar); folder menu is **3** items (**Rename** · Archive disabled · Delete). §6's "when menus land" is now closed (`96c31eb`).
- **Inline rename SHIPPED** (28 Jul 2026) — supersedes the "DEFERRED" note that stood here, and with it the `ProjectSidebarOutline.swift` header's "one remaining controller-track item" framing. Reachable **four ways**, all funnelling into one seam (`beginRename(nodeID:)`, `ProjectSidebarOutline.swift:556`): context menu (project **and** folder), menu-bar Project ▸ Rename, **Return** on the selected row, and **slow-second-click** (the Photos-sidebar idiom). Plus rename-on-create for New Folder and (since 3 Oct 2026) New Project. Mechanism and its four guard-rails: **§2.6**.
- **Top edge (29 Sep 2026)** — headings scroll with the list (`floatsGroupRows = false`, `ProjectSidebarOutline.swift:373`) and the outline runs under the toolbar (`.ignoresSafeArea(.container, edges: .top)`, `ContentView.swift:2640`), so rows fade softly under the traffic lights as in Photos and Notes. §1.4.
- Failure/partial glyph → clickable `DiagnosticGlyphButton` (opens the diagnostic popover); default project icon `circle.fill` → open `circle` (`4e0c584`); Finder folder-of-videos drops wired via `SidebarExternalDrop` (3 cases — root/folder/project; empty-area folds to root, not a 4th case).

**What remains** (replaces the retired "inline rename is the one remaining controller-track item"): the flag cutover to default-on + SwiftUI-path deletion (`BristlenoseFlags.swift:11`, `ContentView.swift:1736`) · folder **Archive** still inert (`ProjectSidebarOutline.swift:1396`, `// Phase 5`) · the lens double-selection VoiceOver gap (§6) · `reloadData`-on-every-`update` churn (§6) — now *more* load-bearing, since a live rename survives it only via the §2.6 freeze.

---

## 0. Why this exists

The nav/toolbar rearrangement shipped the sidebar lens rail + rebuilt toolbar. Visual QA against Mail / Photos / Notes / Finder surfaced that **neither** our SwiftUI lens rail **nor** our SwiftUI project `List` matches the native macOS **source-list** selection: a neutral grey ground with the selected row's icon **and** text tinted to the accent, *focus-stable* (it doesn't flip to a saturated accent fill when the table loses first-responder).

That look is **structurally unreachable from pure SwiftUI.** `List(selection:)` can only emit the *emphasized* table selection — a vivid accent fill with white content that flips vivid↔grey on focus. There is no public SwiftUI knob for `NSTableView.selectionHighlightStyle = .sourceList`.

Apple's own flagship apps keep their sidebars in **AppKit `NSOutlineView`** for exactly this reason. Verified this session: Notes / Photos / Finder all link `AppKit.framework` directly (not Catalyst — Maps is the Catalyst contrast, its SwiftUI coming from `/System/iOSSupport/`); all *also* link SwiftUI (so linkage alone proves nothing), but the **behavioural** proof is dispositive — source-list selection is AppKit-only, our SwiftUI `List` shows the emphasized style (the contrapositive), and Notes/Photos don't flip on focus. Their sidebars are `NSOutlineView`. Both apps predate SwiftUI (2012 / 2015).

**Posture (nav spec §0):** *"99% SwiftUI… targeted AppKit surgery where SwiftUI genuinely can't deliver — the exception, not a retreat."* This is that exception, earned by a visible defect on a flagship surface. **Bonus:** the same migration subsumes the long-parked drag-drop "sidebar apocalypse" — one `NSOutlineView` buys both the source-list look *and* the unified insertion model that fixes out-of-folder / between-folder drag.

---

## 1. The benchmark — the macOS source list (what we're matching)

> The whole look is produced by one switch: `NSOutlineView.selectionHighlightStyle = .sourceList`, inside an `NSScrollView`, in the `NavigationSplitView` sidebar column. Everything below falls out of that + `NSTableCellView` cells + ~~`rowSizeStyle = .default`~~ → **`.custom`** (see the banner below). **The spec rule throughout: these are system-drawn — we do not set colours, metrics, or selection fills.**

> **Superseded on `rowSizeStyle` (28 Jul 2026).** This doc says `.default` in four places (§1, §2 recipe, §2.2, §2.3). **Shipped is `rowSizeStyle = .custom`** (`ProjectSidebarOutline.swift:276`), and it is *required*: `.default`/`.small`/`.medium`/`.large` all pin a fixed style height and **never call** `heightOfRowByItem` (`:1196`) — no error, no warning, the variable-height work is simply inert. The two-line project cell needs it. Cost: a row-pitch fix was committed and did nothing until `.custom` was set. Consequence you now own — `.custom` also drops the style's automatic icon sizing, so icon `pointSize` is explicit (`ProjectCellSpec`). Same hard rule is in `desktop/CLAUDE.md`. The `.default` mentions below are preserved as the pre-contact design intent (icon-size tracking), which `.custom` trades away deliberately.

### 1.1 Selection
- **Ground:** neutral grey / translucent rounded-rect behind the selected row — *not* an accent fill. Drawn by `NSTableRowView`.
- **Content:** the selected row's **icon** tints to the user's accent colour; the **label** takes the system's selected-content colour (a high-contrast neutral), **not** accent. *(Don't chase accent-coloured text — forcing it fights the `backgroundStyle` behaviour we came for. Verify the exact tint against the live SDK on a real `NSOutlineView`.)*
- **Focus-stable** — the differentiator vs SwiftUI:
  - Window key **+** table first responder → full accent tint on content; grey ground at full strength.
  - Window key, focus **elsewhere** (e.g. the web report pane) → **persists** — grey ground + accent content largely unchanged. *(SwiftUI's emphasized selection de-emphasizes here; that's the bug.)*
  - Window **not** key → ground desaturates to a quiet grey, accent softens. System-drawn — don't fight it.
- **Rule:** selection colour is *system state*, never a colour we own (`feedback_state_via_semantic_colour_emphasis_via_neutral_ladder`; HIG color §App-accent-colors). The exact `NSColor` resolution is system-internal — **do not hardcode constants.**

### 1.2 Spacing · alignment · the icon column
- **Uniform icon column** — every row's icon occupies the same leading column; labels align regardless of glyph width. *(This is today's wonky-alignment bug — `person.2` shoving "Sessions" right — gone for free with a cell template.)*
- **Row size tracks General ▸ Sidebar icon size** (Small / Medium / Large): row height, glyph size, text size all follow the system setting. Keeps `macos-ux-checklist.md`'s "row-height follows icon-size ✓" true after the rewrite.
- Metrics (row height ≈24pt medium, icon ≈16pt, icon→text gap, leading inset) are **system-provided — we do not set them.**
- **Free native behaviours the SwiftUI `List` lacked, all system-drawn — retired from our code:** **type-to-select** ("ik" → IKEA — the headline win), **keyboard expand/collapse** (←/→ on folders) + arrow nav, **no row separators** (hairlines read as "settings table"), **per-level icon-column alignment** (`indentationPerLevel` — code sets 14pt, `ProjectSidebarOutline.swift:108`), **right-click highlight ring**, **select-all-on-rename**, and the **blue insertion-line** drop affordance (which *deletes* today's hand-drawn `RoundedRectangle.stroke` highlight).

### 1.3 Structure
- **Multi-group source list** (Finder-style): a **lenses** group (the 5 mode rows, §3.1) · a **"Projects"** group (mixed case, Finder-style — *not* all-caps) holding project + folder rows · **built for more groups** (more headers are coming). ≤2 levels of project hierarchy (HIG); one folder level today, deeper nesting becomes free.
  - **Future (user, 22 Jun — "one day"): a bottom-pinned "Archive" / "Trash" group**, always last regardless of `position`. This is the Notes "Recently Deleted" / Mail Trash *destination* pattern — a row you navigate **to** — which is native and **distinct** from the deprecated bottom +/−/gear *action* strip (`feedback_no_bottom_of_sidebar_actions`); the ban is on bottom *actions*, not bottom *destinations*. Open choice for that day: **Archive** (keep-but-hidden) vs **Trash** (delete-with-grace-period) — two different concepts, pick then. The multi-group structure accommodates it cheaply.
- **Native disclosure triangles**; group headers **scroll with the list** (`floatsGroupRows = false`, `ProjectSidebarOutline.swift:373`), as Photos' and Notes' do. _Was, until 29 Sep 2026: "floating/pinned group headers (`floatsGroupRows = true`)". Pinned, the blank lens heading (§3.1) stuck under the toolbar as a frosted band with a line of its own._ This is top-edge pinning only; the bottom-pinned Archive/Trash group above is an ordering rule, not `floatsGroupRows`.

### 1.4 Material / glass (macOS 26)
- The sidebar glass/vibrancy is owned by the `NavigationSplitView` sidebar column; the AppKit content renders *into* it. **We add no `NSVisualEffectView`** (double material = wrong). Standard system components adopt the material automatically (HIG materials). **But the column's glass is not *quite* free:** the one material thing we *do* set is a **removal** — `scrollView.drawsBackground = false` + clear `NSOutlineView` background — or the scroll/table's default opaque `controlBackgroundColor` paints a slab over the column's vibrancy (the opposite failure from double-material, equally wrong). QA under **Reduce-Transparency** specifically. Selection / groups / disclosure / row-sizing are all **floor-level (Sequoia 15)**; only the surrounding glass is 26-era — `#available`-gate chrome only, per the nav spec meta-rule.
- **The top edge is the second thing we set: the outline runs under the toolbar** (29 Sep 2026). A SwiftUI `List` sidebar extends under the titlebar by itself; a hosted `NSViewControllerRepresentable` does not, so the scroll view's frame began at the toolbar's bottom edge (51.5 pt on macOS 27). That gave a hard clip where content met the toolbar, and no soft scroll edge, because macOS draws that only where a scroll view underlaps the toolbar. `automaticallyAdjustsContentInsets = true` (`ProjectSidebarOutline.swift:403`) had nothing to adjust for. The fix is `.ignoresSafeArea(.container, edges: .top)` on `ProjectSidebarOutline` (`ContentView.swift:2640`); the automatic insets then keep the first row clear of the traffic lights. **The two settings only work together:** under the toolbar with headings still pinned keeps the band and line; headings unpinned without the underlap keeps the hard clip. Measured in Diagnostics ▸ Sidebar Lab (§5) against Photos and Notes, where the sidebar shows no line at all and rows fade out between about 30 and 45 pt from the window top.

---

## 2. The least-bespoke AppKit recipe

```
NavigationSplitView {
    ProjectSidebarOutline()
        .ignoresSafeArea(.container, edges: .top)   // run under the toolbar (§1.4) — added 29 Sep 2026
} detail: { … }

struct ProjectSidebarOutline: NSViewControllerRepresentable {  // controller, not view — real lifecycle
    func makeNSViewController(context:) -> SidebarOutlineController
    func updateNSViewController(_:context:)                     // push model snapshot + @Binding in
    // the controller IS the dataSource + delegate (no separate Coordinator)
}

// Inside the controller:
NSScrollView(hasVerticalScroller: true)
└─ NSOutlineView
     selectionHighlightStyle = .sourceList   // ← buys the whole look
     style = .automatic                        // resolves to source-list in a sidebar; `.sourceList` enum case is soft-deprecated — verify vs live SDK
     floatsGroupRows = false                    // headings scroll (§1.3) — was `true`, pinned, until 29 Sep 2026
     rowSizeStyle = .custom                      // REQUIRED for heightOfRowByItem (was .default)
     headerView = nil                            // sidebars have no column header
     allowsMultipleSelection = true              // preserve today's Cmd/Shift multi-select
```

`NSViewControllerRepresentable` (not `…ViewRepresentable`) — the outline owns real lifecycle: scroll view, data-source/delegate objects, menu + first-responder wiring. The controller (itself the dataSource + delegate — **no separate Coordinator**) reports user selection out via the `@Binding`; selection state + restore stay in SwiftUI (§2.5).

### 2.1 What AppKit draws — DO NOT reimplement
| Behaviour | Mechanism |
|---|---|
| Grey selection ground + focus-stability | `selectionHighlightStyle = .sourceList` |
| Accent tint of selected **icon** (label takes system selected-content colour, not accent) | `NSTableRowView` sets `backgroundStyle` → `NSTableCellView` forwards to its `imageView`/`textField` (automatic) |
| Row height / glyph / text tracking the icon-size setting | ~~`rowSizeStyle = .default`~~ → **`.custom`** + explicit `heightOfRowByItem` — we own row height AND icon `pointSize` (see the §1 banner) |
| Disclosure triangles | native `NSOutlineView` |
| Group-row styling ("Projects" header) | delegate `isGroupItem` + a plain `NSTextField` cell (system applies group attributes) |
| Top-edge scroll fade under the toolbar | the system, once the outline underlaps the toolbar (§1.4). Headers are **not** pinned: `floatsGroupRows = false` is a deliberate opt-out (_was_ "Floating/pinned headers — `floatsGroupRows = true`") |
| Sidebar vibrancy / glass | the `NavigationSplitView` sidebar column |

### 2.2 What we must provide (unavoidable content)
- **Data source** — `numberOfChildrenOfItem` / `child:ofItem:` / `isItemExpandable`.
- **Delegate `viewFor:`** — a configured `NSTableCellView` per row (set `imageView.image`, `textField.stringValue`).
- **Selection bridge** (the controller) — push user selection out by writing the `@Binding` (`onSelectionChange`); render external/programmatic selection in via `applySelection` (§2.5).
- **Drag / drop + reorder** — `NSOutlineViewDataSource` pasteboard methods. *This is also the apocalypse fix (§3.3 Phase B).*
- **Context menu** (`NSMenu` via `menu(for:)`) + **inline rename** (editable `textField`).

### 2.3 Over-bespoke traps — the scope fence
1. **The one rule: use `NSTableCellView`, never a bare `NSView` cell.** The moment you abandon it you lose automatic `backgroundStyle` forwarding and must hand-write accent-tinting + selected-text colour — *exactly the system behaviour we switched to AppKit to get.* Extra content (trailing status glyph) → **subclass** `NSTableCellView`, add outlets; never replace it.
2. ~~**Don't hardcode `rowHeight`** — breaks icon-size tracking. Use `rowSizeStyle = .default`.~~ **Reversed 28 Jul 2026** — the two-line cell needs variable heights, so shipped is `.custom` + `heightOfRowByItem`. Icon-size tracking is the deliberate trade; metrics are pixel-tuned in `ProjectCellSpec`. Trap: any style *other* than `.custom` makes `heightOfRowByItem` silently inert.
3. **Don't add an `NSVisualEffectView`** — the column supplies the material.
4. **Don't draw a custom selection fill or disclosure triangle** — both native.
5. **Don't build a custom group-header view** — a plain string cell gets group styling automatically.
6. **Trailing status stays plain AppKit (`NSImageView` + `NSProgressIndicator`) — never an `NSHostingView` of the SwiftUI indicator.** Hosting a SwiftUI island in the cell re-introduces the cell-reuse + `backgroundStyle`-forwarding + popover-anchoring problems the whole migration exists to escape (trap #1, one level down). The cell carries **two image views with opposite tint policies**: the leading identity `imageView` *inherits* accent via `backgroundStyle`; the trailing status glyph sets `contentTintColor` *explicitly* to its semantic colour. `backgroundStyle didSet` is hand-implemented **per-subview** — the "automatic forwarding" (§2.1) only covers the standard `imageView`/`textField`, not the rich subviews.

   **One exception, recorded 16 Nov 2026: the shimmering status line.** A running row's status text is the shared SwiftUI `ShimmerText` in an `NSHostingView` (since July 2026, "shimmer: thinking-text sweep on activity chip + native sidebar status line"; design-motion §4.7.1), because the sweep has one implementation and the tuner reads it. It is display-only text, so it has no popover to anchor and takes no tint from `backgroundStyle`; the reasons above do not reach it. It did bring a fault of its own kind: unframed SwiftUI content is centred in a hosting view that Auto Layout stretches, so "Screens · 2 of 3" sat centred under the project name until 16 Nov. **The status line is built only by `ProjectStatusLine.make(text:kind:)`** (`ProjectStatusLine.swift`: plain label, shimmer host, or text button), which owns font, colour, truncation, priorities and leading alignment for all three; `projectTwoLineCell` only chooses the kind. `ProjectStatusLineTests` draws each kind stretched and reads where the ink starts. A new kind of status line is a new `Kind` there and a case in that test, not a branch in the cell.

### 2.4 The cell — bn.app's row on `NSTableCellView`
`ProjectRow`'s content becomes an `NSTableCellView` subclass:
- `imageView` (leading identity icon; `contentTintColor = nil` → **inherits accent via `backgroundStyle`**; SF Symbol via `NSImage(systemSymbolName:)` + a **scale-based** `NSImageSymbolConfiguration` so the glyph rides row size — never an absolute `pointSize`).
- `textField` (project name; editable for inline rename).
- **Extra subviews** (the rich content): trailing **session count**; the **activity indicator** (running spinner / copy determinate ring / failure glyph → diagnostic popover); the **subtitle line** (`ProjectSubtitle.resolve`, kept as a pure testable helper); the **availability / iCloud qualifier**.
- **Trailing status slot sets `contentTintColor` explicitly** to its semantic state colour (it must *not* inherit accent) — the `leading = identity / trailing = state` row-anatomy rule (`feedback_sidebar_row_anatomy`).

### 2.5 Selection funnel + reload contract — the spine (read before §3.4)

> **The load-bearing asymmetry — and how Phase A sidestepped it.** SwiftUI's `List(selection:)` is a *value binding* — assigning to it **is** the side-effect channel, so serve-switch / persist / bridge ride it for free, for programmatic writes *and* user clicks alike. A raw `NSOutlineView` has **no binding** (`outlineViewSelectionDidChange(_:)` fires on user clicks but **not** on `selectRowIndexes(_:)`). The original plan in this section was to rebuild that side-effect channel by hand in AppKit; **what shipped keeps the SwiftUI binding instead.** Selection STATE stays in a SwiftUI `@Binding var selection` (`ProjectSidebarOutline.swift:22`); the controller only *renders* it and *reports* user changes back. So the existing serve/persist/consent wiring (`ContentView.applySelectionChange`, `:365-370,572-632`) is **reused untouched**, and the programmatic-selection trap is sidestepped, not paid (`ProjectSidebarOutline.swift:5-9`).

**Item identity (the foundation).** `Project`/`Folder` are value types; `NSOutlineView` holds items **by reference**, and `@Published var projects` is wholesale-reassigned on every `save()`. Feed `Project` values directly → the outline drops selection and collapses folders on every mutation. **A UUID-keyed reference node** (`final class OutlineNode` with `isEqual`/`hash` off a stable `id` string keyed on the model UUID — `OutlineNode.swift:35-49`) makes identity survive array swaps — the AppKit manifestation of the `Identifiable`/UUID-stability the SwiftUI `List` got free. Foundation, not refinement.

**The funnel IS the binding.** Two directions, both through `@Binding var selection`:
- **User click →** `outlineViewSelectionDidChange` builds the `SidebarSelection` set from `selectedRowIndexes` (lens/group rows map to `nil`, filtered out) and calls `onSelectionChange`, which writes the binding (`ProjectSidebarOutline.swift:346-361`, closure set at `:42-44`). SwiftUI then fires `.onChange(of: selection)` → `ContentView.applySelectionChange` → the existing ordered side-effects (`bridgeHandler.reset()` → sole-selection branch → `persistedProjectID` → `updateLastOpened` → **consent+availability gate** → `switchProject`, single `switchTask`+`generation` discipline, `ContentView.swift:572-632`).
- **Programmatic →** set the binding; SwiftUI pushes it in via `updateNSViewController` → `applySelection`, which wraps `selectRowIndexes` in `isApplyingProgrammatic = true` (`:158-160`) so the delegate's echo is suppressed (the `outlineViewSelectionDidChange` guard, `:347`).

- **Re-entrancy guard (`isApplyingProgrammatic`) is mandatory** — without it `selectRowIndexes` re-enters the delegate → loop / double serve-start.
- **No "~15 programmatic sites to enumerate" gate** (the original plan here) — because state lives in the binding, every `selection =` site (new-project, drop-onto-existing, undo-restore, locate-success, context-menu navigate, deselect-to-empty) already rides `.onChange` exactly as under the SwiftUI `List`. That is the *point* of keeping the binding: the BUG-3 "highlights but serves nothing" class can't reappear per-site, because no site writes the outline directly.
- **Consent+availability gate stays in `applySelectionChange`** (co-located with `switchProject`), **never** in `shouldSelectItem` — that delegate only reports selectability (`:216-230`, see its DEAD-END note).

**`@AppStorage("selectedProjectID")` restore** is the existing SwiftUI `.onAppear` path (`ContentView.swift:396-402`), gated `selection.isEmpty && projects.contains(id)` with the stale-deleted-ID guard — unchanged by this migration (it writes the binding; the outline renders it). No AppKit `hasRestored`-after-`reloadData` dance was needed.

**Reload contract — Phase A is deliberately blunt.** `update()` calls full `reloadData()` on **every** model push (`ProjectSidebarOutline.swift:130`), then re-expands groups/folders and re-applies selection. Simple and correct; the cost is churn (§6 "Deferred: `reloadData` on every `update`"). The targeted-`reloadItem` contract below is the **Phase-B-or-later optimisation, not shipped:**

| Mutation / live signal | Targeted reload (future) |
|---|---|
| rename | `reloadItem(node)` |
| move project | `reloadItem(oldParent, reloadChildren: true)` + new parent |
| remove / restore | animated `removeItems`/`insertItems`, else `reloadData()` (avoid dangling-item crash) |
| live `unanalysed` / `pipelineRunner.state` / copy fraction | sink → `reloadItem(node(forProjectID:))` — else the activity ring freezes + count goes stale (the WAL count-blank class) |
| folder collapse | ✅ **manual `folder.collapsed`** (25 Sep 2026) — `outlineViewItemDidCollapse`/`DidExpand` → `ProjectIndex.setFolderCollapsed`, only when the value changes. Not autosave: nodes are rebuilt every `update()`, and `projects.json` is the record the SwiftUI path already reads. _Was: "`autosaveExpandedItems` + `autosaveName`, else manual `folder.collapsed`"._ |

### 2.6 Inline rename + the reload contract (SHIPPED 28 Jul 2026)

Rename is the one feature that collides head-on with §2.5's reload contract, which is why it gets a
section rather than a table row: **an `NSText` field editor is a subview of the edited cell, and
`update()` calls a full `reloadData()` on every model tick** (`liveData` is `@ObservedObject`, so
that's ~1 Hz+ during a run). An unguarded reload tears the field editor down mid-type and eats the
keystrokes. Four guard-rails, one framing — all four are AppKit responder/field-editor lifecycle,
so **no unit test can catch any of them**; they're on-device acceptance only. _(The freeze itself is now tested with a real field editor in an off-screen window, 21 Oct 2026; the other three still aren't.)_

| Guard-rail | Where | What it closes |
|---|---|---|
| `editingNodeID` reload freeze | `update()`, `paletteDidChange()`, `refreshRowsAroundRename()` | While non-nil, `update()` **and** `paletteDidChange()` skip the full `reloadData()`. During an active edit the correct number of reloads of **the edited row** is **zero** — even a targeted `reloadItem` kills the editor. Since 21 Oct 2026 (R56) `update()` redraws every *other* row in place (`reloadData(forRowIndexes:)`), so a run's progress keeps moving while a name is typed; only when the rows are the same rows (`OutlineTree.rowsToRefreshDuringRename`), since an added or moved study would shift them under the field. Pinned by `SidebarOutlineDropAndRevealTests` (a real field editor in an off-screen window). |
| `validateProposedFirstResponder` override | `:158-161` | The default table implementation *refuses* the editable field — it looks focused but keystrokes fall through to type-select. Approve editable `NSTextField`s explicitly. |
| `selectionChangedByCurrentClick` | `:227-233`, `:614`, `:963` | The click that *made* the selection must never also arm slow-second-click rename. State, not a timing threshold — exact rather than heuristic. |
| `renameArmTimer` + `doubleAction` cancel | `:234-239`, `:644-659` | The action method fires for the first click of a double-click too, so arming defers by `NSEvent.doubleClickInterval` and a double-click cancels it. |

**Invariants — promoted from code comments because they are precisely the class that gets re-broken:**

- **Begin with `editColumn(0, row:with:select:)`, not `makeFirstResponder` + `selectText`** (`:569-573`). The latter leaves the *outline* as first responder: the field draws its selection, but typing does nothing (it goes to type-select). This is the canonical view-based-table begin.
- **Read `NSEvent.doubleClickInterval` from the system; never hard-code it** (`:237-238`). It is a user-tunable Accessibility setting (Settings ▸ Accessibility ▸ Pointer Control).
- **Clear `editingNodeID` *before* mutating the model** (`:732-736`), or the republished `update()` sees the guard still set and never reloads.

**Commit semantics** (Finder/Notes/Xcode, verified against the HIG + shipping apps): Return commits ·
Escape reverts · **click-away commits** (`controlTextDidEndEditing`, `:727`) · empty string reverts to
the prior name, never writes a blank label.

**Click-away is two paths (5 Dec 2026).** A click on the outline ends the edit by taking first
responder. A click on a toolbar button or the report did not: neither takes first responder, so the
field stayed open. `watchForClickAway()` installs a window-scoped local mouse-down monitor for the
life of the edit; a click that hit-tests outside the outline calls `makeFirstResponder(outlineView)`,
which commits as Escape's path does without `cancellingEdit`. Clicks on the outline are left to the
table. Switching window or app leaves the edit open, as any text field does. The hit test starts at
the window's frame view (`SidebarClickTarget.view(hitBy:in:)`, shared with the empty-space deselect),
not the content view: the list runs up under the toolbar, so over a scrolled list the content view
answers "a row" for a click on a toolbar button. Pinned by `aToolbarButtonOverTheListEndsTheName`;
`aRealClickOffTheSidebarEndsTheNameAndTheWatch` sends a click through `NSApp` so the monitor itself
is exercised, and its removal with the edit.

**The field opens borderless and filled (5 Dec 2026).** `beginRename` makes the label editable with
`drawsBackground` + `.textBackgroundColor` and the exterior focus ring: the white edit box Finder and
Mail show. It used to turn on `isBezeled` + `.squareBezel`, which insets the text 4pt on every side
and grows the field 16pt → 24pt (measured): with the name pinned to the cell's top and the status
line hung from its bottom, the name jumped and the status line was pushed down as editing began.
Two traps on the way to the fill: `field.drawsBackground` drops a label's 2pt alignment inset, so
Auto Layout moves the frame and the text 2pt right (the renamable cells' name is a
`SidebarNameField`, which keeps its label insets); and a fill on the field *editor* instead draws
off screen but shows as the row's grey in the app, because a field that draws no background is
rendered with the sidebar's vibrancy, its contents included. Pinned by
`theNameStaysPutWhenItsFieldOpens` (where the drawn ink begins) and `theOpenNameHasAnEditBoxFill`
(the fill, and `allowsVibrancy` false).

**Trigger plumbing.** `ProjectIndex.pendingRename: UUID?` (`ProjectIndex.swift`; consumed by `maybeStartRename()` in `ProjectSidebarOutline.swift`; `NewItemFallback` in `WindowCommandFocus.swift` feeds it when no window is open) mirrors
`pendingIconReveal` — a one-shot, non-persisted signal consumed by the controller off the tail of
`update()` (`:543-549`). All four entry points plus rename-on-create feed it or `beginRename` directly.

> **Dual-write during soak.** New Folder (and, since 3 Oct 2026, New Project via `renamingProjectID`) currently sets **both** `ContentView.renamingFolderID`
> (SwiftUI row) and `projectIndex.pendingRename` (AppKit controller), and both notification observers
> are live simultaneously (`ProjectSidebarOutline.swift:356-361` and `ContentView.swift:2433-2440`).
> The AppKit side is authoritative whenever the flag is on; the SwiftUI side is inert. **Both die at
> the flag cutover** — delete them together, not one at a time.

Why Return is free to mean rename here (the survey in `design-project-sidebar.md` originally argued
the opposite): in this sidebar **selection already opens** — clicking a project serves its report — so
Return has no "open" job left to collide with. Same reasoning admits slow-second-click without
ambiguity against a future double-click-to-open-in-new-window.

---

## 3. Scope, phasing, what stays

### 3.1 The lens rail — folded into the outline as group rows (DECIDED 22 Jun)
The 5 lenses become **non-selectable rows in the same `NSOutlineView`** — a group at the top, above the "Projects" group. They fire `switchToTab` (mode); they do **not** join the project selection set. One real source list, no SwiftUI/AppKit seam. The active lens shows the source-list selected-state **system-drawn** — it's kept genuinely in the table's `selectedRowIndexes` (`applySelection` + `selectionIndexesForProposedSelection`) but carries no `SidebarSelection` (lens nodes return `nil`, filtered in `outlineViewSelectionDidChange`, so **serve never sees it**), so the table renders its capsule **identically** to a selected project — exact colour / margin / radius. The selection colour is internal to the table and matches **no public UI-element-colour token** (verified 22 Jun by sampling every token via a throwaway probe, not retained), which is *why* genuine selection, not a hand-placed capsule, is the only exact path (the earlier flat-fill / `NSVisualEffectView` attempts are retired). Mode-vs-selection is the orthogonal split: lens rows switch mode (and are **dimmed + inert when no report is showing** — `lensesEnabled`, restoring the old LensRail's `isEnabled` gating), project rows drive serve.
  - **The lens group's heading is blank** (`ProjectSidebarOutline.swift:1437-1443`, title `""` — "lens" is code-internal) and 32 pt tall like any non-project row, so at rest it reads as top padding above the Project lens. Since 29 Sep 2026 the lenses **scroll off** with the list, as Library and Collections do in Photos; ⌘1–⌘5 still reach them. While headings pinned, this blank row was the frosted band under the toolbar (§1.3).
  - **Future enhancement (user, 22 Jun — post-TF): remember per-project view state.** Switching projects loads the new report at its overview route, so the lens resets to **Project** each time (fine for TF). Post-TF: remember **each project's last-selected lens** *and* **the scroll position within each lens**, so returning to a project restores exactly where you were (per-project × per-lens state). Ties into the retained-WebView work (`design-desktop-switch-performance.md` Phase C). The outline is a multi-group source list (lenses · Projects · future groups, §1.3). The `VStack`-not-a-`List` constraint that previously forced the rail out of the list is **removed by this migration** (the positional finders retire, §3.2).

### 3.2 The project list — the migration
SwiftUI `List` + `ProjectRow` + `FolderRow` + `SidebarDrop` + the `DisclosureGroup`s + the two positional-`NSTableView` finders (`SidebarDeselectMonitor`, `focusProjectsList`) → **one `NSOutlineView` source list.**

### 3.3 Phasing — A & B together (DECIDED 22 Jun)
The whole migration in one effort:
- **Phase A — parity.** Replace the project `List` with the `NSOutlineView`, rescuing **every** current affordance verbatim (§3.4) — project icons, right-click menu, folders, rename, pickable icons, status line, progress ring, copy indicator, multi-select. Retire the two positional finders. The rich cell content is the bulk of the work.
- **Phase B — drag, working.** The unified `NSOutlineViewDataSource` insertion-point model so drag **between folders and to the top level** actually works (the currently-broken "apocalypse" cases — a *required* outcome, not a bonus). The data source written for A *is* the drag model, so it's built once. Gated by the `DropRouting.resolve(...)` table test (§5).
  - **Within-scope manual reorder (`toIndex`) — SHIPPED** (`bbda9a6a`, 1 Aug 2026), exactly as the deferral below described it: `position` renumbered on drop, rows animating into place via `moveItem(at:inParent:to:inParent:)`. Root ordering stayed **interleaved** — a folder is another row in the root sequence, sharing one `position` space with root projects — and folders became draggable (`OutlineNode.dragItem`), so the payload is kind-tagged (`"project:<uuid>"` / `"folder:<uuid>"`) and a mixed multi-select drag needs one reader, not two. One `DropPlan` replaced `[ProjectMove]`: the items land as a contiguous run, so a per-item index was redundant state. `DropRouting.reordered(scope:inserting:at:)` is the shared arithmetic — the model renumbers from it and the animation reads each row's final index from it, so they agree by construction rather than as two copies. `moveProject` (the Move-To menu) routes through the same `ProjectIndex.apply(_:)`, which closed a real defect: it used to set `folderId` and leave `position`, so a project leaving a folder carried its in-folder index into root and collided there — and `sidebarItems`' sort has no tiebreak, so tied rows could swap places between renders.
    - _Superseded, kept for the delta —_ **the 22 Jun deferral:** *"Dragging a project/folder to a new position within its scope, with the other rows animating into place, Finder-style. Today sort order is the `position` Int … effectively **fixed at creation** — `DropRouting` computes `toIndex` (unit-tested) but `acceptDrop` wires only `toFolder`, `moveProject` leaves `position` untouched, and the SwiftUI `.onMove` reorder was not ported. To deliver: renumber `position` on drop + animated `moveItem(at:to:)` on the outline. Not in the parity push."*
    - **Ordering is manual, and stays manual.** A curated list gets manual order (Finder Favourites, Xcode's navigator); a derived one gets sorted order (Notes folders are alphabetical). This sidebar is curated — projects arrive by dropping a folder — so a later "sort by last run" default would fight the user's arrangement every time a run finished. New projects still land at `position` 0 and push the rest down; that composes with manual order, an auto-sort would not.
    - **Undo is not wired** — see [`design-undo-debt.md`](design-undo-debt.md). The gesture is live, so this is live debt now, not a pre-condition.
- The lenses ride the **same** outline (§3.1) — no separate rail.

### 3.4 Integration mapping — every behaviour → AppKit equivalent
*(Source: the full sidebar inventory. This table is the Phase-A acceptance checklist. The spine rows — selection→serve, restore, live indicators — point at §2.5: Phase A **keeps the SwiftUI selection binding**, so the existing `applySelectionChange` / `.onAppear` wiring is reused and most "unchanged" cells genuinely hold. "Coordinator" below = the controller; "funnel" = the binding's `.onChange`.)*

| Current (SwiftUI) | file:line | AppKit equivalent |
|---|---|---|
| `@State selection: Set<SidebarSelection>` + `List(selection:)` | `ContentView.swift:164,1434` | `NSOutlineView` selection ↔ controller, written back to the **same `@Binding`** → `Set<SidebarSelection>` |
| Multi-select (Cmd/Shift) | native | `allowsMultipleSelection = true` |
| Selection → serve start/switch/stop + consent gate | `ContentView.swift:572-632` | **reused unchanged** — the binding's `.onChange` → `applySelectionChange` (§2.5); no per-site rewiring |
| `@AppStorage("selectedProjectID")` restore | `:159,398-402` | **reused unchanged** — existing `.onAppear` restore writes the binding; the outline renders it (§2.5). No AppKit `hasRestored` dance |
| `selectedProject`/`soleSelection` derivations | `:228-238` | **unchanged** (pure computed) |
| `ProjectRow` content (icon/name/count/subtitle/activity/copy/availability) | `ProjectRow.swift:82-244` | `NSTableCellView` subclass (§2.4); `ProjectSubtitle.resolve` stays pure |
| `FolderRow` (collapsible, rename) | `FolderRow.swift:9-78` | ✅ outline item + native disclosure; editable `textField` (§2.6) |
| Inline rename (project/folder) | `:171`, `FolderRow:22-44` | ✅ **SHIPPED** — see **§2.6**. Note the semantics differ from the SwiftUI row: **Return *begins* rename** from the outline (`SidebarOutlineView.keyDown`, `:145-151` → `beginRenameSelected`, `:586`); it only *commits* once the field editor is already up. Esc reverts / blur commits / empty reverts, as before. |
| Context menu (up to 10 project / 3 folder items, conditional visibility) | `ContentView.swift:1931` (folder), `:2163` (project) | ✅ `NSMenu` built per clicked row via `menuNeedsUpdate`; same conditional items. Both menus now carry **Rename** (`ProjectSidebarOutline.swift:1365`, `:1395`). |
| 11 menu/undo notifications (`.createNewProject`…`.focusProjects`) — _since replaced by `WindowCommand` cases routed through `ContentView.perform(_:)`; the outline's rename observers became `renameRequest`_ | `:446-485,1959+` | drive the controller; **undo-restore writes the `selection` binding** → the outline renders it (§2.5) |
| Finder-file drops on rows / empty | `:1485,1549,1767` | `NSOutlineViewDataSource` pasteboard (validateDrop/acceptDrop) |
| Internal project drag → folder; root + per-folder reorder | `:1457,1522,SidebarDrop.swift` | unified insertion model (Phase B fixes the gaps) |
| Empty-click deselect (`SidebarDeselectMonitor`) | `:36-80` | **native** — monitor retired; but **keep the deselect → §2.5 funnel → `serveManager.stop()` side effect** (verify auto-deselect on both floors) |
| ⌘0 focus (`focusProjectsList`, positional finder) | `:247-259` | `makeFirstResponder(outlineView)` directly — **no positional finder** |
| Folder collapse state (`folder.collapsed`) | `ProjectIndex` | ✅ **SHIPPED 25 Sep 2026 — three months after the rest of the port.** Read: `reloadAndRestore()` expands every folder whose `collapsed` is false. Write: `outlineViewItemDidCollapse`/`DidExpand` → `persistFolderExpansion` → `setFolderCollapsed`, covering triangle, ←/→ and ⌥-click alike; it saves only when the value differs, which is what stops a restore from writing (an ordinary republish expands nothing — `OutlineNode` is equal by model id, so `reloadData` keeps expansion; the restore acts only when the model leads, as a Finder drop onto a collapsed folder does). Pinned by `SidebarOutlineExpansionTests`. _Was: "`outlineView(shouldExpandItem:)` + persist on expand/collapse" — the persist half was never ported._ |
| Activity / copy / failure indicators, session-count refresh | `ProjectRow*`, `:1779+` | **future (only session-count shipped)** — Phase A reloads via full `reloadData()`; the §2.5 targeted-`reloadItem` contract is the later optimisation. In-row **buttons** re-target to controller callbacks — a dead glyph = no failure cause |
| Icon-picker + diagnostic **popovers** | `:1821-1863,400-408` | anchored to the row via the **controller** (`NSPopover.show(relativeTo:of:)`), torn down on reload — NOT welded to a recycled cell |
| Cmd+Delete remove + plain-Delete reserved | `MenuCommands.swift:470,552` | the outline becomes a new first responder — decide responder vs menu-notification routing; keep plain Delete free (`feedback_delete_key_layering`) |
| Type-to-select ("ik" → IKEA) | — | **free native win** the SwiftUI `List` lacked — `textField.stringValue` makes it work; acceptance check |
| New-Project affordance | `:1439-1445` | ~~stays in-list / `⌘N` / menu~~ — **as of 3 Oct 2026:** a `+⌄` plain menu on the sidebar column (outside the outline) + `⌘N` / File menu; the SwiftUI path's in-list row is gone and this outline never had one. Still **must NOT become a pinned bottom outline row** (`feedback_no_bottom_of_sidebar_actions`) |
| Multi-select → serve teardown (if kept — Q5) | `:622-631` | bridge emits the same `Set<SidebarSelection>` shape on Cmd/Shift-click so the stop-serve default arm fires |

---

## 4. Decided (22 Jun 2026 — settled; do not relitigate)
1. **Lens rail → real AppKit group rows in the same outline** (§3.1). Not a separate SwiftUI control.
2. **Group header → "Projects" (mixed case, Finder-style)** — and the outline is built for **multiple group headers** (more are coming, §1.3).
3. **Phasing → A & B together** (§3.3). One migration; drag between folders + to the top level must work.
4. **Cell → verbatim port.** Rescue **every** existing affordance (project icons · right-click menu · folders · rename · drag between folders + to top level · pickable icons · status line · progress ring · copy indicator). **No redesign, no simplification** — framework switch only.
5. **Multi-select → kept** (existing functionality; verbatim rescue).
6. **Drag vocabulary → native `NSPasteboard` UTTypes** (the migration removes the other SwiftUI drag sites; idiom call, no user-visible difference).
7. **Cutover → AppKit becomes the default for alpha/TestFlight** (22 Jun — *not* deferred to post-TF; supersedes the header's original scoping). The flag stays an escape hatch through soak; the SwiftUI sidebar (`List` / `ProjectRow` / `FolderRow` / `SidebarDrop` / `SidebarDeselectMonitor` / `focusProjectsList`) is deleted at cutover. "Forward to the finish line — not going back to SwiftUI."

## 5. Test strategy
The project's rule fits — but the pure mappings below **cover none of the §2.5 silent failures** (a round-trip test asserting indexes↔set passes whether or not the funnel fired serve). So the gate is two tiers:

**Pure helpers (necessary, not sufficient):**
- **Data-source tree mapping** as a *pure function of `ProjectIndex` state* — `OutlineTree.build(lenses:projects:folders:) -> [OutlineNode]` (`OutlineNode.swift:90`), `isGroup`, expandability. Assert the **output** (`[.folder(f1), .project(p1)]`), NOT that the `NSOutlineViewDataSource` delegate was *called* (don't lock AppKit protocol shape, or a future agent cargo-cults call-count tests).
- **`@AppStorage` restore** lookup for a stored UUID, incl. the stale-deleted-ID case → no selection.
- `ProjectSubtitle.resolve` + existing pure helpers stay.

**Side-effecting round-trip — the real Phase-A acceptance gate** (with a `ServeManager` spy; replaces "verifiable by eyeball"):
- **Push:** set the `selection` binding to B → outline's `selectedRowIndexes` resolves to B **and** the `.onChange`→`applySelectionChange` spy recorded `switchProject(to: B.path)` once. *(Catches the §2.5 spine: highlight without serve.)*
- **Pull:** simulated user click → `selection` updated **and** `persistedProjectID == id` **and** spy fired once. *(Catches stale `selectedProject`.)*
- **Idempotence:** re-applying the same selection / a `reloadItem`-triggering rename → spy fires **zero** extra times. *(Catches double-start + reload re-fire.)*

**Controller harness (25 Sep 2026).** `SidebarOutlineExpansionTests` drives the real `SidebarOutlineController` — `ProjectIndex(fileURL:)` on a temp file, the controller's own `loadView`, `update(roots:)` fed from `OutlineTree.build` — so a SwiftUI republish is one `publish()` call, no window and no app. First used for folder expansion; it is the rig the push/pull/idempotence round-trips above would stand on. One trap it surfaced: because nodes are equal by model id, an ordinary republish exercises almost nothing of `reloadAndRestore()`'s restore loop, so a test of the restore has to make the model lead the view first, or it cannot fail.

**Phase B — `DropRouting.resolve(...)` exhaustive table test** (the apocalypse fix's real gate; the routing produces *silent wrong placement*): `(dragged, target/location, tree) -> insertionDecision` over ~12 cases — out-of-folder, into-folder, between-folder, root-reorder, folder→folder, invalid targets. Factor the helper (static-shaped on a value type, no `NSOutlineView`) **before** Phase B ships.

**Diagnostics ▸ Sidebar Lab (29 Sep 2026, DEBUG only)** — the on-device rig for the column's top edge. It hosts the real `SidebarOutlineController` on fixture projects and crosses "outline under the toolbar" with "headings pin", plus two fixed-lens layouts (explored, not chosen), a `WKWebView` detail with an `obscuredContentInsets` toggle, window-height presets and a geometry readout that names the views drawn over the top of the column. `SidebarLabView.swift`.

**Visual** (selection look, spacing, focus-stability, glass) → cohort + developer-eye on **both floors** {Sequoia 15, Tahoe 26}, Light/Dark, **Reduce-Transparency**, Increase-Contrast — not an automated matrix. No XCUITest / snapshot earned (the look is a one-line `.sourceList` toggle; a snapshot proves unchanged pixels, not correct tint — Hoare's test).

## 6. Risks
- **Surface area** — the rich cell content (rings, subtitle precedence, qualifiers, rename, copy progress) is the bulk; faithful port is non-trivial.
- **Re-wiring** drag-drop / context-menu / rename to AppKit idioms while not regressing the known-working paths.
- **Serve-on-selection timing** + the `@AppStorage` restore must fire at the same moments.
- **macOS-26 glass interplay** — verify the AppKit content sits correctly in the column's material on both floors (and the §1.4 `drawsBackground = false` removal actually lets the vibrancy through). For the top edge (§1.4): scrolled, rows fade under the toolbar with no line; at rest, the first row clears the traffic lights; check both under Reduce-Transparency. The Sidebar Lab (§5) measures it.
- ~~**Focus traversal across the SwiftUI-rail ↔ AppKit-outline seam**~~ — _retired: §3.1 folded the rail into the outline, so there is no seam. Kept as the delta._ **Focus traversal across the SwiftUI-rail ↔ AppKit-outline seam** — Tab / ⌘0 between the (still-SwiftUI) lens rail and the AppKit outline view is a new boundary. Acceptance: ⌘0 focuses the outline, Tab traverses the seam sanely. (Don't design the responder chain in the plan; flag it for the build.)
- *Mitigation:* Phase A is **parity** — the §3.4 table is the acceptance checklist, verifiable against current behaviour; Phase B is additive.

### Selection-machinery review findings (22 Jun — code-review + gruber)
Genuine-selection (active lens forced into `selectedRowIndexes` for the pixel-exact capsule) is sound for exactness but **overloads one selection set with two orthogonal meanings** (project selection ∪ active-lens decoration) — the standing source of the "knife-fight" (capsule itself stayed perfect throughout). The 22 Jun fixes **consolidated** the machinery: the **proposed-selection set is the single source of truth** for what was clicked (it carries the clicked lens row even though it's unselectable), so `selectionIndexesForProposedSelection` alone routes every click (project → honour · lens → keep project + activate · empty → deselect), and `composedSelection` alone owns the lens-injection invariant. **Fewer interception points than the original four** → lower knife-fight risk.

**Fixed (22 Jun):** (1) type-select excludes lens/group rows (typing "c" jumped to the **Codebook** lens); (2) **lens click no longer drops the project** — the original `clickedRow`/`currentEvent` gate misfired (on a real lens click `currentEvent` isn't a mouse-down, so it read −1 and the proposal resolved to *deselect*, leaving "No Project Selected"); replaced by reading the **proposed-selection set directly** (it already contains the clicked lens row — the table's own truth, no event-gating); (3) **lens click now switches mode** — activation moved out of `shouldSelectItem` (which is **not consulted** once `selectionIndexesForProposedSelection` overrides the proposal — proven by live `os_log` trace) into the proposal handler, the one delegate reliably called with the clicked lens; deferred off its call stack + `!isApplyingProgrammatic` guard (re-entrancy); (4) lens-injection deduped into `composedSelection`. Capsule follows the route **honestly** (`activeTab` → `applySelection`), not optimistically (see below). Tests **398/0** (as of `6ce71f7`, 22 Jun — the three new files `OutlineNodeTests`/`LensItemTests`/`DropRoutingTests` add ~17 cases, so the live count runs higher; treat 398 as a point-in-time figure); the temporary `sidebar-sel` `os_log` instrumentation has been **removed** (it earned its keep — the trace pinned bugs 2 & 3 exactly).

**Deferred — decisions for the user / before TestFlight:**
- **Capsule-follows-async-route lag — RESOLVED 22 Jun: honest.** The active-lens capsule pins to `activeTab`, which updates only after `switchToTab`'s JS round-trip, so on a lens click it lags one cycle. Shipped the **honest** path (single source = `activeTab`); the **optimistic** alternative (pre-select the clicked lens row) was rejected because `update()` re-runs `applySelection` many times/sec and would snap an optimistic capsule back to the *stale* `activeTab`'s lens before the route lands — a flicker. Coupled to "`reloadData` on every `update`" below: if that churn is gated, optimistic pinning becomes viable again. Reconsider only if the one-cycle lag reads as sluggish in TF feedback.
- **A11y gap (flag before TF).** Because the lens is *genuinely* selected, VoiceOver announces TWO selected rows ("Codebook, selected" + the project) — incoherent (a row announced selected that can't be selected). Needs an AX-role override (lens row as `.radioButton` / "current view", not selected) OR the escape hatch below. **Don't ship to TestFlight unflagged.**
- **`reloadData` on every `update`.** Every model touch (count tick, rename *commit*) does a full `reloadData` + collapse/re-expand + re-select — visible churn + reopens the stale-lens window during runs. Consider gating reload to structural changes. **Now load-bearing, not just costly:** a rename *in progress* must NOT reload the edited row (it would destroy the field editor), so §2.6's `editingNodeID` freeze is the standing exception; the other rows are redrawn in place (R56). Any future gating work must preserve that freeze.
- ~~**Context-menu demux (when menus land).**~~ **CLOSED** — shipped via `NSMenuDelegate.menuNeedsUpdate`, which switches on `node.kind` and sets `menuClickedNodeID = nil` for `.group` / `.lens` (no items). `ProjectSidebarOutline.swift:1317-1321`.

**The escape hatch (gruber) — still in reserve.** The 22 Jun bugs (2 & 3 above) hit the "more bugs in the overloaded set" threshold, but the **consolidation** (proposed-set as the single source of truth, activation in one delegate) resolved them by *reducing* interception points rather than adding one — so the hatch stayed shut and the user signed off. It remains the fallback: if the overload bites *again* after consolidation, stop overloading `selectedRowIndexes` and move the lenses to their own mode control (segmented / separate single-row table, as the SwiftUI `LensRail` already does) so the project outline means one thing — which also yields correct VoiceOver semantics (the A11y gap above) for free. **The A11y gap is the most likely forcing function before TF.**

## 7. References
- `design-desktop-nav-toolbar-rearrangement.md` (§0 posture, §2.2 parked rewrite, §3.1 lens-vs-selection)
- The sidebar-apocalypse forensic analysis (gitignored handoff notes; commit `7bf0e96`) — the drag-drop structural analysis this fixes
- `docs/design-project-sidebar.md` (row anatomy, project index)
- `docs/design-finder-tags.md` (proposed: Finder-tag dots column, trailing-slot order, antenna slot)
- The diagnosis distillation (gitignored review notes) — the chain that led here
- Apple sample: **"Navigating Hierarchical Data Using Outline and Split Views"** (the canonical `NSOutlineView` source-list + split-view sample)
- API: `NSOutlineView`, `NSOutlineViewDelegate` (`isGroupItem`, `viewFor:`), `NSTableView.selectionHighlightStyle/.sourceList`, `.floatsGroupRows`, `.rowSizeStyle`, `NSTableCellView`/`backgroundStyle`, `NSViewControllerRepresentable`
- HIG: Sidebars (size-tracking + accent-icon rules), Materials (Liquid Glass / sidebar layer), Color (App accent colors)
