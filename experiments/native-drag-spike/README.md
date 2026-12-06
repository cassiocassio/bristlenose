# Native drag spike: page blocks onto the Mac sidebar

**Question.** In the Mac app, the Notebook is a web page in a `WKWebView` and the sidebar is native. Can a researcher drag quote blocks out of the page and drop them on a sidebar row (a lens, or another project)? And can the drag look like the Finder's?

**Short answer.** Yes. An ordinary HTML5 drag in the page leaves the web view and lands on SwiftUI rows. Rows highlight as the drag passes over them, and the picture the page draws with `setDragImage` (a stack of first lines with a count badge) follows the pointer all the way. The page can't choose which type Swift receives, though, and two obvious routes fail. `dropDestination(for: URL.self)` never accepts a page drag. The page's custom MIME type comes out as a WebKit-private blob. What works is `text/plain` into `String.self`, plus a small `Transferable` that reads WebKit's legacy URL pasteboard type. The native-drag questions (an AppKit drag session with formations) were not tested; see the end.

Tested 6 Dec 2026 on **macOS 27.0 (26A428)**, **Xcode 27.2 (27B52)**, signed to run locally with no team and no App Sandbox. Every drag was a real mouse drag (computer use, synthetic HID events) in the running app. `logs-run.txt` is the raw log of all the runs.

## Run it

Open `NativeDragSpike.xcodeproj` in Xcode and press Run. Or from the terminal:

```bash
xcodebuild -project NativeDragSpike.xcodeproj -scheme NativeDragSpike -derivedDataPath /tmp/nds build && /tmp/nds/Build/Products/Debug/NativeDragSpike.app/Contents/MacOS/NativeDragSpike
```

The window has a SwiftUI sidebar, a `WKWebView` showing `page.html`, and a log under the page. The log also goes to stdout and `~/Library/Logs/NativeDragSpike.log`. Each sidebar row says what it accepts. Checkboxes on the page choose which `dataTransfer` types `dragstart` sets. ⌘-click selects several blocks.

One testing trap: a synthetic drag that starts within about a second of a click doesn't start at all. That's an artefact of synthetic events, not a finding. Real hands didn't hit it.

## Question 0: dragging from the page onto native sidebar rows

| Question | Answer | What happened |
|---|---|---|
| Does a plain HTML5 drag (`draggable` + `dataTransfer.setData`) leave the web view and drop on a SwiftUI row? | **Yes** | Dropped on `String.self`, custom `Transferable` and `onDrop(of: [.item])` rows. One block or three, it's one pasteboard item either way. |
| Does `text/plain` reach Swift? | **Yes** | It arrives as `public.utf8-plain-text`. `dropDestination(for: String.self)` gets one string; several blocks are joined with newlines. |
| Does `text/uri-list` reach `dropDestination(for: URL.self)`? | **No** | WebKit writes it under the legacy **`Apple URL pasteboard type`** (NSURLPboardType, `dyn.ah62d4rv4gu8yc6durvwwaznwmuuha2pxsvw0e55bsmwca7d3sbwu`), not `public.url`. So `URL.self` never matches: not with `bristlenose://`, not with `https://`, not with `text/uri-list` as the only type. The row doesn't even highlight. The custom scheme arrives intact; WebKit doesn't strip it. |
| Can Swift read `text/uri-list` some other way? | **Yes** | A `Transferable` with a `DataRepresentation` for `UTType(tag: "Apple URL pasteboard type", tagClass: "com.apple.nspboard-type", conformingTo: .data)` gets `bristlenose://quote/q101` (`LegacyURLRef`, "Signals" row). `conformingTo: .data` is required: with `nil` the system mints a different dyn id and the row never lights. AppKit can read the same type straight off `NSPasteboard`. |
| Does a custom MIME type (`application/x-bristlenose-quote`) reach a custom `Transferable`? | **No, don't use it** | WebKit doesn't write the MIME type as its own pasteboard type. It packs every custom type into one private blob, `com.apple.WebKit.custom-pasteboard-data`, alongside the page's origin. A `Transferable` for that type highlights the row and then decodes **0 values**. A `Transferable` for the MIME type's own dyn UTI never matches. `NSPasteboard` can read the blob's bytes and the JSON is visible in them, but the format is WebKit's own and undocumented. |
| Do rows highlight with `isTargeted` while hovering? | **Yes** | Only rows whose type is on the pasteboard light up. The `URL.self` rows stay dark. Highlighting comes from the `isTargeted` binding on each row ([screenshot 1](screenshots/01-three-blocks-over-string-row.jpg)). |
| Does the `setDragImage` picture follow across the window? | **Yes** | The page's stack of first lines, red count badge included, stays under the pointer over the sidebar ([1](screenshots/01-three-blocks-over-string-row.jpg), [2](screenshots/02-one-block-over-diagnostics-row.jpg)). It's a still picture WebKit takes at `dragstart`; it can't animate. An offscreen element (`position: fixed; left: -2000px`) works as the source. |
| Does the page learn how the drop ended? | **Yes** | `dragend` reports `dropEffect = copy` when a native row accepted, `none` when no row accepted, and `move` for a drop inside the page. |
| Spring-loading (hover to open a row) | **Partly** | SwiftUI's `.springLoadingBehavior(.enabled)` on a row's `Button` fires after about 1 s of hovering, **but only on a row with no drop destination** (Project C). On rows that also had `.dropDestination` (Projects A and B), 2.5 s of hovering fired nothing. A hand-rolled timer works: start 0.7 s when `isTargeted` turns on, select the row if it's still targeted (Project D, [screenshot 3](screenshots/03-hand-rolled-spring-load.jpg)). |
| Do drops inside the page still work? | **Yes** | The in-page drop zone reads all three types, the custom MIME JSON included ([screenshot 4](screenshots/04-in-page-drop-control.jpg)). |

Odds and ends from the log:

- `onDrop(of: [.item])` gave one `NSItemProvider` listing only the first type (the legacy URL), although the pasteboard held four. If you need to see everything, read `NSPasteboard(name: .drag)`; the providers don't show it all.
- With three blocks, `text/uri-list` came back as one string, but the dump stripped carriage returns, so the separator wasn't checked. Use one URL that carries every id (below) and the separator doesn't matter.
- The `WKWebView` registers 17 dragged types of its own (listed in the log). Nothing here needed any change to the web view.

## Question 1: what WebKit draws for an HTML5 drag

- **`setDragImage` works in `WKWebView`.** A drag of one block or of three shows the page's own picture: the stack of lines and the badge.
- **The picture is still.** WebKit snapshots it once at `dragstart`, so the lab's lines flying in from their places can't happen in the drag picture. The page could fake part of it: animate copies of the blocks on the page toward the pointer while the still picture travels. That's untested.
- WebKit's default picture (no `setDragImage`) wasn't looked at.

## Questions 2 and 3: a native AppKit drag session started from the page

**Not tested.** The Notebook session moved these behind question 0, and the owner doubted that a Mac-only drag was worth having while the Notebook also has to work in the browser. The questions still open: getting a usable `NSEvent`, cancelling WebKit's own drag, routing drops back into the page, and formations, badge and snap-back.

## Recommendation for the Notebook

1. **Keep the drag in the page, as an HTML5 drag.** It's the only kind that can leave the web view, and it works the same in the Mac app and the browser. A drag drawn with pointer events (the lab's animated version) can't reach the native sidebar, because it never leaves the page.
2. **Draw the lab's stack as the `setDragImage` picture**: first lines, at most ten, fading, with a count badge. It follows the pointer onto the sidebar. Accept that it's a still picture; any fly-in has to happen in the page.
3. **Set three types in every `dragstart`:**
   - `text/uri-list`: **one** URL carrying everything, for example `bristlenose://quotes?project=<id>&ids=q101,q102`. The Mac sidebar reads it.
   - `text/plain`: the quote text, for anywhere that takes text. The pasteboard holds `public.utf8-plain-text`, so a drop into Mail or Notes should get the quotes, though that wasn't tried.
   - the custom MIME type: for drops inside the page only.
4. **On the Mac, read the legacy URL type, not `URL.self`.** The sidebar is moving to an AppKit `NSOutlineView` (`desktop/Bristlenose/Bristlenose/ProjectSidebarOutline.swift`, opt-in behind `BristlenoseAppKitSidebar`; the SwiftUI `List` is still the default). The outline would register `NSPasteboard.PasteboardType("Apple URL pasteboard type")`, read the string, accept it only if it parses as `bristlenose://` with ids from the open study, and refuse everything else. In the SwiftUI sidebar, the equivalent is `LegacyURLRef` here, joined to `SidebarDrop` as one more case, never stacked as a second `.dropDestination` (`SidebarDrop.swift` explains why). Don't accept the drag through `String.self`. Any text dragged from anywhere would light those rows.
5. **Spring-loading:** in the outline, AppKit's `NSSpringLoadingDestination` (untested here); in SwiftUI, the hand-rolled timer. Don't rely on `.springLoadingBehavior` on a row that also accepts drops.
6. In the browser build, the page's own sidebar takes the same drag as an in-page drop, reading the custom MIME type. One `dragstart` serves both channels.

## Files

- `NativeDragSpike.xcodeproj`: one app target, Swift 5, macOS 15 deployment target, ad-hoc signed.
- `NativeDragSpike/NativeDragSpikeApp.swift`: the window, the sidebar rows (one test each), the log, and the pasteboard dump.
- `NativeDragSpike/PageView.swift`: the `WKWebView` wrapper and the message handler that brings page events into the log.
- `NativeDragSpike/page.html`: the blocks, the type checkboxes, the `setDragImage` stack, and an in-page drop zone.
- `screenshots/`: drags caught in flight.
- `logs-run.txt`: the raw log of the runs.
