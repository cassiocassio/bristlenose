---
status: living
last-trued: 2026-12-22
trued-against: HEAD@main on 2026-12-22
---

# Undo in Bristlenose: principles, inventory, routing

This is where undo decisions are recorded from 11 Dec 2026 on. It covers every
surface: the Mac app's own chrome (sidebar, menus, Settings), the React report in
the app's WKWebView and in a plain browser under `bristlenose serve`, the
read-only HTML export, and the Python server and CLI.

**Two older docs come before it, and both stay as history:**
[`design-undo-debt.md`](design-undo-debt.md) (23 Jun 2026: the "nothing confirms,
everything ⌘Z's" principle and the sidebar register) and
[`design-undo-catalog.md`](design-undo-catalog.md) (28 Jul 2026: the five
ownership domains, the candidate stacks, the Swift ↔ Python divide). This doc
absorbs their principles and inventories and does not repeat their history. A new
decision goes in the Changelog below and in the section it changes, not in those two.

How to read the tags on claims:

- **Measured** — someone did it and watched what happened, with a date.
- **Read from code** — true of the code at the cited line; nobody has pressed the keys.
- **Documented** — Apple's text, with the page.

Path shorthands used in citations, all from the repo root:

| Short | Path |
|---|---|
| `URS` | `desktop/Bristlenose/Bristlenose/UndoableRemovalStore.swift` |
| `MC` | `desktop/Bristlenose/Bristlenose/MenuCommands.swift` |
| `BH` | `desktop/Bristlenose/Bristlenose/BridgeHandler.swift` |
| `CV` | `desktop/Bristlenose/Bristlenose/ContentView.swift` |
| `PI` | `desktop/Bristlenose/Bristlenose/ProjectIndex.swift` |
| `PSO` | `desktop/Bristlenose/Bristlenose/ProjectSidebarOutline.swift` |
| `TEF` | `desktop/Bristlenose/Bristlenose/TextEditingFocus.swift` |
| `US` | `frontend/src/contexts/UndoStore.ts` |
| `USync` | `frontend/src/components/UndoSync.tsx` |
| `QC` | `frontend/src/contexts/QuotesContext.tsx` |
| `TP` | `frontend/src/islands/TranscriptPage.tsx` |

## Changelog

- **22 Dec 2026** — trued against 0.50.1: Delete Session (shipped 18 Dec, `87c404761`) added to §2.1 and §2.4, and recorded in §5.2 as not a gap.
- _2026-12-16_ — G3 fixed (`8c3da3cb9` "cmd-z in the mac transcript editor goes through edit > undo (undo g3)", §3.3). The rest parked by the owner's by-Christmas sort: G4, per-window redo (G2's remainder) and the §4.2 measurements (`100days.md` "Captured for triage", 16 Dec block).
- _2026-12-11_ — created, as an audit. Written the same morning the sidebar's
  undo became a multi-step history with Redo (`f820f1abe`, "sidebar undo becomes
  a history with redo, like finder's; finder tag colours join it"). Everything
  below about the sidebar describes that commit. Owner questions are in §5.3.

---

## 1. Principles

Each principle starts from the seed list written on the Finder-tags work
(11 Dec 2026) or from the two older docs, and was tested against the code and
against Apple's text. Tags: **house rule (cited)**, **Apple guidance (cited)**,
**proposed (needs owner)**. A principle that the code breaks somewhere says where,
and the break is a gap in §5.

### P1. Undo waits — house rule (cited)

There is no clock on any history. The shortcut outlives any toast; in fact no undo
toast exists.

- Sidebar: the 8-second fuse went on 19 Aug 2026 (`5598bd395`). The reason is in
  the doc comment at `URS:17-21`: because ⌘Z routed through the same store, "the
  keyboard shortcut expired too". The toast went with it
  ([`design-analysis-lifecycle.md`](design-analysis-lifecycle.md) §4.2: floating
  notifications are not the feedback surface).
- Report: `US` has no timer anywhere. The 300 ms collapse before a hide is written
  (`QC:826-845`) is not a clock on undo: an undo inside it cancels the write.

**Holds everywhere.** Apple says nothing about time limits; the HIG's "Let people
undo multiple times … Avoid placing unnecessary limits"
([Undo and redo](https://developer.apple.com/design/human-interface-guidelines/undo-and-redo))
is the nearest text.

### P2. Undo instead of a confirm; confirm only a real loss — house rule (cited)

An act that can be reversed happens at once and is undoable. A dialog is kept only
for a loss that cannot be undone, and then the better fix is usually to make it
undoable. Sources: `design-undo-debt.md` §Principle; the owner's "confirm only for
a real loss" rule; Remove from Sidebar and Delete Folder ship with no confirm
because undo exists (`URS:4-15`; R54, `38312294a`).

**Holds** for the sidebar's removals and folder deletes and for every act on the
report's stack. **Broken** where the confirm is the only guard on a loss that
could be made undoable: codebook tag delete, group delete, merge and framework
uninstall each confirm ("This cannot be undone",
`bristlenose/locales/en/common.json:603`) and none is undoable (gap G1).
**Broken the other way** by Settings ▸ LLM Provider's Clear key, which deletes a
Keychain item with neither (gap G11).

Apple's text supports undo as the safety net ("helps people explore and
experiment safely", HIG Undo and redo) but does not state "no confirm when
undoable". That half stays a house rule.

### P3. The Mac bar is Finder's: many steps, Redo, named — Apple guidance (cited) + measured

**Measured (owner, 11 Dec 2026, Finder):** set a colour, set another, ⌘Z takes
back the second only, ⌘Z again takes back the first; Redo steps forward; the Edit
menu names each act (`f820f1abe` message; [`design-finder-tags.md`](design-finder-tags.md) §Undo).
A single-slot undo falls short of that.

**Documented:** "Let people undo multiple times … People generally expect to undo
every action they've performed since taking a logical step like opening a
document or saving their work" and "help people predict the outcome … modify the
menu item labels to identify the result" (HIG Undo and redo). The Edit menu entry
reads "Clarify the target of the undo … such as Undo Paste and Match Style" and
Redo "Reverses the effect of the previous Undo operation"
([The menu bar](https://developer.apple.com/design/human-interface-guidelines/the-menu-bar), Edit menu).

**Holds** for the report (100 steps, `US:53`, Redo on every entry, `US:30-36`) and,
since `f820f1abe`, for the sidebar (unbounded, `URS:88-89`, Redo `URS:224-238`).
**Not met** by every sidebar act that is still off the history (gap G5) and by
codebook and AutoCode acts (gap G1).

### P4. Several histories share one ⌘Z; order is kept by settling, not merging — house rule (cited), with exceptions

Three histories answer ⌘Z: a native text field's, the sidebar's, the report's.
There is no merged timeline. Order is kept by two rules:

1. **A new act in the report clears the sidebar's history** (`BH:1466-1469` calls
   `URS.settle()`, `URS:246-249`). So whatever is left in the sidebar's history is
   always newer than anything in the report's, and the sidebar can go first
   (`EditUndoRoute`, `URS:361-371`).
2. **Undoing into the report drops the sidebar's redo** (`MC:791`, `URS.dropRedo()`
   at `URS:253-255`). So a sidebar redo never replays ahead of a report act undone
   after it (`EditRedoRoute`, `URS:377-387`).

The price, stated in `URS:26-27`: a report edit drops the sidebar's history, where
Finder (one history) would keep it. A user who removes a study, stars a quote,
then presses ⌘Z twice gets the star back and then nothing.

**Holds** for the forward direction (sidebar act → report act → ⌘Z, ⌘Z), pinned
by `SidebarUndoHistoryTests.aNewReportActClearsTheSidebarsHistory` and
`undoingIntoTheReportDropsTheSidebarsRedo`.

**Does not hold in three places (read from code, none exercised):**

- **The report's redo outlives a newer sidebar act.** `pushes` rises only on a new
  report act, never on undo or redo (`US:44-48`), and a new sidebar act clears only
  the sidebar's redo (`URS:259-262`). Sequence: star a quote; ⌘Z (the star is on
  the report's redo list); remove a study; ⇧⌘Z. The sidebar has nothing to redo,
  so Redo goes to the report and re-stars, an act from *before* the removal. Now ⌘Z
  undoes the removal first, though the re-star is newer. In one history (Finder,
  `NSUndoManager`) the removal would have cleared the redo list. Gap G2, **fixed
  11 Dec 2026** for Edit ▸ Redo (see G2).
- **⌘Z inside the transcript editor on the Mac skipped the sidebar.** See §3.3 and gap G3, **fixed 16 Dec 2026**.
- **Multi-window.** The sidebar's history is app-wide and each window has its own
  report history. A new act in window B's report clears sidebar steps made from
  window A. That is consistent (one sidebar, shown in both windows), but it is a
  choice; see P9.

### P5. `NSUndoManager` is not wired through the responder chain, on purpose — house rule (cited)

Stated at `URS:34-37` and `TEF:6-15`. The Edit menu's Undo and Redo are our own
items (`CommandGroup(replacing: .undoRedo)`, `MC:75-76`), so a menu key
equivalent is matched before the first responder sees the key, and the items
route by `EditUndoRoute` instead of sending `undo:` down the responder chain.

One correction to "`NSUndoManager` is used nowhere" (`design-undo-catalog.md`):
**native text fields do use it.** `TextEditingFocus.undo()` calls the field
editor's own `undoManager` (`TEF:43-47`), which AppKit supplies from the window.
What is not used is any `registerUndo` of our own, or `@Environment(\.undoManager)`.

The two options weighed:

| | Use `NSUndoManager` as a data structure, route ourselves | Per-pane undo managers chosen by focus |
|---|---|---|
| What changes | The sidebar's history could be an `UndoManager` instance instead of two arrays; the menu still routes by `EditUndoRoute` | The sidebar pane and the web view each return their own manager through the responder chain (`windowWillReturnUndoManager`), and the menu becomes the standard one |
| Gains | `levelsOfUndo`, grouping, `undoMenuItemTitle` | The standard Edit menu, "dim, never hide" for free, VoiceOver and Shortcuts see the real items |
| Costs | Little gained: our steps are async (P7) and need compare-and-swap (P6), neither of which `UndoManager` does; labels must still be whole locale keys (P8), not `"Undo " + actionName` | ⌘Z would follow focus, not time: with the sidebar focused it undoes the sidebar even when the report's act is newer, and the report's history lives in JavaScript, so its manager would be a proxy over the bridge anyway. The sidebar's history is app-wide, a per-window manager is not |
| Verdict | **Keep routing ourselves.** Revisit only if Apple ships something the custom items cannot do (e.g. Shortcuts actions on Undo) | Rejected for the same reason as on 28 Jul: focus is the wrong ordering key for two histories the user sees side by side |

Apple's documented path is the responder chain: "`NSResponder` implementation
simply invokes this property on the next responder"
([NSResponder.undoManager](https://developer.apple.com/documentation/appkit/nsresponder/undomanager)),
and a window "creates an UndoManager" when its delegate does not supply one
([windowWillReturnUndoManager](https://developer.apple.com/documentation/appkit/nswindowdelegate/windowwillreturnundomanager(_:))).
We depart because Z: two histories in two languages, one of them in a web view,
ordered by time. That sentence is the one `desktop/CLAUDE.md` asks for.

### P6. Undo of state we don't own is compare-and-swap, else the inverse change — house rule (cited)

Finder tags live in an xattr on the study folder, which Finder and other apps also
write. `FinderTagWriter.setColour` returns the tags before and after
(`FinderTagWriter.swift:151-171`); undo writes `before` back only if the folder
still holds `after`, otherwise it flips just that one colour back
(`FinderTagWriter.restore`, `:179`; [`design-finder-tags.md`](design-finder-tags.md)
§Undo, "Exact, unless Finder moved first"). Pinned by
`SidebarUndoHistoryTests.aChangeMadeInFinderMeanwhileIsKept`.

Toggles are not identities: unticking removes every entry with one of the
colour's standard names ("Gray" and "Grey"), and re-ticking adds one at the end,
so a blind re-tick reorders and merges. Hence `undoPutsBackTheOrderAsWell`.

**The same rule already governs two other places, under other names:**

- The report's entries are **deltas**, never snapshots, so an undo does not revert
  what changed meanwhile by a path not on the stack (an AutoCode accept, a refetch)
  (`design-undo-catalog.md` §"The accidental substrate", 4 Oct 2026).
- Redo of a removal is a **fresh removal** of the rows as they stand now: a study
  running or queued since is left alone, its sidecar stops (`URS:228-230`,
  `URS:309-331`; `CV:1179-1190`).

**Proposed (needs owner):** make it the general rule. *Undo restores the exact
earlier state only if the target still holds what we wrote; otherwise it applies
the inverse change, and never a snapshot.*

### P7. Async acts register at act time, and undo waits behind the act's write — house rule (cited), with exceptions

The history must be in the order the researcher acted, not the order the writes
landed.

- Quote store: recorded before the write lands, withdrawn if nothing landed
  (`QC:501-504`, `dropUndo` at `US:200-211`); writes to one route queue, so an
  undo's PATCH lands after the act's (`api.ts:390-396`).
- Speaker names: recorded at once, on one queue (`frontend/src/utils/speakerNames.ts:208-213`).
- Screens arrangement: at act time, per-project queue (`frontend/src/islands/screens/arrangementUndo.ts:11-15`).
- Finder tag colours: recorded when ticked, an undo waits on the same per-project
  chain, and a tick that changed nothing or failed is forgotten (`URS:108-109`,
  `URS:264-272`). Pinned by `anUndoPressedDuringItsWriteWaitsForIt`.

**Exceptions (read from code):** paragraph split, join and reassign
(`frontend/src/utils/paragraphEdits.ts:97-99`, `:111-113`, `:129-131`) and Swap
Roles (`speakerNames.ts:232`) register only *after* the write lands, because the
undo needs the server's id. An ⌘Z pressed during that write undoes the act
before it. Gap G12.

### P8. Labels are copy — house rule (cited)

Every Undo and Redo title is a whole string per language, keyed by act, never
"Undo" + a noun (`US` header: Apple's own "Undo Rename" is not "Undo" + "Rename"
in Spanish, Russian or Norwegian). Report keys: `undo.undo.<action>` and
`undo.redo.<action>`, 22 acts (`bristlenose/locales/en/common.json:772-821`).
Sidebar keys: `menu.edit.undoRemove`, `undoDeleteFolder(s)`, `undoAddFinderTag`,
`undoRemoveFinderTag` and their `redo*` twins
(`bristlenose/locales/en/desktop.json`, `menu.edit`). All in the 20 full
locales; `zh-Hant-HK` takes overrides only.

Where the act names Apple's thing, use Apple's per-language wording. The Finder
tag labels are lifted from Finder's own strings ("Undo Add Tag “Red”",
`f820f1abe`; [`docs/i18n-vendor-terms.md`](i18n-vendor-terms.md),
`bristlenose/locales/vendor-terms.json`).

**Vocabulary clash, now visible in one menu:** "Undo Add Tag" (a codebook tag on a
quote) and "Undo Add Tag “Red”" (a Finder tag on a study folder) are both
possible titles of the same Edit ▸ Undo item. The quoted colour name is the only
difference. Owner question Q4.

**Not met:** a removal of two or more studies reads plain "Undo" / "Redo"
(`URS:167`). Gap G7.

### P9. History scope: the sidebar's is app-wide, the report's is per document — house rule (cited), proposed as the rule

- Sidebar history: one `UndoableRemovalStore`, an app-level `@StateObject`
  (`desktop/Bristlenose/Bristlenose/BristlenoseApp.swift:149`), handed to the menus
  (`:436`) and to every window's bridge (`CV:1178`). Right, because there is one
  sidebar model shown in every window, like Finder's one history across its windows.
- Report history: one per web page, so one per window and study
  (`BridgeHandler` is per window, `CV:258`; `US` is module state in the page).
  Right, because it is the document's history, as an `NSDocument` owns its own
  ([NSDocument.undoManager](https://developer.apple.com/documentation/appkit/nsdocument/undomanager)).
- The app is multi-window (`WindowGroup(id: "main", …)`,
  `BristlenoseApp.swift:187`; File ▸ New Window). The menus read the key window's
  bridge through `@FocusedValue` (`MC:54-62`).

**Not met:** undoing a removal re-selects the restored rows in *every* window,
not just the one where ⌘Z was pressed (`BristlenoseApp.swift:395-401` posts one
notification; each window's `CV:1343-1347` sets `selection = restored`). Gap G4,
**parked 16 Dec 2026** (see G4).

### P10. Show the result — Apple guidance (cited)

"Show the results of an undo or redo … if people undo after deleting a paragraph
in a document area that's no longer onscreen, you might scroll the document to
show the restored paragraph" (HIG Undo and redo).

- Sidebar: undoing a removal selects the restored rows (`URS:286-305`).
- Screens: an undo out of sight reveals its screen
  (`frontend/src/islands/screens/ScreensLens.test.tsx:2117`).
- Quotes, headings, transcript: not audited for this; no test found that pins a
  scroll to the changed card. Owner question Q6 decides whether it is a gap.

### P11. A history ends with its document — house rule (cited)

Neither history survives quit. The report's ends on a page reload, a Mac project
switch (the web view remounts) or a new run (`USync:68-74` clears it when the
run id changes; `US` header). The sidebar's ends on a new report act (P4) or quit.
Recorded 4 Oct 2026: "Does undo survive quit? No. Page-scoped"
(`design-undo-catalog.md` §Open questions). Apple: "since taking a logical step
like opening a document or saving their work" (HIG). Holds.

### P12. View state is not undoable — house rule (cited)

Eye toggles, column widths, collapse, zoom, filters and other view preferences
stay off the stack (decisions of 22 Oct 2026, `design-undo-catalog.md`
Changelog). Apple allows view changes on the stack as *discardable*
([setActionIsDiscardable](https://developer.apple.com/documentation/foundation/undomanager/setactionisdiscardable(_:)):
"An example might be an undo action that changes the viewable area of a
document"), so this is our choice, not Apple's rule. One leak: adding a tag from
an eye-hidden group un-hides the group, and undoing the add does not hide it
again (gap G9).

### P13. Dim, never hide, the Edit menu's Undo — Apple guidance (cited), knowingly broken

"If a menu bar item isn't actionable, disable the action instead of hiding it from
the menu" (The menu bar). While the report's web editor has focus, Undo and Redo
are **removed** from the Edit menu (`MC:781`) so that ⌘Z falls through to
WebKit's text undo, because a disabled item still claims its key equivalent
(`desktop/gotchas.md`, "Undo/Redo editing guard"). Recorded as a deliberate
deviation. Gap G10 proposes a way to keep the items.

---

## 2. Inventory

Every act a user can take that changes persisted state, read from the code on
11 Dec 2026. "Undo" means undo after the act is committed (⌘Z while typing in a
field only undoes typing). "Clears" is what ends the act's history. Test names are
Swift Testing suites in `desktop/Bristlenose/BristlenoseTests/` or vitest files in
`frontend/src/`.

### 2.1 Mac app: sidebar, menus, drag and drop

| Act (surface) | Code | Persisted | Undo / Redo | Edit-menu label key | Confirm instead | Clears | Test |
|---|---|---|---|---|---|---|---|
| Remove from Sidebar, one or many studies (Project menu ⌘⌫; context menu) | `MC:1588` → `CV:2010` → `CV:2242` → `URS:180` → `PI:642` | `projects.json`; study folder untouched; warm sidecar stopped (`CV:2263`) | **Yes / Yes** | `desktop.menu.edit.undoRemove` / `redoRemove` (one study); plain `undo`/`redo` for two or more (G7) | none | a new report act (`BH:1467`); quit | `SidebarUndoHistoryTests`, `RemovalUndoPrecedenceTests`, `ProjectIndexTests` |
| Delete Folder (Project menu ⌘⌫ with a folder; context menu) | `MC:1458` → `CV:1976` → `CV:2018` → `URS:201` → `PI:1038` | `projects.json`; studies move to the root | **Yes / Yes** | `undoDeleteFolder` / `undoDeleteFolders` and `redo*` | none (R54) | as above | `FolderDeleteUndoTests` |
| Finder tag colour on a study (context menu), behind `BristlenoseFinderTags` (`BristlenoseFlags.swift:28`) | `PSO:2818` → `PI:1785` → `FinderTagWriter` | **xattr on the study folder** (user tags and the FinderInfo label) | **Yes / Yes**, compare-and-swap (P6) | `undoAddFinderTag` / `undoRemoveFinderTag` and `redo*` | none | as above | `SidebarUndoHistoryTests`, `FinderTagWriterTests` |
| Colour on a sidebar folder (context menu) | `PSO:2872` → `PI:1094` | `projects.json` `Folder.colours` | **Yes / Yes** | as above | none | as above | `SidebarUndoHistoryTests.aFoldersColoursUndoAndRedo` |
| Rename study (Project ▸ Rename; context menu; inline) | `MC:1514` → `CV:1965` → `PSO:1253` → `PI:710`; serve told (`CV:1009`) | `projects.json`, and the study's stored name | No | — | none | — | none for undo |
| Rename sidebar folder | `MC:1426` → `PSO:1253` → `PI:1083` | `projects.json` | No | — | none | — | none |
| Move to ▸ folder or root (menu; context menu) | `MC:1531` → `CV:1978` → `PI:1119` | `projects.json` | No | — | none | — | `ProjectIndexDropTests` (the move, not undo) |
| Drag to reorder, into or out of a folder | `PSO:1711` → `PI:1153` (`apply(_:)`) | `projects.json` (renumbers both scopes) | No | — | none | — | `DropRoutingTests`, `ProjectIndexDropTests` |
| Choose Icon… (context menu; Get Info) | `PSO:2790` → `PSO:2629` → `PI:723`; `GetInfoView.swift:328` | `projects.json` `icon` | No | — | none | — | none |
| New Folder ⇧⌘N | `MC:536` → `CV:1943` → `PI:1005` | `projects.json` | No | — | none | — | none |
| New Project ⌘N | `MC:528` → `CV:1941` → `PI:566` | `projects.json` (+ a folder on disk when created) | No | — | none | — | none |
| Turn On/Off Agent Access (Project menu; context menu; Get Info; Settings ▸ MCP Agents) | `MC:1393-1397`, `PSO:2838` → `PI:743` | `projects.json` `agentAccess`; MCP handshake file (`BristlenoseApp.swift:330`) | No (the verb swap is the way back) | — | none | — | `AgentAccessWriteTests` |
| Folder disclosure (collapse/expand) | `PSO:1611` → `PI:1105` | `projects.json` `collapsed` | No (view state, P12) | — | none | — | none |
| Locate… | `MC:1499` → `CV:1986` → `CV:2177` → `PI:2002` | `projects.json` path and bookmark | No | — | a Spotlight candidate sheet (`CV:1399`), not a loss confirm | — | none |
| Drop folder from Finder onto the sidebar (new study) | `CV:2401` → `CV:2453` (into a folder: `CV:2417`) | `projects.json`; may create a study folder via `NSSavePanel` (`CV:2668`) and copy files | No (Remove from Sidebar is the practical undo, `design-undo-debt.md`) | — | none | — | `SidebarFinderDropTests`, `StudyFinderDropTests` |
| Drop files on a study / File ▸ Add Files… ⇧⌘A | `MC:583` → `CV:1963` → `CV:1643`; drop on a study `CV:2798` | files copied into the study folder; may start a run | No; a copy can be cancelled in flight (`CopyMachinery.swift:109`) | — | a disk-space alert only (`CV:154`) | — | `SidebarOutlineDropAndRevealTests` |
| File ▸ Import ▸ Zoom / Meet / Teams | `MC:635` → `CloudImportCoordinator.swift:84` | recordings on disk; OAuth tokens in Keychain (`CloudGrantStore.swift:315`) | No | — | none | — | none |
| Analyse / Stop Analysis / Stop AutoCode ⌘. | `PSO:2748`; `MC:1555` → `CV:1988` → `PipelineRunner.swift:2310` | run queue (`RunQueueStore.swift:22`), output on disk | No (not undoable acts: a run) | — | none | — | none |
| Re-analyse… | `MC:1568` → `CV:2001` → sheet | `bristlenose-output/` moved aside, discarded once the new run succeeds | No | — | **`ReAnalyseConfirmSheet`** (`CV:1386`) | — | `ReAnalyseDecisionTests` |
| Quotes ▸ Star / Hide / Add Tag / Apply Last Tag; View ▸ Tidy | `MC:1811-1822`, `MC:1171` → bridge → SPA | SQLite via the serve | Yes / Yes, on the report's history (§2.3) | `undo.undo.*` (report) | none | as §2.3 | `UndoStateBridgeTests` (the mirror only) |
| Codes ▸ Create / Rename / Delete Code Group or Code; Install / Uninstall Codebook | `MC:1644-1710` → bridge → SPA | SQLite | No (§2.4) | — | as §2.4 | — | — |
| Delete Session… (Sessions row's trash; the report's context menu) _(added 22 Dec 2026; shipped 18 Dec)_ | row trash `SessionsTable.tsx:559` → `project-action` `delete-session` → `BH:213`; context menu `ReportContextMenu.swift:196`; sheet `DeleteSessionSheet.swift`, `finish` at `:380` → `POST …/sessions/{id}/delete` (`bristlenose/server/routes/session_deletion.py:143`) | SQLite rows gone; every source file moved to the Trash (or `Deleted by Bristlenose`), journalled in `.bristlenose/session-deletion.json` | No (see §5.2) | — | **`DeleteSessionSheet`** (Delete the red default) | — | `DeleteSessionSheetTests`; `tests/test_session_deletion*.py` |

### 2.2 Mac app: Settings, sheets and accounts

None of these is undoable; Settings on the Mac apply at once and nothing in
System Settings is undoable either, so only real losses matter here (gap G11).

| Act | Code | Persisted | Confirm | Test |
|---|---|---|---|---|
| LLM provider, model, concurrency, Azure fields | `LLMSettingsView.swift:42`, `:651`, `:806`, `:831-833` | UserDefaults; commit restarts the sidecar (`:909`) | none | none |
| Paste / **Clear** an API key | `LLMSettingsView.swift:575`/`:615` → `APIKeyDrafts.swift:84-116`; quit-save `APIKeyQuitSave.swift:74` | **Keychain**; sidecar restart | **none on Clear** | `APIKeyDraftsTests`, `APIKeyQuitSaveTests` |
| Transcription engine, backend, Whisper model, read shared screens | `TranscriptionSettingsView.swift:35-39`, `:100`, `:225` | UserDefaults | none | none |
| Whisper Download Now / Stop / Retry | `TranscriptionSettingsView.swift:325-335` → `WhisperDownloadModel` | model files on disk; `whisperDownloadStoppedByUser` (`WhisperDownloadModel.swift:243`) | a size question on first need (`:493`) | `WhisperAcquirerTests` |
| Appearance, palette, typography, language, toggles | `AppearanceSettingsView.swift:12-44`, `:224`, `:241` | UserDefaults (+ `AppleLanguages`) | none | none |
| News switches; default projects folder | `GeneralSettingsView.swift:62-63`, `:274`, `:366` → `ProjectFolderDefaults.swift:192-200` | UserDefaults (bookmark) | none | none |
| Disconnect a cloud account or Miro | `AccountsSettingsView.swift:266-272` → `CloudGrantStore.disconnect` | Keychain | `.alert` (`:95`) | none |
| MCP Agents: per-study access, anonymise, install | `MCPAgentsSettingsView.swift:81`, `:668`, `:900`, `:1004`; `MCPTokenStore.swift:191` | `projects.json`, UserDefaults, files outside the app, Keychain | none | `AgentAccessWriteTests` |
| AI & Privacy consent | `AIConsentView.swift:344`, `:379` | UserDefaults `consentLog` | it is the consent | none |
| Paste a Miro token | `MiroSheet.swift:226`; `BH:1706` | Keychain | none | none |

### 2.3 The report: acts on the undo stack

Same code in the Mac app and in a browser under `bristlenose serve`. Every row
has Redo (`US:30-36`). Labels are `undo.undo.<action>` / `undo.redo.<action>` in
`common.json`. All of them are cleared by a page reload, a Mac project switch or a
new run (`USync:68-74`), never by time. In the export every producer returns
before recording (§2.6).

| Act | Code (write → registered) | Persisted | Action key | Test |
|---|---|---|---|---|
| Star / unstar, one or bulk | `QC:712` → `QC:718` | `PATCH /starred` (`frontend/src/utils/api.ts:402`) | `star` / `unstar` | `contexts/QuotesUndo.test.ts` |
| Hide quote(s) | `QC:829-845` → `QC:850` | `PATCH /hidden` (`api.ts:398`) | `hide` | `QuotesUndo.test.ts` (during and after the collapse) |
| Unhide / Restore all | `QC:763` → `QC:767` | `PATCH /hidden` | `unhide` | `QuotesUndo.test.ts` |
| Edit quote text, revert to original | `QC:884` → `QC:891` | `PATCH /edits` (`api.ts:407`) | `editQuote` | `QuotesUndo.test.ts:410` |
| Edit words and paragraph breaks together | `QC:954-981` → `QC:995` (one entry) | `PATCH /edits` + `PATCH /quote-breaks` | `editQuote` | `QuotesUndo.test.ts:291-341` |
| Section title, theme title, theme description | `QuoteGroup.tsx:812`, `:820` → `QC:1028` → `QC:891` | `PATCH /edits` (`…:title`, `…:desc`) | `renameSection` / `renameTheme` / `editDescription` | `islands/QuoteSections.test.tsx:126` |
| Add tag (card, bulk, sidebar drag, quick-apply) | `QC:1063` → `QC:1070` | `PATCH /tags` (`api.ts:418`) | `addTag` | `QuotesUndo.test.ts`, `QuotesTagIdentity.test.ts:60-94` |
| Remove tag (× on a card) | `QC:1141` → `QC:1148`; a suggestion's tag comes back as AutoCode (`QC:1160-1179`) | `PATCH /tags` | `removeTag` | `QuotesUndo.test.ts` |
| Delete sentiment badge (card) | `QC:1192` → `QC:1197` | `PATCH /deleted-badges` (`api.ts:422`) | `removeTag` | `QuotesRollback.test.ts` (R10) |
| Rename moderator / observer / participant; confirm name; clear name; change role; "that's me" | `frontend/src/utils/speakerNames.ts:93-133` → `:210`; callers `SessionsTable.tsx:422`, `utils/speakerPicking.ts:269` | `PUT /sessions/{sid}/speakers/{code}`; participants `PUT /people` (+ `people.yaml`) | `renameModerator` / `renameObserver` / `renameParticipant` / `confirmName` / `clearName` / `changeRole` | `utils/speakerNames.test.ts`, `islands/SessionsTable.test.tsx` |
| Swap two speakers' roles | `speakerNames.ts:226` → `:232` (**after** it lands) | `PUT` slot `{swap_with}` | `swapRoles` | `speakerNames.test.ts:461` |
| Split paragraph (Return) | `frontend/src/utils/paragraphEdits.ts:97` → `:99` (after) | `POST /transcripts/{sid}/split`; undo `DELETE …/layout-edits/{id}` | `splitParagraph` | `utils/paragraphEdits.test.ts:121-157` |
| Join paragraphs (Backspace) | `paragraphEdits.ts:111` → `:113` (after) | `POST …/join` | `joinParagraphs` | as above |
| Reassign paragraph to another speaker | `SpeakerPickerTrigger.tsx:67` → `paragraphEdits.ts:129` → `:131` (after) | `POST …/reassign` | `reassignParagraph` | as above |
| Screens: drag, keyboard move, back to automatic | `ScreensLens.tsx:1738`, `:1900`, `:1990` → `arrangementUndo.ts:12` | `PUT /screens/arrangement` (`islands/screens/layout.ts:756`) | `moveQuote` | `ScreensLens.test.tsx:1513`, `:2220`; `arrangementUndo.test.ts:23` |
| Screens: Tidy | `ScreensLens.tsx:1974` → `:1977` | same route | `tidy` | `ScreensLens.test.tsx:1488` |

### 2.4 The report: acts off the undo stack

| Act | Code | Persisted | Confirm | Export |
|---|---|---|---|---|
| Restore tags on a card | `QC:1224` | `PATCH /deleted-badges` | none — off the stack by design (`QC:1207-1212`): the button is the card's own reversal | write no-op (`QC:1218`) |
| **Transcript page: remove tag, delete badge** | `TP:836`, `TP:817` (`patchTags` / `patchDeletedBadges` directly, bypassing the quote store) | SQLite | none | handlers withheld (`TP:1314`, `:1324`) |
| Accept / deny an AutoCode suggestion (card) | `QC:1257`, `QC:1284` → `POST /autocode/proposals/{id}/accept|deny` (`api.ts:745`, `:751`) | SQLite | none | guarded (`QC:1236`, `:1273`) |
| Accept / deny / × during a live AutoCode run | `contexts/AutoCodePlayback.ts:787`, `:800`, `:818` | same routes | none | guarded |
| Review dialog row overrides; Apply (recut) | `components/ThresholdReviewModal.tsx:266`, `:335` → `POST /autocode/{fw}/recut` (`api.ts:784`) | SQLite | the dialog | guarded |
| Codebook group create / rename / subtitle | `hooks/useCodebookAuthoring.ts:161`, `:144` | `POST`/`PATCH /codebook/groups` | refuses a taken name (`CodebookAuthoring.tsx:853`) | read-only |
| Codebook group delete | `useCodebookAuthoring.ts:153` | `DELETE /codebook/groups/{id}` | **`ConfirmDialog`** (`CodebookAuthoring.tsx:726`), skipped when empty (`:493`) | read-only |
| Codebook tag create / rename / move | `useCodebookAuthoring.ts:170`, `:188`, `:211`, `:244` | `POST`/`PATCH /codebook/tags` | none | read-only |
| Codebook tag delete | `useCodebookAuthoring.ts:179` | `DELETE /codebook/tags/{id}` — hard-deletes every `quote_tags` row of the tag (`design-undo-catalog.md`) | **`ConfirmDialog`** (`CodebookAuthoring.tsx:709`), only when used (`:486-490`) | read-only |
| Codebook tag merge | `useCodebookAuthoring.ts:228` | `POST /codebook/merge-tags` | **`ConfirmDialog`** (`CodebookAuthoring.tsx:810`, "This cannot be undone") | read-only |
| Import template + start AutoCode | `CodebookV2.tsx:569`, `:531` | `POST /codebook/import-template`, `POST /autocode/{fw}` (spends tokens) | none, deliberately (`CodebookV2.tsx:562-566`) | hidden |
| Uninstall framework | `CodebookV2.tsx:600` | `DELETE /codebook/remove-framework/{id}` | **`CodebookV2UninstallSheet`** (`CodebookV2.tsx:1013`) | read-only |
| Framework on/off switch | `CodebookV2Sidebar.tsx:345` → `PUT /framework-states` (`api.ts:475`); can start a paid catch-up | SQLite | none | guarded (`:276`) |
| Eye toggle on a tag group | `TagSidebar.tsx:761`, `:656` → `contexts/SidebarStore.ts:672` | `PATCH /hidden-tag-groups` | none — view state (P12) | write no-op (`api.ts:260`) |
| Tag overview open / split | `TagOverviewStore.ts:102` | `PATCH /tag-overview` | none — view state | — |
| Cancel AutoCode, clip or screens export jobs | `layouts/AppLayout.tsx:855`, `:931`, `:1053` | job state | none | — |
| Exports (HTML, CSV, clips, screens), Miro, FigJam | `ExportDialog.tsx:59`; `exportActions.ts:161`, `:202`; `MiroExportPanel.tsx:508-572`; `FigJamExportPanel.tsx:92` | files on disk; a board on Miro's servers | the dialog or panel | hidden |
| Delete Session (browser) _(added 22 Dec 2026)_ | `SessionsTable.tsx:561` → `DeleteSessionDialog.tsx` → `POST …/sessions/{id}/delete` | SQLite; source files to the Trash | **`DeleteSessionDialog`** | hidden (`SessionsTable.tsx:840`) |
| View preferences (appearance, zoom, panels, grouping, locale, subtitles) | `SettingsModal.tsx:250`; `DisplayPrefsStore.ts:175`; `zoom.ts:44`; `i18n/LocaleStore.ts:160` | localStorage | none — view state | — |

Found nowhere in the SPA: prompt or cultivation edits, a session rename on the
Sessions grid, reassigning a quote to a section or theme (`reassignQuotes`,
`api.ts:1039`, has no caller), accept-all / deny-all (`api.ts:755`, `:764`, no
caller outside tests), a re-analyse trigger.

### 2.5 Python server and CLI

The server has **no undo vocabulary**. Routes take deltas and return
`{"status": "ok"}`; no route returns the state before, an inverse, or a revision
token (`design-undo-catalog.md` §"The accidental substrate"). Undo is the
client's: it replays the inverse delta. Two server-side acts cannot be inverted
by the client: the codebook's cascading deletes and merges, and spent LLM tokens.

The CLI has no interactive undo, by nature. Its one destructive act is
`run --clean`: it stashes `bristlenose-output/` before the run
(`bristlenose/cli.py:151`) and asks before discarding a study's work
(`_confirm_clean_discards`, `bristlenose/cli.py:170`; a real zero does not ask,
"the cli people get a bit less handholding", owner 24 Oct 2026; `--yes` skips;
with no terminal it refuses).

### 2.6 The HTML export

Read-only. Nothing in it changes state, so nothing is undoable.

- `UndoSync` is mounted in an export too (`layouts/AppLayout.tsx:1167-1169`) and
  neither it nor `US` checks `isExportMode()`. The stack stays empty because every
  producer returns first (`QC:702`, `:746`, `:809`, `:878`, `:937`, `:1053`,
  `:1124`, `:1190`; `speakerNames.ts:186`, `:224`; `TP:478`; Screens unavailable,
  `islands/screens/availability.ts:109`). With `canUndo` false the browser key
  handler never calls `preventDefault`, so ⌘Z in an export is the browser's own.
- Edit controls are hidden, not disabled (`isExportMode()` store-layer gate).

---

## 3. How ⌘Z is routed today

### 3.1 The Mac app

Edit ▸ Undo and Edit ▸ Redo are our own items (`MC:75-76`, `UndoRedoMenuContent`
at `MC:739`). They are drawn only when the report's web editor is not focused
(`MC:781`). The route is decided **when the key is pressed**, asking AppKit
directly whether a native field is first responder (`TEF:30-38`), not from a
published flag. The label and dimming come from the published state
(`TextEditingWatcher`, `TEF:90-119`), so a stale value costs one dimmed keystroke,
never a wrong act.

**States × keys.** "Sidebar" is `URS.hasPending` / `URS.canRedo`. "Report" is
`canDispatch && canUndo` / `canRedo` from the latest `undo-state` (`BH:1461-1470`);
`canDispatch` means the bridge is live and the page is the report (R70).

| State (first that matches) | Edit ▸ Undo title | ⌘Z does | Edit ▸ Redo title | ⇧⌘Z does |
|---|---|---|---|---|
| A native field has the keyboard (Quotes search, an inline rename, a Settings field) | Undo | the field's own `undoManager` (`TEF:43-47`); never falls through | Redo | the field's redo (`TEF:51-55`) |
| The report's web editor has focus (`isEditing`, `BH:1448-1452`; never the transcript body since 16 Dec, §3.3) | **items absent** | WebKit's text undo, through the responder chain | **absent** | WebKit's text redo |
| Sidebar history not empty | the sidebar's label, e.g. Undo Remove “Pilot 3” (`URS:152`) | `URS.undo()` | the sidebar's redo label, else the report's | sidebar first, else report (`EditRedoRoute`) |
| Report can undo | the report's label, e.g. Undo Star | `URS.dropRedo()`, then `menuAction("undo")` → `bn:menu-action` → `US.undo()` (`MC:789-792`; `USync:37-45`) | the report's redo label | `menuAction("redo")` |
| Nothing | Undo, dimmed | — | Redo, dimmed | — |

**Events × histories.**

| Event | Sidebar history | Report history |
|---|---|---|
| New sidebar act (remove, delete folder, colour) | pushed; sidebar redo cleared (`URS:259-262`) | untouched, but Edit ▸ Redo holds its older redo back (`reportRedoAllowance`, G2 fixed) |
| New report act (a push) | **cleared, undo and redo** (`BH:1467` → `URS:246`) | pushed; redo cleared (`US:127`) |
| ⌘Z into the sidebar | step moves to sidebar redo | untouched |
| ⌘Z into the report | **sidebar redo dropped** (`MC:791`) | entry moves to report redo |
| ⇧⌘Z | sidebar first, else report | — |
| Report undo or redo (not a push) | untouched (`pushes` does not rise) | moves between its stacks |
| A report act whose write failed | untouched (the push already settled it) | entry withdrawn (`dropUndo`, `US:200-211`) |
| Page reload | untouched (`pushes` restarts, `RemovalUndoPrecedenceTests:69`) | ended (module state) |
| Mac project switch / bridge reset | untouched | ended; mirror zeroed (`BH:1852-1856`) |
| New run on the study | untouched | cleared (`USync:68-74`) |
| Second window, report act there | cleared (one app-wide history) | that window's only |
| Undo of a removal, two windows open | rows restored once | — ; **both windows' selections replaced** (G4) |
| Quit | ended | ended |

### 3.2 A plain browser (`bristlenose serve`)

There is one history, the report's. `UndoSync` installs a `keydown` listener only
when not embedded (`USync:47-66`):

- Undo: ⌘Z or Ctrl+Z without Shift. Redo: ⇧⌘Z, Ctrl+Shift+Z, or Ctrl+Y (not ⌘Y).
  Alt held: ignored.
- If `isEditing()` (`frontend/src/utils/editing.ts:13-21`: a focused input,
  textarea, contenteditable, or the tag-suggest box) the key is left to the
  browser's own text undo.
- `preventDefault` only when there is something to undo or redo, so an empty
  stack leaves the browser's behaviour alone.
- Windows and Linux use Ctrl; Meta is accepted too, so Ctrl+Z undoes in a Mac
  browser as well. Pinned by `components/UndoSync.test.tsx`.

The browser's own Edit menu does not know our labels; the only feedback is the
change itself. No e2e spec covers undo (`e2e/tests/`).

### 3.3 The transcript editor (G3, fixed 16 Dec 2026)

The transcript body is one `contentEditable` region (`TP`, the `<section
className="transcript-body">`) that takes a caret so Return splits and Backspace
joins; typing, pasting, cutting and dropping are refused (`beforeinput`, `TP:486-496`).
Its key handler, `onTranscriptKey`, treats mod+Z by surface:

- **In a browser** it takes mod+Z and mod+Shift+Z itself: `preventDefault` and
  `US.undo()` / `redo()`, because `UndoSync` stands down inside editable text
  (§3.2). Unchanged.
- **In the Mac app** it leaves the key alone (`!isEmbedded()` on the mod+Z branch),
  so WebKit hands it to Edit ▸ Undo, which routes sidebar-first and names the act
  (§3.1).

For that to work the Edit items must be in the menu while the caret is in the
transcript. The body carries `data-caret-only` (`CARET_ONLY_ATTR`,
`frontend/src/utils/editing.ts`), and the bridge's editing signal uses
`isEditingForShell()`, which is `isEditing()` less a caret-only region
(`hooks/useKeyboardShortcuts.ts`, `handleFocusChange`). So the app never hears
`editing-started` for the transcript body; a real field inside it (the speaker
picker's name box) still counts. `isEditing()` itself is unchanged, so bare-key
report shortcuts stay off in the transcript as before.

Side effects of the transcript no longer counting as an edit for the shell, both
intended: a run's end may reload the report while the caret is there (nothing typed
there can be lost), and a right-click there gets the report's own menu items and
Reload Report (`ReportContextMenu.apply`, `isEditing`).

Pinned by `islands/TranscriptPage.test.tsx` ("⌘Z in the editable transcript",
browser and app) and `hooks/useKeyboardShortcuts.test.ts` ("the Mac app is told only
of edits that take typing"); each test fails with its half of the fix removed
(mutation-checked 16 Dec). **Not exercised in the built app:** that WebKit passes an
unprevented ⌘Z from a focused contenteditable on to the SwiftUI Edit menu is the
same path every other lens uses, but no one has pressed it in the transcript yet.

### 3.4 The export

No history. See §2.6.

---

## 4. Apple practice

### 4.1 Documented

- **HIG, Undo and redo** (fetched through a browser, 11 Dec 2026): predict the
  result (labels such as Undo Typing, Redo Bold); show the result, scrolling to it
  if needed; let people undo multiple times, without unnecessary limits, back to
  "opening a document or saving their work"; consider reverting a batch of related
  changes at once; on the Mac, Undo and Redo at the top of the Edit menu with ⌘Z
  and ⇧⌘Z; dedicated buttons only when needed, with the system symbols, in a toolbar.
- **HIG, The menu bar**: Edit ▸ Undo "Clarify the target of the undo … Undo Paste
  and Match Style"; Redo "Reverses the effect of the previous Undo operation";
  "disable the action instead of hiding it from the menu".
- **`UndoManager`** ([docs](https://developer.apple.com/documentation/foundation/undomanager)):
  records operations and, on undo, records their reversal so redo works
  automatically; Main-actor isolated; usable as a general state manager, not only
  in UI. `groupsByEvent` defaults to true (one group per run-loop pass).
  `levelsOfUndo` defaults to 0, meaning no limit. `removeAllActions()` clears both
  stacks. `undoMenuItemTitle` returns "Undo" with no action name and nil with
  nothing to undo. `setActionIsDiscardable` marks view-only changes.
- **Scope**: `NSResponder.undoManager` asks the next responder; an `NSWindow`
  creates its own undo manager unless its delegate's
  `windowWillReturnUndoManager(_:)` supplies one, and asks only once; an
  `NSDocument` creates one per document and observes it to track edits.
  SwiftUI's `@Environment(\.undoManager)` is nil where undo is not supported.

Not fetched, so not claimed: what `NSDocument` does to its undo stack on save,
revert or close. "Revert to Saved" clears it in TextEdit by long experience; that
is recalled, not measured.

### 4.2 Measured

| App | What | Who, when |
|---|---|---|
| Finder | Tag colour, colour, ⌘Z takes back only the second, ⌘Z the first; Redo steps forward; the Edit menu names each act | owner, 11 Dec 2026 (`f820f1abe`; `design-finder-tags.md` §Undo) |
| Finder | Its Edit-menu wording for tags, in all 21 of our locales ("Undo Add Tag “Red”") | lifted from Finder's string tables, 11 Dec 2026 (`f820f1abe`) |

**Not measured here, and parked 16 Dec 2026** (owner's by-Christmas sort;
`100days.md` "Captured for triage", 16 Dec block). A Finder, Mail, Notes and Photos
pass was planned for this audit; the computer-use access request went unanswered,
so nothing was run.
What those apps do is well known but unrecorded here, so it is left as questions
to measure, not facts:

1. Finder: is the history one per app or one per window? Does a rename, a move and
   a Move to Bin each appear, and does Put Back count as undo?
2. Mail: after deleting a message and switching mailbox, does ⌘Z still bring it
   back? Is the history per viewer window?
3. Notes: does ⌘Z undo a note's deletion from the list, or only text inside a
   note? One history per note, or per window?
4. Photos: are Favorite, Hide and Delete on one history with edits? Does it
   survive switching albums?
5. All four: do text undo inside a field and the app's own history share one
   stack, or does the field's stack end at blur?

Recipe: a scratch folder (or mailbox, note, album), one act per step, read the
Edit menu title after each, then ⌘Z and ⇧⌘Z, writing the title each time. Record
the macOS version and the date in §4.2.

---

## 5. Gaps and recommendations

### 5.1 Ranked

Ranked by what a researcher loses, then by how often it happens.

**G1. Codebook and AutoCode acts are off the undo stack; the destructive ones have only a confirm.**
- *Failure:* deleting a used code, merging two codes or uninstalling a framework
  asks once, then removes coding labour across the study with no way back
  (`CodebookAuthoring.tsx:709`, `:810`; `CodebookV2.tsx:1013`). Accepting or denying
  an AutoCode suggestion, a recut, a code rename or move, and a framework switch
  cannot be undone either (§2.4). Mac menu twins: `MC:1644-1710`.
- *Rule broken:* P2, P3.
- *Fix:* put the light acts on the stack as deltas (rename, move, create, group
  create/rename, accept, deny). The heavy ones need the server to return what it
  deleted, every `quote_tags` row included, so the client can replay it; then the
  confirm goes. Accept/deny needs a route that returns a proposal to pending.
- *Owner:* yes — Q1 (scope and order).

**G2. A new sidebar act does not end the report's redo.**
- *Failure:* star a quote, ⌘Z, remove a study, ⇧⌘Z: the star comes back, an act
  from before the removal; then ⌘Z undoes the removal ahead of the newer re-star
  (§1 P4). Read from code; not exercised.
- *Rule broken:* P4 (one history, as Finder and `NSUndoManager` behave: a new act
  clears redo).
- *Fix:* when the sidebar records a step, tell every window's report to drop its
  redo (a native → web `menuAction("dropRedo")`, `US` gaining a `clearRedo()` that
  keeps `pushes`). Add the sequence to `SidebarUndoHistoryTests` and
  `UndoStore.test.ts`.
- *Owner:* no.
- **Fixed 11 Dec 2026, natively, not as proposed.** The store keeps
  `reportRedoAllowance`: 0 after a sidebar act, +1 for each ⌘Z routed into the
  report, −1 for each ⇧⌘Z routed there, nil again on the report's next new act.
  Edit ▸ Redo reaches the report only while it is positive or nil
  (`EditRedoRoute`, `SidebarUndoHistoryTests`: the sequence above, and redo of
  report steps undone after the sidebar act). Chosen because it needs no new
  bridge message and no SPA change. **What it leaves:** the report's redo list
  itself is not cleared, so a redo that bypasses the Edit menu could still replay
  a pre-sidebar step; and the allowance is app-wide while each window's report has
  its own list. The first went with G3 (16 Dec): on the Mac nothing but the menu
  reaches the report's redo now. The second, **per-window redo, is parked
  16 Dec 2026** (owner's by-Christmas sort; `100days.md` "Captured for triage",
  16 Dec block). The bridge `clearRedo()` above remains the fix at the source if
  it bites.

**G3. ⌘Z in the Mac transcript editor bypasses the Edit menu.**
- *Failure:* in paragraph editing, Edit ▸ Undo is gone from the menu and ⌘Z
  undoes the report's newest entry even when a sidebar step is newer; the sidebar's
  redo is not dropped; nothing names the act (§3.3). Read from code; not exercised.
- *Rule broken:* P4, P8, P13.
- *Fix:* when embedded, `TP`'s handler should not act on mod+Z, and the
  transcript region should not count as `isEditing` for the bridge (its text is
  not typed into: `beforeinput` is refused outside islands, `TP:490-494`), so the
  menu items stay and route normally. Pin with a vitest for the embedded case and
  a Mac walk.
- *Owner:* no.
- **Fixed 16 Dec 2026, as proposed** (§3.3): in the app the handler leaves mod+Z
  to the menu, and the body is `data-caret-only`, so the bridge never reports it
  as an edit and the Edit items stay. Vitest-pinned for both surfaces; the Mac
  walk is still owed (QA in §3.3).

**G4. Undoing a removal changes the selection in every window.**
- *Failure:* two windows on two studies; remove a study in A, ⌘Z: window B also
  jumps to the restored study (`BristlenoseApp.swift:395-401` posts once with no
  window; every `CV:1343-1347` applies it). Read from code; not exercised.
- *Rule broken:* P9, P10 (show the result where the act was).
- *Fix:* carry the acting window's identity (the key window at press time) in the
  notification and apply it only there; other windows subtract nothing and keep
  their selection. `sidebarRowsRemovedAgain` (`CV:1337-1341`) is right as it is:
  every window must let go of removed rows.
- *Owner:* no.
- **Parked 16 Dec 2026** by the owner's by-Christmas sort (not in the Christmas
  DMG; `100days.md` "Captured for triage", 16 Dec block, with per-window redo and
  the §4.2 measurements).

**G5. Most sidebar acts are still off the sidebar's history.**
- *Failure:* rename, Move to, drag reorder, Choose Icon, New Folder and New
  Project cannot be undone; Finder undoes renames and moves (§2.1;
  `design-undo-debt.md` §Register, which still lists them).
- *Rule broken:* P3.
- *Fix:* now mechanical — a `Step` case each in `URS:82-86`. Reorder is a snapshot
  of the order of every affected scope, and a multi-row drag is one step
  (`design-undo-debt.md` §Register, Reorder row). Rename has a second target, the
  serve's stored name (`CV:1009`). New Project's undo is Remove from Sidebar, never
  deleting the folder.
- *Owner:* only for Agent Access — Q3.

**G6. Tag removal and badge delete on the transcript page are not undoable; the same acts on a card are.**
- *Failure:* `TP:817`, `TP:836` write directly, skipping the quote store.
- *Rule broken:* P3; the regrouped-same-page rule (an act keeps its interactions wherever it is offered).
- *Fix:* route both through `QC`'s `removeTag` / `deleteBadge` so they record.
  The transcript already re-reads on `bn:transcript-written`.
- *Owner:* no.

**G7. A removal of two or more studies is labelled "Undo" / "Redo".**
- *Failure:* `URS:167` falls back to the bare key; the HIG asks for the target.
  (Before `f820f1abe` the item showed the *report's* label while undoing the
  removal; that is fixed.)
- *Rule broken:* P8.
- *Fix:* `undoRemoveStudies` / `redoRemoveStudies` with a count, plural forms in
  20 locales (the Swift side's plural handling, `docs/design-i18n.md`).
- *Owner:* the noun — see Q4.

**G8. No test drives a real ⌘Z through the app.**
- *Failure:* `RemovalUndoPrecedenceTests` and `SidebarUndoHistoryTests` pin
  `EditUndoRoute.resolve` and the store; `UndoStateBridgeTests` pins the mirror.
  Nothing presses ⌘Z with the web editor focused, in the transcript, or with two
  windows, which is where G2–G4 live. No e2e spec mentions undo.
- *Fix:* a guest-walk scenario (`docs/design-guest-walk.md`) for each row of the
  §3.1 states table, and a Playwright spec for §3.2.
- *Owner:* no.

**G9. Adding a tag un-hides its eye-hidden group; undo does not hide it again.**
- *Failure:* `QuoteGroup.tsx:625-626`, `quoteCardHost.tsx:212`.
- *Rule broken:* P12 (view state stays off the stack) meets P3 (undo puts back
  what the act changed). Small.
- *Fix:* the add's undo entry restores the eye it changed, or the add stops
  un-hiding. 
- *Owner:* yes — Q5.

**G10. The Edit menu hides Undo and Redo while the report's web editor is focused.**
- *Failure:* the menu loses its first two items mid-edit; VoiceOver users lose
  them too (P13).
- *Fix to spike:* keep the items enabled; when `isEditing`, have them send
  `undo:` / `redo:` down the responder chain
  (`NSApp.sendAction(Selector(("undo:")), to: nil, from: nil)`), which reaches the
  WKWebView's text undo. Title "Undo Typing" would then need WebKit's own action
  name, which the bridge does not have. Needs a spike to confirm the WKWebView
  answers `undo:` and that dimming follows its `canUndo`.
- *Owner:* no, unless the spike fails and the deviation stays.

**G11. Settings ▸ LLM Provider's Clear deletes a Keychain key with no confirm and no undo.**
- *Failure:* `LLMSettingsView.swift:615`; a researcher who did not keep the key
  must make a new one at the provider.
- *Rule broken:* P2 (a real loss, neither guard).
- *Fix:* either keep the cleared key in memory for one Undo while the Settings
  window is open, or confirm. Disconnect in Accounts already confirms
  (`AccountsSettingsView.swift:95`).
- *Owner:* yes — Q2.

**G12. Split, join, reassign and swap register after their write lands.**
- *Failure:* ⌘Z pressed while the write is in flight undoes the act before it
  (P7). Short window, local server.
- *Fix:* push at act time with a pending id that the write resolves; the undo
  awaits it, as speaker renames do.
- *Owner:* no.

### 5.2 Not gaps (recorded so nobody reopens them)

- **Re-analyse is not an undo problem.** A snapshot before the act is the
  instrument ("restore previous analysis"), not a history
  (`design-undo-catalog.md` §"The re-analyse exception"). The Mac's sheet and the
  CLI's prompt are the right guard until that exists.
- **Undo does not survive quit or reload** (P11; decided 4 Oct 2026).
- **Settings are not undoable** apart from real losses (§2.2): no Mac app's
  Settings window is.
- **Spent tokens and a board created on Miro cannot be undone.**
- **Delete Session confirms, and that is right under P2** _(22 Dec 2026)_. It is a
  real loss: the session's transcript, quotes and curation leave the database, and
  Put Back from Finder returns only the recording, as a new session that costs a run
  (`design-delete-session.md` §"The operation" and §"Owner rulings"). The journal is
  crash recovery for the file moves, not an undo. One confirmation was the owner's
  ruling (`design-delete-session.md` ruling 5). Shipped in `87c404761` "delete
  session: one session leaves the study, its files go to the trash", with
  `feab58b9a` and `82f1130a8` for files that can't all go back.

### 5.3 Owner questions

1. Which codebook and AutoCode acts go on the stack first: the light ones (rename,
   move, accept, deny) now, and the heavy ones (delete a used code, merge,
   uninstall) once the server returns what it deleted, so their confirms can go?
2. Should Clear on an API key be undoable while Settings is open, ask first, or
   stay as it is?
3. Should Turn On/Off Agent Access be undoable like a colour, or stay a switch
   whose undo is its own opposite verb?
4. Is the clash between the report's "Undo Add Tag" (a code on a quote) and
   Finder's "Undo Add Tag “Red”" (a colour on a study) acceptable in one Edit
   menu, and what noun names two or more removed studies ("Undo Remove 3 Studies"?
   "Projects"?)?
5. When adding a tag un-hides its group, should undoing the add hide the group
   again?
6. Should every undo in the report scroll to and highlight what it changed, as
   Screens does and the HIG asks?
7. Should the general rule be P6's — undo restores the exact earlier state only if
   the target still holds what we wrote, otherwise applies the inverse change?
8. Is clearing the sidebar's history on a report act still the price you want
   (P4), now that the sidebar holds many steps? The alternative is one merged,
   time-ordered history across both, which is a coordinator, not a settle rule.
