import AppKit
import SwiftUI
import WebKit

// MARK: - Menu bar

/// Native menu bar — every command reachable, keyboard shortcuts discoverable.
///
/// Uses the `View`-inside-`Commands` pattern: `@ObservedObject` is unreliable
/// directly in `Commands.body`, so each menu section is a small `View` struct
/// that owns `@ObservedObject var bridgeHandler`. Views inside `CommandMenu` /
/// `CommandGroup` follow normal SwiftUI view lifecycle and observe correctly.
///
/// The stores are plain `let`s on this struct, never `@ObservedObject`. The
/// wrapper does not reliably re-render a `Commands` body, but it does
/// subscribe to the whole object, and every publish then rewrites the entire
/// menu bar. An open Window menu loses the items AppKit appends at open time
/// (the tiling group, Move to <display>, the tab items) until it is next
/// opened. With the 1.5 s agent pulse publishing on every tick that was a
/// visible collapse under a second after opening (20 Sep 2026).
///
/// All actions dispatch through `bridgeHandler.menuAction(_:payload:)` which
/// calls `callAsyncJavaScript` with structured arguments (security rule 3).
///
/// Menu order: Bristlenose · File · Edit · View · Project · Codes · Quotes · Video · Window · Help
///
/// Menu item labels are translated via `I18n` (reads from shared JSON locale files).
/// `CommandMenu` titles stay in English — SwiftUI resolves `LocalizedStringKey`
/// from `.lproj` bundles, not runtime JSON. Matches ATLAS.ti/MAXQDA precedent.
struct MenuCommands: Commands {
    let serveManager: ServeManager
    let projectIndex: ProjectIndex
    let removalStore: UndoableRemovalStore
    let i18n: I18n
    /// Used only by the Diagnostics menu's DEBUG harness section (Ollama
    /// setup-pill state forcing).
    let ollamaDownload: OllamaDownloadModel
    /// Read by File ▸ Import so a running batch can dim the other
    /// platforms. One store globally (§9), so switching platform
    /// mid-transfer would otherwise abandon it — see
    /// `CloudImportCoordinator.openLive`.
    let cloudImport: CloudImportCoordinator
    /// Gates the Diagnostics menu's presence. `@AppStorage` is a
    /// DynamicProperty, so flipping the toggle in Appearance settings should
    /// re-evaluate menu presence live; if a macOS release regresses that, the
    /// documented fallback is applies-on-next-launch (Safari-acceptable).
    @AppStorage(DiagnosticsPreference.key)
    private var showDiagnosticsMenu: Bool = DiagnosticsPreference.defaultValue
    /// The Notebook lens, in progress (BristlenoseFlags.notebookLens): its Format menu.
    @AppStorage(BristlenoseFlags.notebookLensKey)
    private var notebookLens: Bool = BristlenoseFlags.notebookLensDefault

    /// The key window's bridge. Read once here and handed down as a plain
    /// `@ObservedObject` to each section, so the sections keep observing
    /// correctly (the `View`-inside-`Commands` pattern the doc comment above
    /// describes) while the *choice of object* follows the front window.
    @FocusedValue(\.bridge) private var focusedBridge

    /// The bridge the menus read. With a popout player in front there is no
    /// focused scene, so it is the report that owns the player
    /// (`PopoutOwners`). Otherwise the never-attached stand-in when no project
    /// window is frontmost — see `BridgeHandler.unattached`, whose default
    /// state dims exactly the items that need a window.
    private var bridgeHandler: BridgeHandler {
        focusedBridge ?? PopoutOwners.owner(of: NSApp.keyWindow) ?? .unattached
    }

    var body: some Commands {
        CommandGroup(replacing: .appInfo) {
            AppMenuContent(serveManager: serveManager, i18n: i18n)
        }

        CommandGroup(replacing: .newItem) {
            FileMenuContent(bridgeHandler: bridgeHandler, projectIndex: projectIndex,
                            i18n: i18n, cloudImport: cloudImport, serveManager: serveManager)
        }

        CommandGroup(replacing: .undoRedo) {
            UndoRedoMenuContent(bridgeHandler: bridgeHandler, removalStore: removalStore,
                                textEditing: TextEditingWatcher.shared, i18n: i18n)
        }

        CommandGroup(after: .textEditing) {
            FindMenuContent(bridgeHandler: bridgeHandler, i18n: i18n)
        }

        CommandGroup(replacing: .toolbar) {
            ViewMenuContent(bridgeHandler: bridgeHandler, i18n: i18n)
        }

        // Format (docs/design-notebook.md §13): the notebook editor's commands,
        // in the system's Format menu, between Edit and View. The whole group is
        // gated, so with the lens off there is no empty Format menu.
        if notebookLens {
            CommandGroup(after: .textFormatting) {
                FormatMenuContent(bridgeHandler: bridgeHandler, i18n: i18n,
                                  textEditing: TextEditingWatcher.shared)
            }
            // Edit ▸ Copy as Markdown (owner, 8 Dec 2026;
            // docs/mockups/notebook-copy-as-markdown.html). After Select All:
            // the system's own pasteboard group is never replaced, so it cannot
            // sit between Copy and Paste.
            CommandGroup(after: .pasteboard) {
                CopyAsMarkdownMenuContent(bridgeHandler: bridgeHandler, i18n: i18n,
                                          textEditing: TextEditingWatcher.shared)
            }
        }

        // CommandMenu titles stay in English (see doc comment above).
        // Grouped into a child Commands struct to stay under CommandsBuilder's
        // 10-element limit.
        CustomMenus(
            bridgeHandler: bridgeHandler,
            projectIndex: projectIndex,
            i18n: i18n
        )

        // (`Window ▸ Bristlenose` lived here until 16 Aug 2026. It is
        // `File ▸ New Window` now — see FileMenuContent for why the Window menu
        // was the wrong home.)

        CommandGroup(replacing: .help) {
            HelpMenuContent(bridgeHandler: bridgeHandler, i18n: i18n)
        }

        // Diagnostics menu — gated by the `showDiagnosticsMenu` preference
        // (Appearance settings; off by default, on in local DEBUG builds), so
        // a keen tester on ANY channel can opt into the poke-around tools.
        // Contents compound by build inside the one menu: Section 1 (user
        // diagnostics) ships everywhere; Section 2 (devtools — the SQLAdmin
        // browser) only where `exposesDebugTools` (local DEBUG + Developer-ID
        // .dmg beta, never App Store/TestFlight); Section 3 (fake-state
        // harness) is `#if DEBUG` only. See docs/design-diagnostics-menu.md.
        if showDiagnosticsMenu {
            CommandMenu("Diagnostics") {
                DiagnosticsMenuContent(
                    ollamaDownload: ollamaDownload,
                    serveManager: serveManager,
                    bridgeHandler: bridgeHandler
                )
            }
        }
    }
}

/// The single Diagnostics menu — three sections, gates compounding inside it
/// (the pref gates the menu; the channel + build-config gates pick sections).
/// Labels are commands only, no ellipsis on open-window items (HIG — opening a
/// window that IS the thing takes no further input). English-only for now,
/// matching the menu's tester-facing register.
private struct DiagnosticsMenuContent: View {
    @ObservedObject var ollamaDownload: OllamaDownloadModel
    @ObservedObject var serveManager: ServeManager
    /// Used by the DEBUG harness section's "Grid Specimen" (navigates the SPA).
    @ObservedObject var bridgeHandler: BridgeHandler
    @Environment(\.openWindow) private var openWindow
    /// The Notebook lens, in progress (BristlenoseFlags.notebookLens).
    @AppStorage(BristlenoseFlags.notebookLensKey)
    private var notebookLens: Bool = BristlenoseFlags.notebookLensDefault

    var body: some View {
        // Section 1 — user diagnostics, every channel. Reveal-existing-data
        // actions for the served project + the Shoal animation at defaults.
        // (Web Inspector is a side-effect of the preference toggle, not a menu
        // item — there's no public API to open a hosted WKWebView's inspector.)

        // Check Health — opens the native Health window (`DoctorReportView`),
        // which runs the doctor-style local system checks via `GET /api/doctor`
        // and renders them as a native list. No ellipsis: opening a window that
        // IS the thing takes no further input (HIG). Replaced the dead
        // `menuAction("checkSystemHealth")` bridge dispatch (28 Jul 2026).
        Button("Check Health") {
            openWindow(id: "health")
        }

        Divider()

        Button("Reveal .bristlenose/ in Finder") {
            DiagnosticsActions.revealInternalDir(serveManager: serveManager)
        }
        Button("Open Log in Console") {
            DiagnosticsActions.openLog(serveManager: serveManager)
        }
        Button("Copy Build Provenance") {
            DiagnosticsActions.copyBuildProvenance(serveManager: serveManager)
        }
        Button("Shoal Screensaver") { openWindow(id: "shoal-view") }

        // The Notebook lens, on on this branch for its beta (.dmg or TestFlight;
        // owner, 4 Dec 2026), rough: here, in the section every channel shows, so a
        // tester can switch it off. The branch never goes to the store.
        Divider()
        Toggle("Notebook Lens (In Progress)", isOn: $notebookLens)

        // No "Screens Lens" item: the Screens lens is a rail row and ⌘7 whenever Read
        // shared screens is on, usable when the front project has shared screens,
        // so a second way to reach it from here would be a fork of the one lens list
        // (docs/design-screens.md).

        if DistributionChannel.current.exposesDebugTools {
            Divider()
            // Section 2 — developer tools (.dmg beta + local DEBUG only).
            // No ellipsis — opens the panel directly in the browser.
            Button("Open Admin Panel") {
                AdminPanelAction.open(serveManager: serveManager)
            }
            .disabled(serveManager.runningPort == nil)

            // The cloud-import window, driven by fixtures instead of Google.
            //
            // This is not a convenience. Every failure state the design turns
            // on — a capped paginator, a declined scope, a personal account
            // with a full calendar and no recordings, a half-failed batch — is
            // unreachable from a healthy live account, and most are unreachable
            // without a paid Workspace tenant, a recorded meeting and a
            // verified OAuth client, none of which exist yet. Without this
            // menu the states could be written but never *seen*, which is how
            // an empty-state's copy stays wrong for two releases.
            Menu("Cloud Import") {
                ForEach(CloudPlatform.allCases) { platform in
                    Menu(platform.displayName) {
                        ForEach(CloudImportScenario.allCases) { scenario in
                            Button(scenario.menuTitle) {
                                NotificationCenter.default.post(
                                    name: .openCloudImportFixture,
                                    object: FixtureRequest(platform: platform,
                                                           scenario: scenario)
                                )
                            }
                        }
                    }
                }

                Divider()

                // A stored Zoom sign-in, without a Zoom account.
                //
                // The fixtures above drive the import *window*; they cannot
                // reach Settings ▸ Accounts or the restore path, because both
                // read the Keychain and a fixture session deliberately holds no
                // credentials. For Teams and Meet that gap is closed by having
                // a real tenant. Zoom has no account at all — so without this,
                // the row states, Disconnect, and "does a sign-in survive a
                // relaunch" are writable but never *seeable*, which is the
                // argument this whole menu already makes one level up.
                //
                // The token is deliberately junk: listing with it fails, which
                // is itself the refusal path worth watching. The address uses
                // `.invalid` (RFC 2606) so it can never collide with a real
                // account, and Forget is offered beside it so the item can
                // always be undone from here.
                Button("Store a Test Zoom Sign-In") {
                    CloudGrantStore.saveZoom(
                        ZoomGrant(
                            tokens: ZoomTokens(accessToken: "fixture-access",
                                               refreshToken: "fixture-refresh",
                                               expiresAt: Date().addingTimeInterval(3600),
                                               scopes: ZoomScopes.requested),
                            identity: "zoom-test@example.invalid"),
                        previousKey: CloudAccountKey.unidentified)
                }
                Button("Forget the Test Zoom Sign-In") {
                    if let key = CloudGrantStore.firstAccountKey(for: .zoom) {
                        CloudGrantStore.disconnect(.zoom, accountKey: key)
                    }
                }
            }

            // Settings ▸ LLM Provider ▸ Azure, forced into a failure.
            //
            // The Settings window never scrolls and nothing limits it to the
            // screen, so an Azure failure's height is a budget against the
            // smallest Mac we support (M1 Air, 1440×900). These open the real
            // pane with fake state, so the window can be seen refitting. See
            // `AzureSettingsFixture` for what is proposed wording. Never reaches
            // an App Store build (same gate as above).
            Menu("Azure Settings") {
                ForEach(AzureSettingsFixture.allCases) { fixture in
                    Button(fixture.menuTitle) {
                        AzureSettingsFixture.present(fixture)
                    }
                }
            }
        }

        #if DEBUG
        Divider()
        // Section 3 — full-fat harness, dev machines only.
        DebugMenuContent(
            ollamaDownload: ollamaDownload,
            serveManager: serveManager,
            bridgeHandler: bridgeHandler
        )
        #endif
    }
}

#if DEBUG
/// DEBUG-only menu driving the Ollama setup pill through every state for live
/// UX QA — no daemon or network needed. Forcing any scene also resurrects the
/// pill from idle (the `BRISTLENOSE_DEBUG_OLLAMA_PHASE` bootstrap only fires at
/// launch). View struct per the `@ObservedObject`-in-Commands pattern.
private struct DebugMenuContent: View {
    @ObservedObject var ollamaDownload: OllamaDownloadModel
    @ObservedObject var serveManager: ServeManager
    /// "Grid Specimen" navigates the report SPA (no native window scene).
    @ObservedObject var bridgeHandler: BridgeHandler
    /// The pill's state — a singleton, so the menu and the toolbar item share it
    /// without touching the app's environment-object wiring.
    @ObservedObject private var providerProblem = ProviderProblemModel.shared
    @AppStorage("BristlenoseDebugPillTrailing") private var debugPillTrailing = false
    @Environment(\.openWindow) private var openWindow
    @FocusedValue(\.windowCommands) private var windowCommands

    var body: some View {
        // Diagnostics windows take NO keyboard shortcut — except Run Inspector,
        // the one tool slated to ship to users (Tier U per design-diagnostics-menu.md),
        // which keeps ⌃⌘R. Rationale + canonical rule: docs/design-keyboard-shortcuts.md
        // § "Diagnostics windows".
        // No ellipsis: opening a window that IS the thing takes no further input
        // (HIG — ellipsis means "needs more input before it completes").
        Button("Type Parity Inspector") { openWindow(id: "type-parity") }

        Button("Run Inspector") { openWindow(id: "run-inspector") }
            .keyboardShortcut("r", modifiers: [.command, .control])

        // The tuning harness (sliders/presets/FPS probe) — distinct from the
        // Section-1 "Shoal Screensaver" (the animation at defaults).
        Button("Shoal Tuner") { openWindow(id: "shoal") }

        Button("Shimmer Tuner") { openWindow(id: "shimmer-tuner") }

        Button("Keycap Gallery") { openWindow(id: "keycap-gallery") }

        // Stress rig for content degradation in the fixed welcome geometry —
        // scale vs ellipsis vs clause-split vs authored ladder, over a corpus
        // of clause shapes, meaning traps and head-final scripts.
        Button("Degradation Lab") { openWindow(id: "degradation-lab") }

        // Where the AppKit sidebar meets the WKWebView. Cycles the candidate
        // background treatments against the real report and reports the live
        // seam geometry — Tahoe draws an inset plateau, macOS 27 reverts to
        // edge-anchored, so the numbers are measured rather than assumed.
        Button("Seam Lab") { openWindow(id: "seam-lab") }

        // How the projects column's top meets the toolbar when the list
        // scrolls — the real outline controller on fixture projects, with the
        // pinning and safe-area choices crossed.
        Button("Sidebar Lab") { openWindow(id: "sidebar-lab") }

        // The moderator-identity picker, AppKit beside WebKit, on real tokens.
        Button("Picker Lab") { openWindow(id: "picker-lab") }

        // The colour tool: nudge a palette, judge it on real report pages and an
        // every-component page, light and dark, then send it to the app. Starts
        // experiments/brand-palettes/workbench.py from this checkout and opens it
        // in the browser (see PaletteLabLauncher).
        Button("Palette Lab") { PaletteLabLauncher.open() }

        // Every changed surface in the state that shows it, on fake inputs —
        // the real views, with Mark Reviewed per commit list.
        Button("Review Gallery") { openWindow(id: "review-gallery") }

        // Debug lens — test content on a visible grid, inside the report
        // webview itself (measures the production CSS in situ). Routes the
        // SPA to /report/specimen; needs a served project.
        Button("Grid Specimen") { bridgeHandler.menuAction("openSpecimen") }
            .disabled(serveManager.runningPort == nil)

        // The design system drawn by the shipped React components and theme
        // CSS on fixture data, in the report webview (so the desktop type scale
        // and Edo are the real ones). Routes the SPA to /report/style-guide.
        Button("Style Guide") { bridgeHandler.menuAction("openStyleGuide") }
            .disabled(serveManager.runningPort == nil)

        // (Reveal / Open Log / Copy Provenance moved to Section 1 — they ship
        // to every channel now. See DiagnosticsActions.)

        // Inject a synthesized diagnostic state into the SELECTED project's
        // sidebar row — flip popover/indicator scenes live, no relaunch. Posts
        // to ContentView, which owns the selection. (Previously env-var-only.)
        Menu("Diagnostic fixtures ▸ selected project") {
            ForEach(DiagnosticFixture.summaryScenarioNames, id: \.self) { name in
                Button(name) { postFixture(name) }
            }
            Divider()
            ForEach(DiagnosticFixture.simpleStateNames, id: \.self) { name in
                Button(name) { postFixture(name) }
            }
            Divider()
            Button(DiagnosticFixture.noSummaryScenarioName) {
                postFixture(DiagnosticFixture.noSummaryScenarioName)
            }
            Divider()
            // An Azure run's failure, from the run's recorded output
            // (`AzureRunScenario`); the shipped wording, not a proposal.
            ForEach(AzureRunScenario.allCases, id: \.self) { scenario in
                Button(scenario.rawValue) { postFixture(scenario.rawValue) }
            }
        }

        // Settings ▸ LLM Provider ▸ Azure in each scenario on the Azure scenario
        // page, with the SHIPPED wording: a fake configuration, answered by the
        // real validator from a recorded Azure body (`AzureScenarioFixture`).
        Menu("Azure Scenarios") {
            ForEach(AzureScenarioFixture.allCases) { fixture in
                Button(fixture.menuTitle) { AzureScenarioFixture.present(fixture) }
            }
        }

        Divider()

        // Flyout submenu — the pill state harness is a deep but rarely-needed
        // list; keep the top-level Debug menu to the inspectors + a Cycle
        // shortcut, and tuck the per-scene buttons behind one hover.
        Button("Cycle Ollama pill ▸ next state") { ollamaDownload.debugCycleNext() }
            .keyboardShortcut("o", modifiers: [.command, .control])
        Menu("Ollama setup pill") {
            ForEach(OllamaDownloadModel.DebugScene.allCases, id: \.self) { scene in
                Button(scene.label) { ollamaDownload.debugApply(scene) }
            }
            Divider()
            Button("Hide pill (idle)") { ollamaDownload.cancel() }
        }

        // The provider-problem pill, forced into any look without running a
        // provider dry (`ProviderProblemModel.debugForced`; the real state is
        // untouched and wins again when this is cleared).
        Menu("Provider problem pill") {
            ForEach(ProviderProblemCondition.allCases, id: \.self) { c in
                Button((providerProblem.debugForced?.condition == c ? "✓ " : "") + c.debugLabel) {
                    providerProblem.debugForce(condition: c)
                }
            }
            Divider()
            ForEach([ProviderProblemStage.loud, .settled, .collapsed], id: \.self) { st in
                Button((providerProblem.debugForced?.stage == st ? "✓ " : "") + st.debugLabel) {
                    providerProblem.debugForce(stage: st)
                }
            }
            Divider()
            Toggle("Pill in the trailing group (toolbar experiment)", isOn: $debugPillTrailing)
            Divider()
            Button("Back to the real state") { providerProblem.debugForced = nil }
        }
    }

    /// Ask the key window (which owns the sidebar selection) to inject `name`
    /// into its selected project.
    private func postFixture(_ name: String) {
        windowCommands?.perform(.applyDebugFixture(scenario: name))
    }
}
#endif

// MARK: - Custom CommandMenus grouped

private struct CustomMenus: Commands {
    let bridgeHandler: BridgeHandler
    let projectIndex: ProjectIndex
    let i18n: I18n

    var body: some Commands {
        // **Menu-bar titles, via `LocalizedStringKey(runtime String)`.**
        //
        // `CommandMenu` takes a `LocalizedStringKey`, which resolves against the
        // main bundle's `.lproj` tables — not our runtime JSON — which is why
        // these were English literals and `docs/design-i18n.md` recorded them as
        // untranslatable. The escape is that a `LocalizedStringKey` built from a
        // runtime string **falls back to its own content when the lookup misses**,
        // and this bundle has `knownRegions = (en, Base)` and ships no
        // `Localizable.strings` at all, so every lookup misses by construction.
        // The already-translated value is what renders. Same idiom as
        // `Text(LocalizedStringKey(error))` in `LLMSettingsView` and the two in
        // `OllamaDownloadPill`.
        //
        // Three of the four are **lifts of reviewed strings**, not new copy —
        // the house rule from `CLAUDE.md` ("look for an already-translated twin
        // first"). Only `video.title` is new.
        //
        // **Caveat that comes with the idiom:** `LocalizedStringKey` interprets
        // markdown and `%` format specifiers. Today's twenty-one values are all
        // single plain nouns, and `tests/test_menu_title_keys.py` fails if one
        // ever gains a character that would be eaten.
        //
        // Not `Diagnostics` (below): App-Store-hidden chrome, English by the
        // surface table in `docs/design-i18n.md`.
        CommandMenu(LocalizedStringKey(i18n.t("common.nav.project"))) {
            ProjectMenuContent(bridgeHandler: bridgeHandler, projectIndex: projectIndex, i18n: i18n)
        }
        CommandMenu(LocalizedStringKey(i18n.t("desktop.toolbar.codes"))) {
            CodesMenuContent(bridgeHandler: bridgeHandler, i18n: i18n)
        }
        CommandMenu(LocalizedStringKey(i18n.t("common.nav.quotes"))) {
            QuotesMenuContent(bridgeHandler: bridgeHandler, i18n: i18n)
        }
        CommandMenu(LocalizedStringKey(i18n.t("desktop.menu.video.title"))) {
            VideoMenuContent(bridgeHandler: bridgeHandler, i18n: i18n,
                             keyWindow: KeyWindowWatcher.shared)
        }
    }
}

// MARK: - Format menu

/// The notebook's formatting and block moves (docs/design-notebook.md §13),
/// present while the Notebook lens is switched on and live only on it. Each
/// item sends a menu action the lens's editor runs (`NotebookLens.tsx`). The
/// shortcuts are the editor's own: while the report has the keyboard, the page
/// takes the key first and it never reaches the menu twice; while a native
/// field has it, the items dim. Add Link… waits for a link field.
/// Edit ▸ Copy as Markdown: the notebook's selection as the export's Markdown
/// (§9.4). Dimmed off the lens, with nothing selected, and while a native field
/// has the keyboard.
private struct CopyAsMarkdownMenuContent: View {
    @ObservedObject var bridgeHandler: BridgeHandler
    @ObservedObject var i18n: I18n
    @ObservedObject var textEditing: TextEditingWatcher

    var body: some View {
        Button(i18n.t("notebook.blockMenu.copyAsMarkdown")) {
            bridgeHandler.menuAction("notebookBlock", payload: ["command": "copyAsMarkdown"]) { answer in
                guard let markdown = NotebookFormat.markdown(fromAnswer: answer) else { return }
                NotebookFormat.writeMarkdown(markdown)
            }
        }
        .disabled(!(bridgeHandler.canDispatch && bridgeHandler.activeTab == .notebook
                    && bridgeHandler.notebookCanCopy && !textEditing.isEditing))
    }
}

private struct FormatMenuContent: View {
    @ObservedObject var bridgeHandler: BridgeHandler
    @ObservedObject var i18n: I18n
    /// A native field (a sidebar rename, a search box) with the keyboard: ⌘B
    /// and ⌘I there are the field's, never the notebook's (found by review).
    @ObservedObject var textEditing: TextEditingWatcher

    private var onNotebook: Bool {
        bridgeHandler.canDispatch && bridgeHandler.activeTab == .notebook && !textEditing.isEditing
    }

    var body: some View {
        Group {
            Button(i18n.t("notebook.format.bold"), systemImage: "bold") {
                bridgeHandler.menuAction("formatBold")
            }
            .keyboardShortcut("b", modifiers: .command)
            .disabled(!onNotebook)
            Button(i18n.t("notebook.format.italic"), systemImage: "italic") {
                bridgeHandler.menuAction("formatItalic")
            }
            .keyboardShortcut("i", modifiers: .command)
            .disabled(!onNotebook)
            Button(i18n.t("notebook.format.highlight"), systemImage: "highlighter") {
                bridgeHandler.menuAction("formatHighlight")
            }
            .keyboardShortcut("h", modifiers: [.command, .shift])
            .disabled(!onNotebook)
            Button(i18n.t("notebook.format.heading"), systemImage: "textformat.size") {
                bridgeHandler.menuAction("formatHeading")
            }
            // No shortcut for Heading or Insert… for now (owner, 8 Dec 2026).
            .disabled(!onNotebook)
            Button(i18n.t("notebook.insert.menuItem"), systemImage: "plus.square") {
                bridgeHandler.menuAction("formatInsert")
            }
            .disabled(!onNotebook)
            Divider()
            Button(i18n.t("notebook.format.moveBlockUp"), systemImage: "arrow.up") {
                bridgeHandler.menuAction("moveBlockUp")
            }
            .keyboardShortcut(.upArrow, modifiers: [.command, .option])
            .disabled(!onNotebook || !bridgeHandler.notebookCanMoveUp)
            Button(i18n.t("notebook.format.moveBlockDown"), systemImage: "arrow.down") {
                bridgeHandler.menuAction("moveBlockDown")
            }
            .keyboardShortcut(.downArrow, modifiers: [.command, .option])
            .disabled(!onNotebook || !bridgeHandler.notebookCanMoveDown)

            Divider()
            // The Notebook's type (docs/design-notebook-type-menu.md §3.3). Present on every
            // lens and dimmed off the Notebook (HIG: disable, don't hide): the submenu still
            // opens and shows the current choice, dimmed; its rows are what is disabled. A
            // choice goes as the toolbar popover's does; the SPA validates, saves and mirrors
            // it back (`notebook-type-prefs`). Not gated on a native field having the keyboard:
            // these change the page's type, not the text being edited.
            Menu(i18n.t("notebook.type.font")) {
                ForEach([("serif", "notebook.type.serif"), ("sans", "notebook.type.sansSerif")], id: \.0) { value, key in
                    Toggle(i18n.t(key), isOn: Binding(
                        get: { bridgeHandler.notebookTypePrefs.font == value },
                        set: { _ in bridgeHandler.menuAction("setNotebookFont", payload: ["value": value]) }
                    ))
                    .disabled(!onNotebookType)
                }
            }
            // Text Size is continuous (the popover's slider); the menu names its three
            // stops and ticks one only when the size is exactly on it, as View ▸ Display
            // does for Density.
            Menu(i18n.t("notebook.type.textSize")) {
                ForEach(NotebookTypePrefs.sizeStops, id: \.key) { stop in
                    Toggle(i18n.t(stop.key), isOn: Binding(
                        get: { bridgeHandler.notebookTypePrefs.size == stop.value },
                        set: { _ in bridgeHandler.menuAction("setNotebookSize", payload: ["value": stop.value]) }
                    ))
                    .disabled(!onNotebookType)
                }
            }
        }
    }

    /// The type choices need only a live Notebook; a lens gate on a `menuAction`
    /// reads `commandTab` (desktop/CLAUDE.md, Menu bar).
    private var onNotebookType: Bool {
        bridgeHandler.canDispatch && bridgeHandler.commandTab == .notebook
    }
}

// MARK: - App menu (Bristlenose)

private struct AppMenuContent: View {
    @ObservedObject var serveManager: ServeManager
    @ObservedObject var i18n: I18n
    @FocusedValue(\.windowCommands) private var windowCommands

    var body: some View {
        Button(i18n.t("desktop.menu.app.about")) {
            let buildNumber = Bundle.main.infoDictionary?["CFBundleVersion"] as? String
            var options: [NSApplication.AboutPanelOptionKey: Any] = [:]

            if let version = serveManager.serverVersion {
                var versionString = version
                if let build = buildNumber {
                    versionString += " (\(build))"
                }
                options[.applicationVersion] = versionString
            }

            // Stash the BuildInfo block in the standard panel's Credits area
            // so users posting an "About" screenshot already include enough
            // provenance to disambiguate the build.
            let credits = BuildInfo.current.detailed(
                sidecar: serveManager.mode?.shortSummary ?? "?"
            )
            options[.credits] = NSAttributedString(
                string: credits,
                attributes: [
                    .font: NSFont.monospacedSystemFont(ofSize: 10, weight: .regular),
                    .foregroundColor: NSColor.secondaryLabelColor,
                ]
            )

            options[.version] = ""
            NSApp.orderFrontStandardAboutPanel(options: options)
        }

        Divider()

        Button(i18n.t("desktop.menu.app.aiPrivacy"), systemImage: "hand.raised") {
            windowCommands?.perform(.showAIConsent)
        }
        .disabled(!WindowCommand.showAIConsent.isEnabled(hasKeyWindow: windowCommands != nil))

        Divider()

        // Connect an Agent… — the plain word where discovery happens; the
        // pane it opens says MCP everywhere (the precise word where the
        // work happens). Honest that it only opens Settings — the same
        // shape as Mail's Add Account…, which also opens a pane. Setup is
        // a once-ever, app-level act, so it lives in the app menu, not the
        // project menu (that one gets the per-project verb swap).
        Button(i18n.t("desktop.menu.app.connectAgent"),
               systemImage: "antenna.radiowaves.left.and.right") {
            SettingsWindow.shared.show(pane: .mcpAgents)
        }
    }
}

// MARK: - File menu

private struct FileMenuContent: View {
    @ObservedObject var bridgeHandler: BridgeHandler
    @ObservedObject var projectIndex: ProjectIndex
    @ObservedObject var i18n: I18n
    @ObservedObject var cloudImport: CloudImportCoordinator
    /// Only for ⌥⌘N's gate — see the button. The File menu asks one question of
    /// it: is any study currently being served.
    @ObservedObject var serveManager: ServeManager
    @FocusedValue(\.windowCommands) private var windowCommands
    @Environment(\.openWindow) private var openWindow
    /// The Notebook lens, in progress (BristlenoseFlags.notebookLens).
    @AppStorage(BristlenoseFlags.notebookLensKey)
    private var notebookLens: Bool = BristlenoseFlags.notebookLensDefault

    /// The notebook's exports act on the lens on screen, as Screens' do.
    private var onNotebook: Bool {
        bridgeHandler.canDispatch && bridgeHandler.activeTab == .notebook
    }

    /// The study the front window is on, if any.
    ///
    /// Via the bridge's path rather than an id because that is what the front
    /// window publishes; `samePath` because bookmark healing can respell
    /// `Project.path` while the bridge holds the spelling it was given.
    private var frontProjectID: UUID? {
        guard !bridgeHandler.selectedProjectPath.isEmpty else { return nil }
        return projectIndex.projects.first {
            AgentActivity.samePath($0.path, bridgeHandler.selectedProjectPath)
        }?.id
    }

    var body: some View {
        Button(i18n.t("desktop.menu.file.newProject"), systemImage: "plus") {
            newItem(.newProject) {
                NewItemFallback.createProject(
                    in: projectIndex, named: i18n.t("desktop.chrome.newProject"))
            }
        }
        .keyboardShortcut("n", modifiers: .command)

        Button(i18n.t("desktop.menu.file.newFolder"), systemImage: "folder.badge.plus") {
            newItem(.newFolder) {
                NewItemFallback.createFolder(
                    in: projectIndex, named: i18n.t("desktop.chrome.newFolder"))
            }
        }
        .keyboardShortcut("n", modifiers: [.command, .shift])

        // File ▸ New Window (⌥⌘N) — was `Window ▸ Bristlenose`, which was wrong
        // twice over. Wrong menu: Apple's standard Window-menu command list
        // contains no new-window command at all, while `File ▸ New <Item>` is
        // defined as "Creates a new document, file, or window." And wrong
        // label: it called `openWindow(id:)` against a `WindowGroup`, which
        // *spawns* a window rather than reopening one — a New Window command
        // wearing a reopen label, and the way a second window got opened by
        // accident. Sits with New Project / New Folder because it is the third
        // New item, and ⌥⌘N keeps that family's shape.
        //
        // **Passes no value, deliberately — measured 20 Aug 2026.** SwiftUI keeps
        // at most one window per unique scene value, so `openWindow(id:value:)`
        // for a study that already has a window *brings that window forward*
        // instead of opening another. Observed on screen: ⌥⌘N with two windows
        // open re-activated one of them rather than making a third.
        //
        // That is fatal for this command specifically. New Window's whole job is
        // "another view of what I'm looking at" — the case that wants two windows
        // on one study — and it is what the `WindowRoster` ordinals exist to
        // number. Deduping makes both unreachable.
        //
        // Passing NO value was the first repair and it did not work either:
        // `nil` is itself a unique value, so exactly one no-value window can
        // exist. With nil plus one project that is a hard ceiling of two, and
        // which two depends on the order you opened them in. Both observed.
        //
        // `WindowSeed.fresh` mints a token nobody else holds, so this always
        // opens — and it can now carry the front window's study AND lens, which
        // is what the command always meant and what dedup made impossible.
        Button(i18n.t("desktop.menu.file.newWindow"), systemImage: "macwindow") {
            openWindow(id: "main", value: WindowSeed.fresh(
                project: frontProjectID,
                lens: LensMemory.remember(bridgeHandler.activeTab)))
        }
        .keyboardShortcut("n", modifiers: [.command, .option])

        // Add Files… — the menu twin of drag-drop. ⇧⌘A mirrors Apple Mail's
        // File ▸ Attach Files. Dims without a selected study, or when the
        // study can't take files now (the gate below).
        Button(i18n.t("desktop.menu.file.addFiles"), systemImage: "plus.rectangle.on.folder") {
            windowCommands?.perform(.addFiles)
        }
        .keyboardShortcut("a", modifiers: [.command, .shift])
        // Selection-targeted (group 3), so it needs a selected project as well
        // as a window — it was gated on the window alone, which let a
        // researcher pick files with nothing selected and then be told off.
        // …and a study that can take files: a failed or unreachable one would
        // accept the pick and do nothing, as a drop on it is refused (R47). A
        // running or queued one takes them (decision #100).
        .disabled(!bridgeHandler.hasSelectedProject
                  || !bridgeHandler.selectedProjectTakesFiles
                  || !WindowCommand.addFiles.isEnabled(hasKeyWindow: windowCommands != nil))

        // Import ▸ — cloud sources, beside Add Files… because that is the same
        // act from a different place (`docs/design-cloud-import.md` §9).
        //
        // A submenu holding one item is normally a Mac smell, and the design
        // doc says to stay flat until the second platform lands. It is a
        // submenu here because Teams and Zoom are both designed and queued
        // behind this, and the alternative — ship `Import from Google Meet…`
        // flat, then move it into a submenu two releases later — relocates a
        // menu item users have already learned. Cheaper to be one item wide
        // for a while than to move it afterwards.
        Menu {
            // Only platforms with a live adapter appear. An item that opens a
            // window which then says "not built yet" is worse than no item —
            // menus are a promise about what the app can do.
            // **While a batch is transferring, only the platform running it is
            // reachable, and its verb changes.** There is one import window
            // globally (§9), so picking another platform mid-transfer would
            // abandon the running batch — files still arriving, nothing left
            // that could show or stop them. Dimming is the HIG answer (menus
            // dim, never hide) and it prevents the request rather than refusing
            // it; `CloudImportCoordinator.openLive` keeps a guard behind this
            // because a menu can be raced and the notification has other
            // senders.
            //
            // The ellipsis goes with it. "Google Meet…" promises a window that
            // asks something; while a batch runs the window only *shows* what
            // is already happening, and HIG reserves the ellipsis for the
            // former.
            ForEach(CloudPlatform.shipping) { platform in
                let busyElsewhere = cloudImport.isFetching && cloudImport.platform != platform
                let showing = cloudImport.isFetching && cloudImport.platform == platform
                // No glyph. It was a stand-in — a person for Teams, a camera
                // for Meet — carried because a generic SF Symbol is *lawful*
                // where the vendor's real mark is not. Lawful was never the
                // argument for having one: it is there because we can, not
                // because it helps, and every other item in this menu bar is a
                // plain title. See `AccountService` for the same removal in
                // Settings ▸ Accounts, and why the real marks are not coming.
                Button(platform.displayName + (showing ? "" : "…")) {
                    NotificationCenter.default.post(name: .openCloudImport, object: platform)
                }
                .disabled(busyElsewhere)
            }
        } label: {
            Label("Import", systemImage: "square.and.arrow.down")
        }

        // **`File ▸ Open in New Window` (⇧⌘O) was retired here on 20 Aug 2026,
        // and the reason is structural rather than a matter of user
        // sophistication.**
        //
        // Its distinction from New Window was "opens the SELECTED project"
        // versus "another view of the one showing". That works in Finder, where
        // selection and current-folder are genuinely independent — you view A,
        // select B, and B is selected-but-not-shown. **Bristlenose has no such
        // state:** selecting a study in the sidebar IS how a window comes to
        // show it, so the two inputs are one input. The code said so too — both
        // items read `frontProjectID`; there was never a selection input here.
        //
        // Worse than no difference: ⌥⌘N always spawned, ⇧⌘O sometimes revealed,
        // and only when its target window had itself arrived by a reveal and
        // never switched study. `design-workspace.md` rules that shape out —
        // "an invisible clock deciding where you land is an unlearnable rule…
        // either always or never".
        //
        // **The three sidebar context-menu items stay**, because a clicked row
        // genuinely can be a study the window is not showing — an arbitrary
        // target, which the menu bar does not have. That is the real split:
        // arbitrary-target versus current-target, not two spellings of one.
        //
        // Cost, stated: those items now have no menu-bar twin, and the lens one
        // is pointer-only (there is no default system key for a context menu).
        // The capability is still reachable — select a study, ⌥⌘N — but the lens
        // accelerator is not, and the honest fix is a *named* menu item
        // ("Open Codebooks in New Window") rather than restoring this one.
        // ⇧⌘O is free.

        Divider()

        // Parity with the toolbar twin, which has always gated on availability
        // (`ContentView.swift`, `lensAvailability.isAvailable`) while this one was
        // ungated — same command, two surfaces, two answers. House rule is *menus
        // dim, toolbars morph*: they agree on availability and differ only on
        // presentation. Apple splits Export the same way — Preview's
        // document-scoped `exportSelection:` is nil-target and dims; Mail's
        // library-scoped `exportMailbox:` targets a controller and stays live.
        // This one is document-scoped. It also dims while the report is partial
        // (a first analysis still delivering, or a stopped one), because the
        // SPA refuses a partial export and the press did nothing (R61).
        Button(i18n.t("desktop.menu.file.exportReport"), systemImage: "square.and.arrow.up") {
            bridgeHandler.menuAction("exportReport")
        }
        .keyboardShortcut("e", modifiers: [.command, .shift])
        .disabled(!bridgeHandler.canExportReport)

        // The Screens lens's own exports (docs/design-screens-export.md §7). The toolbar's export
        // popover shows them on Screens only; here they dim off it, so they can be found.
        Button(i18n.t("desktop.menu.file.exportScreens"), systemImage: "photo.on.rectangle") {
            bridgeHandler.menuAction("exportScreens")
        }
        .disabled(!bridgeHandler.canDispatch || bridgeHandler.activeTab != .screens)
        Button(i18n.t("desktop.menu.file.copyScreens"), systemImage: "doc.on.clipboard") {
            bridgeHandler.menuAction("copyScreens")
        }
        .disabled(!bridgeHandler.canDispatch || bridgeHandler.activeTab != .screens)

        // The notebook's own outputs (docs/design-notebook.md §13), dimmed off its
        // lens like the Screens rows. The names question is the export popover's
        // (asked first, owner 3 Dec 2026); from here names are shown, and the
        // dialog's name check stops before any leaves.
        if notebookLens {
            Button(i18n.t(NotebookFormat.html.labelKey), systemImage: "text.book.closed") {
                bridgeHandler.menuAction("exportNotebook", payload: ["format": NotebookFormat.html.rawValue])
            }
            .disabled(!onNotebook)
            Menu(i18n.t("notebook.saveNotebookAs")) {
                ForEach(NotebookFormat.saveAs, id: \.self) { format in
                    Button(i18n.t(format.labelKey)) {
                        bridgeHandler.menuAction("exportNotebook", payload: ["format": format.rawValue])
                    }
                }
            }
            .disabled(!onNotebook)
        }

        // "Export Anonymised…" was removed here on 28 Jul 2026: anonymise is a
        // checkbox on the export save panel itself (`ExportAccessoryView`, attached
        // as the NSSavePanel accessoryView in `WebView.swift`), so a second menu
        // item offering the same choice was redundant — one command, one dialog,
        // the option lives in the dialog. Export Report… now stands alone here:
        // the File menu carries the whole-report export; per-quote destinations
        // (Miro, clips, spreadsheets) live in the Quotes menu.

        // File ▸ Page Setup… and File ▸ Print… (⌘P) were removed for v1 on
        // 23 Oct 2026: printing is post-v1. What printed was not a deliverable —
        // cards below the fold blank, the app chrome on the page, real names
        // whatever Anonymise says — and `com.apple.security.print` is off with
        // it. `PrintActions` is kept, unreferenced, for when printing is
        // designed; the locale keys are kept too. See docs/design-printing.md.
    }

    /// Group 1 — the two commands that must work with **no project window
    /// frontmost**, so neither is ever dimmed.
    ///
    /// With a key window it creates, selects and begins inline rename there, as
    /// before. Without one, `fallback` does the app-global half (the model
    /// mutation) and stages the rest on `ProjectIndex`'s one-shot batons; the
    /// window opened here drains them on appear. See `NewItemFallback`, which
    /// documents the one case this gets wrong.
    private func newItem(_ command: WindowCommand, fallback: () -> Void) {
        if let windowCommands {
            windowCommands.perform(command)
        } else {
            fallback()
            openWindow(id: "main")
        }
    }
}

// MARK: - Edit > Undo/Redo

private struct UndoRedoMenuContent: View {
    @ObservedObject var bridgeHandler: BridgeHandler
    @ObservedObject var removalStore: UndoableRemovalStore
    /// Whether a native text field has the keyboard. Drives how the items read
    /// and whether they are dimmed; what they do is decided when pressed
    /// (`TextEditingFocus`).
    @ObservedObject var textEditing: TextEditingWatcher
    @ObservedObject var i18n: I18n

    /// A native text field's undo is the field's: it never names a removal.
    /// Otherwise a pending removal goes first: it is always the newer act,
    /// because a new act on the report settles it (`BridgeHandler`,
    /// `undo-state`). `EditUndoRoute` holds the rule.
    private var undoLabel: String {
        if textEditing.isEditing { return i18n.t("desktop.menu.edit.undo") }
        if let name = removalStore.pendingName {
            return String(format: i18n.t("desktop.menu.edit.undoRemove"), name)
        }
        if let name = removalStore.pendingFolderName {
            return String(format: i18n.t("desktop.menu.edit.undoDeleteFolder"), name)
        }
        if removalStore.pendingFolderCount > 1 {
            return i18n.t("desktop.menu.edit.undoDeleteFolders")
        }
        return bridgeHandler.undoLabel ?? i18n.t("desktop.menu.edit.undo")
    }

    /// The report's undo needs a live channel; a pending sidebar removal is
    /// native and does not (R70: `canUndo` outlives a dead sidecar).
    private func route(textEditing: Bool) -> EditUndoRoute {
        EditUndoRoute.resolve(textEditing: textEditing,
                              removalPending: removalStore.hasPending,
                              reportCanUndo: bridgeHandler.canDispatch && bridgeHandler.canUndo)
    }

    /// On the Notebook lens (§13) the items are the page's: one timeline, the
    /// newest act wins, between its own text and the report's acts on its
    /// cards (`undoTimeline.ts`), so a star made after typing is undone first
    /// whatever has the focus. While writing, the key goes to the page first,
    /// whose editor takes ⌘Z itself, so the item never runs twice for one
    /// press. A native field being edited, or a sidebar removal waiting, keeps
    /// the report's items, which route to those first.
    private var notebookOwnsUndo: Bool {
        guard bridgeHandler.canDispatch, bridgeHandler.activeTab == .notebook,
              BristlenoseFlags.notebookLens() else { return false }
        return bridgeHandler.isEditing || (!textEditing.isEditing && !removalStore.hasPending)
    }

    var body: some View {
        if notebookOwnsUndo {
            Button(bridgeHandler.notebookUndoLabel ?? i18n.t("desktop.menu.edit.undo"),
                   systemImage: "arrow.uturn.backward") {
                bridgeHandler.menuAction("notebookUndo")
            }
            .keyboardShortcut("z", modifiers: .command)
            .disabled(!bridgeHandler.notebookCanUndo)
            Button(bridgeHandler.notebookRedoLabel ?? i18n.t("desktop.menu.edit.redo"),
                   systemImage: "arrow.uturn.forward") {
                bridgeHandler.menuAction("notebookRedo")
            }
            .keyboardShortcut("z", modifiers: [.command, .shift])
            .disabled(!bridgeHandler.notebookCanRedo)
        }
        // `isEditing` is a report mirror too, and survives a dead sidecar; with
        // no channel there is no editor to hand ⌘Z to (R70).
        else if !(bridgeHandler.canDispatch && bridgeHandler.isEditing) {
            Button(undoLabel, systemImage: "arrow.uturn.backward") {
                // Asked now, not read from the published flag: a field focused
                // by code is first responder before any update has told the menu.
                switch route(textEditing: TextEditingFocus.isEditing()) {
                case .textField: TextEditingFocus.undo()
                case .removal: removalStore.undoLastRemoval()
                case .report: bridgeHandler.menuAction("undo")
                case .none: break
                }
            }
            .keyboardShortcut("z", modifiers: .command)
            .disabled(route(textEditing: textEditing.isEditing) == .none)

            Button(textEditing.isEditing
                   ? i18n.t("desktop.menu.edit.redo")
                   : (bridgeHandler.redoLabel ?? i18n.t("desktop.menu.edit.redo")),
                   systemImage: "arrow.uturn.forward") {
                if !TextEditingFocus.redo() { bridgeHandler.menuAction("redo") }
            }
            .keyboardShortcut("z", modifiers: [.command, .shift])
            .disabled(!(textEditing.isEditing
                        || (bridgeHandler.canDispatch && bridgeHandler.canRedo)))
        }
    }
}

// MARK: - Edit > Find

private struct FindMenuContent: View {
    @ObservedObject var bridgeHandler: BridgeHandler
    @ObservedObject var i18n: I18n

    var body: some View {
        Divider()

        // Search *filters* on exactly one lens — Quotes. The toolbar control
        // is shown on Sessions, Codebook and Signals too (toolbar rev 3), but
        // inert there, and focusing an inert field is worse than a dimmed menu
        // item. So the whole family stays lens-scoped, the shape the View menu
        // already uses three times: "a live-but-inert menu item is worse than a
        // dimmed one."
        //
        // `canDispatch` as well as the lens, because `currentPath` survives an
        // in-place reload: after a run fails in place, `activeTab` can still say
        // `.quotes` over a freshly-loaded status page with no SPA behind it.
        Button(i18n.t("desktop.menu.edit.find"), systemImage: "magnifyingglass") {
            bridgeHandler.requestSearchFocus()
        }
        .keyboardShortcut("f", modifiers: .command)
        .disabled(!canSearch)

        // Find Next / Find Previous withdrawn 12 Sep 2026, after QA found ⌘G did
        // nothing. It was never broken — it has no meaning on this surface.
        //
        // The chain is intact end to end: ⌘E writes the find pasteboard
        // (`BridgeHandler` `find-pasteboard-write`), ⌘G reads it back and sends
        // `findNext` with that text, and the web handler calls
        // `setSearchQuery(text)` — with the text already in the box. Same query,
        // same filter, identical result.
        //
        // Because search here FILTERS the quote grid: `searchQuery` feeds the
        // filter in `QuoteSections`, and nothing renders a `<mark>`. Every
        // visible card is already a match. "Find Next" presupposes a cursor
        // stepping through occurrences in content that stays put — the document
        // model — and a filter has no cursor and nothing to step to. Moving
        // through the results is list navigation, which `j` and the arrows
        // already do.
        //
        // So this was gated in the same change that gated ⌘F, and gating an
        // unimplemented command is the lie the ⌘J note below refuses. Withdrawn
        // for the same reason.
        //
        // Restore WITH transcript search, not before — a transcript is a real
        // document, where stepping match to match is exactly right (see the
        // planning notes kept outside the public tree). The 21 locale keys stay
        // so this is a one-line re-enable; the `AppLayout.tsx` cases survive
        // orphaned, like ⌘J's.
        //
        // Button(i18n.t("desktop.menu.edit.findNext")) {
        //     let text = NSPasteboard(name: .find).string(forType: .string) ?? ""
        //     bridgeHandler.menuAction("findNext", payload: ["text": text])
        // }
        // .keyboardShortcut("g", modifiers: .command)
        // .disabled(!canSearch)
        //
        // Button(i18n.t("desktop.menu.edit.findPrevious")) {
        //     let text = NSPasteboard(name: .find).string(forType: .string) ?? ""
        //     bridgeHandler.menuAction("findPrevious", payload: ["text": text])
        // }
        // .keyboardShortcut("g", modifiers: [.command, .shift])
        // .disabled(!canSearch)

        Button(i18n.t("desktop.menu.edit.useSelectionForFind")) {
            bridgeHandler.menuAction("useSelectionForFind")
        }
        .keyboardShortcut("e", modifiers: .command)
        .disabled(!canSearch)

        // Jump to Selection withdrawn 12 Sep 2026 — same treatment as `mergeCode`
        // in the Codes menu, and for the same reason: it is not ungated, it is
        // unimplemented. It dispatched `menuAction("jumpToSelection")`; the web
        // side is an explicit `break` behind a comment claiming the native layer
        // handles it, and no native handler exists — `jumpToSelection` appears
        // only here and in 21 locale files. It could never have reached WKWebView
        // as `centerSelectionInVisibleRect:` either: a SwiftUI `.keyboardShortcut`
        // installs an NSMenu key equivalent, which is matched *before* the
        // responder chain. So ⌘J has done nothing since it shipped.
        //
        // Not dimmed, because a `.disabled` that will never go live is a lie that
        // reads as diligence. Withdrawn instead, with the question that blocks it:
        // what does "jump to selection" mean in a quote grid? There is no design,
        // only a shortcut borrowed from text editors.
        //
        // Restore is one line here plus a real handler; the 21 locale keys are
        // deliberately left in place so it stays one line.
        //
        // Button(i18n.t("desktop.menu.edit.jumpToSelection")) {
        //     bridgeHandler.menuAction("jumpToSelection")
        // }
        // .keyboardShortcut("j", modifiers: .command)
    }

    /// Search is Quotes-only and needs a live SPA. See the note above the family.
    private var canSearch: Bool {
        bridgeHandler.canDispatch && bridgeHandler.activeTab == .quotes
    }
}

// MARK: - View menu

private struct ViewMenuContent: View {
    /// The lenses on which View ▸ Focus Mode is live. Each has a recede
    /// transform in `templates/focus-mode.css`; the bare `z` route gate in
    /// `useKeyboardShortcuts.ts` lists the same lenses, and the two must agree.
    static let focusModeTabs: Set<Tab> = [.quotes, .signals]
    /// The lenses whose quote cards the Display settings change (the Quotes groups, and the
    /// Signals evidence quotes and card stack). Dimmed elsewhere, like Focus Mode.
    static let displayTabs: Set<Tab> = [.quotes, .signals]

    /// Timeline Detail ▸, in the order the web pulldown lists them; the names
    /// are the web's own keys (common.sessions.tapestry.*), shared.
    struct TimelineDetail: Identifiable {
        let lanes: Int
        let key: String
        var id: Int { lanes }
    }
    static let timelineDetails: [TimelineDetail] = [
        TimelineDetail(lanes: 2, key: "common.sessions.tapestry.compact"),
        TimelineDetail(lanes: 3, key: "common.sessions.tapestry.standard"),
        TimelineDetail(lanes: 5, key: "common.sessions.tapestry.full"),
    ]

    @ObservedObject var bridgeHandler: BridgeHandler
    @ObservedObject var i18n: I18n
    @FocusedValue(\.windowCommands) private var windowCommands

    /// The FRONT window's projects-sidebar binding, published by its
    /// `ContentView` via `focusedSceneValue`. Window-scoped on purpose: Hide/Show
    /// Projects must move one window, not all of them. `nil` when no project
    /// window is key, which dims the item.
    @FocusedValue(\.sidebarVisibility) private var sidebarVisibility
    /// Read shared screens (Settings ▸ Transcription): whether the Screens row,
    /// ⌘7, is in this menu at all. Read here rather than mirrored onto the
    /// bridge, so the row is dimmed, not gone, when no window is in front.
    @AppStorage(ScreenTextPreference.key)
    private var readSharedScreens: Bool = ScreenTextPreference.defaultValue

    /// The Notebook lens's row and ⌘-number come and go with its flag.
    @AppStorage(BristlenoseFlags.notebookLensKey)
    private var notebookLens: Bool = BristlenoseFlags.notebookLensDefault

    /// Locale key suffix for the left-panel label, per tab.
    ///
    /// `.sessions` deliberately absent since the popover switcher replaced that
    /// lens's left panel — its ⌘⌥L row is the dedicated switcher branch below,
    /// so this key never labels a toggle for a panel that no longer exists.
    private var leftPanelKey: String? {
        switch bridgeHandler.activeTab {
        case .quotes:   return "Contents"
        case .codebook: return "Codes"
        case .signals: return "Signals"
        case .discussion: return "DiscussionGuide"
        case .screens:  return "Screens"
        default:        return nil
        }
    }

    private var hasLeftPanel: Bool {
        // `Tab.hasLeftPanel` is the one list; `leftPanelKey` only names the
        // panel. Deriving membership from a label's nil-ness meant a new lens
        // needed both edited, and the toolbar's own gate was a third copy.
        // `activeTab` is optional here (it is not in ContentView): no tab yet
        // means no lens, which means no panel. `commandTab`: the row is a
        // `menuAction`, so a dead channel means no panel either (R70).
        bridgeHandler.commandTab?.hasLeftPanel ?? false
    }

    /// Whether Hide/Show All Sidebars should read "Hide". The projects column is
    /// read straight off the focused binding; the two web panels arrive over the
    /// `panel-state` mirror, because native can't see inside the WKWebView.
    ///
    /// Deliberately excludes `inspectorOpen`: the heatmap inspector is a bottom
    /// panel on the data, not navigation chrome, so counting it would let the
    /// row say "Hide All Sidebars" about something that isn't one.
    private var allSidebarsShowing: Bool {
        AllSidebars.anyShowing(
            projects: SidebarToggle.isVisible(sidebarVisibility?.wrappedValue ?? .all),
            leftPanel: bridgeHandler.leftPanelOpen,
            rightPanel: bridgeHandler.rightPanelOpen
        )
    }

    /// The tag sidebar and the heatmap inspector each exist on one lens only.
    /// Read once for both the row's label verb and its `.disabled`, so an
    /// unavailable row can't dim and still say "Hide".
    /// `commandTab`, like every lens gate in this menu that guards a
    /// `menuAction`: the report's mirrors outlive a dead sidecar (R70).
    private var hasTagPanel: Bool {
        bridgeHandler.commandTab == .quotes
    }

    private var hasHeatmapPanel: Bool {
        bridgeHandler.commandTab == .signals
    }

    private var onScreens: Bool { bridgeHandler.commandTab == .screens }

    var body: some View {
        // Lens shortcuts ⌘1 onwards — ⌘1–⌘6 for the six shipping lenses, ⌘7 for
        // Screens while Read shared screens is on, then the Notebook while its flag
        // is on (⌘8, or ⌘7 with Screens off), dimmed unless the front
        // window's project has shared screens to show (`screensLensAvailable`,
        // mirrored by its ContentView). `activateLens`, not `switchToTab`:
        // the Sessions lens restores the view the user left (route memory).
        // Iterates the RAIL, not Tab.allCases. The comment above LensItem.all
        // says the rail and these shortcuts "can't drift apart"; reading the
        // same array is what makes that structural rather than a promise, and
        // is why a lens that joins the rail gets its number automatically.
        ForEach(Array(LensItem.lenses(screens: readSharedScreens, notebook: notebookLens).enumerated()), id: \.element.id) { index, lens in
            let tab = lens.tab
            Button(tab.localizedLabel(i18n), systemImage: lens.systemImage) {
                bridgeHandler.activateLens(tab)
            }
            // Menus dim (HIG): these rows follow the same availability truth
            // as the sidebar lens rows — mirrored onto the bridge by
            // ContentView, since the derivation reads objects the menu bar
            // can't see. Before this, ⌘1–⌘5 fired unconditionally and the
            // activation died silently wherever the sidebar was dimmed.
            .disabled(!bridgeHandler.lensesAvailable || !bridgeHandler.lensReadiness.allows(tab)
                      || (tab == .screens && !bridgeHandler.screensLensAvailable))
            .keyboardShortcut(
                KeyEquivalent(Character("\(index + 1)")),
                modifiers: .command
            )
        }

        // View ▸ Move Focus to Projects was REMOVED 28 Jul 2026 — deliberately
        // not replaced. It existed as a "§10.1 keyboard no-trap" escape, but a
        // menu item is not an accessibility affordance: a keyboard user stuck in
        // the web view will not discover the fourth row of the View menu. macOS
        // already provides the real escapes — ⌃F6 / ⇧⌃F6 cycle split-view panes,
        // ⌃F2 focuses the menu bar, and Tab should exit the WKWebView at document
        // end. WCAG 2.1.2 asks for "unmodified arrow or tab keys, or other
        // standard exit methods"; ⌃F6 is one, a bespoke menu item is not.
        // If a trap is ever demonstrated, the fix is the window's key-view loop,
        // not another unread menu row. Verification task filed in TODO.md.

        Divider()

        // All four rows are toggles, so all four swap Hide↔Show off the panel's
        // real state (Finder convention) — see `PanelToggle`. Projects reads its
        // own window's split-view visibility; the three web panels read the
        // SPA's `panel-state` mirror, which is the only way native can know.
        // Content-named "Projects" to match the reveal-family (Contents /
        // Sessions / Codes / Signals / Tags) and disambiguate from the web left
        // panel. Toggles through the `columnVisibility` binding via ContentView,
        // not the AppKit selector, so the auto toolbar button and this item
        // share one source of truth.
        Button(i18n.t(PanelToggle.labelKey(
            panel: "Projects",
            isOpen: SidebarToggle.isVisible(sidebarVisibility?.wrappedValue ?? .all),
            isAvailable: sidebarVisibility != nil
        )), systemImage: "sidebar.left") {
            guard let sidebarVisibility else { return }
            withAnimation {
                sidebarVisibility.wrappedValue = SidebarToggle.next(sidebarVisibility.wrappedValue)
            }
        }
        .keyboardShortcut("s", modifiers: [.command, .option])
        .disabled(sidebarVisibility == nil)

        // ⌘⌥L is lens-appropriate: a panel TOGGLE on Quotes/Codebook/Analysis,
        // the session SWITCHER on Sessions — where the left panel is gone and a
        // toggle row would confidently offer "Hide Sessions" for a panel not on
        // screen. Replaced, not hidden: the row stays real on every lens.
        if bridgeHandler.activeTab == .sessions {
            Button(i18n.t("desktop.toolbar.switchSession"), systemImage: "list.bullet") {
                windowCommands?.perform(.showSessionsSwitcher)
            }
            .keyboardShortcut("l", modifiers: [.command, .option])
            .disabled(!WindowCommand.showSessionsSwitcher
                .isEnabled(hasKeyWindow: windowCommands != nil))
        } else {
            Button(i18n.t(PanelToggle.labelKey(
                       panel: leftPanelKey ?? "Contents",
                       isOpen: bridgeHandler.leftPanelOpen,
                       isAvailable: hasLeftPanel
                   )), systemImage: "list.bullet") {
                bridgeHandler.menuAction("toggleLeftPanel")
            }
            .keyboardShortcut("l", modifiers: [.command, .option])
            .disabled(!hasLeftPanel)
        }

        Button(i18n.t(PanelToggle.labelKey(
            panel: "Tags",
            isOpen: bridgeHandler.rightPanelOpen,
            isAvailable: hasTagPanel
        )), systemImage: "sidebar.right") {
            bridgeHandler.menuAction("toggleRightPanel")
        }
        .keyboardShortcut("t", modifiers: [.command, .option])
        .disabled(!hasTagPanel)

        Button(i18n.t(PanelToggle.labelKey(
            panel: "Heatmap",
            isOpen: bridgeHandler.inspectorOpen,
            isAvailable: hasHeatmapPanel
        )), systemImage: "square.grid.2x2") {
            bridgeHandler.menuAction("toggleInspectorPanel")
        }
        .disabled(!hasHeatmapPanel)

        // Last in the panel group, reading specific → general: the umbrella over
        // the three items above it. ⌘⌥\ keeps the family shape of its siblings
        // (⌘⌥S/L/T) and reuses the key that already means "both sidebars" in the
        // web layer, where bare `\` does the same for the two content panels.
        // A *modified* equivalent is load-bearing, not taste — a bare menu key
        // equivalent fires before the responder chain and would eat the
        // character in every rename field and inline editor (desktop/CLAUDE.md,
        // "No bare-key menu shortcuts"). That is also why the ISO-only `§` is a
        // web-layer alias rather than what this row advertises.
        Button(i18n.t(allSidebarsShowing
                      ? "desktop.menu.view.hideAllSidebars"
                      : "desktop.menu.view.showAllSidebars"),
               systemImage: "rectangle.split.3x1") {
            guard let sidebarVisibility else { return }
            let hiding = allSidebarsShowing
            withAnimation {
                sidebarVisibility.wrappedValue = AllSidebars.nextVisibility(
                    sidebarVisibility.wrappedValue, hiding: hiding
                )
            }
            bridgeHandler.menuAction(AllSidebars.webAction(hiding: hiding))
        }
        .keyboardShortcut("\\", modifiers: [.command, .option])
        .disabled(sidebarVisibility == nil)

        Divider()

        // Moving through the lens (docs/design-screens.md, "Menus"). No bare-key
        // equivalents: a bare menu key fires before the responder chain and would
        // eat typing; the page's own keys (↑↓ screens, ←→ backdrop) still work, and
        // `?` lists them. Modifier shortcuts can come later, checked against macOS.
        let tab = bridgeHandler.commandTab
        Button(i18n.t(LensStep.labelKey(tab: tab, next: true))) {
            bridgeHandler.menuAction(LensStep.action(tab: tab, next: true))
        }
        .disabled(!LensStep.isEnabled(tab: tab))

        Button(i18n.t(LensStep.labelKey(tab: tab, next: false))) {
            bridgeHandler.menuAction(LensStep.action(tab: tab, next: false))
        }
        .disabled(!LensStep.isEnabled(tab: tab))

        // The Screens backdrop: one participant's version of the screen at a time.
        Button(i18n.t("desktop.menu.view.nextScreenshot")) {
            bridgeHandler.menuAction("nextScreenshot")
        }
        .disabled(!onScreens)

        Button(i18n.t("desktop.menu.view.previousScreenshot")) {
            bridgeHandler.menuAction("previousScreenshot")
        }
        .disabled(!onScreens)

        // Every card back to automatic placement; the route to Tidy that needs no
        // hover. Undoable with ⌘Z, so no confirm.
        Button(i18n.t("desktop.menu.view.tidy")) {
            bridgeHandler.menuAction("tidy")
        }
        .disabled(!(onScreens && bridgeHandler.screensArrangementCustom))

        Divider()

        // Radio-style pair: the active view mode carries a checkmark. A Toggle
        // inside a menu is the native idiom for "this option is on"; the set
        // closure ignores the new value and dispatches the action (the SPA owns
        // the state, mirrored back via `quotes-filter`). Tag filtering moved to
        // the tag sidebar (View ▸ Show Tags) — the old Filter by Tag item is gone.
        Toggle(i18n.t("desktop.menu.view.allQuotes"), isOn: Binding(
            get: { bridgeHandler.quotesViewMode == "all" },
            set: { _ in bridgeHandler.menuAction("allQuotes") }
        ))
        .disabled(bridgeHandler.commandTab != .quotes)

        Toggle(isOn: Binding(
            get: { bridgeHandler.quotesViewMode == "starred" },
            set: { _ in bridgeHandler.menuAction("starredQuotesOnly") }
        )) {
            Label(i18n.t("desktop.menu.view.starredQuotesOnly"), systemImage: "star")
        }
        .disabled(bridgeHandler.commandTab != .quotes)

        Divider()

        // Section of one. Bare title + checkmark, not a Turn On/Off verb swap:
        // the checkmark carries the state, so the label is the thing rather than
        // the act — matching the two items above, which is the register this menu
        // already has. `Turn On/Off` stays reserved for permissions that keep
        // working while you're not looking (Agent Access). No systemImage: the
        // radio pair above is the only item here carrying one. See
        // docs/design-focus-mode.md § Label and shortcut.
        //
        // Live on the lenses that define a recede transform — Quotes and, since
        // docs/design-focus-mode-signals.md, Signals — and dimmed elsewhere: a
        // live-but-inert menu item is worse than a dimmed one. Must agree with
        // the bare `z` route gate in useKeyboardShortcuts.ts, or the menu says
        // "unavailable" while the key still works. Adding a lens is a change to
        // both lists.
        Toggle(i18n.t("desktop.menu.view.focusMode"), isOn: Binding(
            get: { bridgeHandler.focusModeActive },
            set: { _ in bridgeHandler.menuAction("focusMode") }
        ))
        .keyboardShortcut("f", modifiers: [.command, .option])
        .disabled(!(bridgeHandler.commandTab.map(Self.focusModeTabs.contains) ?? false))

        // The Display settings, the same choices as the toolbar popover and sent the
        // same way (`menuAction` with a value; the SPA validates, saves and mirrors
        // back as `display-prefs`). One submenu so the View menu gains one row.
        // Density offers its three named stops; the slider's in-between values tick
        // none of them, as on the web menu. docs/design-display-preferences.md §10.6.
        Menu(i18n.t("common.toolbar.display")) {
            let prefs = bridgeHandler.displayPrefs
            Toggle(i18n.t("common.toolbar.displayColumns"), isOn: Binding(
                get: { prefs.layout == "columns" },
                set: { _ in bridgeHandler.menuAction("setDisplayLayout", payload: ["value": "columns"]) }
            ))
            Toggle(i18n.t("common.toolbar.displaySingleColumn"), isOn: Binding(
                get: { prefs.layout == "single" },
                set: { _ in bridgeHandler.menuAction("setDisplayLayout", payload: ["value": "single"]) }
            ))
            Divider()
            ForEach([("displayCompact", 0.0), ("displayNormal", 0.5), ("displaySpacious", 1.0)], id: \.0) { key, stop in
                Toggle(i18n.t("common.toolbar." + key), isOn: Binding(
                    get: { prefs.density == stop },
                    set: { _ in bridgeHandler.menuAction("setDisplayDensity", payload: ["value": stop]) }
                ))
            }
            Divider()
            Toggle(i18n.t("common.toolbar.displayBreakParagraphs"), isOn: Binding(
                get: { prefs.breaksOn },
                set: { _ in bridgeHandler.menuAction("setDisplayBreaks", payload: ["value": prefs.breaksOn ? "off" : "on"]) }
            ))
        }
        .disabled(!(bridgeHandler.commandTab.map(Self.displayTabs.contains) ?? false))

        Divider()

        // The transcript's sticky slot: the journey chain or the session
        // timeline, and how much timeline (docs/mockups/transcript-timeline-toggle.html).
        // The SPA owns the state (TranscriptTimelineStore) and mirrors it via
        // `timeline-state`; the web split control does the same two things.
        // Live only while a transcript with a timeline is on screen. No
        // shortcut: shortcuts are earned. The symbol pairs with Lucide
        // `gallery-horizontal` on the web (docs/design-icon-system.md).
        Button(i18n.t(bridgeHandler.timelineOn
                      ? "desktop.menu.view.hideSessionTimeline"
                      : "desktop.menu.view.showSessionTimeline"),
               systemImage: "timeline.selection") {
            bridgeHandler.menuAction("toggleSessionTimeline")
        }
        .disabled(!(bridgeHandler.canDispatch && bridgeHandler.timelineAvailable))

        Menu(i18n.t("desktop.menu.view.timelineDetail")) {
            // Radio-style, like All Quotes / Starred Quotes Only above: the
            // ticked detail is the SPA's, and picking one turns the timeline on.
            // A detail this session has no lanes for is dimmed, not removed: menus dim, never hide.
            ForEach(Self.timelineDetails) { detail in
                Toggle(i18n.t(detail.key), isOn: Binding(
                    get: { bridgeHandler.timelineLanes == detail.lanes },
                    set: { _ in bridgeHandler.menuAction("setSessionTimelineLanes", payload: ["lanes": detail.lanes]) }
                ))
                .disabled(detail.lanes > bridgeHandler.timelineMost)
            }
        }
        // Only Compact drawable is no choice: the whole submenu dims.
        .disabled(!(bridgeHandler.canDispatch && bridgeHandler.timelineAvailable) || bridgeHandler.timelineMost <= 2)

        // How the transcript became each quote (docs/design-quote-edits-view.md).
        // Off by default and not remembered; no shortcut. Live only while a
        // transcript is on screen. Parked behind a flag until the transcript can
        // draw it: a shipped row would do nothing.
        if BristlenoseFlags.quoteEdits {
            let quoteEditsLive = bridgeHandler.canDispatch && bridgeHandler.quoteEditsAvailable
            // `PanelToggle.labelKey`: a dimmed row reads "Show" whatever the mirror last
            // said, since off the transcript the mirrored `on` describes the page just left.
            Button(i18n.t(PanelToggle.labelKey(panel: "QuoteEdits",
                                               isOpen: bridgeHandler.quoteEditsOn,
                                               isAvailable: quoteEditsLive))) {
                bridgeHandler.menuAction("quoteEdits")
            }
            .disabled(!quoteEditsLive)
        }

        Divider()

        // ⌘R, as in Safari: the remedy for a part of the report that couldn't be
        // shown (the broken mark, PanelErrorBoundary), and for anything else that
        // looks wrong. `hasChannel`, not `canDispatch`: it hands the view to
        // WebKit and dispatches no JS, so it works on a status page too. Dimmed
        // while text is being edited, as the right-click item is withheld then
        // (ReportContextMenu.offersReload): a reload would drop the typed words.
        Button(i18n.t("desktop.menu.view.reloadReport"), systemImage: "arrow.clockwise") {
            bridgeHandler.reloadWebView()
        }
        .keyboardShortcut("r", modifiers: .command)
        .disabled(!bridgeHandler.hasChannel || !ReportContextMenu.offersReload(isEditing: bridgeHandler.isEditing))

        Divider()

        // `canDispatch`, not `isReady`: zoom is a capability, and `isReady` goes
        // true on the status page where `applyZoom` does not exist. See its note
        // on BridgeHandler. The clamp is deliberately NOT modelled here — the
        // level lives in the SPA's localStorage and is never mirrored back, so no
        // menu predicate can know it, and a further ⌘= at 200% is a bounded,
        // reversible, self-evident nothing.
        Button(i18n.t("desktop.menu.view.zoomIn"), systemImage: "plus.magnifyingglass") {
            bridgeHandler.menuAction("zoomIn")
        }
        .keyboardShortcut("=", modifiers: .command)
        .disabled(!bridgeHandler.canDispatch)

        Button(i18n.t("desktop.menu.view.zoomOut"), systemImage: "minus.magnifyingglass") {
            bridgeHandler.menuAction("zoomOut")
        }
        .keyboardShortcut("-", modifiers: .command)
        .disabled(!bridgeHandler.canDispatch)

        // ⌘0 — the platform's reset-zoom binding, and semantically identical to
        // WKWebView's own. Taking it here resolves the collision this file
        // previously worked around rather than creating one.
        Button(i18n.t("desktop.menu.view.actualSize")) {
            bridgeHandler.menuAction("actualSize")
        }
        .keyboardShortcut("0", modifiers: .command)
        .disabled(!bridgeHandler.canDispatch)
    }
}

// MARK: - Project menu

private struct ProjectMenuContent: View {
    @ObservedObject var bridgeHandler: BridgeHandler
    @ObservedObject var projectIndex: ProjectIndex
    @ObservedObject var i18n: I18n
    @FocusedValue(\.windowCommands) private var windowCommands

    /// Whether a folder is selected.
    private var hasFolder: Bool {
        !bridgeHandler.selectedFolderName.isEmpty
    }

    /// The single selected project, resolved by path — empty
    /// `selectedProjectPath` covers both no-selection and multi-selection
    /// (Rename's guard). Same path standardisation the badge identity uses.
    private var selectedProject: Project? {
        let path = bridgeHandler.selectedProjectPath
        guard !path.isEmpty else { return nil }
        return projectIndex.projects.first { AgentActivity.samePath($0.path, path) }
    }

    private var selectedProjectAccessOn: Bool { selectedProject?.agentAccess ?? false }

    private var selectedProjectCanShare: Bool {
        selectedProject.map {
            AgentAccessPolicy.canShare(
                $0, sessionCount: projectIndex.unanalysed[$0.id]?.sessionCount)
        } ?? false
    }

    /// Is there a window for this command to act in? Every item in this menu
    /// acts on the front window's sidebar selection, so all of them dim when no
    /// project window is frontmost — the same rule the View menu's Hide/Show
    /// Projects has followed since Stage 1. Composed with each item's own
    /// selection guard, which still reads app-global `BridgeHandler` state
    /// until Stage 3a makes it per-window.
    private func enabled(_ command: WindowCommand) -> Bool {
        command.isEnabled(hasKeyWindow: windowCommands != nil)
    }

    var body: some View {
        if hasFolder {
            // Folder-specific items
            Button(i18n.t("desktop.menu.folder.rename"), systemImage: "pencil") {
                windowCommands?.perform(.renameFolder)
            }
            .disabled(!enabled(.renameFolder))

            // Folder ▸ Archive withdrawn 20 Oct 2026 (R66) — same treatment as
            // `jumpToSelection` in the Find menu: it is not ungated, it is
            // unimplemented. Its action was an empty closure behind
            // `.disabled(true)` ("Phase 5"), so it sat dimmed on every folder,
            // always, which tells the researcher "not right now" when the truth
            // is "not in this build". Withdrawn rather than dimmed, because a
            // `.disabled` that will never go live is a lie that reads as
            // diligence. Blocking question: what archiving a study means (move
            // the folder? hide the row? keep the serve?) — there is no design.
            //
            // Restore is one block here plus a real handler; the
            // `desktop.menu.folder.archive` key is kept in all 21 locales so it
            // stays that. Twins: Project ▸ Archive below, and both sidebar
            // context menus. docs/design-desktop-menu-actions.md § Retired actions.
            //
            // Button(i18n.t("desktop.menu.folder.archive"), systemImage: "archivebox") {
            //     // a real handler
            // }

            Divider()

            Button(i18n.t("desktop.menu.folder.delete"), systemImage: "trash", role: .destructive) {
                // ⌘⌫ with a text field focused (a folder being renamed, the
                // search box) is the field's: delete to the start of the line.
                // The delete itself is undoable (R54), so it asks nothing.
                if TextEditingFocus.deleteToStartOfLine(invokedBy: NSApp.currentEvent) { return }
                windowCommands?.perform(.deleteFolder)
            }
            .keyboardShortcut(.delete, modifiers: .command)
            .disabled(!enabled(.deleteFolder))
        } else {
            // Project-specific items (or nothing selected)
            Button(i18n.t("desktop.menu.project.showInFinder"), systemImage: "folder") {
                let path = bridgeHandler.selectedProjectRevealablePath
                if !path.isEmpty {
                    NSWorkspace.shared.selectFile(nil, inFileViewerRootedAtPath: path)
                }
            }
            .keyboardShortcut("r", modifiers: [.command, .shift])
            .disabled(bridgeHandler.selectedProjectRevealablePath.isEmpty)

            // Show Transcripts in Finder — the menu twin of the export popover's
            // row, which was the only surface carrying it (the menu bar is the
            // canonical accessible one). Sits with Show in Finder because the
            // object is the same — the selected project's files, one level down.
            // `doc.text`, not a second `folder`, so two adjacent reveals don't
            // share a glyph.
            Button(i18n.t("desktop.menu.quotes.revealTranscripts"), systemImage: "doc.text") {
                windowCommands?.perform(.revealTranscripts)
            }
            .disabled(bridgeHandler.selectedProjectPath.isEmpty || !enabled(.revealTranscripts))

            Button(i18n.t("desktop.chrome.locate"), systemImage: "location.magnifyingglass") {
                windowCommands?.perform(.locateProject)
            }
            .disabled(
                (bridgeHandler.selectedProjectAvailable
                    && !bridgeHandler.selectedProjectNeedsFolderAccess)
                || !enabled(.locateProject))

            // HIG: every context-menu item is also reachable from the menu
            // bar. Turn On/Off Agent Access — the context menu's verb swap
            // (§3.6a). Opposite visibility rule to the context menu: menus
            // dim, context menus hide. Rename's single-selection guard, the
            // antenna on both label states, and deliberately NO keyboard
            // shortcut — exposure is a deliberate act, and accelerators are
            // for things fired without looking.
            Button(selectedProjectAccessOn
                       ? i18n.t("desktop.menu.project.turnOffAgentAccess")
                       : i18n.t("desktop.menu.project.turnOnAgentAccess"),
                   systemImage: "antenna.radiowaves.left.and.right") {
                if let project = selectedProject {
                    projectIndex.setAgentAccess(id: project.id, enabled: !project.agentAccess)
                }
            }
            .disabled(!selectedProjectCanShare)

            Button(i18n.t("desktop.menu.project.rename"), systemImage: "pencil") {
                windowCommands?.perform(.renameProject)
            }
            // Single-selection-only operation; receiver guards on `sole`.
            // `selectedProjectPath.isEmpty` covers both no-selection AND
            // multi-selection (cleared by applySelectionChange's default
            // branch). Indie-consensus: Finder/Notes/Mail/Things disable
            // Rename on multi-select rather than silently no-op.
            .disabled(bridgeHandler.selectedProjectPath.isEmpty || !enabled(.renameProject))

            // "Move to" submenu — lists all folders + "No Folder" for root.
            // Disabled on no-selection AND multi-selection for the same
            // reason as Rename — receiver guards on `sole`, so submenu
            // children would silently no-op (and that's especially bad in
            // a submenu, where the user has invested two clicks before
            // discovering the dead end).
            if !projectIndex.folders.isEmpty {
                Menu(i18n.t("desktop.menu.project.moveTo"), systemImage: "folder") {
                    Button(i18n.t("desktop.menu.project.noFolder")) {
                        windowCommands?.perform(.moveProject(toFolder: nil))
                    }

                    Divider()

                    ForEach(projectIndex.folders) { folder in
                        Button(folder.name) {
                            windowCommands?.perform(.moveProject(toFolder: folder.id))
                        }
                    }
                }
                .disabled(bridgeHandler.selectedProjectPath.isEmpty
                          || !enabled(.moveProject(toFolder: nil)))
            }

            // ⌘. is the canonical macOS Stop/Cancel; here it's the keyboard
            // accelerator for the row's hover-× and context-menu Stop (a run's or AutoCode's). Acts on
            // the sole-selected project; dimmed (not hidden) when it isn't
            // running, per menu-bar HIG (context menus hide instead).
            // "Stop AutoCode" when a running AutoCode pass is what it will stop (Phase 5a review;
            // the run, when there is one, wins, and keeps "Stop Analysis").
            Button(i18n.t(bridgeHandler.selectedProjectStopTarget.labelKey), systemImage: "stop.circle") {
                windowCommands?.perform(.stopProject)
            }
            // ⌘. only for the run's Stop Analysis: on Quotes the report binds ⌘. to the sidebars,
            // and Stop AutoCode must not take it there (`StopTarget.takesCommandPeriod`).
            .keyboardShortcut(bridgeHandler.selectedProjectStopTarget.takesCommandPeriod
                              ? KeyboardShortcut(".", modifiers: .command) : nil)
            .disabled(!bridgeHandler.selectedProjectCanStop || !enabled(.stopProject))

            // Routed natively (`windowCommands`), not through the web bridge —
            // it deletes a directory and spawns a subprocess, and the bridge
            // event it used to send had no listener anywhere in `frontend/src`.
            // Dims rather than hides, per menu-bar HIG; the context-menu twin
            // in `ProjectSidebarOutline.buildProjectMenu` hides instead.
            Button(i18n.t("desktop.menu.project.reAnalyse"), systemImage: "arrow.clockwise") {
                windowCommands?.perform(.reAnalyseProject)
            }
            .disabled(!bridgeHandler.selectedProjectIsAnalysed
                      || bridgeHandler.selectedProjectIsRunning
                      || !enabled(.reAnalyseProject))

            // Project ▸ Archive withdrawn 20 Oct 2026 (R66), with Folder ▸ Archive
            // above and for the same reason: unimplemented, not ungated. It
            // dispatched `menuAction("archive")`, which nothing in `frontend/src`
            // listens for, behind `.disabled(true)`. The
            // `desktop.menu.project.archive` key is kept in all 21 locales so
            // restoring is this block plus a real handler.
            //
            // Button(i18n.t("desktop.menu.project.archive"), systemImage: "archivebox") {
            //     bridgeHandler.menuAction("archive")  // no listener: add one first
            // }

            Divider()

            Button(i18n.t("desktop.menu.project.removeFromSidebar"), systemImage: "minus.circle") {
                // As Folder ▸ Delete: ⌘⌫ in a focused text field is the field's.
                if TextEditingFocus.deleteToStartOfLine(invokedBy: NSApp.currentEvent) { return }
                windowCommands?.perform(.removeFromSidebar)
            }
            .keyboardShortcut(.delete, modifiers: .command)
            // Dims while the selected project is running — the menu-bar half
            // of the rule the context menu answers by hiding.
            .disabled(bridgeHandler.selectedProjectIsRunning || !enabled(.removeFromSidebar))
        }
    }
}

// MARK: - Codes menu

private struct CodesMenuContent: View {
    @ObservedObject var bridgeHandler: BridgeHandler
    @ObservedObject var i18n: I18n

    // Every row routes through `menuAction`, and the listener lives in the
    // `CodebookV2` island — which mounts on the codebook lens only. This used
    // to read `.codebook || .quotes`, lighting the whole menu on a lens whose
    // listener is not mounted; the commands were dead there regardless, so the
    // dimming merely told the truth about it late.
    private var onLens: Bool {
        bridgeHandler.activeTab == .codebook && bridgeHandler.canDispatch
    }

    /// A group carries the cursor, AND no code inside it does. Focus, not
    /// selection — see `docs/design-codebook-focus.md`.
    ///
    /// The `!codebookTagFocused` half is load-bearing and was missing when this
    /// shipped. `focusCodebookTag` sets BOTH ids (a code's group is part of
    /// knowing where the code is), so `codebookGroupFocused` is true whenever a
    /// chip is focused — while the card deliberately withholds its wash in
    /// exactly that state, because one cursor should not paint twice. The two
    /// together lit Delete Code Group over a group with nothing on screen
    /// marking it as the target. "One cursor, not two" held for the wash and
    /// not for the state, and the menu reads the state.
    ///
    /// So the menu's enablement now follows what is VISIBLE, which is the only
    /// defensible rule for a command whose target the user cannot otherwise
    /// name. The cost is real and accepted: with a chip focused, New Code dims
    /// too, so adding a sibling code means clicking the card first. The
    /// alternative — a de-emphasised wash on the parent card, the
    /// `NSOutlineView` idiom — keeps all three live and is the better UI; it
    /// needs a second treatment that reads as *context* rather than *cursor*,
    /// which is a design decision rather than a gate, and is recorded as the
    /// next step rather than taken here.
    private var groupFocused: Bool {
        onLens && bridgeHandler.codebookGroupFocused && !bridgeHandler.codebookTagFocused
    }
    private var tagFocused: Bool { onLens && bridgeHandler.codebookTagFocused }

    var body: some View {
        // Creation needs no cursor, only a page that grows groups.
        Button(i18n.t("desktop.menu.codes.createCodeGroup"), systemImage: "folder.badge.plus") {
            bridgeHandler.menuAction("createCodeGroup")
        }
        .disabled(!(onLens && bridgeHandler.codebookCanCreateGroups))

        // A code is created INSIDE a group, so this one does need the cursor —
        // `createCodebookTag(name, groupId)` has no group to default to, which
        // is why it could not be wired before focus existed.
        Button(i18n.t("desktop.menu.codes.createCode"), systemImage: "tag") {
            bridgeHandler.menuAction("createCode")
        }
        .disabled(!(groupFocused && bridgeHandler.codebookGroupAcceptsTags))

        Divider()

        // No icons on these four, deliberately. The menu-icon audit already
        // flags `pencil` ×4 and `trash` ×3 as the thinning candidates; the
        // obvious glyphs here would take the bar to ×6 and ×5, on rows whose
        // labels are unambiguous. `docs/design-menu-icons.md`.
        Button(i18n.t("desktop.menu.codes.renameCodeGroup")) {
            bridgeHandler.menuAction("renameCodeGroup")
        }
        .disabled(!(groupFocused && bridgeHandler.codebookGroupEditable))

        Button(i18n.t("desktop.menu.codes.deleteCodeGroup")) {
            bridgeHandler.menuAction("deleteCodeGroup")
        }
        .disabled(!(groupFocused && bridgeHandler.codebookGroupEditable))

        Divider()

        // Gated on tag focus ALONE, not on `codebookGroupEditable`. Only a
        // `TagRow` can take tag focus, and a framework's tags do not render as
        // one — while `Uncategorised` reports `editable: false` (its group
        // cannot be renamed) and its codes are renameable. Reusing the group
        // flag here would dim Rename Code over chips the card lets you click.
        Button(i18n.t("desktop.menu.codes.renameCode")) {
            bridgeHandler.menuAction("renameCode")
        }
        .disabled(!tagFocused)

        Button(i18n.t("desktop.menu.codes.deleteCode")) {
            bridgeHandler.menuAction("deleteCode")
        }
        .disabled(!tagFocused)

        Divider()

        Button(i18n.t("desktop.menu.codes.browseCodebooks"), systemImage: "books.vertical") {
            bridgeHandler.menuAction("browseCodebooks")
        }
        .disabled(!onLens)

        // ONE row whose verb swaps, not two rows and not a checkmark — the
        // Turn On/Off Agent Access idiom (`design-mcp-extension.md` §3.6a). It
        // mirrors the detail page's own button, including its predicate: the
        // floor and Sentiment can be neither installed nor uninstalled (D20),
        // which reaches here as `codebookInstallable` rather than being
        // re-derived. Replaces `importFramework`/`removeFramework`, which named
        // a concept ("framework") the lens stopped using.
        if bridgeHandler.codebookInstalled {
            Button(i18n.t("desktop.menu.codes.uninstallCodebook"), systemImage: "minus.circle") {
                bridgeHandler.menuAction("uninstallCodebook")
            }
            .disabled(!(onLens && bridgeHandler.codebookInstallable))
        } else {
            Button(i18n.t("desktop.menu.codes.installCodebook"), systemImage: "square.and.arrow.down") {
                bridgeHandler.menuAction("installCodebook")
            }
            .disabled(!(onLens && bridgeHandler.codebookInstallable))
        }
    }
}

// MARK: - View ▸ Next/Previous, following the lens

/// View ▸ Next/Previous: screens on Screens, questions on Discussion, dimmed
/// elsewhere — replaced, not hidden, like the ⌘⌥L row. It reads as Screen while
/// dimmed. The web side answers the actions (`ScreensLens`, `DiscussionLens`).
enum LensStep {
    static func isEnabled(tab: Tab?) -> Bool { tab == .screens || tab == .discussion }

    static func labelKey(tab: Tab?, next: Bool) -> String {
        let noun = tab == .discussion ? "Question" : "Screen"
        return "desktop.menu.view.\(next ? "next" : "previous")\(noun)"
    }

    static func action(tab: Tab?, next: Bool) -> String {
        "\(next ? "next" : "previous")\(tab == .discussion ? "Question" : "Screen")"
    }
}

// MARK: - Quotes menu

private struct QuotesMenuContent: View {
    @ObservedObject var bridgeHandler: BridgeHandler
    @ObservedObject var i18n: I18n
    /// The Notebook lens, in progress (BristlenoseFlags.notebookLens).
    @AppStorage(BristlenoseFlags.notebookLensKey)
    private var notebookLens: Bool = BristlenoseFlags.notebookLensDefault
    @FocusedValue(\.windowCommands) private var windowCommands

    /// `commandTab`, not `activeTab`: every item here dispatches through
    /// `menuAction`, and the report's mirrors outlive a dead sidecar (R70).
    private var onQuotesTab: Bool {
        bridgeHandler.commandTab == .quotes
    }

    /// A lens that shows quote cards, so Star, Hide, Tag, Reveal, Play and
    /// Next/Previous act on the selected card there too (the owner, 15 Oct
    /// 2026: "I would expect star and hide and tag to work the same"). Screens
    /// and Discussion draw the shared QuoteCard (Discussion since 19 Oct 2026).
    /// The web side acts only on a card the lens renders (`useKeyboardShortcuts`
    /// scopedFocus), never on a cursor left over from Quotes. Export and
    /// selection-extend stay on Quotes.
    private var onCardLens: Bool {
        let tab = bridgeHandler.commandTab
        return tab == .quotes || tab == .screens || tab == .discussion
    }

    private var hasFocus: Bool {
        onCardLens && bridgeHandler.focusedQuoteId != nil
    }

    private var hasSelection: Bool {
        onCardLens && bridgeHandler.selectedQuoteCount > 0
    }

    /// Star / Hide / Apply-Last-Tag act on the selection *or* the focused quote
    /// (the same `selection || focused` target the click and `s`/`h`/`r` keys
    /// use). ⌘A produces a selection with no focused quote, so gating these on
    /// `hasFocus` alone would wrongly disable them right after Select All.
    private var hasTarget: Bool {
        hasFocus || hasSelection
    }

    /// Star command label — flips Star⇄Unstar to match the click/`s`-key intent
    /// (unstar when the target set is all-starred), and carries the selection
    /// count when acting on a multi-selection ("Star 3 Quotes"), mirroring the
    /// Copy Quotes scope labels. Falls back to the plain verb for a single
    /// focused quote.
    private var starLabel: String {
        let base = bridgeHandler.starActionIsUnstar ? "unstar" : "star"
        let count = bridgeHandler.selectedQuoteCount
        if count > 0 {
            return i18n.plural("desktop.menu.quotes.\(base)Count", count: count)
        }
        return i18n.t("desktop.menu.quotes.\(base)")
    }

    /// Star glyph, flipped in step with `starLabel`. The icon previews the
    /// *result*, not the negation of it: "Star" shows the filled star the
    /// quote is about to get; "Unstar" shows the open star it reverts to.
    /// (`star.slash` would read as "starring is disabled" — wrong meaning.)
    private var starSymbol: String {
        bridgeHandler.starActionIsUnstar ? "star" : "star.fill"
    }

    /// Apply-last-tag label — names the tag when one has been applied this
    /// session ("Apply “usability”"); otherwise the generic verb (and the item
    /// is disabled, since there's nothing to repeat).
    private var applyLastTagLabel: String {
        if let name = bridgeHandler.lastTagName {
            return i18n.t("desktop.menu.quotes.applyTagNamed", ["name": name])
        }
        return i18n.t("desktop.menu.quotes.applyLastTag")
    }

    var body: some View {
        Button(starLabel, systemImage: starSymbol) {
            bridgeHandler.menuAction("star")
        }
        .disabled(!hasTarget)

        Button(i18n.t("desktop.menu.quotes.hide"), systemImage: "eye.slash") {
            bridgeHandler.menuAction("hide")
        }
        .disabled(!hasTarget)

        // The notebook (docs/design-notebook.md §13): the card's toggle and `n`.
        // The title says what it will do, as Star⇄Unstar does; the SPA says
        // which (`notebook-action-state`). Show in Notebook opens the lens on
        // the focused quote's block.
        if notebookLens {
            Button(
                i18n.t(bridgeHandler.notebookActionRemoves ? "notebook.removeFromNotebook" : "notebook.addToNotebook"),
                systemImage: bridgeHandler.notebookActionRemoves ? "text.book.closed" : "text.book.closed.fill"
            ) {
                bridgeHandler.menuAction("toggleNotebook")
            }
            .disabled(!hasTarget)

            Button(i18n.t("notebook.showInNotebook"), systemImage: "arrow.right.circle") {
                bridgeHandler.menuAction("showInNotebook")
            }
            .disabled(!hasFocus || !bridgeHandler.focusedQuoteInNotebook)
        }

        // Add Tag opens the tag input on the focused quote specifically, so it
        // stays focus-gated (unlike the bulk-capable Star/Hide/Apply above).
        Button(i18n.t("desktop.menu.quotes.addTag"), systemImage: "tag") {
            bridgeHandler.menuAction("addTag")
        }
        .disabled(!hasFocus)

        Button(applyLastTagLabel, systemImage: "tag.fill") {
            bridgeHandler.menuAction("applyLastTag")
        }
        .disabled(!hasTarget || bridgeHandler.lastTagName == nil)

        Button(i18n.t("desktop.menu.quotes.revealInTranscript"), systemImage: "doc.text.magnifyingglass") {
            bridgeHandler.menuAction("revealInTranscript")
        }
        .disabled(!hasFocus)

        // The quote card's right-click offers the same (docs/design-webview-
        // context-menu.md D9). A plain item: SwiftUI menus have no Option
        // alternates, so it cannot hide under Show in Transcript.
        Button(i18n.t("desktop.menu.context.openTranscriptInNewWindow"), systemImage: "macwindow.badge.plus") {
            bridgeHandler.menuAction("openTranscriptInNewWindow")
        }
        .disabled(!hasFocus)

        Button(i18n.t("desktop.menu.quotes.playPause"), systemImage: "play") {
            bridgeHandler.menuAction("playPause")
        }
        .disabled(!onCardLens)

        Divider()

        Button(i18n.t("desktop.menu.quotes.nextQuote")) {
            bridgeHandler.menuAction("nextQuote")
        }
        .disabled(!onCardLens)

        Button(i18n.t("desktop.menu.quotes.previousQuote")) {
            bridgeHandler.menuAction("previousQuote")
        }
        .disabled(!onCardLens)

        Divider()

        Button(i18n.t("desktop.menu.quotes.extendSelectionDown")) {
            bridgeHandler.menuAction("extendSelectionDown")
        }
        .disabled(!onQuotesTab)

        Button(i18n.t("desktop.menu.quotes.extendSelectionUp")) {
            bridgeHandler.menuAction("extendSelectionUp")
        }
        .disabled(!onQuotesTab)

        Button(i18n.t("desktop.menu.quotes.toggleSelection")) {
            bridgeHandler.menuAction("toggleSelection")
        }
        .disabled(!onCardLens)

        Button(i18n.t("desktop.menu.quotes.clearSelection")) {
            bridgeHandler.menuAction("clearSelection")
        }
        .disabled(!hasSelection)

        Divider()

        // Export — mirrors the toolbar export popover so every export action has
        // a keyboard- and VoiceOver-reachable path (the popover is a convenience;
        // the menu bar is the canonical, accessible surface). Native submenus
        // give scope/format pickers proper keyboard nav + VoiceOver for free.
        // TODO: surface the global Anonymise toggle here too (needs a shared
        // persisted-flag decision) and retire the legacy copyAsCSV item below.
        Menu(i18n.t("desktop.menu.quotes.copyQuotes"), systemImage: "doc.on.clipboard") {
            Button(i18n.t("desktop.menu.quotes.copyScopeAll",
                          ["count": String(bridgeHandler.totalQuoteCount)])) {
                bridgeHandler.menuAction("copyQuotes", payload: ["scope": "all"])
            }
            Button(i18n.t("desktop.menu.quotes.copyScopeSelected",
                          ["count": String(bridgeHandler.selectedQuoteCount)])) {
                bridgeHandler.menuAction("copyQuotes", payload: ["scope": "selected"])
            }
            .disabled(bridgeHandler.selectedQuoteCount == 0)
            Button(i18n.t("desktop.menu.quotes.copyScopeStarred",
                          ["count": String(bridgeHandler.starredQuoteCount)])) {
                bridgeHandler.menuAction("copyQuotes", payload: ["scope": "starred"])
            }
            .disabled(bridgeHandler.starredQuoteCount == 0)
        }
        .disabled(!onQuotesTab)

        Menu(i18n.t("desktop.menu.quotes.saveSpreadsheet"), systemImage: "tablecells") {
            Button(i18n.t("desktop.menu.quotes.formatCSV")) {
                bridgeHandler.menuAction("saveSpreadsheet", payload: ["format": "csv"])
            }
            Button(i18n.t("desktop.menu.quotes.formatXLSX")) {
                bridgeHandler.menuAction("saveSpreadsheet", payload: ["format": "xlsx"])
            }
        }
        .disabled(!onQuotesTab)

        Button(i18n.t("desktop.menu.quotes.extractClips"), systemImage: "film") {
            bridgeHandler.menuAction("extractClips")
        }
        .disabled(!onQuotesTab)

        // A setting that Extract Video Clips reads: each video clip also gets a
        // "(subtitled)" copy with the subtitles in its pixels, for slides. The
        // SPA owns it (the Export menu carries the same checkbox); the checkmark
        // is its mirror, and the toggle is dispatched back rather than set here.
        Toggle(i18n.t("desktop.menu.quotes.burnSubtitles"), isOn: Binding(
            get: { bridgeHandler.burnSubtitlesInClips },
            set: { _ in bridgeHandler.menuAction("toggleBurnSubtitles") }
        ))
        .disabled(!onQuotesTab)

        // Send to Miro — the toolbar export popover's Miro row is its twin, on
        // the same gate. Any tab (it uploads the project's quotes), but dimmed
        // without the key window's own report server, which the sheet needs
        // (R62): `reportServerPort` rides the window's bridge, never the menu
        // bar's fronted serve. Presents the native MiroSheet (ContentView owns the .sheet).
        // Lives HERE, not in File: Miro exports quotes, and File carries the
        // whole-report export. (Briefly moved to File on 28 Jul 2026 and moved
        // straight back — recorded so it isn't "tidied" there again.)
        Button(i18n.t("common.miro.menuLabel")) {
            windowCommands?.perform(.showMiro)
        }
        .disabled(!MiroSheet.offered(hasKeyWindow: windowCommands != nil,
                                     runningPort: bridgeHandler.reportServerPort))

        // Send to FigJam — the board file for the FigJam plugin; the native
        // FigJamSheet, which ContentView owns. Behind
        // `BristlenoseFlags.figjamExport` (on), so absent rather than dimmed
        // when parked: it is not a command that is unavailable here, it is one
        // that does not exist.
        if BristlenoseFlags.figjamExport {
            Button(i18n.t("common.figjam.menuLabel")) {
                windowCommands?.perform(.showFigJam)
            }
            .disabled(!FigJamSheet.offered(hasKeyWindow: windowCommands != nil,
                                           runningPort: bridgeHandler.reportServerPort))
        }

        Divider()

        Button(i18n.t("desktop.menu.quotes.copyAsCSV"), systemImage: "doc.on.clipboard") {
            bridgeHandler.menuAction("copyAsCSV")
        }
        .disabled(!hasSelection)
    }
}

// MARK: - Video menu

private struct VideoMenuContent: View {
    @ObservedObject var bridgeHandler: BridgeHandler
    @ObservedObject var i18n: I18n
    /// Redraws this section when the key window changes.
    @ObservedObject var keyWindow: KeyWindowWatcher

    /// The popout player is the key window.
    private var playerInFront: Bool {
        _ = keyWindow.keyWindowNumber
        return PopoutOwners.owner(of: NSApp.keyWindow) === bridgeHandler
    }

    /// `canDispatch` too: `hasPlayer` is the report's mirror and keeps its last
    /// value when the sidecar dies, while every command here is a `menuAction`
    /// (R70).
    private var active: Bool { bridgeHandler.canDispatch && bridgeHandler.hasPlayer }

    /// The player's keys, shown — and bound — only while the player is in
    /// front. Bare keys on a menu item are taken before any view sees them, so
    /// with the report in front ← → would stop moving through quotes and Space
    /// would stop typing spaces. The player has no text to type into. Chosen
    /// 29 Sep 2026: ← → 5 s and ⌥← ⌥→ 30 s (QuickTime's arrows, the player's
    /// own jumps), YouTube's ⇧, ⇧. for speed and C for subtitles (no Mac
    /// player has a well-known key for them), Space, and fn-F for full screen
    /// like the rest of the app. Volume has the Mac's own keys. player.html
    /// binds the same keys for the browser.
    private func key(_ shortcut: KeyboardShortcut) -> KeyboardShortcut? {
        playerInFront ? shortcut : nil
    }

    var body: some View {
        Button(bridgeHandler.playerPlaying
               ? i18n.t("desktop.menu.video.pause")
               : i18n.t("desktop.menu.video.play"),
               systemImage: bridgeHandler.playerPlaying ? "pause" : "play") {
            bridgeHandler.menuAction("playPause")
        }
        .keyboardShortcut(key(KeyboardShortcut(.space, modifiers: [])))
        .disabled(!active)

        Divider()

        Button(i18n.t("desktop.menu.video.skipForward5"), systemImage: "goforward.5") {
            bridgeHandler.menuAction("skipForward5")
        }
        .keyboardShortcut(key(KeyboardShortcut(.rightArrow, modifiers: [])))
        .disabled(!active)

        Button(i18n.t("desktop.menu.video.skipBack5"), systemImage: "gobackward.5") {
            bridgeHandler.menuAction("skipBack5")
        }
        .keyboardShortcut(key(KeyboardShortcut(.leftArrow, modifiers: [])))
        .disabled(!active)

        Button(i18n.t("desktop.menu.video.skipForward30"), systemImage: "goforward.30") {
            bridgeHandler.menuAction("skipForward30")
        }
        .keyboardShortcut(key(KeyboardShortcut(.rightArrow, modifiers: .option)))
        .disabled(!active)

        Button(i18n.t("desktop.menu.video.skipBack30"), systemImage: "gobackward.30") {
            bridgeHandler.menuAction("skipBack30")
        }
        .keyboardShortcut(key(KeyboardShortcut(.leftArrow, modifiers: .option)))
        .disabled(!active)

        Divider()

        Button(i18n.t("desktop.menu.video.speedUp"), systemImage: "forward") {
            bridgeHandler.menuAction("speedUp")
        }
        .keyboardShortcut(key(KeyboardShortcut(".", modifiers: .shift)))
        .disabled(!active)

        Button(i18n.t("desktop.menu.video.slowDown"), systemImage: "backward") {
            bridgeHandler.menuAction("slowDown")
        }
        .keyboardShortcut(key(KeyboardShortcut(",", modifiers: .shift)))
        .disabled(!active)

        Button(i18n.t("desktop.menu.video.normalSpeed"), systemImage: "gauge.medium") {
            bridgeHandler.menuAction("normalSpeed")
        }
        .disabled(!active)

        Divider()

        Button(i18n.t("desktop.menu.video.volumeUp"), systemImage: "speaker.wave.3") {
            bridgeHandler.menuAction("volumeUp")
        }
        .disabled(!active)

        Button(i18n.t("desktop.menu.video.volumeDown"), systemImage: "speaker.wave.1") {
            bridgeHandler.menuAction("volumeDown")
        }
        .disabled(!active)

        Button(i18n.t("desktop.menu.video.mute"), systemImage: "speaker.slash") {
            bridgeHandler.menuAction("mute")
        }
        .disabled(!active)

        // After the sound, before the window commands — what you hear, then
        // what you read, as QuickTime groups it. A preference, not a player
        // command: live whenever the report can hear it, so subtitles can be
        // switched on before the player opens. The SPA owns the setting; this
        // checkmark mirrors `subtitle-prefs`.
        Toggle(i18n.t("desktop.menu.video.subtitles"), isOn: Binding(
            get: { bridgeHandler.playerSubtitlesOn },
            set: { _ in bridgeHandler.menuAction("toggleSubtitles") }
        ))
        .keyboardShortcut(key(KeyboardShortcut("c", modifiers: [])))
        .disabled(!bridgeHandler.canDispatch)

        Divider()

        // Run in the player page itself, not relayed through the report:
        // picture in picture is refused without a user gesture, and a
        // postMessage from another window isn't one. A constant script, no
        // interpolation.
        Button(i18n.t("desktop.menu.video.pictureInPicture"), systemImage: "pip.enter") {
            if let player = PopoutOwners.window(ownedBy: bridgeHandler)?.contentView as? WKWebView {
                player.evaluateJavaScript("window.bristlenosePlayer && window.bristlenosePlayer.togglePip()")
            } else {
                bridgeHandler.menuAction("pictureInPicture")
            }
        }
        .disabled(!active)

        // The player window's own full screen, as fn-F gives every other
        // window — not the page's element full screen, which kept the title
        // bar's world behind it. View ▸ Enter Full Screen carries the same
        // keys and does the same thing to the key window; this row says so.
        Button(i18n.t("desktop.menu.video.fullscreen"), systemImage: "arrow.up.left.and.arrow.down.right") {
            if let window = PopoutOwners.window(ownedBy: bridgeHandler) {
                window.toggleFullScreen(nil)
            } else {
                bridgeHandler.menuAction("fullscreen")
            }
        }
        .keyboardShortcut(key(KeyboardShortcut("f", modifiers: .function)))
        .disabled(!active)
    }
}

// MARK: - Help menu

private struct HelpMenuContent: View {
    @ObservedObject var bridgeHandler: BridgeHandler
    @ObservedObject var i18n: I18n
    @FocusedValue(\.windowCommands) private var windowCommands
    @Environment(\.openWindow) private var openWindow

    var body: some View {
        // Help, Keyboard Shortcuts, and Acknowledgements open external pages in
        // the browser — the in-app Help modal is retired ("Help opens browser
        // docs"). They don't route through the web bridge, so they work whether
        // or not the SPA is mounted (e.g. on the status page after a failed run).
        Button(i18n.t("desktop.menu.help.bristlenoseHelp"), systemImage: "questionmark.circle") {
            Self.open("https://bristlenose.app/docs/")
        }
        .keyboardShortcut("?", modifiers: .command)

        // Opens (or brings forward) the Welcome window — the only opener it has,
        // because Welcome is help (Model 2, docs/design-welcome-screen.md). No
        // shortcut: a rare, unmemorable destination (the deliberate no-⌘⇧1 call).
        // Always enabled — it needs no main window — and it leaves every main
        // window's selection, and the show-at-launch setting, exactly as they are.
        // Its label is the window's title, `chrome.welcomeTitle`.
        Button(i18n.t("desktop.chrome.welcomeTitle")) {
            openWindow(id: WelcomeWindow.id)
        }

        Button(i18n.t("desktop.menu.help.keyboardShortcuts")) {
            Self.open("https://bristlenose.app/docs/keyboard-shortcuts.html")
        }

        Divider()

        // Always shown, in every build: Guideline 5.1.1(i) wants the privacy
        // policy reachable in the app, and the Terms go with it. This is the
        // app's only unconditional privacy link, and its shape (top level, no
        // `if`/`#if`, no modifiers) is pinned by tests/test_help_menu_privacy_link.py.
        Button(i18n.t("desktop.menu.help.privacyPolicy")) {
            Self.open("https://bristlenose.app/privacy.html")
        }
        Button(i18n.t("desktop.menu.help.termsOfUse")) {
            Self.open("https://bristlenose.app/terms.html")
        }

        Button(i18n.t("desktop.menu.help.releaseNotes")) {
            Self.open("https://bristlenose.app/docs/changelog.html")
        }

        // Opens ONE native FeedbackSheet (R82), with the live-serve config or
        // the serve-free `.serverless` fallback when no project is selected:
        //   - a project window in front: that window;
        //   - its popout player in front: the report window that owns it;
        //   - neither (Settings, the Welcome window, no window): the fallback
        //     broadcast, which exactly one project window claims; with none
        //     open to claim it, a project window opens and takes it.
        // So the item never dims, never goes dead, and never opens two.
        Button(i18n.t("desktop.menu.help.sendFeedback")) {
            if let windowCommands {
                windowCommands.perform(.showFeedback)
            } else if bridgeHandler !== BridgeHandler.unattached {
                bridgeHandler.requestFeedback()
            } else if !bridgeHandler.openFeedback() {
                openWindow(id: "main")
            }
        }

        Divider()

        // Native, like every other URL-opening item in this menu. It was the
        // last one still routed through the bridge, and `menuAction` opens with
        // `guard let webView` — `webView` is a *weak* ref, so with no project
        // selected the WebView is deallocated and the call was dropped to the
        // log. On the Welcome screen the item did nothing at all.
        Button(i18n.t("desktop.menu.help.blog")) {
            Self.open("https://blog.bristlenose.app")
        }

        Button(i18n.t("desktop.menu.help.acknowledgements")) {
            Self.open("https://github.com/cassiocassio/bristlenose/blob/main/ACKNOWLEDGEMENTS.md")
        }
    }

    /// Open an external URL in the system browser, scheme-guarded (defence in
    /// depth — this is the native sink, so it doesn't pass through WebView's
    /// navigation allowlist).
    private static func open(_ string: String) {
        guard let url = URL(string: string),
              let scheme = url.scheme?.lowercased(),
              scheme == "https" || scheme == "http" else { return }
        NSWorkspace.shared.open(url)
    }
}
