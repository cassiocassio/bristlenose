import OSLog
import SwiftUI
import UserNotifications

private let appLog = Logger(subsystem: "app.bristlenose", category: "app")

/// App-lifecycle hooks: launch provenance, the appearance seam, and the
/// Dock-icon reopen. Sidecar teardown on quit is *not* here — `ServeManager`
/// observes termination itself, because it owns the process.
final class AppDelegate: NSObject, NSApplicationDelegate {
    /// Before any window exists: SwiftUI names each window's split-view
    /// autosave as it builds the window, and AppKit restores the stored column
    /// width at that moment, so a stored width can only be corrected before
    /// it. Proven across two launches (`SidebarRealWindowProbeTests` p04/p05).
    /// See `SidebarAutosaveMigration`.
    func applicationWillFinishLaunching(_ notification: Notification) {
        SidebarAutosaveMigration.run()
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        MainActor.assumeIsolated { PerfSignpost.begin(.launchToReady) }
        // Symmetry with the existing `Mode:` line in ServeManager — this one
        // captures provenance facts known at *build* time so support sessions
        // can disambiguate Debug vs Release archives even when the screenshot
        // doesn't include the diagnostic footer. Sidecar mode is appended
        // when ServeManager finishes its own resolve, so emit "?" here and
        // let the per-launch ServeManager line carry the sidecar slot.
        appLog.info("BuildInfo: \(BuildInfo.current.oneLine(sidecar: "?"), privacy: .public)")
        appLog.info("Sidebar: \(SidebarScope.current.summary, privacy: .public)")

        // One seam for light/dark. Every window, panel, alert, menu and popover
        // the app creates inherits `NSApp.appearance` — so no individual surface
        // has to apply the Settings ▸ Appearance preference itself. See
        // `AppAppearance`. AppKit calls this delegate method on the main thread.
        MainActor.assumeIsolated { AppAppearance.beginApplying() }

        // The run-finished banner. The notification delegate must exist before
        // this method returns: a banner entry outlives the app, and a click on
        // one relaunches us and delivers its response to whatever delegate is
        // there by then.
        UNUserNotificationCenter.current().delegate = RunBannerNotificationDelegate.shared

        // The expired-alpha `.dmg` block is presented by `AlphaExpiryFlow` as
        // SwiftUI modals over the (serve-less) main window — see ContentView's
        // `.alphaExpiryFlow(...)`. Serve is refused by `ServeManager.start()`'s
        // AlphaBuild guard, so nothing runs behind them. No-op off the alpha
        // channel.
    }

    /// Opens a project window. Set once at launch by the App scene, which is
    /// where `openWindow` is reachable from.
    @MainActor var openProjectWindow: (() -> Void)?

    /// Whether this launch has already decided about the Welcome window. The first
    /// main window to appear decides; ⌥⌘N, a Dock reopen or a restored second
    /// window must not open Welcome again — it opens at launch only.
    @MainActor var welcomeOfferedThisLaunch = false

    /// Clicking the Dock icon with no project window open.
    ///
    /// Until 16 Aug 2026 this did nothing: `Window ▸ Bristlenose` was the only
    /// way back, and it has since become `File ▸ New Window`. The menu bar
    /// outlives windows, so that item is still reachable from an empty state —
    /// but the Dock icon is where a Mac user reaches first, and an app that
    /// ignores a click on it reads as hung.
    ///
    /// Asks the roster rather than trusting AppKit's `hasVisibleWindows`, which
    /// counts Settings and the Import window too and would answer "yes, there's
    /// a window" when there is nothing to come back to.
    func applicationShouldHandleReopen(
        _ sender: NSApplication, hasVisibleWindows flag: Bool
    ) -> Bool {
        MainActor.assumeIsolated {
            if !WindowRoster.shared.hasProjectWindow {
                openProjectWindow?()
            }
        }
        return true
    }

    /// Responder-chain entry point for opening Settings. The web bridge
    /// (`BridgeHandler` "open-settings") calls
    /// `NSApp.sendAction(Selector(("showSettingsWindow:")), to: nil, ...)`,
    /// which the SwiftUI `Settings {}` scene used to answer. Now that Settings
    /// is an AppKit `SettingsWindowController`, the app delegate answers it —
    /// so that call site needs no change.
    ///
    /// It is the only one left. Everything with a pane in mind deep-links
    /// instead, via `SettingsWindow.shared.show(pane:)` — the out-of-credit
    /// pill and the welcome "Setup →" to `.llm`, Connect an Agent… to
    /// `.mcpAgents` — because this entry point cannot name a pane.
    @MainActor
    @objc func showSettingsWindow(_ sender: Any?) {
        SettingsWindow.shared.show()
    }

    /// ⌘Q, Dock ▸ Quit and logout. Saves an API key pasted into Settings and not
    /// yet committed, then quits; the run and serve teardown stays on
    /// `willTerminate`, which follows the reply. See `APIKeyQuitSave`.
    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        MainActor.assumeIsolated {
            APIKeyQuitSave.shared.shouldTerminate { sender.reply(toApplicationShouldTerminate: $0) }
        }
    }
}

@main
struct BristlenoseApp: App {
    /// True only in a Debug launch that names a screenshot scene.
    static var screenshotSceneActive: Bool {
        #if DEBUG
        return ScreenshotScene.active != nil
        #else
        return false
        #endif
    }
    @NSApplicationDelegateAdaptor(AppDelegate.self) var appDelegate

    /// Handed to the app delegate so a Dock-icon click can open a window when
    /// none is open. `openWindow` is a scene affordance, so this is the only
    /// place that can reach it on the delegate's behalf.
    @Environment(\.openWindow) private var openWindow

    // State lifted from ContentView so .commands and .onReceive can access them.

    /// One serve per project (Stage 3b). Injected alongside `serveManager`
    /// rather than replacing it: the fleet is live and observable, but until
    /// `ContentView` derives its manager from it (§1a-ter A3, which turns
    /// `serveManager` optional) the app still runs the single manager above.
    ///
    /// Additive on purpose. The migration re-derives `applySelectionChange`
    /// from a different premise — a window changing study *observes a different
    /// manager* rather than switching one — and that is a re-write, not a
    /// line-by-line move. Landing the fleet first means the crossing is one
    /// well-scoped change with everything under it already proven.
    @StateObject private var serveFleet = ServeFleet(screenReading: .shared)

    /// Holds the prefs/consent observer that fans out to every sidecar.
    @State private var prefsFanOut: (any NSObjectProtocol)?
    /// Holds the agent-access observer that designates the exposed study.
    @State private var agentAccessFanOut: (any NSObjectProtocol)?
    @State private var standbyScheduled = false
    #if DEBUG
    @StateObject private var projectIndex = ProjectIndex(fileURL: ScreenshotScene.active?.projectsIndexURL)
    #else
    @StateObject private var projectIndex = ProjectIndex()
    #endif

    /// Owns the single import window's store. App-level rather than
    /// scene-level: one window globally (§9), so one store, or two windows
    /// would race for the same destination with two tick sets.
    @StateObject private var cloudImport = CloudImportCoordinator()
    @StateObject private var pipelineRunner = PipelineRunner()
    /// The subscription (App Store channel only; holds no store elsewhere).
    @StateObject private var subscriptionGate = SubscriptionGate()
    /// The run-finished banner's decision-maker. Held here so the runner's weak
    /// reference stays valid; built once the app's `i18n` exists (see `.task`).
    @State private var runBannerCoordinator: RunBannerCoordinator?
    /// Watches what AppKit cannot say: display asleep, screen locked.
    @State private var screenState = ScreenState()
    @StateObject private var volumeWatcher = VolumeWatcher()
    @StateObject private var removalStore = UndoableRemovalStore()
    @StateObject private var copyMachinery = CopyMachinery()
    // Ambient local-model pull (Beat 3). Owned at app level so the download
    // survives the consent sheet's dismissal and surfaces in the toolbar pill.
    @StateObject private var ollamaDownload = OllamaDownloadModel.shared
    /// The daily news check (`docs/private/design-news-and-counts.md`). One per
    /// app, like the fleet: its single-flight guard is what stops a launch and
    /// a wake from both sending `first=1`. Handed to the Welcome window (items,
    /// once per window) and Settings ▸ General (the two switches).
    @StateObject private var newsFetcher = NewsFetcher(world: NewsFetcher.productionWorld())
    /// Wake and activation observers that ask the fetcher whether a check is
    /// due. Registered once per process; never a timer.
    @State private var newsObservers: [any NSObjectProtocol] = []
    @StateObject private var i18n: I18n = {
        let i = I18n()
        if let dir = I18n.findLocalesDirectory() {
            i.configure(localesDirectory: dir)
        }
        return i
    }()

    /// Active palette (Settings ▸ Appearance ▸ Palette). Read here so a
    /// palette-aware `.tint` can propagate through every Scene — otherwise
    /// SwiftUI `.tint` / `.foregroundStyle(.tint)` consumers resolve to
    /// `AccentColor.colorset` (system blue) even under Edo, producing a
    /// visible seam between the sidebar chrome accent and the Edo palette.
    @AppStorage("palette") private var palette: String = "default"

    /// Palette accent as a SwiftUI `Color`, resolved via the asset catalogue
    /// so Xcode picks the Any/Dark variant per effective appearance.
    private var paletteAccent: Color {
        Color(SidebarPalette.assetName(.accent, palette: palette))
    }

    var body: some Scene {
        // `id` is what `File ▸ New Window` (⌥⌘N) and the Dock-icon reopen both
        // open — `openWindow(id:)` against a `WindowGroup` spawns a window,
        // which is what both of them want.
        WindowGroup(id: "main", for: WindowSeed.self) { $seed in
            // The BINDING, not a snapshot. A window that switches study must
            // write the new one back, or restoration returns it to the study it
            // was *opened* on rather than the one it was showing.
            ContentView(seed: $seed)
                .frame(minWidth: SidebarAutoCollapse.windowMinWidth, minHeight: 500)
                .environmentObject(serveFleet)
                .environmentObject(projectIndex)
                .environmentObject(pipelineRunner)
                .environmentObject(subscriptionGate)
                .environmentObject(removalStore)
                .environmentObject(copyMachinery)
                // The main window reads this so a sidebar row can show a cloud
                // batch after the import window is closed. It was already
                // injected into the import scene (:238) and nowhere else — and
                // an `@EnvironmentObject` that is declared but not injected is
                // a **launch crash**, not a nil: SwiftUI traps in
                // `EnvironmentObject.error()` the first time the body reads it.
                .environmentObject(cloudImport)
                .environmentObject(ollamaDownload)
                .environmentObject(i18n)
                .onAppear {
                    // The AppKit Settings window is built lazily on first open;
                    // hand it the app's i18n so its SwiftUI panes can translate.
                    // AppKit picks its language from AppleLanguages at
                    // process start, and only the picker used to write it — so
                    // an install that had already chosen never told AppKit, and
                    // File / Edit / View / Window / Help stayed English under a
                    // fully translated app. Takes effect next launch.
                    I18n.adoptChosenLanguageForAppKit()
                    SettingsWindow.shared.i18n = i18n
                    // The provider-problem pill announces a new refusal to
                    // VoiceOver from the model (once, not once per window), so the
                    // model needs the translator. Idempotent across windows.
                    ProviderProblemModel.shared.i18n = i18n
                    // Dock-icon click with no project window open — see
                    // `AppDelegate.applicationShouldHandleReopen`.
                    appDelegate.openProjectWindow = { openWindow(id: "main") }
                    // Welcome opens at launch, once, when the researcher has left
                    // its checkbox ticked (design-welcome-screen.md, Model 2).
                    // One runloop hop later than this `onAppear`, so AppKit has
                    // finished making the main window key and Welcome reliably
                    // arrives in front of it. Never over an expired alpha: that
                    // window's block-and-quit sheet must not sit behind a lesson.
                    if !appDelegate.welcomeOfferedThisLaunch {
                        appDelegate.welcomeOfferedThisLaunch = true
                        if WelcomeWindow.showsOnLaunch && !AlphaBuild.isExpired() && !Self.screenshotSceneActive {
                            Task { @MainActor in openWindow(id: WelcomeWindow.id) }
                        }
                    }
                    // The MCP Agents pane's live inputs (Now-showing line,
                    // payloads, the agent-access list).
                    SettingsWindow.shared.serveFleet = serveFleet
                    SettingsWindow.shared.projectIndex = projectIndex
                    SettingsWindow.shared.pipelineRunner = pipelineRunner
                    SettingsWindow.shared.newsFetcher = newsFetcher
                    // The news check: now that a window is up, then on wake and
                    // on activation. `checkIfDue()` makes at most one request a
                    // (server) day and none at all while news is off, the AI
                    // disclosure is unanswered or the build trusts no key, so
                    // an activation that is not due costs a defaults read.
                    // Once per process, for the same reason as the observers below.
                    // Launch and every activation also note the local day the
                    // app was opened (`days`, counted only with a yes); a wake
                    // is not an opening, so it only checks.
                    if newsObservers.isEmpty {
                        let fetcher = newsFetcher
                        // `sub` reads the subscription (App Store channel only).
                        let gate = subscriptionGate
                        fetcher.readSubscription { [weak gate] in gate?.store?.state }
                        let check: @Sendable (Notification) -> Void = { _ in
                            Task { @MainActor in await fetcher.checkIfDue() }
                        }
                        let opened: @Sendable (Notification) -> Void = { _ in
                            Task { @MainActor in
                                fetcher.recordAppOpened()
                                await fetcher.checkIfDue()
                            }
                        }
                        newsObservers = [
                            NSWorkspace.shared.notificationCenter.addObserver(
                                forName: NSWorkspace.didWakeNotification, object: nil,
                                queue: .main, using: check),
                            NotificationCenter.default.addObserver(
                                forName: NSApplication.didBecomeActiveNotification, object: nil,
                                queue: .main, using: opened),
                        ]
                        Task { @MainActor in
                            fetcher.recordAppOpened()
                            await fetcher.checkIfDue()
                        }
                    }
                    // What a landed cloud batch is handed to. The coordinator
                    // is the one app-wide owner of the import store, so it is
                    // the only place this can live without a second open window
                    // starting a second run for the same batch.
                    cloudImport.projectIndex = projectIndex
                    cloudImport.pipelineRunner = pipelineRunner
                    volumeWatcher.projectIndex = projectIndex
                    projectIndex.refreshAvailability()
                    // The handshake writer's policy input: which projects have
                    // Agent Access on. A closure, not a stored ProjectIndex —
                    // ServeManager stays ignorant of the sidebar model.
                    // (Both objects are app-lifetime; the capture is benign.)
                    serveFleet.agentAccessResolver = { [weak projectIndex] path in
                        projectIndex?.agentAccess(forPath: path) ?? false
                    }
                    // A copy made by Work on a Copy keeps its answer until it first opens.
                    serveFleet.takeKeptUpgradeAnswer = { [weak projectIndex] path in
                        projectIndex?.takeUpdatesOnFirstOpen(forPath: path) ?? false
                    }
                    // A sidecar booted before a study is chosen, so opening one skips the boot.
                    // Configured and scheduled once per process, like the observers below.
                    if !standbyScheduled {
                        standbyScheduled = true
                        serveFleet.standby.configure(
                            mode: { [weak serveFleet] in serveFleet?.frontedOrIdle.mode },
                            leasedPaths: { [weak projectIndex] in projectIndex?.leasedPaths() ?? [] },
                            // The same two gates a study's serve sits behind: the AI disclosure
                            // acknowledged, and a build that has not expired.
                            isEnabled: { StandbyPolicy.isEnabled() && StandbyPolicy.isAllowedNow() })
                        serveFleet.standby.scheduleStart(after: StandbyPolicy.launchDelay)
                    }
                    // …and the same permission keyed by id, which is what
                    // `syncHandshake` reads. The path-keyed form resolves
                    // first-match, so two entries whose paths standardise
                    // equal could answer for each other; the Settings register
                    // keys on the id, and the two must read one value.
                    serveFleet.agentAccessByID = { [weak projectIndex] id in
                        projectIndex?.projects.first { $0.id == id }?.agentAccess ?? false
                    }
                    // The agent sees the sidebar's own label for a study, not its folder name (N195).
                    serveFleet.nameByID = { [weak projectIndex] id in
                        projectIndex?.projects.first { $0.id == id }?.name
                    }
                    // A sidecar bakes provider, model, key and consent into
                    // its environment at spawn (Anonymise is pushed instead). One notification,
                    // N sidecars — the action is a fan-out, not a restart.
                    // Exposure follows turning Agent Access ON — a deliberate
                    // act with a visible control — never fronting a window,
                    // which would silently re-point an external agent at a
                    // different study because someone pressed Cmd-backtick.
                    // Once per process: this closure runs
                    // for every main window that appears, and an observer per
                    // window ran one Agent Access change as N syncs.
                    if agentAccessFanOut == nil {
                        agentAccessFanOut = NotificationCenter.default.addObserver(
                            forName: .bristlenoseAgentAccessChanged, object: nil, queue: .main
                        ) { note in
                            // The payload is deliberately unread. Scope is derived
                            // from the permission plus the window roster, so the
                            // sweep re-reads every project — which is also what
                            // makes it correct when several change at once. Binding
                            // `id`/`enabled` to silence them was the shape that
                            // left one of the two as a build warning; this target
                            // has no CI, so warnings are its only mechanical signal.
                            Task { @MainActor in
                                serveFleet.syncHandshake()
                            }
                        }
                    }
                    // Once per process, for the same reason: N windows would
                    // otherwise run N environment sweeps per preferences change.
                    if prefsFanOut == nil {
                        prefsFanOut = NotificationCenter.default.addObserver(
                            forName: .bristlenosePrefsChanged, object: nil, queue: .main
                        ) { _ in
                            Task { @MainActor in serveFleet.applyEnvChange() }
                        }
                    }
                    // Anonymise is pushed, never restarted for: on a change from
                    // any writer (popover, Settings, a report's own switch), PUT
                    // it to every running serve and tell every window's report.
                    // Once per process (`beginObserving` ignores a second call).
                    AnonymisePreference.beginObserving { on in
                        serveFleet.pushAnonymise()
                        NotificationCenter.default.post(
                            name: .bristlenoseAnonymiseChanged, object: nil,
                            userInfo: ["anonymise": on])
                    }
                    pipelineRunner.setProjectIndex(projectIndex)
                    if pipelineRunner.subscriptionGate == nil {
                        pipelineRunner.subscriptionGate = subscriptionGate
                        subscriptionGate.resume = { [weak pipelineRunner] project, clean in
                            pipelineRunner?.start(project: project, clean: clean)
                        }
                        NotificationCenter.default.addObserver(
                            forName: NSApplication.didBecomeActiveNotification, object: nil, queue: .main
                        ) { _ in
                            Task { @MainActor in subscriptionGate.refreshOnActivation() }
                        }
                    }
                    if runBannerCoordinator == nil {
                        let screen = screenState
                        let coordinator = RunBannerCoordinator(
                            system: SystemRunBannerSystem(),
                            preAlert: NSAlertRunBannerPreAlert(),
                            i18n: i18n,
                            attention: { screen.attention() })
                        runBannerCoordinator = coordinator
                        pipelineRunner.runBanner = coordinator
                    }
                    // Whisper starts downloading in the background once the AI
                    // disclosure is acknowledged; once per process.
                    WhisperDownloadModel.shared.runIsLive = { [weak pipelineRunner] in
                        pipelineRunner?.state.values.contains(.running) ?? false
                    }
                    WhisperDownloadModel.shared.askToDownload = WhisperDownloadModel.alertAsk(i18n: i18n)
                    WhisperDownloadModel.shared.checkAtLaunch()
                    pipelineRunner.scanAllProjects(projectIndex.projects)
                    // The queue the last Quit or crash left, in order, when it
                    // is fresh and its studies are still there (R19). Once per
                    // process; nil in a second copy of the app and under tests.
                    if let store = DefaultsRunQueueStore.live {
                        Task { @MainActor in
                            await pipelineRunner.restoreQueue(from: store, index: projectIndex)
                        }
                    }
                    removalStore.setProjectIndex(projectIndex)
                    // Selection-restore is owned by ContentView (the @State
                    // selection holder); wired via NotificationCenter to keep
                    // the store SwiftUI-free.
                    removalStore.setOnUndo { restoredSelection in
                        NotificationCenter.default.post(
                            name: .undoableRemovalRestoredSelection,
                            object: nil,
                            userInfo: ["selection": restoredSelection]
                        )
                    }
                }
                // (Sidecar teardown on quit moved into `ServeManager`'s own
                // termination observer, 16 Aug 2026. It was here, on a view
                // inside the WindowGroup, so quitting with no window open never
                // ran it — and the serve now deliberately outlives its windows.)
                // Palette-aware SwiftUI accent. Reads `PaletteDefaultAccent` /
                // `PaletteEdoAccent` (see `SidebarPalette` / Assets.xcassets)
                // so every SwiftUI `.tint` consumer downstream — tab labels,
                // toolbar buttons, selection highlights — tracks the palette
                // instead of falling through to the palette-agnostic
                // `AccentColor.colorset`. AppKit chrome (title bar, traffic
                // lights, `NSOutlineView` capsule) still reads system accent —
                // deliberate, per the seam-alignment discipline.
                .tint(paletteAccent)
                // Expired-alpha `.dmg` modal sequence (Expired → feedback sheet
                // → Thanks → quit). No-op unless this is an expired alpha build;
                // i18n passed explicitly (the modifier isn't inside its
                // .environmentObject scope); the flow draws its own toasts.
                .alphaExpiryFlow(i18n: i18n)
                // Opens the cloud-import scene. Lives here rather than in
                // ContentView so it is alive even with no project selected.
                .modifier(CloudImportOpener(
                    coordinator: cloudImport,
                    projectIndex: projectIndex,
                    selectedProjectID: nil
                ))
        }
        #if DEBUG
        .defaultSize(width: ScreenshotScene.active?.window.width ?? 1000,
                     height: ScreenshotScene.active?.window.height ?? 700)
        #else
        .defaultSize(width: 1000, height: 700)
        #endif
        .windowResizability(.contentMinSize)
        .commands {
            // No `bridgeHandler` parameter: each window owns its own (Stage
            // 3a), so the menu bar reads the key window's through
            // `@FocusedValue(\.bridge)`. Passing an app-level one here is what
            // made every window show the same lens.
            MenuCommands(serveManager: serveFleet.frontedOrIdle, projectIndex: projectIndex, removalStore: removalStore, i18n: i18n, ollamaDownload: ollamaDownload, cloudImport: cloudImport)
        }
        .commands {
            // The Settings window is an AppKit `SettingsWindowController`
            // (`SettingsWindow` in SettingsView.swift), not a SwiftUI
            // `Settings {}` scene — so we own the App-menu item + Cmd+, that
            // the scene would otherwise provide for free. `showSettingsWindow(_:)`
            // on AppDelegate handles the responder-chain callers (web bridge,
            // out-of-credit pill).
            CommandGroup(replacing: .appSettings) {
                Button(i18n.t("desktop.menu.app.settings")) { SettingsWindow.shared.show() }
                    .keyboardShortcut(",", modifiers: .command)
            }
        }

        // Shipping Shoal animation window (Diagnostics ▸ Shoal Screensaver —
        // Tier U, every channel, beta-era). Animation at defaults only; the
        // tuning harness stays DEBUG ("Shoal Tuner" below). `.commandsRemoved()`
        // is a hard acceptance criterion, not polish: this scene ships, and
        // without it SwiftUI adds a stray Window-menu row to every App Store /
        // TestFlight user even with the Diagnostics toggle off.
        // Cloud import. A WINDOW, not a sheet — Image Capture is the system
        // analogue and it is a window. Mechanically a sheet cannot work here:
        // it is window-modal, so keeping it up would hide the sidebar-row
        // progress behind it, and dismissing it would destroy the per-row
        // outcomes recovery depends on (`docs/design-cloud-import.md` §9).
        //
        // `.commandsRemoved()` for the usual reason — a titled Window scene
        // otherwise contributes an automatic Window-menu reopen entry, and HIG
        // reserves that menu for windows that are *currently open*. Reopening
        // belongs in File, which is where the import item lives.
        // Welcome — its own window since Model 2 (design-welcome-screen.md,
        // 3 Oct 2026). `.commandsRemoved()` because it is help: Help ▸ Welcome
        // to Bristlenose is its only opener, and a Window-menu opener would be a
        // second. Launch presentation is ours, not SwiftUI's — suppressed and
        // never restored, so the checkbox alone decides (see the main window's
        // `onAppear`); its frame is remembered by `WelcomeWindowContent`.
        Window(i18n.t("desktop.chrome.welcomeTitle"), id: WelcomeWindow.id) {
            WelcomeWindowContent()
                .environmentObject(i18n)
                .environmentObject(newsFetcher)
                .tint(paletteAccent)
        }
        .defaultSize(width: WelcomeWindow.naturalContentWidth, height: WelcomeWindow.naturalContentHeight)
        // Placed before it is shown: the remembered frame, or centred over the
        // main window. Placing it after it appeared made it jump on every launch.
        .defaultWindowPlacement { _, _ in
            guard let (topLeft, size) = WelcomeWindowPlacement.currentPlacement() else {
                return WindowPlacement()
            }
            return WindowPlacement(topLeft, size: size)
        }
        .windowResizability(.contentSize)
        .restorationBehavior(.disabled)
        .defaultLaunchBehavior(.suppressed)
        .commandsRemoved()

        Window("Import", id: "cloud-import") {
            CloudImportWindowHost()
                .environmentObject(projectIndex)
                .environmentObject(cloudImport)
                .environmentObject(i18n)
                .tint(paletteAccent)
        }
        .defaultSize(width: 900, height: 560)
        .commandsRemoved()

        Window("Shoal Screensaver", id: "shoal-view") {
            ShoalWindowView()
                .tint(paletteAccent)
        }
        .defaultSize(width: 800, height: 600)
        .commandsRemoved()

        // Shipping Health window (Diagnostics ▸ Check Health — every channel,
        // gated by the Diagnostics preference). Runs the doctor-style local
        // system checks via `GET /api/doctor` and renders them natively. Needs
        // the serve URL + token, so inject the shared ServeManager.
        // `.commandsRemoved()` is a hard requirement (not polish): this is a
        // non-DEBUG titled `Window` scene, so without it SwiftUI leaks a stray
        // Window-menu row to every App Store / TestFlight user even with the
        // Diagnostics toggle off. See desktop/CLAUDE.md "titled Window scenes
        // auto-populate the Window menu".
        Window("System Health", id: "health") {
            DoctorReportView()
                .environmentObject(serveFleet)
                .tint(paletteAccent)
        }
        .defaultSize(width: 480, height: 420)
        .commandsRemoved()

        #if DEBUG
        // DEBUG-only calibration tool — launched from the Diagnostics menu's
        // harness section. Not a shipping surface; the whole TypeParity* file
        // set is #if DEBUG.
        Window("Type Parity Inspector", id: "type-parity") {
            TypeParityView()
                .tint(paletteAccent)
        }
        .defaultSize(width: 1200, height: 820)
        // Debug/diagnostics windows are launched from the Debug menu. Suppress the
        // entry SwiftUI auto-adds to the standard Window menu for every titled
        // `Window` scene — otherwise each doubles up (Window menu + Debug menu).
        // See desktop/CLAUDE.md "titled Window scenes auto-populate the Window menu".
        .commandsRemoved()

        // DEBUG-only Run Inspector — infoviz over the last run's instrumentation,
        // served from `/api/dev/run`. Needs the serve URL + token, so inject the
        // shared ServeManager.
        Window("Run Inspector", id: "run-inspector") {
            RunInspectorView()
                .environmentObject(serveFleet)
                .tint(paletteAccent)
        }
        .defaultSize(width: 1000, height: 720)
        .commandsRemoved()   // no auto Window-menu entry — see Type Parity above

        // DEBUG-only tuning harness for the typographic shoal (sliders, FPS
        // probe, presets). Diagnostics ▸ Shoal Tuner. Distinct from the
        // shipping "Shoal Screensaver" viewer scene above.
        Window("Shoal Tuner", id: "shoal") {
            ShoalDebugView()
                .tint(paletteAccent)
        }
        .defaultSize(width: 800, height: 600)
        .commandsRemoved()   // no auto Window-menu entry — see Type Parity above

        // DEBUG-only "thinking" shimmer tuner — native half of the shimmer spike,
        // mirrors docs/mockups/shimmer-tuner.html. Debug ▸ Shimmer Tuner.
        Window("Shimmer Tuner", id: "shimmer-tuner") {
            ShimmerTunerView()
                .tint(paletteAccent)
        }
        .defaultSize(width: 900, height: 620)
        .commandsRemoved()   // no auto Window-menu entry — see Type Parity above

        // DEBUG-only keycap gallery — native half of "how do we show a key to
        // press?", mirrors docs/mockups/keycap-gallery.html. Debug ▸ Keycap Gallery.
        Window("Keycap Gallery", id: "keycap-gallery") {
            KeycapGalleryView()
                .tint(paletteAccent)
        }
        .defaultSize(width: 680, height: 720)
        .commandsRemoved()   // no auto Window-menu entry — see Type Parity above

        // DEBUG-only degradation rig — how welcome-cell content gives way when
        // the fixed golden slot is too short. Diagnostics ▸ Degradation Lab.
        Window("Degradation Lab", id: "degradation-lab") {
            WelcomeDegradationLab()
                .environmentObject(i18n)   // the news-card row draws the real card
                .tint(paletteAccent)
        }
        .defaultSize(width: 1240, height: 900)
        .commandsRemoved()   // no auto Window-menu entry — see Type Parity above

        // DEBUG-only seam laboratory — the join between the AppKit sidebar and
        // the WKWebView. Borrows the fronted project's sidecar so the surface
        // under test is the real one, cycles the candidate CSS treatments as an
        // additive overlay, and reports the live geometry (safe-area inset,
        // visual-effect frames + corner radii) rather than assuming it. Needs
        // the fleet for the serve URL/token and i18n because WebView requires
        // it. Diagnostics ▸ Seam Lab.
        Window("Seam Lab", id: "seam-lab") {
            SeamLabView()
                .environmentObject(serveFleet)
                .environmentObject(i18n)
                .tint(paletteAccent)
        }
        .defaultSize(width: 1100, height: 760)
        .commandsRemoved()   // no auto Window-menu entry — see Type Parity above

        // Where the projects column meets the toolbar when the list scrolls:
        // crosses "outline under the toolbar" with "headings pin", plus two
        // fixed-lens layouts, on the real outline controller with fixture
        // projects. Diagnostics ▸ Sidebar Lab.
        Window("Sidebar Lab", id: "sidebar-lab") {
            SidebarLabView()
                .environmentObject(i18n)
                .tint(paletteAccent)
        }
        .defaultSize(width: 1200, height: 760)
        .commandsRemoved()

        // The moderator-identity picker built twice — stock AppKit in a real
        // NSPopover beside the SPA's version on the fronted sidecar — so web
        // against native is judged on the real rendering. The native badges
        // are painted from styles the web half measures. Diagnostics ▸ Picker Lab.
        Window("Picker Lab", id: "picker-lab") {
            PickerLabView()
                .environmentObject(serveFleet)
                .environmentObject(i18n)
                .tint(paletteAccent)
        }
        .defaultSize(width: 1100, height: 640)
        .commandsRemoved()   // no auto Window-menu entry — see Type Parity above

        // Every changed surface in the state that shows the change, on fake
        // inputs — the real views, a registry of entries, review state per
        // commit list. docs/mockups/review-gallery.html. Diagnostics ▸ Review Gallery.
        Window("Review Gallery", id: "review-gallery") {
            ReviewGalleryView()
                .environmentObject(i18n)
                .tint(paletteAccent)
        }
        .defaultSize(width: 1200, height: 800)
        .commandsRemoved()   // no auto Window-menu entry — see Type Parity above

        #endif
    }
}
