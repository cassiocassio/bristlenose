# Design: About window

## Changelog

- **2026-12-05** — Custom About window replaces AppKit's standard panel (direction D, owner-approved, 3:2). The standard panel's credits area had been showing the Build Info dump (branch, commit, sandbox, hardened runtime, sidecar) to every App Store user. Mockup and the directions set aside: [`docs/mockups/about-window-directions.html`](mockups/about-window-directions.html). Implementation: [AboutWindow.swift](../desktop/Bristlenose/Bristlenose/AboutWindow.swift).
- **2026-04-29** — Build Info diagnostic landed: a monospaced credits block in the standard panel and a sibling **Build Info…** menu item with a copyable sheet. The sheet and its menu item were later removed; the credits block went on 5 Dec 2026 (above).

## Principle: only what you can't get elsewhere

The About window holds facts no other place in the app gives you, and nothing a menu already does. Help, Release Notes, Acknowledgements and Send Feedback live in the Help menu, where Mac users look for them, so they are not repeated here as buttons or links. Big buttons in an About window (Claude for Mac, ChatGPT) are a web-app habit, not a Mac one. Owner direction, 5 Dec 2026.

## Current implementation

An `NSPanel` made by `AboutWindowPresenter` (titled, closable, full-size content, title hidden), as the standard About panel is: close is its only live title-bar button, and it stays out of the Window menu. Fixed at **360 × 240 points (3:2)**, chosen from five proportions drawn in the mockup. The system primitive is `orderFrontStandardAboutPanel`; we depart because its layout is fixed and can do none of the following.

- **Icon:** `NSApp.applicationIconImage` on a 100-point canvas, so it is the real icon as macOS renders it, glass and all.
- **Name:** "Bristlenose", never translated.
- **Version line:** `Version 0.49.0`. Each **click** moves it on, round and round, as About This Mac's version line and the login window's clock do: `Build 7349 · App Store`, then `22f586f · 29 Nov 2026` (commit, with `-dirty` when the tree was, and the build date), then back to the version. VoiceOver reads all three at once, so nothing is hidden from it. The decision lives in `AboutVersionLine.next`, tested in `AboutWindowTests`.
- **Channel:** "App Store" for the store and TestFlight (one channel to the app; the build number tells them apart), "Direct download" for the `.dmg`, the Xcode configuration for a debug build. "App Store" is Apple's name and stays as it is in every language.
- **Footer:** `© 2026 Martin Storey · AGPL-3.0`. The copyright is `NSHumanReadableCopyright` (shortened on 5 Dec 2026: "All rights reserved" has had no legal effect since 2000 and contradicts the AGPL). "AGPL-3.0" is grey until the pointer is over it, then link blue; it opens the repository on GitHub, where the licence and the code are. There is no separate "Source code" link (owner: people who care will follow it).
- **Easter egg:** Option-click the icon and it crossfades (0.35 s; instant with Reduce Motion) to the photographic bristlenose from the icon research (`AboutEgg` image set; L7 in the Figma exploration, the one that failed as an icon because it smudges below 64 pt). Any click brings the icon back. The photo sits on the icon's tile (412 of 512 px in the macOS render), so the window never changes.
- **Not shown:** sidecar mode, sandbox and Hardened Runtime. A shipped build always reads `bundled`, on and on, so they tell a user or support nothing. They stay in the launch log line (`BuildInfo.oneLine`, Console) and the debug footer.

### Strings

`desktop.about.version`, `desktop.about.build` and `desktop.about.directDownload`, in all 21 full locales. Version and Build follow Apple's own wording, read from the system loctables through `scripts/apple-locale-map.json`: AppKit `InfoPanel` ("Version %@") and `loginwindow` (`SYSTEM_BUILD_INFO`, "Build %@").

### Owed outside this repo

- **App Review notes**, for the first submission that carries this window: *"And for a smile: in About Bristlenose, Option-click the fish to meet a real one."* There to make the reviewer smile, not as a defence: App Review's rule against hidden or undocumented features is about real functionality a reviewer would miss (a press-and-hold that opens a menu, say), and an Easter egg that swaps a picture isn't that (owner, 5 Dec 2026). The clickable version line is About This Mac's own idiom and needs no note. The notes stood at 3,960 of App Store Connect's 4,000 characters on 1 Dec, so the line needs a trim elsewhere.
- **Website docs:** optional; the same line could sit on the About or help page if it earns a place.

### Next

- **A living egg:** a 4–6 s seamless loop of the fish breathing, rasping and fluttering, in place of the still, played only without Reduce Motion. Brief with ChatGPT since 5 Dec 2026 (private notes, `icon-research/egg-video/`).

## History: what was considered

The 5 Dec 2026 mockup drew three other directions before D: Apple's standard panel with honest credits (A, kept as the fallback), a Ghostty-style custom window with a tagline, rows and two buttons (B), and a Claude-style window with stacked full-width buttons (C). B and C were set aside because their buttons duplicate the Help menu. An earlier vision, a Nova-style status window with licence and update rows, doesn't fit an App Store app: the store owns updates and payment, as Panic's own store build of Transmit shows.
