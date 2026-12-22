---
status: partial
last-trued: 2026-12-22
trued-against: HEAD@main on 2026-12-22
last-trued-sections: [checkSystemHealth row (2026-07-28), retired-actions section (2026-07-28), find family + channel gate (2026-09-12, c9688b44), Codes menu section (2026-09-12), Video menu + player + Codes restoration (2026-09-29), View quote filters + allQuotes retirement + search focus (2026-12-22), toolbar Export gate + undo/redo live + project ops + sessionDeleted (2026-12-22)]
---

> **Do not honour the "recently trued, skip" short-circuit on this doc.** The
> `2026-07-28` date it previously carried covered **one row**. A 28 Jul audit found
> five rows naming actions that exist on neither side of the bridge, three section
> counts wrong, seven shipped actions missing entirely, and **0 of 12
> `MenuCommands.swift:N` line anchors still resolving**. The date has been rolled
> back to the last genuinely whole-doc pass. Re-anchor to struct names
> (`FileMenuContent`, `CodesMenuContent`, …) when next edited — line numbers here
> rot within days.

> **Trued 2026-06-15 (`per-project-activity` @ `518e6d3`):** the Project menu + row context menu
> gained **Stop Analysis** (⌘. on the Project menu) and **Show Diagnostics…**; the toolbar pill that
> previously carried Retry was deleted. Only the §"Project operations" alpha-gap callout changed; the
> rest of the catalogue is untouched by this branch.

> **Truing status:** Trued. Project-ops table rewritten with NotificationCenter / bridge split; old contradicting Future-only table removed. Keyboard shortcuts added throughout. `openInNewWindow` corrected (Shipped, not Future). Help, View, and Codes menus given dedicated sub-sections. Alpha gap (no Analyse/Resume/Retry in context menu) called out inline. See changelog.

## Retired actions — do not re-wire

_Added 2026-07-28; `find`, `jumpToSelection` and the six Codes commands added 2026-09-12._ The action
names below appear in this catalogue's history but are **dispatched by nothing
today**. (The preamble used to open "Eight action names"; the table has grown
twice since and the number was wrong both times. It is the table that is
authoritative, not a count in front of it.) They are listed together because they share one
failure mode: a contributor finds the row, writes a `case` for it in
`AppLayout.tsx`, and ships dead code. That is exactly how `checkSystemHealth` and
`pageSetup`/`print` became silent no-ops in the first place.

| Action | Status | Why |
|---|---|---|
| `pageSetup`, `print` | **Withdrawn 23 Oct 2026 — printing is post-v1** | Removed from the File menu with `com.apple.security.print` (`docs/design-printing.md`). They had been native since 28 Jul 2026, `PrintActions.pageSetup()` / `PrintActions.print(webView:window:)`, which is kept unreferenced: `window.print()` in a WKWebView can't raise the macOS print panel, so the bridge was never the right target. |
| `checkSystemHealth` | **Now native** | Opens the Health window (`openWindow(id: "health")` → `DoctorReportView` → `GET /api/doctor`). |
| `mergeCode` / `mergeCodes` | **Withdrawn 28 Jul 2026; deleted 12 Sep 2026** | Merging needs a source *and* a target and the codebook has no multi-select. Commented out in `CodesMenuContent` in July, removed outright with the other five Codes commands in September; locale keys pruned from all 21 full locales. _(The "Codes menu" section below listed this as **Shipped (bridge)** until 12 Sep 2026 — the two tables contradicted each other for six weeks. Code agrees with this one.)_ |
| `find` | **Now native, not bridge** _(12 Sep 2026)_ | ⌘F never reaches the SPA. `requestSearchFocus()` bumps the published counter `BridgeHandler.focusSearchRequests`, which `QuotesSearchToolbarControl` observes to expand and focus. A counter, not a `Bool` — ⌘F must work twice in a row. _(16 Dec 2026, d75998cb2: the magnifier and ⌘F are the only two expands that take the caret. A store-pushed expand — ⌘E, a token, coming back to a filtered Quotes — shows the term and leaves focus where it was, as Safari's ⌘E does; an empty field folds on blur, and on a store clear when it isn't being typed in.)_ The old `case "find"` is deleted; it had dispatched cleanly into `focusSearchInput()` and done nothing, in every project, on every lens, since it shipped. |
| `allQuotes` | **Renamed and split** _(18 Dec 2026, 3ae763c3d; owner ruling 16 Dec)_ | View ▸ All Quotes had dispatched `allQuotes`, a full reset (search text, tokens, tag filter, Starred), while the toolbar star only switched the view. The menu item now sends `showAllQuotes` (view only, the star's twin); the full reset moved to a new item, View ▸ Clear All Filters → `clearAllFilters`. No `case "allQuotes"` remains in `AppLayout.tsx`. |
| `findNext`, `findPrevious` | **Withdrawn** _(12 Sep 2026)_ | Unimplemented, not ungated — and the plumbing was never the problem. ⌘E writes the find pasteboard, ⌘G reads it back and dispatches with that text, and the handler sets the query that is already set: same filter, identical result. Search here **filters** the quote grid, so every visible card is already a match and nothing renders a `<mark>`; "next" presupposes a cursor stepping through occurrences in content that stays put, and a filter has neither. Stepping through results is list navigation (`j`, arrows). Restore **with transcript search**, where a document has real matches to step between. Commented out in `FindMenuContent`; 21 locale keys kept, `AppLayout.tsx` cases survive orphaned. |
| `jumpToSelection` | **Withdrawn** _(12 Sep 2026)_ | Unimplemented, not ungated — the distinction this table exists to preserve. The `AppLayout.tsx` case is an explicit `break` behind a comment claiming the native layer handles it; no native handler ever existed. It could not have reached WKWebView as `centerSelectionInVisibleRect:` either — a SwiftUI `.keyboardShortcut` installs an NSMenu key equivalent, matched *before* the responder chain. Commented out in `FindMenuContent` rather than dimmed, because a `.disabled` that will never go live is a lie that reads as diligence. Blocking question: what does "jump to selection" mean in a quote grid? The 21 locale keys are kept so restore is one line. **The `AppLayout.tsx` case survives orphaned.** |
| `renameCodeGroup`, `deleteCodeGroup`, `toggleCodeGroup` / `showHideCodeGroup`, `renameCode`, `deleteCode` | **Retired** _(12 Sep 2026)_ — **four of five restored the same day; only `toggleCodeGroup` is still retired** (see the Codes menu section) | **Not deferred — a category error**, and the reason to read this row before writing a `case`. They spent six weeks in a five-arm warn-stub (*"requires native focus context — not yet wired"*), which reads as *blocked on plumbing*; it was never plumbing. `docs/design-codebook-v2.md` pins selection as **single**, living **in the master list**, with the detail pane *"a pure function of it … no second place a thing can be 'current'"* (29 Aug) — and the master list selects a **codebook**, so a command naming one group or one tag has no target the model permits. Each is already direct manipulation on the lens: click a name to rename, a per-chip delete, drag to merge. Show/Hide was never a codebook command at all — **D7** puts the eye in `TagSidebar` / `TagGroupCard` on the **Quotes** lens and confirms hide *"was never a third axis here"*, which closes that doc's **G7**/**Q11** with a third answer the registers did not list. Swift, the `AppLayout.tsx` stub and the `desktop.menu.codes.*` keys in all 21 full locales are all gone — **no orphans left behind**, unlike the rows above. Restoring any of them means reopening the 29 Aug pin, not adding a handler. `createCodeGroup` and `createCode` stay: creation needs no target. **Reasoning corrected the same day** — see `design-codebook-focus.md`: focus is a separate axis from selection, and with a focus cursor these four have a target after all. Proposed, not decided; the commands are still gone. `toggleCodeGroup` is unaffected (D7, wrong lens). _**Post-script, 29 Sep 2026:** decided and built the same afternoon — `codebook: a focus cursor, and the Codes menu it makes possible` restored `renameCodeGroup`, `deleteCodeGroup`, `renameCode` and `deleteCode` in `CodesMenuContent`, handled in `islands/CodebookV2.tsx` and gated on the focus cursor. This row read "still gone" for seventeen days._ |
| `importFramework`, `removeFramework` | **Retired** _(12 Sep 2026)_ | Replaced by `installCodebook` / `uninstallCodebook` — **one row whose verb swaps** with the detail page's own button, the Turn On/Off Agent Access idiom. `importFramework` could never have worked from a menu: it needed a `templateId`, and a menu cannot name which card on the browse page. Both names, their locale keys in all 21 full locales, and their dead `AppLayout.tsx` dispatches are gone. **The dispatches are the part worth noting** — they fired `bn:codebook-*` CustomEvents that lost their listener in `baa1aa0e`, and a CustomEvent with no listener resolves normally, so nothing was ever red. |
| `archive`, Folder ▸ Archive | **Withdrawn** _(20 Oct 2026, R66)_ | Unimplemented, not ungated. Project ▸ Archive dispatched `menuAction("archive")`, which nothing in `frontend/src` listens for, behind `.disabled(true)`; Folder ▸ Archive was an empty closure behind `.disabled(true)`; the folder row's context menu carried it `enabled: false` on a no-op selector, and so did the SwiftUI flag-off menu. All four sat dimmed on every folder and project, always, saying "not right now" when the truth was "not in this build". Commented out in `ProjectMenuContent`, `ProjectSidebarOutline.buildFolderMenu` and `ContentView`'s folder row; `desktop.menu.project.archive` and `desktop.menu.folder.archive` are kept in all 21 locales so restoring is one block plus a real handler. Blocking question: what archiving a study means (move the folder, hide the row, stop the serve?) — there is no design. |
| `toggleDarkMode` | **Removed from the View menu** | Appearance is owned by Settings ▸ Appearance. _(This row said the frontend handler survived orphaned in `AppLayout.tsx`; as of 29 Sep 2026 no `toggleDarkMode` remains anywhere in `frontend/src`.)_ |
| `exportAnonymised` | **Retired** | Anonymise is one researcher-wide preference (`docs/design-user-preferences.md`, 18 Dec 2026): the export popover and Settings set it, the app pushes it to every serve, and the serve applies it to every export; the save panel's message says which way it went. The save-panel checkbox (`ExportAccessoryView`) that replaced this item was itself retired then. A menu item offering the choice stays redundant. _(This row said its `AppLayout.tsx` case was orphaned; as of 29 Sep 2026 no `exportAnonymised` remains in `frontend/src`. The locale key's state was not re-checked.)_ |
| `filterByTag` | **Retired** | Superseded by the tag sidebar (View ▸ Show Tags). |
| `exportQuotesCSV` | **Never existed** | No Swift dispatch, no frontend case. |
| `showHelp`, `showKeyboardShortcuts`, `showReleaseNotes` | **Native** | Help menu opens browser docs directly; no bridge hop. |

**One more unconsumed action — resolved 30 Jul 2026.** ~~`set-appearance` is
pushed by `BridgeHandler.syncAppearance()` on every `ready`~~ — **the emitter was
deleted on 30 Jul 2026** (`BridgeHandler.swift:517-518` records the removal), which
is precisely what the recommendation at the end of this note asked for. Neither the
action nor `syncAppearance()` exists today. The analysis below is kept because it
is the reasoning that justified the deletion, and because the same question recurs
every time someone proposes a second channel for a fact the platform already
carries.

_As it stood before the deletion:_ `set-appearance` had **zero** consumers (it
routed via `menuAction`, so it needed a `case` in AppLayout's switch; there was
none — unlike its sibling `syncAnalysisAnimation`, which uses the
`window.__bristlenose.setX()` namespace pattern and does work).

Unlike the rows above, **nothing is broken by this**: appearance reaches the report
through native inheritance — `ContentView.swift:393` `.preferredColorScheme(…)`
forces the window's appearance, the WKWebView inherits it, and the report's CSS
`prefers-color-scheme` follows. `set-appearance` is therefore **vestigial**, a
redundant round-trip that fires on every load and lands nowhere, not a dead menu
item. Recommended: **delete the emitter** — a second channel for a fact the platform
already carries is how two surfaces drift. Wire it only if the SPA ever needs
`data-theme` set explicitly (e.g. if "auto" must mean something other than "follow
system").

**That recommendation was carried out on 30 Jul 2026.** Nothing above describes
live code; it is the argument, preserved.

## Changelog

- **22 Dec 2026** — trued against 0.50.1: the toolbar Export Report row is gated (`999c0c799`); undo/redo is live, not a stub (`66f370d29`); `exportAnonymised` struck from Payload conventions (retired, `164f5eb86`); project ops no longer wait on re-analysis or archive; `sessionDeleted` added to the AppLayout table (`87c404761`).
- _2026-10-15_ — **Quote actions reach the Screens lens; View menu moves through Screens and Discussion.** Quotes ▸ Star / Hide / Add Tag / Apply Last Tag / Reveal / Play / Next / Previous / Toggle Selection now enable on Screens as well as Quotes (`onCardLens`), and the web acts only on a card the current lens renders (`useKeyboardShortcuts` `scopedFocus` / `scopedSelection`), never on a cursor carried over from Quotes. Discussion is **not** included: it renders transcript turns with its own focus, not the shared QuoteCard under FocusContext. On Screens the lens answers `nextQuote` / `previousQuote` itself (time order, J/K) and selection-extend stays on Quotes. New View rows (see View menu below): a lens-following Next/Previous pair (`LensStep`), Next/Previous Screenshot, and Tidy, enabled from the `screens-arrangement` mirror.
- _2026-09-29_ — **Video menu and popout player; Codes commands restored.** New sub-section **Video menu — the popout player in front**: the menus fall back to the report that owns the player (`PopoutOwners`), so the Video menu no longer dims when the player is key; the player's keys (Space, ← →, ⌥← ⌥→, ⇧, ⇧., C, fn-F) are shown and bound only while it is in front (`KeyWindowWatcher`); Picture in Picture and Full Screen no longer go through the bridge when a player is open. Added `toggleSubtitles`, `toggleBurnSubtitles` and `selectAllQuotes` to the useKeyboardShortcuts table and dropped its count. **Codes:** `createCode` was **Orphaned** here and the four rename/delete commands **Retired**, "proposed, not decided"; all five are handled in `islands/CodebookV2.tsx` behind the focus cursor since `codebook: a focus cursor, and the Codes menu it makes possible` (12 Sep 2026, the same afternoon as the last edit here), and `installCodebook` / `uninstallCodebook` were never rowed. Old text kept with post-scripts. `toggleDarkMode` and `exportAnonymised` no longer leave orphaned `AppLayout.tsx` cases (grep finds neither in `frontend/src`). `last-trued` not bumped — section-scoped, recorded in `last-trued-sections`.
- _2026-09-12_ — **Codes menu corrected: five actions documented as Shipped have been dispatched into nothing since 0.29.0.** All five send a `bn:codebook-*` CustomEvent; an exhaustive grep of `frontend/src` finds no listener for any of them. `42d06638` put those listeners in v1's `CodebookPanel`; `baa1aa0e` deleted the panel and took them with it — `git describe --contains` → `v0.29.0~3`, three commits before the tag, so the menu has been inert on all nine channels since the release whose headline was the codebook lens. `browseCodebooks` named `CodebookPanel` as its consumer, i.e. the row cited its own missing listener. Old claims preserved inline per never-silently-delete. **Not dimmed, deliberately** — gating an unimplemented command is the lie the `jumpToSelection` row refuses; re-homing the listeners in the v2 navigator versus withdrawing the menu is an untaken product call. Nothing was ever red: a `CustomEvent` with no listener resolves normally, so the bridge succeeds and the Swift `catch` never fires. `last-trued` again NOT bumped — section-scoped, recorded in `last-trued-sections`.
- _2026-09-12_ — **Trued against the Find sweep and the channel gate; front-matter deliberately NOT bumped.** New **Enablement** section — the doc modelled routing and never availability, while five items gated on `hasChannel` / `canDispatch` / `canSearch`, none of which appeared anywhere in it. `find` and `jumpToSelection` moved from the handled catalogue into **Retired actions** (⌘F is native end-to-end via `BridgeHandler.focusSearchRequests`; ⌘J withdrawn as unimplemented). Two self-contradictions closed: `mergeCode` read **Shipped (bridge)** in the Codes table while the Retired table read **Withdrawn** — the Retired table was right, and had been for six weeks; `hasPlayer`/`playerPlaying` were listed as stubs one section after the prose said they report live — the prose was right. `set-appearance` corrected in three places: the doc recommended deleting the emitter, the deletion happened **30 Jul 2026**, and the doc went on describing it in the present tense for six weeks. Section counts dropped rather than recounted (the AppLayout header claimed 27 over 28 rows / 30 names / 35 `case` arms, eleven of which the code does not have and seven of which this doc already called retired). **Known-stale, not fixed:** the `MenuCommands.swift:N` anchors — the 28 Jul banner asked for struct names and 0 of 5 spot-checked still resolve; new text here uses struct names, old rows do not. Anchors: `FindMenuContent`, `FileMenuContent`, `BridgeHandler.swift:135-149,262-285,517-518`, `AppLayout.tsx:409`, `Toolbar.tsx:63`; commit subjects `find: wire Cmd+F to the search that exists, dim it where none does` and `menus: gate bridge commands on a live channel, not on isReady`.
- _2026-07-28_ — `checkSystemHealth` row corrected: it is no longer a bridge dispatch (that action was dead — no frontend consumer). Wired to open the native Health window (`DoctorReportView`) via `openWindow(id: "health")` from Diagnostics ▸ Check Health; the window fetches the new `GET /api/doctor` endpoint (`bristlenose/server/routes/doctor.py`, `doctor.run_local_checks`). See `docs/fix-the-menus.md` and `docs/design-diagnostics-menu.md`.
- _2026-07-25_ — trued against the working-tree Welcome/sidebar change. **View menu:** `toggleSidebar` (static "Toggle Sidebar", responder-chain `NSSplitViewController.toggleSidebar`) became **`toggleProjectsSidebar`** — a dynamic **Hide/Show Projects** label routed through the NavigationSplitView `columnVisibility` binding via the `.toggleProjectsSidebar` notification (⌥⌘S unchanged). **Help menu:** gained **Welcome to Bristlenose** (7th item, no shortcut; posts `.showWelcome` → ContentView `selection = []`). Also corrected pre-existing drift in the Help table: items open **browser docs** (retired in-app Help modal), not a modal, and re-anchored the section from stale line numbers to the `HelpMenuContent` struct. Anchors are struct-named where possible (line numbers rot).
- _2026-06-21_ — re-confirmed fresh: the `project-status-line` + `warm-sidecar-pool` work (19–21 Jun) did **not** touch menu actions / `BridgeHandler.menuAction` — the catalogue still matches `MenuCommands.swift`. One new row-level affordance landed: a "Cancel copy" item on the project **row context menu** (`ProjectRow.swift`, `onCancelCopy`) — a context-menu action, not a `menuAction()` bridge dispatch, so it sits outside this catalogue's scope (noted for completeness).
- _2026-04-24_ — Tier 1 truing follow-up (post `design-doc-review` audit): deleted the stale Future-only project-ops table that contradicted the rewritten one above it; added Shortcut column to the rewritten project-ops table (⇧⌘R, ⌘N, ⇧⌘N, ⌘⌫, ⇧⌘O); corrected `openInNewWindow` from Future to Shipped (bridge); added `chooseIcon` and `aiPrivacy` rows; added new sub-sections for View menu (Cmd+1–5, toggleSidebar, heatmap toggle), Help menu (6 actions), and Codes menu (6 wired actions, `mergeCode` moved out of project-ops); added inline alpha-gap callout for missing Analyse/Resume/Retry in the project context menu; noted `playPause` triple-dispatch (Video / Quotes / kbd). Section heading count corrected from "(8)" to "(17)".
- _2026-04-23_ — trued up during port-v01-ingestion QA: rewrote §"Project operations — native-only or future" to reflect shipped NotificationCenter-based project ops (newProject, renameProject, deleteProject, locateProject, createNewFolder, renameFolder, deleteFolder, moveSelectedProject); kept `reAnalyse` (`.disabled(true)` per `MenuCommands.swift:397-400`) and `archive` (Phase 5) as Future; added missing entries (`openBlog`, `showAcknowledgements`, `mergeCode`); flagged `revealInFinder` label drift vs shipped `showInFinder`. Anchors: `MenuCommands.swift:355-360, 397-405, 433-466, 692-698`, `ContentView.swift:279-292, 1118-1176`. Commit: 3d9f43c.

# Desktop Menu Actions — Bridge Handler Cookbook

Reference for all menu actions wired through `BridgeHandler.menuAction()`. Working context (the 3-file chain, how to add a new handler) lives in `desktop/CLAUDE.md`.

> **Note (2026-04-23):** Project operations use **two wiring patterns** — actions affecting the native sidebar (project/folder CRUD, rename, move) post `Notification.Name` events that ContentView receives via `.onReceive`, while actions targeting the web layer (re-analyse, archive, codebook ops) dispatch through `bridgeHandler.menuAction()`. The catalogue below should be read with this distinction in mind. Detail in `desktop/CLAUDE.md` "Project menu actions use Notification.Name not bridge."

## Enablement — what gates a menu item

_Added 2026-09-12._ Until then this catalogue modelled *routing* and nothing
about *availability*, while five shipped items across three menus gated on
predicates it never named. The gap has a cost: the obvious signal to reach for is
`isReady`, and reaching for it is what `b06f923a` had to undo.

Three predicates, each answering a different question:

| Predicate | Means | Use it for |
|---|---|---|
| `hasChannel` | A web view is registered. A published mirror of `webView`, driven by its `didSet`, so a menu gate can never disagree with the `guard let webView` it stands in for. | Commands that hand the web view to AppKit or WebKit and never dispatch JS: **View ▸ Reload Report** (⌘R). A status page is a real document and reloads. **Print** gated on it too until it was withdrawn on 23 Oct 2026 (printing is post-v1). |
| `canDispatch` | `hasChannel && documentState == .spa` — there is a channel *and* something on the far end that understands it. | Any command routed through `menuAction(...)`. **Export Report**, zoom. |
| `canSearch` | `canDispatch && activeTab == .quotes` (`FindMenuContent`). | The Find family. Search filters on one lens. _(Corrected 22 Dec 2026: `SearchComingSoonButton` is gone. Quotes, Sessions, Codebook and Signals all carry the same `QuotesSearchToolbarControl`, its magnifier dimmed off Quotes since 3 Dec, 322caa31d.)_ |
| `commandTab` | `canDispatch ? activeTab : nil` (`BridgeHandler`). _Added 20 Oct 2026, R70._ | Every lens gate on a `menuAction` command: the Quotes menu, the View menu's panel, lens-step, quotes-filter and Focus rows. `activeTab` and the other report mirrors (`hasPlayer`, `canUndo`, `timelineAvailable`) keep their last value when the sidecar dies, so a gate on the mirror alone stayed lit over a dead channel. A mirror without a lens is gated `canDispatch && mirror` (Video, Undo/Redo, the timeline rows). A pending sidebar removal is native and its Undo needs no channel. |
| `canExportReport` | `canDispatch && lensReadiness == .all` (`BridgeHandler`). _Added 20 Oct 2026, R61._ | File ▸ Export Report…. The SPA refuses a partial report (`isReportPartial`: some lens withheld) during a first analysis and after a stopped one, and its `exportReport` case breaks silently; `lensReadiness` is the native mirror of that lens map. ~~**Open:** the toolbar export popover's Export Report row still dispatches unconditionally.~~ _Closed 20 Oct 2026, `999c0c799` "review fixes for the menu gates: toolbar Export twin, stale isEditing, clear not ok": the row carries `.disabled(!bridgeHandler.canExportReport)` (`ContentView.swift:4771`)._ |

**Why not `isReady`.** It is force-set true 2 s after *any* load, status page
included, and goes false only in `reset()` (a selection change). So it reads true
over a document with no `window.__bristlenose`, which is the failure it looks like
it prevents. A sidecar dying mid-session leaves `isReady` true over a nil web view.

**Why both halves of `canDispatch`.** They go false in different states.
`documentState` describes the *document* and stays `.spa` across a channel
teardown; `hasChannel` describes the *channel* and says nothing about what is
loaded.

**Why a lens gate needs `canDispatch` too.** `currentPath` survives an in-place
reload, so `activeTab` can still say `.quotes` over a freshly-loaded status page
with no SPA behind it.

**The hole in the mirror, so nobody has to rediscover it.** `didSet` fires on
*assignment* only. A weak reference zeroed by its referent deallocating runs no
observer, so a web view released without `dismantleNSView` assigning nil would
leave `hasChannel` reading true over a dead channel. The defined teardown does
assign — that is what makes the mirror safe today, not a property of `weak`.
Relatedly, `webView` is cleared by `WebView.dismantleNSView` under an identity
guard and **not** by `reset()`: two owners with no defined order were wiping a
registration a warm switch had just made.

**House rule: menus dim, toolbars morph.** They agree on availability and differ
only on presentation — so a menu item and its toolbar twin gate on the same
predicate. Export Report was ungated here while its toolbar twin gated on lens
availability; that split is what `b06f923a` closed.

**A `.disabled` that will never go live is a lie that reads as diligence.** An
item that is *unimplemented* rather than *ungated* is withdrawn — commented out
with its blocking question and its restore path — not dimmed. `mergeCode` and
`jumpToSelection` are the two precedents; both are in Retired actions above.

**Not every menu command is a `menuAction`.** There are four routes, not one:
the bridge (`menuAction`), a `Notification.Name` to `ContentView` (project ops),
straight to AppKit (`PrintActions`, parked since 23 Oct 2026), and — since 12 Sep 2026 — **native to
native**, where the target is a native control and nothing crosses the bridge.
⌘F is the first: `requestSearchFocus()` bumps a published counter that
`QuotesSearchToolbarControl` observes. Reach for that route whenever the thing
the command operates on is already in Swift; routing it through the SPA and back
is how ⌘F came to spend its whole life dispatching cleanly into nothing.

## Action catalogue

### Already handled — AppLayout

_Count dropped 12 Sep 2026._ It read "(27 actions)" against a table of 28 rows
naming 30 actions, over 35 `case` arms, eleven of which the table names and the
code does not — seven of those eleven already declared retired in the table
above it. A count in prose is a count nothing recomputes; `grep -c 'case "'
AppLayout.tsx` is the answer and it is always current.

| Action | Handler |
|--------|---------|
| `toggleLeftPanel` | `sidebarAnimations.toggleToc()` |
| `toggleRightPanel` | `sidebarAnimations.toggleTags()` |
| `hideAllSidebars` | `sidebarAnimations.hideAll()` — explicit, not a toggle (native owns the direction; see `AllSidebars`) |
| `showAllSidebars` | `sidebarAnimations.showAll()` — restores the stashed arrangement |
| `toggleInspectorPanel` | `toggleInspector()` |
| `showAllQuotes` | `setViewMode("all")` only — View ▸ All Quotes, the toolbar star's twin. Search, tokens and the tag filter stay (18 Dec 2026). |
| `starredQuotesOnly` | `setViewMode("starred")` — View ▸ Starred Quotes Only and the toolbar star. |
| `clearAllFilters` | Full reset: search text, search tokens, tag filter and view mode back to All — View ▸ Clear All Filters (owner ruling 16 Dec, shipped 18 Dec 2026, 3ae763c3d). Gated on `commandTab == .quotes` only, not on whether anything is filtered: the tag filter isn't mirrored to the Mac, so the menu can't tell. |
| `sessionDeleted` | `bumpRefreshKey()`, so every lens re-reads at once. Not a menu item: the Mac app's Delete Session sheet sends it after a delete succeeds (`DeleteSessionSheet.swift:390`, `AppLayout.tsx:672`). Shipped 18 Dec 2026, `87c404761` "delete session: one session leaves the study, its files go to the trash". |
| `useSelectionForFind` | Selection → search query + find pasteboard write. The capsule surfaces the term via the `quotes-filter` push; its `focusSearchInput()` call is inert in embedded mode and correct in the browser. |

> **The Find family, corrected 12 Sep 2026.** `find`, `findNext`, `findPrevious`
> and `jumpToSelection` are all in **Retired actions** now; `useSelectionForFind`
> is the only row left here.
>
> It is gated natively on `canSearch = canDispatch && activeTab == .quotes`
> (`FindMenuContent`) — search exists on one lens, and `canDispatch` as well as
> the lens because `currentPath` survives an in-place reload, so `activeTab` can
> still say `.quotes` over a freshly-loaded status page.
>
> Its `focusSearchInput()` call (`focusSearchInput` in `AppLayout.tsx`) queries `.search-input`, an
> element `Toolbar` never renders in embedded mode (`Toolbar.tsx:63`). That is
> dead in the app and **correct in the browser**, where the SPA's own SearchBox
> is rendered — so it stays. The desktop path needs no focus of its own:
> ⌘E's job is to load the term, and the capsule expands and mirrors it when the
> SPA posts `quotes-filter` back (the `quotes-filter` case in `BridgeHandler.swift`). macOS convention
> agrees — Safari and TextEdit do not open the find bar on ⌘E.

### Already handled — useKeyboardShortcuts

These are in the `handleMenuAction` switch inside `useKeyboardShortcuts.ts`, sharing closures with the keyboard handlers.

| Action | Handler |
|--------|---------|
| `star` | `handleStar()` — bulk-aware (uses focused/selected) |
| `hide` | `handleHide()` — bulk-aware, moves focus after |
| `addTag` | `handleTagOpen()` — opens TagInput on focused quote |
| `applyLastTag` | `handleQuickApply()` — quick-apply last-used tag |
| `playPause` | `sendCommand("playPause")` — toggle play/pause on open player |
| `skipForward5` / `skipBack5` | `sendCommand("skipRelative", { seconds: ±5 })` |
| `skipForward30` / `skipBack30` | `sendCommand("skipRelative", { seconds: ±30 })` |
| `speedUp` / `slowDown` | `sendCommand("speedStep", { delta: ±0.25 })` |
| `normalSpeed` | `sendCommand("setSpeed", { rate: 1 })` |
| `volumeUp` / `volumeDown` | `sendCommand("volumeStep", { delta: ±0.1 })` |
| `mute` | `sendCommand("toggleMute")` |
| `pictureInPicture` | `sendCommand("togglePip")` — **only when no popout player is open**; with one open the Mac menu runs it in the player page instead (see below) |
| `fullscreen` | `sendCommand("toggleFullscreen")` — **fallback only**; with a popout open the Mac menu full-screens the player window natively |
| `toggleSubtitles` | `toggleSubtitlePref("playerSubtitles")` — Video ▸ Subtitles; the setting lives in `utils/subtitlePrefs.ts` |
| `toggleBurnSubtitles` | `toggleSubtitlePref("burnSubtitles")` — Quotes ▸ Burn Subtitles into Clips, and the checkbox in the toolbar's export popover |
| `selectAllQuotes` | `selectAll()` — ⌘A |
| `nextQuote` | `moveFocus(1)` — on Screens, answered by the lens instead (its quotes in time order) |
| `previousQuote` | `moveFocus(-1)` — likewise |
| `extendSelectionDown` | `handleShiftMove(1)` |
| `extendSelectionUp` | `handleShiftMove(-1)` |
| `toggleSelection` | `toggleSelection(focusedId)` + anchor |
| `clearSelection` | `clearSelection()` |
| `revealInTranscript` | `navigate(/report/sessions/<session_id>#t-<seconds>)` from the focused quote in the store, where the card's speaker link lands. It read a `data-anchor` no card set until 20 Oct 2026 (R68) |

Video player commands use `sendCommand()` from `PlayerContext` which posts `bristlenose-command` messages to the popout player window. The popout `player.html` handles all commands (skip, speed, volume, PiP, fullscreen). Bridge `getState()` reports live `hasPlayer` / `playerPlaying` from module-level getters in `PlayerContext.tsx` — Swift uses these to dim/enable the Video menu's player commands. Video ▸ Subtitles is the exception: it is a preference, gated on `canDispatch`, so it can be set before a player opens.

### Video menu — the popout player in front _(29 Sep 2026)_

The popout player is a plain AppKit `NSWindow` (`WebView.Coordinator` `createWebViewWith`). Three rules follow from that, all in `VideoMenuContent` (`MenuCommands.swift`) and `WebView.swift`:

- **Which bridge the menus read.** `@FocusedValue(\.bridge)` is set only by SwiftUI scenes, so with the player key the menus used to fall back to `BridgeHandler.unattached` and the **whole Video menu dimmed**. Now `bridgeHandler = focusedBridge ?? PopoutOwners.owner(of: NSApp.keyWindow) ?? .unattached`: each popout registers the report bridge that opened it (weak both ways).
- **The player's keys, bound only while it is in front.** A bare key on a menu item is taken before any view sees it, so with the report in front ← → would stop moving through quotes and Space would stop typing spaces. The player has no text to type into. So the keys are attached (and shown in the menu) only when `playerInFront`, which `KeyWindowWatcher` keeps current — an AppKit window becoming key does not reliably rebuild the SwiftUI menu bar. `player.html` binds the same keys for the browser.

| Item | Key (player in front) | Why this key |
|---|---|---|
| Play / Pause | Space | Universal |
| Skip Back / Forward 5 Seconds | ← / → | QuickTime's arrows, the player's own jump |
| Skip Back / Forward 30 Seconds | ⌥← / ⌥→ | |
| Slow Down / Speed Up | ⇧, / ⇧. (`<` `>`) | YouTube's; QuickTime has none |
| Subtitles | C | YouTube's and Vimeo's; no Mac player has a well-known one (QuickTime, Apple TV app: none; IINA cycles; VLC/mpv use V) |
| Fullscreen | fn-F | Like every other window; View ▸ Enter Full Screen carries the same keys |
| Normal Speed, Volume Up/Down, Mute, Picture in Picture | none | The Mac has hardware volume keys; the rest are not earned |

- **Picture in Picture and Full Screen don't go through the bridge when a player is open.** PiP needs a user gesture, and a command relayed by `postMessage` from the report isn't one, so it was refused and swallowed; the menu now runs `window.bristlenosePlayer.togglePip()` in the player page with `evaluateJavaScript` (a constant script, no interpolation). Full Screen calls `toggleFullScreen` on the player window (`PopoutOwners.window(ownedBy:)`), the native window full screen rather than the page's element full screen.

**Related, not menu-routed:** Quotes ▸ **Burn Subtitles into Clips** and the matching checkbox under Extract Video Clips in the toolbar's export popover (`ContentView` `ExportPopoverContent`) mirror a web-owned setting. The SPA posts it as `subtitle-prefs` (`shims/bridge.ts` `postSubtitlePrefs`); `BridgeHandler` saves it to UserDefaults and seeds each new webview with it, because the webview's storage is non-persistent per serve session.

### Need new frontend implementation (0)

All Tier 2 actions are wired — moved to "Already handled — AppLayout" above.

### Project operations — native-side or future (17)

These are either native-only (Finder, print) or depend on features not yet built (re-analysis, archive). _As of 22 Dec 2026: neither dependency remains. Re-analyse shipped 19 Aug 2026 and Archive was withdrawn 20 Oct 2026 (rows below)._

> **Trued 2026-04-24.** Most "Future: project management" entries shipped during sidebar Phases 1–3 via the NotificationCenter pattern. Remaining true-Future items are `reAnalyse`, `archive`, `archiveFolder` (all `.disabled(true)` or unwired in `MenuCommands.swift`). Catalogue:
>
> | Action | Shortcut | Status | Notes |
> |---|---|---|---|
> | `showInFinder` | ⇧⌘R | **Shipped** (native) | `NSWorkspace.shared.selectFile` in `MenuCommands.swift:355-361`; also wired to ProjectRow context menu (`ContentView.swift:954-961`). _Doc previously named this `revealInFinder`._ |
> | `newProject` | ⌘N | **Shipped** (NotificationCenter) | `createNewProject` notification → ContentView handler (`MenuCommands.swift:113-116`) |
> | `createNewFolder` | ⇧⌘N | **Shipped** (NotificationCenter) | `createNewFolder` notification (`MenuCommands.swift:118-121`) |
> | `renameProject` | — | **Shipped** (NotificationCenter) | `renameSelectedProject` notification |
> | `renameFolder` | — | **Shipped** (NotificationCenter) | `renameSelectedFolder` notification |
> | `deleteProject` | ⌘⌫ | **Shipped** (NotificationCenter) | `deleteSelectedProject` notification — multi-select bug noted (only deletes focused row, alpha fix); `MenuCommands.swift:412` |
> | `deleteFolder` | ⌘⌫ | **Shipped** (NotificationCenter) | `deleteSelectedFolder` notification (`MenuCommands.swift:352`) |
> | `moveSelectedProject` | — | **Shipped** (NotificationCenter) | "Move to" submenu populated from folders + "No Folder" |
> | `locateProject` | — | **Shipped** (NotificationCenter) | NSOpenPanel for moved/deleted projects — and, since 28 Sep 2026, for a folder that exists but can't be read (`PipelineState.needsFolderAccess`), where the panel opens on the folder and one click re-grants |
> | `openInNewWindow` | ~~⇧⌘O~~ | **RETIRED 20 Aug 2026** | Deleted from the menu bar. Its distinction from `File ▸ New Window` — "opens the SELECTED project" vs "another view of the one showing" — **has no referent in this app**: selecting a study in the sidebar IS how a window comes to show it, so both read one input, and the code agreed (both called `frontProjectID`). Worse, it *sometimes* revealed instead of opening, and only when its target had itself arrived by a reveal and never switched study — the unlearnable rule `design-workspace.md` rules out. **The three sidebar context-menu items survive** (project / lens / folder row), because a clicked row genuinely can be a study the window is not showing — arbitrary-target, which the menu bar has no equivalent for. That split is the reason not to "restore" this. ⇧⌘O is free. See `MenuCommands.swift` § the retirement comment |
> | `chooseIcon` | — | **Shipped** (project-row context menu) | SF Symbol picker via `IconPickerPopover` (`ContentView.swift:967-969`) |
> | `aiPrivacy` | — | **Shipped** (NotificationCenter) | Posts `.showAIConsentSheet` (`MenuCommands.swift:93-96`); opens AIConsentView |
> | `reAnalyse` | — | **Shipped 19 Aug 2026** | No longer a bridge action at all: it routes natively via `windowCommands?.perform(.reAnalyseProject)`, because it deletes a directory and spawns a subprocess and never touched the web view. The bridge event it used to send had no listener anywhere in `frontend/src`, which is plausibly why it stalled. See `docs/design-analysis-lifecycle.md` §6.1 |
> | `archive` (project) | — | **Withdrawn 20 Oct 2026** | Unimplemented, not ungated — see Retired actions |
> | `archiveFolder` | — | **Withdrawn 20 Oct 2026** | Same; it never had an action name, only an empty closure |
> | `checkSystemHealth` | — | **Shipped** (native window — no bridge) | No longer a `menuAction()` dispatch. Diagnostics ▸ **Check Health** → `openWindow(id: "health")` (`MenuCommands.swift` `DiagnosticsMenuContent`), opening the native Health window `DoctorReportView`, which fetches `GET /api/doctor` (local doctor checks, bearer-authed). The old bridge action was dead (no frontend consumer); wired 28 Jul 2026. See `docs/fix-the-menus.md`. |
> | `pageSetup` / `print` | ~~⌘P (print)~~ | **Withdrawn 23 Oct 2026** | Printing is post-v1; see the table at the top |
>
> **Alpha gap (24 Apr 2026; partially closed 15 Jun 2026):** the Project menu and row context menu now
> include **Stop Analysis** (Project menu ⌘., `MenuCommands.swift`, gated on
> `BridgeHandler.selectedProjectIsRunning`; row context-menu, gated on run state) and **Show
> Diagnostics…** (locale keys `desktop.menu.project.stopAnalysis` / `.showDiagnostics`, all 7
> `desktop.json`). `Analyse` / `Resume` / `Retry` verbs remain **absent** as menu items. The per-project
> toolbar pill that previously carried Retry was **deleted** (commit `8ffa470`) — Stop now lives on the
> sidebar-row hover-× + the two menus above; the original `ContentView.swift:572` pill-Retry anchor is
> dead. Tracked in the private alpha-blocker shortlist (ingestion-lifecycle truing note, 23 Apr 2026).

### View menu (9)

| Action | Shortcut | Status | Notes |
|---|---|---|---|
| `toggleProjectsSidebar` | ⌥⌘S | **Shipped** (columnVisibility binding) | Dynamic **Hide Projects / Show Projects** label (flips on `bridgeHandler.sidebarVisible`). Posts `.toggleProjectsSidebar` → `ContentView` flips the NavigationSplitView `columnVisibility` binding — the same source of truth the auto toolbar sidebar button drives. Renamed 2026-07-25 from `toggleSidebar`/"Toggle Sidebar"; retired the `NSSplitViewController.toggleSidebar` responder-chain call (it left no reliable SwiftUI state for the dynamic label). Distinct from `toggleLeftPanel` (web sidebar). |
| Tab switch (Cmd+1…Cmd+5) | ⌘1–⌘5 | **Shipped** (bridge) | `bridgeHandler.switchToTab(tab)` — separate code path from `menuAction` (`MenuCommands.swift:235-243`) |
| `toggleInspectorPanel` (heatmap) | — | **Shipped** (bridge, tab-gated) | Disabled when the lens has no heatmap (`hasHeatmapPanel` in `ViewMenuContent`); Show/Hide label |
| `nextScreen` / `previousScreen` | — | **Shipped** (bridge, lens-following) | One pair that follows the lens (`LensStep`): **Next/Previous Screen** on Screens (the lens's ↑↓), **Next/Previous Question** (`nextQuestion` / `previousQuestion`) on Discussion, which steps the navigator's focus through the asked questions, wrapping. Dimmed elsewhere, reading Screen — replaced, not hidden. No bare-key equivalent (house rule); the page keys still work. |
| `nextScreenshot` / `previousScreenshot` | — | **Shipped** (bridge, Screens only) | The Screens backdrop: one participant's version of the screen at a time (the lens's ←→). |
| `tidy` | — | **Shipped** (bridge, Screens only) | Every card on the board back to automatic placement, undoable with ⌘Z. Enabled only while the arrangement is custom, read from the `screens-arrangement` message (`BridgeHandler.screensArrangementCustom`), which the lens posts on mount and on change. The route to Tidy that needs no hover. |
| `hideAllSidebars` / `showAllSidebars` | ⌥⌘\ | **Shipped** (binding + bridge) | Dynamic **Hide All Sidebars / Show All Sidebars** label. The umbrella over the projects column *and* the two web panels — the only View item that drives both layers in one press, so it moves the `columnVisibility` binding itself **and** dispatches to the web. Direction is decided natively (`AllSidebars.anyShowing`) from the column plus the `panel-state` mirror, then sent as an explicit command; a web-side toggle would invert whenever the two layers disagreed. Web keeps bare `\` / `⌘.` / `§` for its own two panels. |

### Help menu (7)

All in `HelpMenuContent` (`MenuCommands.swift`). Order top→bottom: Bristlenose Help · **Welcome to Bristlenose** · Keyboard Shortcuts · ─ · Release Notes · Send Feedback… · ─ · Bristlenose on Substack · Acknowledgements. Most items open **browser docs** via `NSWorkspace` (the in-app Help modal is retired — "Help opens browser docs"), so they work whether or not the SPA is mounted.

| Action | Status | Notes |
|---|---|---|
| `bristlenoseHelp` | **Shipped** (native) | ⌘? — opens `bristlenose.app/docs/` in the browser (not a modal) |
| Welcome to Bristlenose | **Shipped** (native, 2026-07-25) | No shortcut (rare, unmemorable destination — discoverability comes from living in Help). Posts `.showWelcome` → ContentView `selection = []`, showing the app-level `WelcomeHomeView`. Same effect as clicking the sidebar's empty space. Reuses the vetted all-locale `chrome.welcomeTitle`. |
| `keyboardShortcuts` | **Shipped** (native) | Opens `docs/keyboard-shortcuts.html` in the browser |
| `releaseNotes` | **Shipped** (native) | Opens `docs/changelog.html` in the browser |
| `sendFeedback` | **Shipped** (native, one sheet since 2026-10-20) | Native `FeedbackSheet` (live-serve or `.serverless`) in **one** window (R82): the key project window via `windowCommands.perform(.showFeedback)`; with a popout player in front, the report window that owns it (`bridgeHandler.requestFeedback()`); with no project window in front, `openFeedback()`'s broadcast, which one window claims through the `FeedbackFallback` one-shot, or, with none open, a project window opened to take it. |
| `openBlog` | **Shipped** (native, 2026-09-12) | `Self.open("https://blog.bristlenose.app")`. **Was bridge-routed and silently dead on the Welcome screen** — `bridgeHandler.menuAction` opens with `guard let webView`, and `webView` is a **weak** ref (`BridgeHandler.swift:231`), so with no project selected the WebView is deallocated, the call is dropped to the log (`menuAction(openBlog) dropped — no webView registered`) and the menu item does nothing. It was the last URL-opening item in this menu still going through the bridge; the other four were migrated to `Self.open` earlier and the comment in `AppLayout.tsx` recording that migration had simply not been extended to this one. Going native also picks up the scheme guard in `Self.open` and drops a JS round-trip for something `NSWorkspace` does directly. The web-side `case "openBlog"` is deleted — the native menu was its only dispatcher. |
| `showAcknowledgements` | **Shipped** (native) | Opens `ACKNOWLEDGEMENTS.md` on GitHub in the browser |

### Codes menu (9)

5 stubs that need native focus context are catalogued separately under "Codebook operations" below.

> **Corrected 12 Sep 2026 — the five "wired" actions are dispatched into nothing,
> and have been since 0.29.0.** Every row below read **Shipped (bridge)**. All five
> dispatch a `bn:codebook-*` CustomEvent and an exhaustive grep of `frontend/src`
> finds **no listener for any of them** — only the dispatch sites. `42d06638`
> ("wire codebook menu actions: **CodebookPanel listeners** for remove,
> create-group, create-code") put those listeners in the v1 panel; `baa1aa0e`
> ("codebook v2 becomes the codebook lens: **v1 deleted**") removed the panel and
> took them with it. `git describe --contains baa1aa0e` → **`v0.29.0~3`** — three
> commits before the tag, so the menu has been inert on all nine channels since
> the release whose headline feature was the codebook lens.
>
> **Nothing was red at any point.** A `CustomEvent` with no listener resolves
> normally, so the bridge succeeds, the Swift `catch` never fires, and the log
> stays clean. This is the "deleting a UI surface orphans the thing that was its
> only witness" gotcha in the root `CLAUDE.md`, one level out: it orphaned the
> **listeners**, and the dispatcher went on dispatching.
>
> **They are deliberately NOT dimmed.** Gating a command with no implementation is
> the lie the `jumpToSelection` row refuses. Re-homing the listeners in the v2
> navigator, or withdrawing the menu with the `mergeCode` idiom, is a product call
> and has not been taken. Measurements and the rejected options are in the
> maintainer's private review log, kept outside the public tree.

| Action | Status | Notes |
|---|---|---|
| `browseCodebooks` | **Shipped (bridge → `CodebookV2`)** _(12 Sep 2026, second edit)_ | Handled in `islands/CodebookV2.tsx`; switches the lens to `?view=library`. _(Read **Shipped (bridge → CodebookPanel)** until 12 Sep, then **Orphaned** for part of that day — `baa1aa0e` deleted the panel and took the listener, so the row named its own missing consumer. The dead `bn:codebook-browse` dispatch in `AppLayout.tsx` is now deleted.)_ |
| ~~`importFramework`~~ | **Retired** _(12 Sep 2026)_ | Replaced by `installCodebook`. It needed a `templateId` the menu cannot name — install is a browse-card act. See **Retired actions**. |
| ~~`removeFramework`~~ | **Retired** _(12 Sep 2026)_ | Replaced by `uninstallCodebook`, one row whose verb swaps with the detail page's own button. See **Retired actions**. |
| `createCodeGroup` | **Shipped (bridge → `CodebookV2`)** _(12 Sep 2026, second edit)_ | Calls `authoring.onCreateGroup()` behind `view === "page" && page.floor && !readOnly` — the condition the page renders its New Group placeholder under. The guard is not belt-and-braces: `createCodebookGroup` takes no codebook id and always writes the floor, so an unguarded call against a stale native dim writes an invisible row. |
| `createCode` | **Shipped (bridge → `CodebookV2`)** _(12 Sep 2026, third edit)_ | Handled in `islands/CodebookV2.tsx`, gated on a focused group that accepts tags (a code is created inside a group, so it needed the focus cursor). _(Read **Orphaned** here until 29 Sep 2026 — `bn:codebook-create-code` had no listener before the focus cursor landed — and **Shipped (bridge)** before that.)_ |
| `renameCodeGroup`, `deleteCodeGroup`, `renameCode`, `deleteCode` | **Shipped (bridge → `CodebookV2`)** _(12 Sep 2026)_ | Restored with the focus cursor (`design-codebook-focus.md`); each targets the focused group or code. See the post-script under **Codebook operations — RETIRED** below. |
| `installCodebook` / `uninstallCodebook` | **Shipped (bridge → `CodebookV2`)** _(12 Sep 2026)_ | One row whose verb swaps with the detail page's own button; replaced `importFramework` / `removeFramework`. |
| `mergeCode` | **Deleted** _(12 Sep 2026)_ | Withdrawn 28 Jul, removed from `CodesMenuContent` on 12 Sep with the other five Codes commands; see the Retired-actions table. _(This row said **Shipped (bridge)** until 12 Sep 2026, contradicting that table since 28 Jul. The web half `mergeCodebookTags` still works — it is the menu item that is gone.)_ |

### Quotes menu — `playPause` triple-dispatch note

`playPause` appears in three menu-source paths: the Video menu, the **Quotes menu** (`QuotesMenuContent`, gated on the Quotes lens, no key), and `useKeyboardShortcuts.ts`. All three resolve to `sendCommand("playPause")` via `PlayerContext`. Since 29 Sep 2026 there is a fourth, outside the menus: Space in the player page itself (`player.html`), which is also what the Video menu's Space binds to while the player is in front.

### Codebook operations — RETIRED 12 Sep 2026 (was "5 stubs, need native focus context")

> **Post-script, 29 Sep 2026: four of these five came back the same afternoon.**
> `renameCodeGroup`, `deleteCodeGroup`, `renameCode` and `deleteCode` were
> restored by `codebook: a focus cursor, and the Codes menu it makes possible`
> (12 Sep 2026): focus is a separate axis from selection, so a command naming one
> group or code has a target after all. Only `toggleCodeGroup` stays retired (D7,
> wrong lens). The section below is the reasoning as it stood that morning.

**This section is kept as a correction, not a backlog.** The five commands are
gone; so is their `AppLayout.tsx` warn-stub and every `desktop.menu.codes.*` key
they owned. Full reasoning in **Retired actions** above.

| Action | Was "blocked on" | Actually |
|--------|------------------|----------|
| `toggleCodeGroup` | No expand/collapse state in CodebookPanel | Wrong axis and wrong lens. **D7**: hide and enable are different axes; the eye lives in `TagSidebar` / `TagGroupCard` on **Quotes**, and hide *"was never a third axis here"*. Closes `design-codebook-v2.md`'s **G7**/**Q11** |
| `renameCodeGroup` | Native sidebar focus tracking (which group is selected) | There is no such focus to track. Selection is **single** and lives in the **master list**, which selects a *codebook*; the detail pane is *"a pure function of it"*. Renaming is clicking the name |
| `deleteCodeGroup` | Native sidebar focus tracking | As above; deletion is the group card's own control |
| `renameCode` | Native sidebar focus tracking (which code is selected) | As above; renaming is clicking the chip |
| `deleteCode` | Native sidebar focus tracking | As above; deletion is the per-chip × |

The "blocked on" column is the thing to learn from: **it named a component that
`baa1aa0e` had already deleted (`CodebookPanel`) and a focus model the design
doc forbids.** A stub whose blocker is stated in terms of a surface that no
longer exists will sit in a backlog indefinitely, because nobody can tell it
apart from work that is merely not yet done.

### Edit operations — partially handled (2)

| Action | Status |
|--------|--------|
| `undo` / `redo` | ~~Stub (`canUndo: false` in `getState()`). Needs undo store~~ **Live since 4 Oct 2026** (`66f370d29` "people: a speaker name pick, confirm or rename is undoable"). `UndoSync.tsx:40` handles both actions; `postUndoState` (`bridge.ts:419-425`) posts `undo-state` with per-language labels, which `BridgeHandler.swift:1482` mirrors into `canUndo`; `getState()` reads the undo store (`bridge.ts:614-615`). Native routing: `UndoRedoMenuContent` in `MenuCommands.swift`. |

### Internal (not from menu)

| Action | Notes |
|--------|-------|
| ~~`set-appearance`~~ | **Removed 30 Jul 2026** — emitter deleted; appearance reaches the report by native inheritance, not over the bridge. See Retired actions. |

## Payload conventions

Most actions are **stateless** — the action string is sufficient because the frontend reads current state from FocusContext/QuotesContext (which quote is focused, which are selected).

Actions that need **payloads** (the optional second argument to `menuAction`):

| Action | Payload shape | Example |
|--------|--------------|---------|
| ~~`set-appearance`~~ | — | **Removed 30 Jul 2026** — no longer sent. |
| ~~`exportAnonymised`~~ | ~~`{ anonymise: true }`~~ | ~~Proposed~~ **Retired** — see Retired actions; Anonymise is one researcher-wide preference (18 Dec 2026, `164f5eb86`). |
| ~~`importFramework`~~ | ~~`{ templateId: string }`~~ | **Retired 12 Sep 2026** — no payload; `installCodebook` acts on the open page |
| ~~`removeFramework`~~ | ~~`{ frameworkId: string }`~~ | **Retired 12 Sep 2026** — `uninstallCodebook` acts on the open page |
| ~~`findNext` / `findPrevious`~~ | ~~`{ text: string }`~~ | **Withdrawn 12 Sep 2026** — no longer dispatched. The payload shape is kept here for the transcript-search restore. |

**Rule:** if the frontend already knows the target (focused quote, active tab), don't pass it in the payload. Payloads are for data the native side has that the web side doesn't.

## getState() stubs

> **Superseded as of 4 Oct 2026** — `canUndo` / `canRedo` are live, read from the undo store (`bridge.ts:614-615`), since `66f370d29`. No stubs remain. Kept as written below.

`bridge.ts` `getState()` has four hardcoded stubs:

| Property | Stub value | Wired when |
|----------|-----------|------------|
| `canUndo` | `false` | Undo store ships (tracks quote edits, tag changes) |
| `canRedo` | `false` | Same |

`hasPlayer` and `playerPlaying` were listed here as stubs until 12 Sep 2026.
They are **live** — `bridge.ts:295-298` reads them from
`deps.getHasPlayer()` / `deps.getPlayerPlaying()`, which is what the Video-player
paragraph above this section already said. The two statements contradicted each
other; the paragraph was right.

These control menu item dimming in Swift. Until wired, the **Undo/Redo** menu dims
correctly (items disabled when the stubs are `false`). The Video menu is no longer
part of that claim — it dims on live state.

## Recommended implementation order (remaining)

1. ~~**New frontend handlers, no new infra**~~ — Done. All 14 Tier 2 actions wired in `AppLayout.tsx`
2. ~~**Codebook**~~ — Done. _(This said "5 stubbed pending native focus context"; four of them shipped with the focus cursor on 12 Sep 2026 and `toggleCodeGroup` is retired — see the Codes menu section.)_
3. ~~**Video**~~ — Done. Live `hasPlayer` / `playerPlaying` state, and since 29 Sep 2026 the menu works with the player in front and carries its keys.
4. **Project operations** — requires project list feature _(22 Dec 2026: done. The project list shipped with the sidebar; re-analyse shipped 19 Aug 2026; archive was withdrawn 20 Oct 2026.)_
5. **Undo/Redo** — requires undo store design _(22 Dec 2026: done, 4 Oct 2026, `66f370d29`.)_
