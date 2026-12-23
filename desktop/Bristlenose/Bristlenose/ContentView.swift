import SwiftUI
import UniformTypeIdentifiers
import os

// MARK: - Sidebar empty-click deselection monitor

/// Clears the sidebar selection when the user clicks in the empty area below
/// all list rows. Uses NSEvent local monitor + NSTableView.row(at:) so it
/// doesn't conflict with List's selection gesture (no SwiftUI gesture needed).
/// The monitor is installed once and removed in deinit — no leak risk.
///
/// **Scoped to its own window.** `addLocalMonitorForEvents` is *app*-wide: every
/// window installs one, and every one of them sees every click anywhere in the
/// app. Each then called its **own** `deselect`, so one click in one window's
/// empty sidebar area deselected every open window — which showed up as going to
/// the welcome screen putting all six windows on Welcome at once (reported
/// 17 Aug 2026, the first multi-window run). Harmless while there was only ever
/// one window; total the moment there are two.
private struct SidebarDeselectMonitor: NSViewRepresentable {
    let deselect: () -> Void

    func makeCoordinator() -> Coordinator { Coordinator(deselect: deselect) }

    func makeNSView(context: Context) -> NSView {
        let view = NSView()
        // How the coordinator learns which window it belongs to. Read at click
        // time, not now: `view.window` is nil until SwiftUI inserts it.
        context.coordinator.host = view
        return view
    }

    func updateNSView(_ view: NSView, context: Context) {
        context.coordinator.deselect = deselect
        context.coordinator.host = view
    }

    final class Coordinator {
        var deselect: () -> Void
        /// The view this monitor was installed for — its window is the only one
        /// whose clicks count. Weak: the coordinator outlives nothing, but the
        /// view is owned by the view hierarchy.
        weak var host: NSView?
        private var monitor: Any?

        init(deselect: @escaping () -> Void) {
            self.deselect = deselect
            monitor = NSEvent.addLocalMonitorForEvents(matching: .leftMouseDown) { [weak self] event in
                self?.handle(event)
                return event  // always pass through — we never consume
            }
        }

        private func handle(_ event: NSEvent) {
            guard let window = event.window,
                  // Our window, or none of our business — see the type doc.
                  window === host?.window,
                  // What the click landed on. Asked first and answered by hit-testing, which is
                  // cheap: nearly every click is on the report, and finding the sidebar table by
                  // walking the whole window's view tree first cost ~190 ms a click (Debug trace,
                  // 4 Nov 2026). A click on something drawn over the table (on macOS 26 the list
                  // slides under the sidebar footer, so Send Feedback is inside the table's bounds,
                  // below the last row; a toolbar button sits over a scrolled list) is not on the
                  // table, so it never clears the selection.
                  let hit = SidebarClickTarget.view(hitBy: event, in: window),
                  let tableView = SidebarClickTarget.enclosingTableView(of: hit) else { return }
            let point = tableView.convert(event.locationInWindow, from: nil)
            // Only act when click is inside the table view but below all rows.
            guard tableView.bounds.contains(point) else { return }
            if tableView.row(at: point) < 0 {
                DispatchQueue.main.async { self.deselect() }
            }
        }

        deinit { if let m = monitor { NSEvent.removeMonitor(m) } }
    }
}

/// Whether a window's rail carries the Screens lens, and for which project —
/// the key `ContentView` watches, so a project switch is not mistaken for the
/// lens leaving the rail under the same project.
struct ScreensRailState: Equatable {
    let project: UUID?
    let available: Bool
}

/// State for the disk-space precheck alert thrown by `CopyMachinery`.
struct CopyDiskSpaceAlertState: Identifiable {
    let id = UUID()
    let needed: Int64
    let available: Int64
}

/// Sheet + alert presentation for the drag-onto-project copy flow.
/// Extracted into a ViewModifier so the ContentView body stays inside the
/// Swift type-checker's expression-complexity budget.
/// The doors into this window's feedback sheet that arrive from outside the
/// view: the menu's no-project-window broadcast, this window's page asking, and
/// a window opened to take a request nobody else could (R82). Lifted out of
/// `body` for the type-checker's sake (see `CopyDropPresentation`); the sheet
/// itself stays in `body`, beside the doors that set the flag directly.
private struct FeedbackDoors: ViewModifier {
    @Binding var isShowing: Bool
    /// The sheet's journey. Only the page's door sets it, copying what the page
    /// asked for (`BridgeHandler.requestedFeedbackMode`); the menu's doors leave
    /// it at feedback.
    @Binding var mode: FeedbackSheetMode
    let feedbackRequests: Int
    let requestedMode: FeedbackSheetMode

    func body(content: Content) -> some View {
        content
            // The menu's fallback with no project window in front. Every window
            // hears it; the one that claims `FeedbackFallback` opens the sheet.
            .onReceive(NotificationCenter.default.publisher(for: .showFeedbackSheet)) { _ in
                guard FeedbackFallback.claim() else { return }
                isShowing = true
            }
            // This window's page asked: the status page, or Help ▸ Send
            // Feedback with this report's popout player in front.
            .onChange(of: feedbackRequests) { _, _ in
                mode = requestedMode
                isShowing = true
            }
            // The menu opened this window because no project window was open to
            // take its request: take it now.
            .onAppear {
                if FeedbackFallback.claim() {
                    isShowing = true
                }
            }
    }
}

private struct CopyDropPresentation: ViewModifier {
    @Binding var newFilesSheet: NewFilesSheetState?
    @Binding var copyDiskSpaceAlert: CopyDiskSpaceAlertState?
    let i18n: I18n
    let diskSpaceMessage: (CopyDiskSpaceAlertState) -> String
    /// Resolves the sheet's primary action, or `nil` when this project cannot
    /// run right now. Resolved per presentation rather than captured once, so
    /// the answer reflects the pipeline state at the moment the sheet opens.
    let analyseAction: (NewFilesSheetState) -> (() -> Void)?

    func body(content: Content) -> some View {
        content
            .sheet(item: $newFilesSheet) { state in
                NewFilesSheet(
                    state: state,
                    onDismiss: { newFilesSheet = nil },
                    onAnalyse: analyseAction(state)
                )
                .environmentObject(i18n)
                .systemSheetControls()
            }
            .alert(
                i18n.t("desktop.chrome.copyDiskSpaceTitle"),
                isPresented: Binding(
                    get: { copyDiskSpaceAlert != nil },
                    set: { if !$0 { copyDiskSpaceAlert = nil } }
                ),
                presenting: copyDiskSpaceAlert
            ) { _ in
                Button(i18n.t("common.buttons.close"), role: .cancel) {}
            } message: { alert in
                Text(diskSpaceMessage(alert))
            }
    }
}

/// The once-only sheet alert for a `projects.json` that would not decode and
/// was set aside at launch (decision #19, 22 Oct 2026): why the sidebar is
/// empty, and that the projects themselves are safe in their folders. The
/// first window to appear claims it, so it is said once however many windows
/// are restored.
private struct ProjectListSetAsideAlert: ViewModifier {
    let projectIndex: ProjectIndex
    let i18n: I18n
    @State private var showing = false

    func body(content: Content) -> some View {
        content
            .task { if projectIndex.claimListSetAsideNotice() { showing = true } }
            .alert(i18n.t("desktop.chrome.projectListDamagedTitle"), isPresented: $showing) {
                Button(i18n.t("common.buttons.ok")) {}
                    .keyboardShortcut(.defaultAction)
            } message: {
                Text(i18n.t("desktop.chrome.projectListDamagedMessage"))
            }
    }
}

/// State for the Spotlight one-shot confirm sheet. Carries the resume
/// continuation so the LocateFlow can wait for the user's choice.
struct SpotlightConfirmState: Identifiable {
    let id = UUID()
    let project: Project
    let candidate: URL
    let resume: (SpotlightConfirmChoice) -> Void
}

/// State for the post-pick validation error alert. Carries the project so
/// the "Choose Different…" alert button can re-enter the NSOpenPanel step.
struct LocateErrorState: Identifiable {
    let id = UUID()
    let project: Project
    let pickedURL: URL
    /// The folder is analysed but holds another study, not this one.
    var differentStudy = false
}

/// Two-column NavigationSplitView: project list sidebar + WKWebView detail.
///
/// Selecting a project starts `bristlenose serve` and loads the React SPA
/// in embedded mode. The WKWebView is recreated on project switch (via .id)
/// to get a fresh ephemeral data store per project.
///
/// The toolbar provides:
/// - Leading: back/forward buttons (Cmd+[/Cmd+]) + project title (explicit ToolbarItem)
/// - Trailing: Export menu + per-tab actions; Ollama status pill (.status)
/// The five tab lenses moved OUT of the toolbar into the sidebar LensRail
/// (Cmd+1-5 still switch tabs) — see design-desktop-nav-toolbar-rearrangement.md.
/// The window's and the detail pane's widths as last measured. A reference box and
/// not `@State`: both are written on every frame of a window drag, and only
/// handlers read them (never `body`), so a `@State` write re-evaluated this very
/// large view's body once per frame for nothing (traced 3 Nov 2026).
private final class WidthReadings {
    var split: CGFloat = 0
    var detail: CGFloat = 0
    /// The projects column's width the last time it showed. Here, not `@State`, for the
    /// same reason: a divider drag changes it every frame and only handlers read it.
    var lastSidebar: CGFloat = SidebarAutoCollapse.columnIdeal
}

struct ContentView: View {

    @Environment(\.openWindow) private var openWindow
    @EnvironmentObject var serveFleet: ServeFleet

    /// This window's serve, or nil when it shows no study.
    ///
    /// Optional by decision, not by accident: a window with no study genuinely
    /// has no serve, and every alternative is a hack — an idle manager keyed on
    /// the window id mixes the fleet's key space, and a shared null manager is a
    /// second source of state by another name. The type now enforces what a gate
    /// used to: **no window may read a serve it has no study for**, which is
    /// `design-workspace.md` constraint 5 expressed as a type.
    var serveManager: ServeManager? {
        selectedProject.map { serveFleet.manager(for: $0.id) }
    }
    /// **This window's** bridge to its web view — Stage 3a.
    ///
    /// Was one app-level `@StateObject` injected into every window, which meant
    /// `activeTab` and its ~28 siblings were global: two windows physically
    /// could not sit on different lenses, and the menu bar's labels described
    /// whichever window moved last. `@StateObject` here gives each window its
    /// own, and `.focusedSceneValue(\.bridge, …)` is how the menu bar finds the
    /// front one. Both windows still point at the *same* sidecar — this is the
    /// half of multi-window that needs no serve rework.
    @StateObject private var bridgeHandler = BridgeHandler()
    #if DEBUG
    /// Diagnostics ▸ Provider problem pill ▸ "Pill in the trailing group": moves
    /// only the provider-problem pill out of the centre `.status` shelf to the
    /// head of the trailing actions. Off by default, DEBUG-only; to revert the
    /// experiment delete every `debugPillTrailing` / `trailingPill` mention.
    @AppStorage("BristlenoseDebugPillTrailing") private var debugPillTrailing = false
    #endif
    @EnvironmentObject var projectIndex: ProjectIndex
    @EnvironmentObject var pipelineRunner: PipelineRunner
    @EnvironmentObject var subscriptionGate: SubscriptionGate
    /// This window's toasts. Each window owns its store and draws only it: there was
    /// one for the app, so a drop refused in one window put its toast in every
    /// window (R90). Every `toast.show` here is this window's own act.
    @StateObject private var toast = ToastStore()
    @EnvironmentObject var removalStore: UndoableRemovalStore
    @EnvironmentObject var copyMachinery: CopyMachinery
    /// Read only to hand to the sidebar, so a row can show a cloud batch after
    /// the import window is closed.
    @EnvironmentObject var cloudImport: CloudImportCoordinator
    @EnvironmentObject var ollamaDownload: OllamaDownloadModel
    @EnvironmentObject var i18n: I18n
    @AppStorage("appearance") private var appearance: String = "auto"
    @AppStorage("showAnalysisAnimation") private var showAnalysisAnimation = true
    /// Also gates the build-info capsule: the same "show me the machinery"
    /// switch as the Diagnostics menu, so one toggle hides both.
    @AppStorage(DiagnosticsPreference.key)
    private var showDiagnostics: Bool = DiagnosticsPreference.defaultValue
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    /// Whether this window is the key one. `.key` while it is frontmost,
    /// `.active` when a sibling window is, `.inactive` when the app itself
    /// isn't — so this is per-window without any AppKit plumbing.
    @Environment(\.controlActiveState) private var controlActiveState
    // Scoped like the sidebar it points into (SidebarScope): a branch build's
    // selection names a row only its own sidebar holds.
    @AppStorage(SidebarScope.current.defaultsKey("selectedProjectID"))
    private var persistedProjectID: String = ""
    @AppStorage("aiConsentVersion") private var consentVersion: Int = 0
    /// Selection binding for the List — uses `SidebarSelection` enum so both
    /// projects and folders are selectable. UUID-based to survive field mutations.
    /// Set enables Cmd+click / Shift+click multi-select natively.
    /// This window's study, as its scene value.
    ///
    /// Stage 3b: `WindowGroup(for:)` carries it, so restoration gives each
    /// window **its own** study back rather than all of them the last-used one.
    ///
    /// A **binding**, because it is written as well as read: a window that
    /// switches study writes the new one back, or restoration would return it to
    /// whatever it was opened on. nil means "no particular study" — a plain
    /// ⌥⌘N, which deliberately passes no value so SwiftUI's per-value window
    /// dedup cannot swallow the command — and then `persistedProjectID` supplies
    /// the last-used study, which is what that global is now for.
    @Binding var seed: WindowSeed?

    /// What each study was, and the bridge's post count, when its run began
    /// (SignalsPreparing.RunStart); dropped when the run ends.
    @State private var signalsRunStarts: [UUID: SignalsPreparing.RunStart] = [:]
    @State private var selection: Set<SidebarSelection> = []
    /// The last selection change, from and to: where Cancel at "Work on a copy of this
    /// project?" puts the window back (owner, 14 Dec 2026). Kept as a pair so the answer
    /// doesn't depend on whether this change's handler has run yet (`UpgradeCancelReturn`).
    @State private var lastSelectionChange = UpgradeCancelReturn.Change()
    /// The row a sidebar drop of an analysed study just added, while it is still the
    /// selection: Cancel at that study's question undoes the add.
    @State private var rowAddedByDrop: UUID?
    /// Tracks whether the project list sidebar column is visible.
    /// Used to gate sidebar-specific toolbar items — if the user has hidden
    /// the project list, don't compensate by moving project controls to the toolbar.
    @State private var columnVisibility: NavigationSplitViewVisibility = .all
    /// Auto-collapse of the projects column when the report would otherwise
    /// drop below its reading measure (`SidebarAutoCollapse`). `widths.split`
    /// and `widths.detail` are measured; `widths.lastSidebar` is the column's
    /// width the last time it showed; `sidebarAutoCollapsed` marks a collapse
    /// as ours, so a column the researcher hid is never given back unasked.
    @State private var widths = WidthReadings()
    @State private var sidebarAutoCollapsed = false
    /// When the logic last wrote the column's visibility (system uptime): a
    /// hide landing soon after is a late report of it, not the researcher.
    @State private var sidebarLastWriteAt: TimeInterval?
    @State private var showingAIConsent = false
    @State private var aiConsentReviewMode = false
    @State private var showingMiroSheet = false
    @State private var showingFigJamSheet = false
    @State private var showingFeedbackSheet = false
    /// Which journey the sheet opens in. A problem door sets it just before
    /// opening; dismissal puts it back, so the next door gets feedback.
    @State private var feedbackSheetMode: FeedbackSheetMode = .feedback

    /// The ID of the project currently in inline rename mode, or nil.
    @State private var renamingProjectID: UUID?

    /// The ID of the folder currently in inline rename mode, or nil.
    @State private var renamingFolderID: UUID?

    /// The ID of the project currently showing the icon picker popover, or nil.
    @State private var iconPickerProjectID: UUID?

    /// The project currently showing the diagnostic popover (anchored to its
    /// failure glyph), or nil. Owned here so both the glyph click and the
    /// context-menu "Show Diagnostics…" backstop open the same popover.
    @State private var diagnosticProjectID: UUID?

    /// The project row currently targeted by a drag hover, or nil.
    /// Bound to per-row `.dropDestination(isTargeted:)` closures; drives the
    /// hover-highlight visual on `ProjectRow`.
    @State private var dropTargetProjectID: UUID?

    /// The folder row currently targeted by a drag hover, or nil.
    /// Bound to per-folder `.dropDestination(isTargeted:)` closures; drives
    /// the accent-stroke overlay on the folder row.
    @State private var dropTargetFolderID: UUID?

    /// Whether a Finder drag is hovering the empty-project content pane ("Drag
    /// interviews here"). Drives the accent-ring drop affordance on that pane.
    @State private var emptyProjectDropTargeted = false

    /// The same, for the no-selection pane ("Drop a folder").
    @State private var noSelectionDropTargeted = false

    /// Alert state for duplicate folder drop warning.

    /// "Added N files to X" sheet shown after a copy completes (Plan §11).
    /// nil = sheet hidden. Stub for #14; will gain richer affordances.
    @State private var newFilesSheet: NewFilesSheetState?

    /// Disk-space precheck alert state. Populated when the copy machinery
    /// throws `.insufficientDiskSpace`. Carries needed/available byte counts
    /// for a localised message.
    @State private var copyDiskSpaceAlert: CopyDiskSpaceAlertState?
    /// The project awaiting a Re-analyse confirmation, with the measurements
    /// the sheet reads out. Nil when nothing is pending — and *never* set for a
    /// project with no curation: that one is asked too, without the list.
    @State private var reAnalyseConfirm: PendingReAnalyse?

    /// Spotlight one-shot confirm sheet — populated when the Locate flow
    /// found a unique high-confidence match. Resolves the awaiting continuation.
    @State private var spotlightConfirm: SpotlightConfirmState?

    /// Validation-error alert after the user picked a folder without
    /// `bristlenose-output/` inside.
    @State private var locateError: LocateErrorState?

    /// This window's identity, for the `WindowCommandSink` published as a scene
    /// focused value. Stable for the window's lifetime and the only thing the
    /// menu bar compares, since the sink's closure is rebuilt every body pass.
    @State private var windowID = UUID()


    /// Bumped by Project ▸ Rename …; consumed by this window's sidebar outline.
    /// See `ProjectSidebarOutline.renameRequest`.
    @State private var renameRequest = 0
    /// Project ▸ Get Info (⌘I); see `ProjectSidebarOutline.getInfoRequest`.
    @State private var getInfoRequest = 0

    /// Bumped by View ▸ Switch Session (⌘⌥L on the Sessions lens); consumed by
    /// this window's `SessionsSwitcherButton`.
    @State private var sessionsSwitcherRequest = 0

    /// The roster, observed rather than merely called: a window's number can
    /// change after it was handed out — the last window left in a group gives
    /// its number up — so the title has to follow, not cache. See
    /// `WindowRoster.compact`.
    @ObservedObject private var windowRoster = WindowRoster.shared

    /// The project this window has already restored the remembered lens for.
    ///
    /// Load-bearing twice, which is why it isn't a bool. It stops the restore
    /// re-firing on the *next* `isReady` — a run-completion reload raises that
    /// flag again, and yanking the researcher back to a lens they had since
    /// navigated away from would be worse than not restoring at all. And it
    /// gates the *capture*: the SPA lands on the dashboard and reports it before
    /// the restore runs, so capturing unconditionally would overwrite the
    /// memory with `project` and then dutifully restore that.
    @State private var lensRestoredFor: UUID?

    /// Read shared screens (Settings ▸ Transcription). Observed so the Screens
    /// row leaves the rail the moment it is switched off, without waiting for
    /// the next poll to say so.
    @AppStorage(ScreenTextPreference.key)
    private var readSharedScreens: Bool = ScreenTextPreference.defaultValue

    /// The projects with a Screens lens to offer, copied from
    /// `ScreenReadingStore.available` by `.onReceive` rather than observing the
    /// store, so a progress tick does not re-render the window.
    @State private var screensAvailableProjects: Set<UUID> = []

    /// A project whose remembered lens is Screens, opened before its serve had
    /// said it has screens. Availability arrives on the poll, seconds after the
    /// report is ready, so the restore waits for it instead of losing the lens
    /// to the dashboard. Cleared once spent, and by any other lens choice.
    @State private var pendingScreensRestore: UUID?

    /// Handle to the in-flight project-switch Task. Switching is async (serve
    /// sidecar teardown + respawn); a background pipeline run makes rapid
    /// switching routine, so we cancel the prior switch before starting the
    /// next — only one switch is ever in flight. `switchProject` itself honours
    /// the cancellation (guards before `start()`), so a superseded switch bails
    /// rather than clobbering the winner's sidecar.
    @State private var switchTask: Task<Void, Never>?

    /// A study this window wants served, deferred until the window is looked at.
    ///
    /// Carries the **project id as well as the path**. Holding a bare path let a
    /// stale defer fire against whatever study the window had moved on to:
    /// defer A → A removed → pick C → lose and regain key → C's manager started
    /// on A's folder. Window titled C, sidebar highlighting C, sidecar serving
    /// A — and `Send to Miro` would export A's quotes to a board named C.
    @State private var pendingStart: (id: UUID, path: String)?

    /// A live mirror of `isKeyWindow`, for reading inside an async Task.
    ///
    /// `controlActiveState` is an `@Environment` value resolved into the view
    /// *value*, so a Task started from `body` captures the state as it was a
    /// turn ago. A window that became key in between took the defer branch and
    /// nothing re-armed it — `.onChange(of: isKeyWindow)` had already fired —
    /// so it sat unstarted until the user clicked away and back. The converse
    /// bit the folder loop: each window is transiently key as it is created.
    @State private var windowIsKey = false
    /// This window's identity for the paywall claim (see `SubscriptionGate.paywall`).
    @State private var paywallWindowID = UUID()
    /// In-flight retry task that reloads the detail WebView after a run finishes
    /// — see scheduleReportReloadIfNeeded.
    @State private var reportReloadTask: Task<Void, Never>?
    /// The lens a study was on when its run started: the run replaces the report with its own page,
    /// which records Project as the lens, so the lens to return to is taken before that happens.
    @State private var lensAtRunStart: [UUID: Tab] = [:]

    /// Is this the front window?
    private var isKeyWindow: Bool { controlActiveState == .key }

    /// The position to remember for the current lens.
    ///
    /// Two sources because the two lenses mean different things by "position":
    /// Quotes and Codebook report a heading id over the bridge as the reader
    /// scrolls, while Sessions' position is which transcript is open — a route,
    /// already tracked per window by `SessionsRouteMemory`. See `LensAnchor`.
    private var capturedAnchor: String? {
        guard let tab = bridgeHandler.activeTab else { return nil }
        if tab == .sessions { return bridgeHandler.restoreSessionID }
        // Only honour an anchor reported *for this lens*. The two messages are
        // independent, so a stale one can arrive either side of a lens switch.
        guard bridgeHandler.currentAnchorLens == tab.rawValue else { return nil }
        return bridgeHandler.currentAnchor
    }

    /// The sheet's journey lasts one opening (`feedbackSheetMode`).
    private func resetFeedbackSheetMode() {
        feedbackSheetMode = .feedback
    }

    /// Put the window back where it was within the restored lens.
    /// The place this window was opened at (the report's right-click, Open …
    /// in New Window), while it is still to be gone to.
    private func seedPlace(for project: UUID) -> WindowPlace? {
        seed?.project == project ? seed?.place : nil
    }

    private func placeArrival(for project: UUID) -> WindowSeed.PlaceArrival {
        WindowSeed.placeArrival(hasPlace: seedPlace(for: project) != nil,
                                document: bridgeHandler.documentState,
                                lensIntentReplayed: bridgeHandler.lensIntentReplayed)
    }

    /// Go to the seed's place, once: the seed forgets it, so a restored window
    /// comes back where the researcher left it rather than at the link.
    private func arriveAtSeedPlace(for project: UUID) -> Bool {
        guard let place = seedPlace(for: project) else { return false }
        forgetSeedPlace()
        bridgeHandler.goToPlace(place)
        return true
    }

    private func forgetSeedPlace() {
        if seed?.place != nil { seed = seed?.withoutPlace }
    }

    private func restoreAnchor(_ anchor: String?, on tab: Tab) {
        switch LensAnchor.action(lens: tab, anchor: anchor) {
        case .scroll(let id):
            bridgeHandler.scrollToAnchor(id)
        case .session(let id):
            bridgeHandler.navigateToSession(id)
        case .top:
            break
        }
    }

    /// Which set of windows this one is a duplicate of, for titling — keyed on
    /// the **menu row**, not the lens. Nil with no project selected: an unselected
    /// window shows "Bristlenose", and two of those are not worth numbering.
    ///
    /// `countSubtitle` rather than `activeTab`, because Project, Sessions and a
    /// not-yet-reported lens all render the same session count — see
    /// `WindowRoster.Group`.
    private var windowGroup: WindowRoster.Group? {
        guard let id = windowProject?.id else { return nil }
        return WindowRoster.Group(projectID: id, subtitle: countSubtitle)
    }

    /// The project this window is *about* — the single source its whole chrome
    /// reads from.
    ///
    /// **A master picks it; a child inherits it.** The master's comes from its
    /// own `selection`. A child has no selection at all — "masters get projects,
    /// children get lenses" is meant literally — so its project is whatever the
    /// sidecar is currently serving.
    ///
    /// That asymmetry is the whole design. A child has no second source, so it
    /// has nothing to drift *from*, so it cannot name a study it isn't showing.
    /// The failure `design-workspace.md` constraint 5 describes becomes
    /// unrepresentable rather than guarded.
    ///
    /// The master still needs a guard, because between "clicked study B" and
    /// "sidecar for B is up" its title already says B while the pane shows A —
    /// see the mount site in `detail`.
    /// The project this window is about — its **own selection**, kept in step
    /// with the serve by the sync above.
    ///
    /// Deliberately not derived from the serve. Four detail panes exist for
    /// studies that are legitimately *not* served — a volume-ejected project, a
    /// brand-new one with no path yet, an unsupported subset, a never-analysed
    /// folder — and reading the serve here would render Welcome for all of them,
    /// so `File ▸ New Project` would show the welcome screen instead of its drop
    /// target. The **content** gates on the serve; the **window** does not.
    private var windowProject: Project? { selectedProject }

    /// The window's title: the project's name, or "Bristlenose" with none selected,
    /// plus an ordinal when a sibling window already shows the same lens of the
    /// same study (mockup E4 — nine identical Window-menu rows is the case that
    /// earned it).
    private var windowTitle: String {
        // With no project the window is "Bristlenose", not "Welcome": the Welcome
        // content has its own window now, "Welcome to Bristlenose", and the two
        // must not read alike in the Window menu's list. The app name is not
        // translated, so there is no key.
        let base = windowProject?.name ?? "Bristlenose"
        return base + WindowRoster.suffix(for: windowRoster.assignments[windowID] ?? 1)
    }

    /// The single selected item, if exactly one is selected.
    private var soleSelection: SidebarSelection? {
        selection.count == 1 ? selection.first : nil
    }

    /// The selected study, when its engine stopped to ask "Work on a copy of this
    /// project?" (plan step 6). Read by the `.onChange` that runs `UpgradeCopyFlow`.
    ///
    /// Nil while this window is not key or already runs the flow: the question waits on the
    /// study, and this turns non-nil (firing the `.onChange`) the moment the window can ask
    /// it, so a question is never lost, and the sheet lands on the window that asks.
    private var studyAsksBeforeUpgrade: UUID? {
        guard windowIsKey, !upgradeFlowRunning, let project = selectedProject,
              serveFleet.manager(for: project.id).asksBeforeUpgrade else { return nil }
        return project.id
    }

    /// The selected study, when its Analyse stopped to ask the same question.
    private var analyseAsksBeforeUpgrade: UUID? {
        guard windowIsKey, !upgradeFlowRunning, let project = selectedProject,
              pipelineRunner.asksBeforeUpgrade.contains(project.id) else { return nil }
        return project.id
    }

    /// One flow at a time per window; the question is never stacked on itself.
    @State private var upgradeFlowRunning = false

    /// "Work on a copy of this project?" for `id`, and, when Analyse asked, the analysis
    /// on whichever the researcher chose (docs/mockups/beta-copy-flow-logic.html).
    private func runUpgradeCopyFlow(for id: UUID, thenAnalyse: Bool) {
        let clean = thenAnalyse && pipelineRunner.takeCleanAfterUpgradeQuestion(id)
        guard let original = projectIndex.projects.first(where: { $0.id == id }) else { return }
        upgradeFlowRunning = true
        let before = lastSelectionChange.before(current: selection)
        let addedByDrop = rowAddedByDrop == id ? id : nil
        let host = AppUpgradeCopyHost(
            i18n: i18n, projectIndex: projectIndex, serveFleet: serveFleet,
            copyMachinery: copyMachinery, pipelineRunner: pipelineRunner,
            select: { selection = [.project($0)] })
        Task { @MainActor in
            let outcome = await UpgradeCopyFlow(
                screens: AppKitUpgradeCopyScreens(i18n: i18n), host: host
            ).run(original: original)
            upgradeFlowRunning = false
            if outcome == .closed, !thenAnalyse {
                returnAfterCancel(asked: id, to: before, removingDroppedRow: addedByDrop)
            }
            guard thenAnalyse else { return }
            let target: Project?
            switch outcome {
            case .closed: target = nil
            case .updated: target = original
            case .copied(let row, _): target = projectIndex.projects.first { $0.id == row }
            }
            guard let target else { return }
            pipelineRunner.answerNextRun(forProjectPath: target.path)
            // A Re-analyse that stopped to ask is still a Re-analyse (review, 14 Dec).
            pipelineRunner.start(project: target, clean: clean)
        }
    }

    /// Cancel at the question for a study being opened: the window goes back where it was
    /// (`UpgradeCancelReturn`), and a row that the same drop added goes again, so the sidebar
    /// is as it was before the drop. A study already in the sidebar keeps its row, which
    /// reads "Needs updating" (`ServeFleet.needsUpdating`). Analyse's question is not routed
    /// here: Analyse was pressed on the study the window was already showing.
    private func returnAfterCancel(asked id: UUID, to before: Set<SidebarSelection>,
                                   removingDroppedRow added: UUID?) {
        // Only while the window is still with the study that asked: someone who moved on
        // during a long copy keeps where they went.
        guard UpgradeCancelReturn.stillWith(asked: id, selection: selection,
                                            projects: Set(projectIndex.projects.map(\.id)))
        else { return }
        if let added {
            rowAddedByDrop = nil
            serveFleet.discard(added)
            projectIndex.removeProject(id: added)
        }
        selection = UpgradeCancelReturn.selection(
            before: before, asked: id,
            projects: Set(projectIndex.projects.map(\.id)),
            folders: Set(projectIndex.folders.map(\.id)),
            needsUpdating: serveFleet.needsUpdating)
    }

    /// The currently selected project (when exactly one project is selected).
    /// Computed so that mutations to `projectIndex.projects` (e.g. rename,
    /// updateLastOpened) don't break selection — the UUID is stable.
    private var selectedProject: Project? {
        guard case .project(let id) = soleSelection else { return nil }
        return projectIndex.projects.first { $0.id == id }
    }

    /// The resting body of the window subtitle — the per-lens count. An
    /// in-flight run outranks it (`WindowSubtitleModifier`), and a name clash
    /// prefixes it with the folder (`WindowSubtitle.folderDisambiguator`).
    ///
    /// Sessions/Project show the session count + total time from the local
    /// analysis DB — stable, and painted instantly before the report loads. The
    /// report-derived lenses (Quotes/Codebook/Signals/Screens) carry *live*
    /// counts only
    /// the SPA can compute (Signals don't exist in the DB; visible-quote/tag
    /// counts shift as the researcher edits), so they arrive over the bridge as
    /// `lensSubtitle` — including the empty string the SPA now sends when a lens
    /// counts zero, so the title stops commenting on a filter that found
    /// nothing. Empty renders as no subtitle, the title centring on its own.
    /// Recomputes reactively: `activeTab`/`lensSubtitle` are `@Published`, as is
    /// `unanalysed`.
    private var countSubtitle: String {
        switch bridgeHandler.activeTab {
        case .quotes?, .codebook?, .signals?, .screens?:
            // Honour the bridged subtitle only when it's for the lens we're on,
            // so a tab switch never momentarily shows the previous lens's count.
            guard bridgeHandler.lensSubtitleTab == bridgeHandler.activeTab?.rawValue else {
                return ""
            }
            return bridgeHandler.lensSubtitle
        default:
            return sessionsSubtitle
        }
    }

    /// "16 Sessions · 18h 23m" — session count + summed duration from the
    /// project's analysis DB (the same figures the Project dashboard shows).
    /// Empty when no project is selected or the DB isn't readable yet
    /// (pre-analysis). Recomputes when the watcher republishes `unanalysed`.
    private var sessionsSubtitle: String {
        guard let project = selectedProject,
              let state = projectIndex.unanalysed[project.id],
              let count = state.sessionCount, count > 0
        else { return "" }
        let sessions = sessionCountPhrase(count)
        guard let seconds = state.totalDurationSeconds, seconds > 0 else { return sessions }
        return "\(sessions) · \(DurationFormat.human(seconds: seconds))"
    }

    /// Localised "<N> Sessions" using the active locale's CLDR plural form,
    /// mirroring `ProjectRow.deltaText` (one/few/many/other + `_other` fallback
    /// for single-form locales like ja/ko).
    private func sessionCountPhrase(_ count: Int) -> String {
        i18n.plural("desktop.chrome.titleSessions", count: count)
    }

    /// The selected project's folder, present only when another project shares
    /// its name — see `WindowSubtitle.folderDisambiguator` for why the trigger
    /// is the index rather than the open windows.
    private var subtitleFolder: String? {
        guard let project = selectedProject else { return nil }
        return WindowSubtitle.folderDisambiguator(
            for: project,
            projects: projectIndex.projects,
            folders: projectIndex.folders
        )
    }

    /// Whether the selected project's run is in flight. Read off
    /// `pipelineRunner.state`, which is low-frequency and which ContentView
    /// already observes; the per-second progress churn lives in `liveData` and
    /// is observed by `WindowSubtitleModifier` instead.
    private var isSelectedProjectRunning: Bool {
        guard let id = selectedProject?.id else { return false }
        if case .running = pipelineRunner.state[id] { return true }
        return false
    }

    /// The currently selected folder (when exactly one folder is selected).
    private var selectedFolder: Folder? {
        guard case .folder(let id) = soleSelection else { return nil }
        return projectIndex.folders.first { $0.id == id }
    }

    /// Extract the project UUID from a single selection (for persistence and onChange).
    private var selectedProjectID: UUID? {
        guard case .project(let id) = soleSelection else { return nil }
        return id
    }

    /// Whether this window's project has shared screens to show, per its serve.
    private var selectedProjectHasScreens: Bool {
        selectedProjectID.map { screensAvailableProjects.contains($0) } ?? false
    }

    /// The lenses this window can use: the shipping lenses, plus Screens while
    /// Read shared screens is on and this project has shared screens to show.
    /// Where a window may land, restore or replay — not the rows it draws.
    private var usableLenses: [LensItem] {
        LensItem.rail(screenText: readSharedScreens, screensAvailable: selectedProjectHasScreens)
    }

    /// The lens rows this window draws. Screens is drawn whenever Read shared
    /// screens is on, dimmed (`dimmedLenses`) on a project with nothing to show,
    /// so a project switch never changes the row count and the project list
    /// under the rail stays put.
    private var shownLenses: [LensItem] {
        LensItem.lenses(screens: readSharedScreens)
    }

    /// Rows drawn but not usable: what a run withholds, plus Screens on a
    /// project without shared screens. From this view's own state, so the row
    /// list and its dimming change in the same update.
    private var dimmedLenses: Set<Tab> {
        bridgeHandler.lensReadiness.unavailable.union(
            LensItem.withheld(screenText: readSharedScreens,
                              screensAvailable: selectedProjectHasScreens))
    }

    /// The Screens half of `usableLenses`, keyed by project, so a change of
    /// project is told apart from the lens becoming unusable under the same
    /// project.
    private var screensRail: ScreensRailState {
        ScreensRailState(project: selectedProjectID,
                         available: usableLenses.contains { $0.tab == .screens })
    }

    /// How many items are currently selected.
    private var selectionCount: Int { selection.count }

    /// Whether the user has acknowledged the current AI data disclosure.
    private var hasConsent: Bool { AIConsentView.isAcknowledged(consentVersion) }

    /// Inject the native locale as a URL query parameter so the React SPA
    /// can detect it synchronously on first render (prevents language flash).
    private var serveURLWithLocale: URL? {
        guard var components = serveManager?.serveURL.flatMap({
            URLComponents(url: $0, resolvingAgainstBaseURL: false)
        }) else { return serveManager?.serveURL }
        // Unconditional, including "en". Omitting the param does not mean
        // English to the SPA — it means ABSENT, so `LocaleStore.detectLocale`
        // falls through to `navigator.language`, which in a WKWebView follows
        // the system. A researcher who has explicitly chosen English on a
        // French Mac was getting a French first paint, corrected only when
        // `syncLocale` arrived on `ready`. Absence is not a value.
        var items = components.queryItems ?? []
        items.append(URLQueryItem(name: "locale", value: i18n.locale))
        components.queryItems = items
        return components.url ?? serveManager?.serveURL
    }

    /// SwiftUI's spelling of the appearance preference. `AppAppearance` already
    /// applies it app-wide via `NSApp.appearance`, so this is belt-and-braces —
    /// it states the window's appearance locally, which is also what the
    /// WKWebView inherits to drive the report's `prefers-color-scheme` CSS
    /// (see the note at `BridgeHandler.swift:234`).
    private var colorScheme: ColorScheme? {
        AppAppearance.colorScheme(for: appearance)
    }

    /// The NavigationSplitView plus structural modifiers and the first cluster
    /// of lifecycle / state-sync handlers. Split out of `body` so each modifier
    /// chain type-checks within the Swift compiler's per-expression budget — the
    /// merged chain tripped "unable to type-check this expression in reasonable
    /// time". Pure refactor; no behaviour change.
    private func applySidebarAutoCollapse() {
        let action = SidebarAutoCollapse.decide(
            windowWidth: widths.split,
            sidebarWidth: widths.lastSidebar,
            minWidth: DetailFloor.resolve(
                webMinWidth: bridgeHandler.detailMinWidth,
                showingReport: detailPaneKind == .report
            ),
            sidebarVisible: SidebarToggle.isVisible(columnVisibility),
            autoCollapsed: sidebarAutoCollapsed
        )
        if action != .none { SidebarFitTrace.note(
            "decide → \(action)", split: widths.split, detail: widths.detail, lastSidebar: widths.lastSidebar,
            floor: DetailFloor.resolve(webMinWidth: bridgeHandler.detailMinWidth,
                                       showingReport: detailPaneKind == .report),
            visibility: columnVisibility, autoCollapsed: sidebarAutoCollapsed) }
        sidebarAutoCollapsed = SidebarAutoCollapse.autoCollapsed(after: action, was: sidebarAutoCollapsed)
        if action != .none { sidebarLastWriteAt = ProcessInfo.processInfo.systemUptime }
        switch action {
        case .collapse:
            withAnimation { columnVisibility = .detailOnly }
        case .expand:
            withAnimation { columnVisibility = .all }
        case .none:
            break
        }
    }

    // The two columns are their own properties: as one expression, the split view
    // took Xcode 26.3's type-checker past its limit ("unable to type-check this
    // expression in reasonable time"), the compiler on macOS 15 (15 Dec 2026).
    private var sidebarColumn: some View {
        // On the column, not the split view: there it is inert (AppKit
        // reported min 140, no max). The range is also what
        // `restingColumnWidth` trusts.
        sidebarWithFooter
            .navigationSplitViewColumnWidth(
                min: SidebarAutoCollapse.columnMin,
                ideal: SidebarAutoCollapse.columnIdeal,
                max: SidebarAutoCollapse.columnMax
            )
            // `+⌄` in the sidebar's title bar: New Project / New Folder…, a
            // plain menu as in NetNewsWire so New Folder is discovered by the
            // click that looks for New Project (toolbar rev 3, 3 Oct 2026;
            // design-desktop-nav-toolbar-rearrangement.md §3.3). On the
            // column, not on `projectList`: that view is only rendered on the
            // SwiftUI sidebar path, so attached there (the New Folder
            // button's slot since Phase 1) it never showed on the AppKit
            // outline — measured 3 Oct, no item before the split-view
            // separator. Shown only while the column is: with the sidebar
            // hidden SwiftUI keeps a column's items beside the toggle, but
            // the new row would land somewhere the researcher can't see —
            // NetNewsWire's + likewise goes with its sidebar (owner, 3 Oct).
            // File ▸ New Project / New Folder stay available either way.
            .toolbar {
                if SidebarToggle.isVisible(columnVisibility) {
                    ToolbarItem(placement: .automatic) {
                        Menu {
                            Button(i18n.t("desktop.menu.file.newProject")) { createNewProject() }
                            Button(i18n.t("desktop.menu.file.newFolder")) { createNewFolder() }
                        } label: {
                            // `Label` + `.help`: VoiceOver name, tooltip and the
                            // toolbar's Icon-and-Text mode from one string.
                            Label(i18n.t("desktop.toolbar.add"), systemImage: "plus")
                        }
                        .help(i18n.t("desktop.toolbar.add"))
                    }
                }
            }
    }

    private var detailColumn: some View {
        detail
            .toolbar {
                toolbarLeading
                toolbarTrailing
            }
            // Native window title + subtitle (Mail/Notes pattern): title =
            // the project (scope), subtitle = session count · total time.
            // `.navigationTitle` on the detail column drives NSWindow.title;
            // `.navigationSubtitle` drives NSWindow.subtitle. The old custom
            // `.navigation` ToolbarItem + `WindowTitleManager` workaround is
            // gone — the duplicate title item it dodged no longer exists,
            // and forcing `titleVisibility = .hidden` was what suppressed
            // the native subtitle.
            .navigationTitle(windowTitle)
            // Width the detail actually has. With the projects column
            // showing this yields its width (window − detail), which is
            // what the auto-collapse decision uses for the expand test —
            // see `SidebarAutoCollapse`. Not updated while the column is
            // hidden, so the value survives a collapse for the way back;
            // readings no resting column could give (mount, animation
            // frames) are ignored — `restingColumnWidth`. A resting reading
            // is also what gives a column up: seen at rest, it is no longer
            // ours (`autoCollapsed(afterReading:)`).
            .onGeometryChange(for: CGFloat.self) { $0.size.width } action: { width in
                widths.detail = width
                let resting = SidebarAutoCollapse.restingColumnWidth(
                    splitWidth: widths.split,
                    detailWidth: width,
                    sidebarVisible: SidebarToggle.isVisible(columnVisibility)
                )
                // `widths.lastSidebar` is a reference box (no body re-evaluation per
                // frame); a @State write re-evaluates this body even for the same value,
                // so `sidebarAutoCollapsed` below is only written when it changes.
                if let resting, resting != widths.lastSidebar { widths.lastSidebar = resting }
                let collapsed = SidebarAutoCollapse.autoCollapsed(
                    afterReading: resting, was: sidebarAutoCollapsed)
                if collapsed != sidebarAutoCollapsed { sidebarAutoCollapsed = collapsed }
                SidebarFitTrace.note(
                    "detail geometry", split: widths.split, detail: widths.detail, lastSidebar: widths.lastSidebar,
                    floor: DetailFloor.resolve(webMinWidth: bridgeHandler.detailMinWidth,
                                               showingReport: detailPaneKind == .report),
                    visibility: columnVisibility, autoCollapsed: sidebarAutoCollapsed)
            }
            // Subtitle composition lives in `WindowSubtitle.swift` — it has
            // to observe `liveData` itself to tick during a run, and its
            // precedence rules are testable decisions, not view code.
            .modifier(WindowSubtitleModifier(
                liveData: pipelineRunner.liveData,
                projectID: selectedProject?.id,
                isRunning: isSelectedProjectRunning,
                narratesRun: isKeyWindow,
                folder: subtitleFolder,
                countSubtitle: countSubtitle,
                i18n: i18n
            ))
    }

    // The split view and its fit cascade; `splitViewCore` adds the window's
    // own modifiers. Two properties for the same type-checker reason as above.
    private var splitViewFitted: some View {
        NavigationSplitView(columnVisibility: $columnVisibility) {
            sidebarColumn
        } detail: {
            detailColumn
        }
        .background(SidebarDeselectMonitor { selection = [] })
        // The fold is a step of the report's fit cascade, after the minimap.
        // `sidebarAutoCollapsed` turns true at the collapse decision and false
        // only once the column is seen at rest, so the minimap neither flashes
        // back while the column animates away nor while it animates in.
        .onChange(of: sidebarAutoCollapsed, initial: true) { _, folded in
            bridgeHandler.setProjectsColumnFolded(folded)
        }
        // The Mail behaviour, explicit: shrink the window and the projects
        // column gives way before the report does; widen it and the column
        // comes back. The WINDOW is the only trigger — not a panel opening,
        // not a lens change, not the column toggling — so the two sides never
        // react to each other's toggles: native owns the column, the web copes
        // with the width it is given. A column the researcher shows in a
        // narrow window therefore stays shown until the next resize, as in
        // Mail. (The one re-run is a hide landing late on a column still ours
        // — see the `onChange` below; it can only give back what we took.)
        // Why not a declared detail minimum: see `DetailFloor`.
        // `SidebarFitHarnessTests` mirrors this wiring (both readers, the
        // onChange, the animated writes) in a real split view — change one,
        // change the other.
        .onGeometryChange(for: CGFloat.self) { $0.size.width } action: { width in
            widths.split = width
            applySidebarAutoCollapse()
            SidebarFitTrace.note(
                "split geometry", split: widths.split, detail: widths.detail, lastSidebar: widths.lastSidebar,
                floor: DetailFloor.resolve(webMinWidth: bridgeHandler.detailMinWidth,
                                           showingReport: detailPaneKind == .report),
                visibility: columnVisibility, autoCollapsed: sidebarAutoCollapsed)
        }
        .onChange(of: columnVisibility) { _, now in
            // Measure it now. The toolbar button animates the column open
            // before this binding flips, so every frame arrived while it read
            // hidden and was skipped — the column would otherwise keep a width
            // from the frames of its last hide (220 → 182, measured). A column
            // measured at rest is no longer ours; the binding merely reading
            // visible is not enough, because it can be a late report of an
            // earlier animation rather than a column anyone can see.
            let resting = SidebarAutoCollapse.restingColumnWidth(
                splitWidth: widths.split,
                detailWidth: widths.detail,
                sidebarVisible: SidebarToggle.isVisible(now)
            )
            if let resting { widths.lastSidebar = resting }
            sidebarAutoCollapsed = SidebarAutoCollapse.autoCollapsed(
                afterReading: resting, was: sidebarAutoCollapsed)
            SidebarFitTrace.note(
                "visibility changed", split: widths.split, detail: widths.detail, lastSidebar: widths.lastSidebar,
                floor: DetailFloor.resolve(webMinWidth: bridgeHandler.detailMinWidth,
                                           showingReport: detailPaneKind == .report),
                visibility: columnVisibility, autoCollapsed: sidebarAutoCollapsed)
            // Hidden, and still ours: a collapse landing late, after a window
            // that has since widened — the decision that should have given it
            // back ran while the binding still read visible. Decide again. Not
            // a second trigger: a column the researcher hid is not ours, so
            // this returns `.none` for it, and a column shown is never decided
            // on here (the researcher's show in a narrow window must stand).
            // A hide this soon after our own write is ours whatever a reading
            // said — see `autoCollapsed(hiddenAt:lastWriteAt:was:)`.
            if !SidebarToggle.isVisible(now) {
                sidebarAutoCollapsed = SidebarAutoCollapse.autoCollapsed(
                    hiddenAt: ProcessInfo.processInfo.systemUptime,
                    lastWriteAt: sidebarLastWriteAt, was: sidebarAutoCollapsed)
                applySidebarAutoCollapse()
            }
        }
    }

    // The window's hooks, in three properties for the type-checker on Xcode 26.3.
    private var splitViewWindowed: some View {
        splitViewFitted
        .overlay(alignment: .bottomTrailing) {
            // Compact build-info diagnostic — Debug only by default; Release
            // exposure gated on a custom build flag so internal/ad-hoc archives
            // can opt in. Never shipped to TestFlight / App Store users.
            // See BuildInfo.swift for the rationale and target format.
            // Within those builds it follows Settings ▸ Appearance ▸ Show
            // Diagnostics menu, so it can be hidden for screenshots and demos.
            #if DEBUG || BRISTLENOSE_SHOW_DIAGNOSTIC_OVERLAY
            if showDiagnostics {
                // Frosted capsule so the diagnostic reads on any background —
                // including the bright empty/welcome state, where first-run QA
                // happens and branch-verification from a screenshot matters most.
                // .thinMaterial + .secondary stay on the system grid (adapts to
                // light/dark automatically); no off-grid colours or opacities.
                Text(BuildInfo.current.oneLine(sidecar: serveManager?.mode?.shortSummary ?? "?"))
                    .font(.system(size: 10, design: .monospaced))
                    .foregroundStyle(.secondary)
                    .textSelection(.enabled)
                    .padding(.horizontal, 8)
                    .padding(.vertical, 4)
                    .background(.thinMaterial, in: Capsule())
                    .padding(8)
                    .allowsHitTesting(true)
                    .accessibilityHidden(true)
            }
            #endif
        }
        .preferredColorScheme(colorScheme)
        // `.preferredColorScheme` carries Dark through the SwiftUI tree (and
        // therefore the report and SwiftUI popovers), but Tahoe's unified
        // AppKit toolbar can otherwise retain the system appearance on an
        // already-open window. Keep the native window chrome on the same axis.
        .background(WindowAppearanceSynchronizer(appearance: AppAppearance.current))
        // Report chrome follows *this* window's key state. Was two
        // `NSWindow.did{Become,Resign}Key` observers with a TODO on them: they
        // fire for any window in the app — Settings, the video pop-out — so a
        // second content window would have been told it went inactive whenever
        // its sibling came forward. `controlActiveState` is the per-window
        // answer SwiftUI already computes, and it correctly reports `.inactive`
        // for the whole app losing focus, which is the other half the
        // notifications covered.
        .onChange(of: isKeyWindow, initial: true) { _, isKey in
            bridgeHandler.setWindowActive(isKey)
            windowIsKey = isKey
            // The other half of lazy start: a window that deferred its serve
            // because nobody was looking at it starts now that they are.
            //
            // Also tells the fleet this is the fronted study — which restarts it
            // if a preference or the consent state changed while it was in the
            // background, the exception that makes the lazy env fan-out safe.
            guard isKey else { return }
            if let pending = pendingStart {
                pendingStart = nil
                // Only if the window still shows the study the defer was for.
                if pending.id == selectedProjectID {
                    // The row's path now, not when the start was put off: the folder
                    // may have moved since (a copy leaving its staging folder).
                    let path = projectIndex.projects.first(where: { $0.id == pending.id })?.path
                        ?? pending.path
                    serveFleet.manager(for: pending.id).start(projectPath: path)
                }
            }
            if let id = selectedProjectID { serveFleet.front(id) }
        }
        .onReceive(NotificationCenter.default.publisher(for: .bristlenoseProjectRenamed)) { _ in
            // A sidebar rename: the handshake names it and the serve is sent it
            // (docs/design-project-name.md §3). Observed here, not in the fleet,
            // so a fleet a test makes never answers another test's rename. Every
            // window syncs; a sync is idempotent.
            serveFleet.syncHandshake()
        }
        .onReceive(NotificationCenter.default.publisher(for: .bristlenoseProjectNameStored)) { note in
            // The serve stored a rename of the project this window shows.
            guard let id = note.userInfo?["id"] as? UUID,
                  let name = note.userInfo?["name"] as? String,
                  Self.soleProject(in: selection) == id else { return }
            bridgeHandler.projectRenamed(name)
        }
        .onReceive(NotificationCenter.default.publisher(for: .bristlenoseAnonymiseChanged)) { note in
            // The Anonymise preference changed (any writer): this window's
            // report updates its switch and line at once. Only a live report:
            // one that loads later is told when it says `ready`
            // (`BridgeHandler.handleMessage`).
            guard bridgeHandler.canDispatch,
                  let on = note.userInfo?["anonymise"] as? Bool else { return }
            bridgeHandler.menuAction("preferencesChanged", payload: ["anonymise": on])
        }
        .onReceive(NotificationCenter.default.publisher(for: .bristlenosePaletteChanged)) { _ in
            // Colour-palette picker changed — apply live to the report webview
            // (runtime data-color-theme swap, no serve restart).
            bridgeHandler.setColorPalette()
        }
        // Translucent chrome (spike): the toolbar-inset was static-at-ready;
        // full-screen entry/exit swaps the window styleMask (no titlebar in
        // full-screen), so the frame-minus-contentLayoutRect delta shrinks
        // and the SPA's cached padding-top overshoots — top of content ends
        // up half-tucked under the visible toolbar. Re-post on the transition
        // notifications; both fire AFTER Apple's animation completes so the
        // window frame is stable when we read it.
        .onReceive(NotificationCenter.default.publisher(for: NSWindow.didEnterFullScreenNotification)) { _ in
            bridgeHandler.syncToolbarInset()
            SidebarFitTrace.note(
                "didEnterFullScreen", split: widths.split, detail: widths.detail, lastSidebar: widths.lastSidebar,
                floor: DetailFloor.resolve(webMinWidth: bridgeHandler.detailMinWidth,
                                           showingReport: detailPaneKind == .report),
                visibility: columnVisibility, autoCollapsed: sidebarAutoCollapsed)
        }
        .onReceive(NotificationCenter.default.publisher(for: NSWindow.didExitFullScreenNotification)) { _ in
            bridgeHandler.syncToolbarInset()
            SidebarFitTrace.note(
                "didExitFullScreen", split: widths.split, detail: widths.detail, lastSidebar: widths.lastSidebar,
                floor: DetailFloor.resolve(webMinWidth: bridgeHandler.detailMinWidth,
                                           showingReport: detailPaneKind == .report),
                visibility: columnVisibility, autoCollapsed: sidebarAutoCollapsed)
        }
        // Belt-and-braces: didResize fires many times during the full-screen
        // animation as the window frame interpolates, and once more when it
        // settles. If the fullscreen notifications don't wire the way we
        // expect, this covers it. Also covers manual resize (harmless — the
        // toolbar height doesn't change with drag-resize, so the recomputed
        // inset just re-posts the same value).
        .onReceive(NotificationCenter.default.publisher(for: NSWindow.didResizeNotification)) { _ in
            bridgeHandler.syncToolbarInset()
        }
        // A live resize of this window, start and end, for the Screens board
        // (BridgeHandler.noteLiveResize ignores other windows' notifications).
        .onReceive(NotificationCenter.default.publisher(for: NSWindow.willStartLiveResizeNotification)) { note in
            bridgeHandler.noteLiveResize(of: note.object as? NSWindow, live: true)
        }
        .onReceive(NotificationCenter.default.publisher(for: NSWindow.didEndLiveResizeNotification)) { note in
            bridgeHandler.noteLiveResize(of: note.object as? NSWindow, live: false)
        }
    }

    private var splitViewSelectionHooks: some View {
        splitViewWindowed
        .onChange(of: selection) { oldSelection, newSelection in
            lastSelectionChange = .init(from: oldSelection, to: newSelection)
            if let added = rowAddedByDrop, newSelection != [.project(added)] { rowAddedByDrop = nil }
            // Switching the viewed project never cancels a background run — the
            // pipeline runs as an independent subprocess. (The cancel-on-switch
            // confirm modal was removed in A1; serialization of the async serve
            // switch lives in applySelectionChange via `switchTask`.)
            applySelectionChange(newSelection, outgoing: Self.soleProject(in: oldSelection))
        }
        // The project's folder moved (Finder rename seen by the watcher, Locate…,
        // or bookmark healing on activation). If this window shows it, the serve
        // follows: `start` on a different path tears the old one down and
        // respawns, so the serve stops polling a path with no folder behind it.
        .onReceive(NotificationCenter.default.publisher(for: .bristlenoseProjectPathChanged)) { note in
            // Sole selection, not `contains`: a multi-selection shows no report
            // and `applySelectionChange` has just cleared these bridge paths.
            guard let id = note.userInfo?["id"] as? UUID,
                  let path = note.userInfo?["path"] as? String,
                  Self.soleProject(in: selection) == id else { return }
            bridgeHandler.selectedProjectPath = path
            bridgeHandler.selectedProjectRevealablePath = path
            rescanAfterRelocate(id)
            guard hasConsent else { return }
            if windowIsKey {
                serveFleet.manager(for: id).start(projectPath: path)
            } else {
                // In the scenario this exists for — a Finder rename — Finder
                // is frontmost and no window is key. Queue the start for the
                // moment this window is looked at, OVERWRITING any deferred
                // start that still names the old path. Without this arm the
                // serve stayed on the old path, which is the 12 Oct bug intact
                // (review finding 2).
                pendingStart = (id: id, path: path)
            }
        }
        // "Work on a copy of this project?" (plan step 6): the serve's question and
        // Analyse's, each taken at once so a second window on the study does not ask
        // too; Cancel leaves the row as it was (Q1, Q2, 13 Dec 2026).
        .modifier(UpgradeQuestionHooks(
            serveAsks: studyAsksBeforeUpgrade,
            analyseAsks: analyseAsksBeforeUpgrade,
            onServeAsks: { id in
                guard !upgradeFlowRunning, serveFleet.manager(for: id).takeUpgradeQuestion() else { return }
                runUpgradeCopyFlow(for: id, thenAnalyse: false)
            },
            onAnalyseAsks: { id in
                guard !upgradeFlowRunning, pipelineRunner.takeUpgradeQuestion(id) else { return }
                runUpgradeCopyFlow(for: id, thenAnalyse: true)
            }))
        // When consent is granted (version updated), start serve for the
        // already-selected project if one exists.
        .onChange(of: consentVersion) { _, newVersion in
            // Answered in another window: this window's first-run sheet closes
            // without recording, so its stale analytics box cannot overwrite
            // the answer just given.
            if showingAIConsent, !AIConsentView.sheetStaysOpen(
                acknowledgedVersion: newVersion, isReviewMode: aiConsentReviewMode) {
                showingAIConsent = false
            }
            // The Whisper download waits for the disclosure too.
            if hasConsent { WhisperDownloadModel.shared.checkAtLaunch() }
            // The spare waits for the disclosure too; granting it is the moment to want one.
            if hasConsent { serveFleet.standby.scheduleStart(after: StandbyPolicy.replaceDelay) }
            if hasConsent, let project = selectedProject {
                if !project.path.isEmpty && project.isAvailable {
                    serveFleet.manager(for: project.id).start(projectPath: project.path)
                }
            }
        }
        // Keep Project ▸ Stop Analysis (⌘.) enablement current as runs
        // start/stop for the selected project (selection-time sync lives in
        // applySelectionChange; `state` is low-frequency, unlike liveData).
    }

    private var splitViewCore: some View {
        splitViewSelectionHooks
        .onChange(of: pipelineRunner.state) { old, new in
            updateSelectedProjectRunState()
            scheduleReportReloadOnCompletion(old: old, new: new)
            // A finished run's session count is written by the serve importer,
            // which lands ~1s+ after the pipeline-exit signal that fires here
            // (and lives under bristlenose-output/, outside the folder watcher's
            // source-file scope). Ride out that import with a few spaced rescans
            // so the sidebar count refreshes in place — no relaunch needed.
            for id in CompletionRescan.projectsLeavingAnalysis(old: old, new: new) {
                scheduleCountRescan(projectID: id)
            }
            // A first analysis ending here predicts the Signals report being
            // built, until this window's bridge says so (SignalsPreparing).
            // "First" is what the study was when the run began (it had no
            // report), not the run stamp below, which any run outcome sets.
            for (id, state) in new {
                if case .running = state, signalsRunStarts[id] == nil {
                    signalsRunStarts[id] = SignalsPreparing.RunStart(
                        before: old[id], posts: bridgeHandler.lensAvailabilityPosts)
                }
            }
            if let id = selectedProjectID {
                let start = signalsRunStarts[id]
                if SignalsPreparing.shouldArm(
                    old: old[id], new: new[id],
                    analysedBefore: SignalsPreparing.hadReport(
                        before: start?.before, known: start != nil)) {
                    bridgeHandler.armSignalsPreparing(postsAtRunStart: start?.posts)
                }
            }
            for id in signalsRunStarts.keys {
                if case .running = new[id] ?? .idle { continue }
                signalsRunStarts[id] = nil
            }
            // Stamp the analysis baseline. Narrower than the rescan above — a
            // passive `.scanning` read must not open the F14 drift gate, since
            // no analysis happened. Write-only field; see
            // `ProjectIndex.recordPipelineRun`.
            for id in CompletionRescan.projectsFinishingRun(old: old, new: new) {
                projectIndex.recordPipelineRun(id: id)
            }
            // A finished run's credit verdict is cleared by PipelineRunner,
            // which knows the run's own provider and whether it called an LLM
            // (R40).
        }
        // Re-analyse reads the session count, which lands ~1.5 s after the run
        // ends (`scheduleCountRescan`), so the state change above still sees
        // the old one (R64).
        .onChange(of: projectIndex.unanalysed) { _, _ in
            updateSelectedProjectRunState()
        }
        .onAppear {
            // A new act on this window's report settles a pending sidebar
            // removal, so ⌘Z reaches the report again (BridgeHandler).
            bridgeHandler.removalStore = removalStore
            // Redo of a removal takes the same care as Remove: a study running
            // or queued stays, and a removed study's warm sidecar stops.
            let runner = pipelineRunner
            let fleet = serveFleet
            removalStore.setRemovalHooks(
                canRemove: { id in
                    switch runner.state[id] {
                    case .running, .queued: return false
                    default: return true
                    }
                },
                willRemove: { id in fleet.discard(id) })
            // The report's Open … in New Window: this study, at that place.
            // Fresh token, so it opens even beside a window already on it.
            bridgeHandler.openInNewWindow = { place in
                guard let project = selectedProjectID else {
                    Logger(subsystem: "app.bristlenose", category: "windows").notice("open in new window dropped: this window shows no study")
                    return
                }
                openWindow(id: "main", value: WindowSeed.fresh(
                    project: project, lens: LensMemory.remember(place.lens), place: place))
            }
            // This window's own study first; the last-used one only as a
            // fallback. Under Stage 3b the scene value is per window, so five
            // restored windows come back on five studies rather than five
            // copies of whichever was selected last.
            #if DEBUG
            NSLog("screenshot scene: onAppear seed.project=\(String(describing: seed?.project)) known=\(projectIndex.projects.map(\.name))")
            // A screenshot scene names the study and lens this window lands on.
            if seed?.project == nil, let scene = ScreenshotScene.active,
               let target = projectIndex.projects.first(where: { $0.name == scene.project }) {
                seed = WindowSeed.fresh(project: target.id, lens: scene.lens)
                // A window opened with no value may not keep a written seed, so select directly too.
                if selection.isEmpty { selection = [.project(target.id)] }
                NSLog("screenshot scene: selected \(target.name)")
                // A window that is not key starts no sidecar (lazy, below), and a capture wants a
                // key window at the scene's size, so activate and size it once it exists.
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.6) {
                    NSApp.activate(ignoringOtherApps: true)
                    if let w = NSApp.windows.first(where: { $0.isVisible && $0.canBecomeMain }) {
                        w.setContentSize(NSSize(width: scene.window.width, height: scene.window.height))
                        w.center()
                        w.makeKeyAndOrderFront(nil)
                        NSLog("screenshot scene: sized and activated \(w.frame)")
                        DispatchQueue.main.asyncAfter(deadline: .now() + 8) {
                            // A player scene waits until the video is paused and drawn.
                            scene.whenSettled {
                                scene.writeShot(of: w)
                                scene.writeOpenedWindows(excluding: w)
                                NSLog("screenshot scene: shot written")
                            }
                        }
                    }
                }
            }
            #endif
            if selection.isEmpty {
                // **A window opens on a study only if its seed names one.**
                //
                // No fallback, deliberately — and this is the second attempt.
                // The first kept a "last-used study" fallback for a seed with no
                // project, which made ⌥⌘N from a **Welcome** window open a study:
                // observed 20 Aug, and wrong twice over. New Window's job is
                // *another view of what I'm looking at*, and what you are looking
                // at is Welcome; and the fallback conjured a sidecar on a study
                // the researcher had not chosen, which is the exact decision the
                // launch behaviour above exists to stop the app making.
                //
                // Restoration is unaffected: a restored window carries the seed
                // it wrote back. `@AppStorage("selectedProjectID")` keeps only
                // its non-window jobs; it stopped being *the* selection the
                // moment windows became independent.
                applySeedSelection()
            }
            // First-run consent check.
            if !hasConsent {
                aiConsentReviewMode = false
                showingAIConsent = true
            }
        }
        // A restored window's seed arrives AFTER `onAppear` has run with nil (see
        // `WindowSeed.projectToOpen`), so the study is also taken when the seed changes.
        .onChange(of: seed?.project) { _, _ in applySeedSelection() }
        #if DEBUG
        .onChange(of: bridgeHandler.documentState) { _, state in
            if state == .spa, let scene = ScreenshotScene.active {
                scene.openInAppState(cloudImport: cloudImport, webView: bridgeHandler.webView) {
                    scene.writeReady(frame: NSApp.keyWindow?.frame)
                }
            }
        }
        // Debug-only: apply BRISTLENOSE_DEBUG_DIAGNOSTIC_FIXTURE only to
        // the currently-selected project, so the other sidebar rows keep
        // their real state for comparison. 500ms delay lets the per-project
        // scan run applyScanResult first; the override survives because
        // applyScanResult early-returns on the diagnostic states.
        //
        // The 500ms is a **heuristic, not a contract** — it's empirically
        // long enough for the initial manifest scan to settle on this Mac
        // under normal load. `_applyDebugFixture` is idempotent per-project
        // (guards via `_debugFixtureApplied: Set<UUID>`), so a late scan
        // racing past it is benign. If a slower machine ever needs a longer
        // wait, the right fix is making the override wait on the scan's
        // completion signal rather than tuning this number.
        .task(id: selectedProjectID) {
            guard let id = selectedProjectID else { return }
            try? await Task.sleep(for: .milliseconds(500))
            pipelineRunner._applyDebugFixture(to: id)
        }
        // Debug-only: if BRISTLENOSE_DEBUG_OLLAMA_PHASE is set, open the
        // local-model pill in that state at launch (no consent dance) so the
        // popover/pill UX can be QA'd without a real daemon. No-op when unset.
        .task {
            ollamaDownload.debugBootstrapFromEnv()
        }
        #endif
        // Defensive cleanup — macOS sometimes fails to fire
        // `isTargeted=false` if the cursor drag-leaves the window
        // entirely (Apple bug, intermittent for years). When the
        // sidebar disappears (window close, scene teardown), clear
        // any stale drop-target highlight state so it doesn't
        // persist into the next appearance. (gruber-pass, fce69e4.)
        .onDisappear {
            dropTargetProjectID = nil
            dropTargetFolderID = nil
            // Give the ordinal back. Deliberately does NOT renumber the
            // survivors — see `WindowRoster.claim`.
            WindowRoster.shared.release(windowID: windowID)
            // This window's study may have just lost its last window. The sweep
            // decides — it is a function of the roster, so it is safe to call
            // more often than strictly needed and safe to miss once.
            serveFleet.sweep(shownProjects: WindowRoster.shared.shownProjects)
        }
    }

    var body: some View {
        observedSplitView
        .sheet(isPresented: $showingMiroSheet) {
            if let port = serveManager?.runningPort {
                MiroSheet(
                    port: port,
                    token: serveManager?.authToken,
                    projectName: selectedProject?.name ?? "",
                    i18n: i18n,
                    screens: bridgeHandler.activeTab == .screens
                )
                .systemSheetControls()
            }
        }
        // Send to FigJam (native) — a board file for the plugin; needs a live
        // serve like the Miro sheet. Behind `BristlenoseFlags.figjamExport` (on).
        .sheet(isPresented: $showingFigJamSheet) {
            if let port = serveManager?.runningPort {
                FigJamSheet(
                    port: port,
                    token: serveManager?.authToken,
                    projectName: selectedProject?.name ?? "",
                    i18n: i18n
                )
                .systemSheetControls()
            }
        }
        // Send Feedback (native). Present in EVERY state: with a live serve the
        // sheet reads its config from `/api/health`; with no serve (the welcome
        // screen, before any project is selected) it falls back to the serve-free
        // `.serverless` config (canonical endpoint, enabled — same path the alpha
        // expiry flow uses), so the menu item is never a dead click.
        //
        // Five doors, each opening ONE sheet (R82): Help ▸ Send Feedback with
        // this window in front (`perform(.showFeedback)`), the sidebar ladybug,
        // the boot pane's Send Feedback… after a failed retry, this window's
        // page asking, and the menu's no-project-window fallback,
        // the only broadcast, which one window takes by claiming
        // `FeedbackFallback`. The last two are `FeedbackDoors`. The boot pane's
        // door, and the page's when the report's crash pane asks, open it as a
        // problem report (`FeedbackSheetMode`); the others open feedback.
        .modifier(FeedbackDoors(
            isShowing: $showingFeedbackSheet,
            mode: $feedbackSheetMode,
            feedbackRequests: bridgeHandler.feedbackRequests,
            requestedMode: bridgeHandler.requestedFeedbackMode
        ))
        .sheet(isPresented: $showingFeedbackSheet, onDismiss: resetFeedbackSheetMode) {
            // One view whatever the serve does while it is up: see
            // `FeedbackSheet.init(port:)`.
            FeedbackSheet(port: serveManager?.runningPort, i18n: i18n, mode: feedbackSheetMode, onToast: { toast.show($0) })
                .systemSheetControls()
        }
        // View ▸ Hide/Show Projects (⌘⌥S) acts on THIS window: publish our
        // `columnVisibility` binding as a scene focused value and let the menu
        // drive it directly. Replaces a `.toggleProjectsSidebar` broadcast that
        // every open window received (so two windows toggled in lockstep) plus a
        // mirror into the app-global `bridgeHandler.sidebarVisible` that the menu
        // label read (so the label could describe a different window). The
        // binding is the single source of truth the auto toolbar button already
        // drives. See `SidebarVisibilityFocus.swift`.
        .focusedSceneValue(\.sidebarVisibility, $columnVisibility)
        // Redo removed rows again: this window lets go of them.
        .onReceive(NotificationCenter.default.publisher(for: .sidebarRowsRemovedAgain)) { note in
            if let gone = note.userInfo?["selection"] as? Set<SidebarSelection> {
                selection.subtract(gone)
            }
        }
        // Undo restored a removal batch — re-apply the prior selection.
        .onReceive(NotificationCenter.default.publisher(for: .undoableRemovalRestoredSelection)) { note in
            if let restored = note.userInfo?["selection"] as? Set<SidebarSelection> {
                selection = restored
            }
        }
        // A click on a run-finished banner opens the study it was about.
        .modifier(RunBannerClickRouting(
            selection: $selection,
            knownProjects: { Set(projectIndex.projects.map(\.id)) },
            windowIsFront: { windowIsKey }
        ))
        // The paywall, in the key window only so two windows never stack two.
        .sheet(item: Binding(
            get: { subscriptionGate.paywall(for: paywallWindowID, isKey: windowIsKey) },
            set: { if $0 == nil { subscriptionGate.dismissPaywall() } }
        )) { _ in
            if let store = subscriptionGate.store {
                PaywallView(
                    store: store,
                    onNotNow: { subscriptionGate.dismissPaywall() },
                    onSubscribed: { subscriptionGate.resumePending() }
                )
                .environmentObject(i18n)
                .systemSheetControls()
            }
        }
        .sheet(isPresented: $showingAIConsent) {
            AIConsentView(
                isReviewMode: aiConsentReviewMode,
                onDismiss: { showingAIConsent = false }
            )
            .environmentObject(i18n)
            .environmentObject(ollamaDownload)
            .interactiveDismissDisabled(!aiConsentReviewMode)
            .systemSheetControls()
        }
        .modifier(CopyDropPresentation(
            newFilesSheet: $newFilesSheet,
            copyDiskSpaceAlert: $copyDiskSpaceAlert,
            i18n: i18n,
            diskSpaceMessage: diskSpaceMessage(for:),
            analyseAction: analyseActionForSheet(_:)
        ))
        .modifier(ProjectListSetAsideAlert(projectIndex: projectIndex, i18n: i18n))
        .sheet(item: $reAnalyseConfirm) { pending in
            ReAnalyseConfirmSheet(
                projectName: pending.project.name,
                sessionCount: pending.sessionCount,
                counts: pending.counts,
                onCancel: { reAnalyseConfirm = nil },
                onConfirm: {
                    let project = pending.project
                    reAnalyseConfirm = nil
                    pipelineRunner.start(project: project, clean: true)
                }
            )
            .environmentObject(i18n)
            .systemSheetControls()
        }
        .modifier(DeleteSessionPresentation(
            bridgeHandler: bridgeHandler,
            identity: { [serveManager] in
                guard let serveManager, let port = serveManager.runningPort,
                      let token = serveManager.authToken else { return nil }
                return (port: port, token: token)
            },
            i18n: i18n
        ))
        .sheet(item: $spotlightConfirm) { state in
            SpotlightConfirmSheet(
                project: state.project,
                candidate: state.candidate,
                onChoose: { choice in
                    state.resume(choice)
                    spotlightConfirm = nil
                }
            )
            .environmentObject(i18n)
            .systemSheetControls()
        }
        .alert(
            i18n.t("desktop.chrome.locateError.title"),
            isPresented: Binding(
                get: { locateError != nil },
                set: { if !$0 { locateError = nil } }
            ),
            presenting: locateError
        ) { err in
            Button(i18n.t("desktop.chrome.spotlight.chooseDifferent")) {
                let project = err.project
                locateError = nil
                // Re-enter the flow at the NSOpenPanel step. Skip Spotlight
                // since the user has already rejected its suggestion (if any).
                Task { @MainActor in
                    chooseDifferentFolder(for: project)
                }
            }
            .keyboardShortcut(.defaultAction)
            Button(i18n.t("common.buttons.cancel"), role: .cancel) {}
        } message: { err in
            // One honest message for a folder that is not an analysed project
            // — the prior split (noOutputFolder / wrongFolder) leaned on a
            // heuristic that misclassified researchers who keep recordings in
            // subdirs. A second, exact one for an analysed folder whose study
            // marker names another study: no heuristic, the ids disagree.
            Text(i18n.t(err.differentStudy
                ? "desktop.chrome.locateError.differentStudy"
                : "desktop.chrome.locateError.message"))
        }
    }

    /// The split view with this window's overlay, focused scene values and
    /// observers; `body` adds the sheets and alerts. Two expressions rather
    /// than one because the whole chain passed the type-checker's budget under
    /// Xcode 26.3 ("unable to type-check this expression in reasonable time",
    /// mac-build on macos-15, 24 Oct 2026). The view tree is the same.
    private var observedSplitView: some View {
        splitViewCore
        .overlay { ToastOverlay().environmentObject(toast) }
        // Every window-scoped menu command arrives through here, routed to
        // whichever window is key rather than broadcast to all of them — see
        // `WindowCommandFocus.swift`. Scene-scoped, not view-scoped, for the
        // reason `SidebarVisibilityFocus` documents: focus spends most of its
        // life inside the WKWebView, and a view-scoped value would drop out.
        .focusedSceneValue(
            \.windowCommands,
            WindowCommandSink(windowID: windowID, perform: { perform($0) })
        )
        // The state half of the same seam: the menu bar reads *this* window's
        // lens, undo stack and selection mirror when it is frontmost.
        .focusedSceneValue(\.bridge, bridgeHandler)
        // Mirror the lens availability onto the bridge so the View menu's
        // ⌘1–⌘5 rows can dim on it — the derivation reads objects the menu
        // bar can't see (project index, pipeline runner, serve fleet). Same
        // selection-mirror pattern as `hasSelectedProject`; `initial: true`
        // seeds it on window attach.
        .onChange(of: lensAvailability, initial: true) { _, availability in
            bridgeHandler.lensesAvailable = availability.isAvailable
        }
        // This window's own report server, for Send to Miro / FigJam in the
        // Quotes menu and the export popover (R62). The window's, not the
        // fronted one the menu bar holds: `serveFleet.front` runs only for a
        // window with a study. Same mirror pattern as `lensesAvailable`.
        .onChange(of: serveManager?.runningPort, initial: true) { _, _ in
            bridgeHandler.mirrorReportServer(serveManager)
        }
        // Take a place in the roster whenever what this window shows changes —
        // a different study, or a different lens of the same one. `initial`
        // covers the window opening already showing something.
        .onChange(of: windowGroup, initial: true) { _, group in
            windowRoster.claim(windowID: windowID, showing: group)
            serveFleet.sweep(shownProjects: windowRoster.shownProjects)
        }
        // Restore the lens this project was left on, once the report is up.
        // `isReady` is cleared by `BridgeHandler.reset()` on every project
        // switch, so this transition marks each fresh open. See `LensMemory`.
        .onChange(of: bridgeHandler.isReady) { _, ready in
            guard ready, let id = selectedProjectID, lensRestoredFor != id else { return }
            // A window opened at a place waits for the report itself: a ready
            // the boot nets fabricate (`didFinish`'s, the uncover ceiling's, a
            // status page's) has no report to go to, and would spend the place.
            // The real `ready` follows as `documentState` → `.spa` (below).
            let arrival = placeArrival(for: id)
            if arrival == .wait { return }
            lensRestoredFor = id
            pendingScreensRestore = nil
            // A lens the user clicked during boot outranks the remembered
            // one — the bridge replayed that intent on `ready` (P3), and
            // restoring on top of it would navigate away from the user's
            // explicit choice. The restore slot is still consumed above, so
            // a later `isReady` flip can't restore either.
            guard !bridgeHandler.lensIntentReplayed else {
                forgetSeedPlace()
                return
            }
            if arrival == .go, arriveAtSeedPlace(for: id) { return }
            guard let project = projectIndex.projects.first(where: { $0.id == id }) else { return }
            // The seed's lens wins over the study's remembered one: it is a
            // deliberate "open THIS lens over there", and it is what makes the
            // lens row's Open in New Window one gesture rather than two.
            let rail = usableLenses
            guard let tab = LensMemory.restore(seed?.lens, rail: rail)
                    ?? LensMemory.restore(project.lastLens, rail: rail) else {
                // Screens remembered, but this serve has not yet said it has
                // screens to show: wait for the poll rather than lose the lens.
                if readSharedScreens, (seed?.lens ?? project.lastLens) == Tab.screens.rawValue {
                    pendingScreensRestore = id
                }
                return
            }
            bridgeHandler.activateLens(tab)
            restoreAnchor(project.lastAnchor, on: tab)
        }
        // The real `ready` after a fabricated one: a window opened at a place
        // goes there now (see the `isReady` restore above).
        .onChange(of: bridgeHandler.documentState) { _, state in
            guard bridgeHandler.isReady, let id = selectedProjectID, lensRestoredFor != id else { return }
            let arrival = placeArrival(for: id)
            guard arrival == .go || arrival == .forget else { return }
            lensRestoredFor = id
            pendingScreensRestore = nil
            if arrival == .forget { forgetSeedPlace() } else { _ = arriveAtSeedPlace(for: id) }
        }
        .onReceive(serveFleet.screenReading.$available) { screensAvailableProjects = $0 }
        // Project ▸ Stop also stops a running AutoCode pass, named for it and without ⌘., which
        // stays the run's (`StopTarget.takesCommandPeriod`): follow the pass's start and end, and
        // a Stop's acknowledgement (Phase 5a review).
        // `@Published` emits before the value is stored, so read it a turn later.
        .onReceive(serveFleet.screenReading.$autocode) { _ in
            Task { @MainActor in refreshStopTarget() }
        }
        .onReceive(serveFleet.screenReading.$autocodeStopping) { _ in
            Task { @MainActor in refreshStopTarget() }
        }
        // Whether the Screens lens is usable follows this project's
        // availability (the row itself stays, dimmed). Mirrored onto the bridge
        // for the View menu's ⌘7. When it becomes unusable under the same
        // project — Read shared screens switched off, whose serve is restarting
        // without screen text — a window showing Screens moves to the dashboard
        // rather than stay on a lens it can no longer reach.
        .onChange(of: screensRail, initial: true) { old, new in
            bridgeHandler.screensLensAvailable = new.available
            guard old.project == new.project else { return }
            if new.available, let pending = pendingScreensRestore, pending == new.project {
                pendingScreensRestore = nil
                if (bridgeHandler.activeTab ?? .project) == .project {
                    bridgeHandler.activateLens(.screens)
                }
                return
            }
            guard let tab = LensMemory.landing(active: bridgeHandler.activeTab,
                                               rail: usableLenses) else { return }
            bridgeHandler.activateLens(tab)
        }
        .onChange(of: bridgeHandler.chooseGuideRequests) { _, _ in chooseDiscussionGuide() }
        .onChange(of: bridgeHandler.speakersRecodedRequests) { _, _ in rescanAfterRecode() }
        // Remember where they leave it. Gated on having restored first — see
        // `lensRestoredFor`.
        .onChange(of: bridgeHandler.activeTab) { _, tab in
            // A lens the researcher chose outranks a Screens restore still
            // waiting on the poll.
            if let tab, tab != .project { pendingScreensRestore = nil }
            guard let id = selectedProjectID, lensRestoredFor == id,
                  let lens = LensMemory.remember(tab) else { return }
            projectIndex.setLastLens(id: id, lens: lens)
            // A lens with no remembered position must clear the old one, or a
            // stale Quotes anchor would be restored against Codebook.
            if !LensAnchor.remembersPosition(tab) {
                projectIndex.setLastAnchor(id: id, anchor: nil)
            }
        }
        // …and where in it. Sessions reports its position as a route rather
        // than a scroll offset, so it comes from the window's own route memory
        // instead of the SPA's scroll reporter.
        .onChange(of: capturedAnchor) { _, anchor in
            guard let id = selectedProjectID, lensRestoredFor == id,
                  LensAnchor.remembersPosition(bridgeHandler.activeTab) else { return }
            projectIndex.setLastAnchor(id: id, anchor: anchor)
        }
        // A lens switch retires the old lens's anchor before the new lens has
        // reported one, so `capturedAnchor` goes nil without meaning "the top".
        // Clearing is handled by the activeTab observer above; this only exists
        // to note that the nil is expected.
        // Whatever `NewItemFallback` staged while there was no window to put it
        // in. `.onAppear` covers the window opened *to receive* it; `.onChange`
        // covers a window that was already up. Both drain the same one-shot.
        .onAppear { consumePendingSelection() }
        .onChange(of: projectIndex.pendingSelection) { _, _ in consumePendingSelection() }
    }

    /// Re-enter the Locate flow at the NSOpenPanel step (skips Spotlight,
    /// since this fires after the user already rejected one folder).
    private func chooseDifferentFolder(for project: Project, startingAt directory: URL? = nil) {
        let panel = NSOpenPanel()
        if let directory { panel.directoryURL = directory }
        panel.canChooseDirectories = true
        panel.canChooseFiles = false
        panel.allowsMultipleSelection = false
        panel.message = String(format: i18n.t("desktop.chrome.locateMessage"), project.name)
        panel.adoptHostAppearance()
        panel.begin { response in
            Task { @MainActor in
                guard response == .OK, let url = panel.url else { return }
                var verdict = LocateFlow.verdict(
                    url: url, expectedStudyID: project.studyID, granted: true
                )
                if verdict == .thisStudy,
                   projectIndex.otherProject(holding: url, excluding: project.id) != nil {
                    verdict = .differentStudy
                }
                if verdict == .thisStudy {
                    projectIndex.relocateProject(id: project.id, newPath: url.path)
                    rescanAfterRelocate(project.id)
                    bridgeHandler.selectedProjectPath = url.path
                    bridgeHandler.selectedProjectAvailable = true
                    bridgeHandler.selectedProjectRevealablePath = url.path
                    if selection.contains(.project(project.id)), hasConsent {
                        serveFleet.manager(for: project.id).start(projectPath: url.path)
                    }
                } else {
                    locateError = LocateErrorState(
                        project: project, pickedURL: url,
                        differentStudy: verdict == .differentStudy
                    )
                }
            }
        }
    }

    /// File ▸ Add Files… — the menu-driven twin of drag-drop. Presents an open
    /// panel, then routes the chosen files through `handleDropOnProject` (the
    /// same intake path as a drop: guards → copy → incremental run for
    /// folder-shaped analysed projects). Toasts if no single project is selected.
    private func addFilesToSelectedProject() {
        // Unreachable from the menu, which now dims without a selection, and
        // unreachable by drag, where you drop *on* something. Kept as a guard,
        // not as a message: there is no researcher to inform here.
        guard let id = selectedProjectID else { return }
        let projectName = projectIndex.projects.first(where: { $0.id == id })?.name ?? ""
        let panel = NSOpenPanel()
        panel.canChooseFiles = true
        panel.canChooseDirectories = false
        panel.allowsMultipleSelection = true
        // Only what the drop path keeps: anything else was pickable and then
        // filtered out without a word (R48).
        panel.allowedContentTypes = Self.addFilesContentTypes
        // …and by extension too: a type lets in everything that conforms to it.
        panel.delegate = AddFilesPanelFilter.shared
        panel.prompt = i18n.t("desktop.chrome.addFilesPrompt")
        panel.message = String(format: i18n.t("desktop.chrome.addFilesMessage"), projectName)
        // Match the app's appearance (window's forced `.preferredColorScheme`);
        // a free-floating panel otherwise follows the system theme.
        panel.adoptHostAppearance()
        panel.begin { response in
            Task { @MainActor in
                guard response == .OK, !panel.urls.isEmpty else { return }
                // Reuse the drop path — extension filtering, copy, and the
                // incremental-run wire (Phase 1) all live in handleDropOnProject.
                handleDropOnProject(id: id, urls: panel.urls, fromPanel: true)
            }
        }
    }

    /// A speaker recode into or out of participant landed (§J7 R3): the session
    /// is owed a re-analysis, which offers Analyse. The count comes from the
    /// database, and the folder watcher never sees the database change, so read
    /// it again: now, and twice more in case the serve's write was still in the
    /// WAL behind another reader (the immutable read cannot see it there).
    private func rescanAfterRecode() {
        guard let project = selectedProject else {
            Logger(subsystem: "app.bristlenose", category: "recode").notice(
                "A recode landed with no project selected; the sidebar reads it at the next scan")
            return
        }
        let id = project.id
        projectIndex.rescan(projectID: id)
        Task { @MainActor in
            for delay in [1.5, 4.0] {
                try? await Task.sleep(for: .seconds(delay))
                projectIndex.rescan(projectID: id)
            }
        }
    }

    /// The Discussion lens's "Add your guide…" on the Mac (plan §4): a native
    /// open panel, the file copied into the project's guide folder, then
    /// **Analyse** — which resumes, so only the discussion stage runs and
    /// nothing the researcher edited is lost. Another study running: this one
    /// queues behind it. This study running: it runs again when that run ends
    /// (`PipelineRunner.analyseForNewGuide`); until 16 Dec 2026 the copy
    /// landed and nothing said so.
    private func chooseDiscussionGuide() {
        guard let project = selectedProject, !project.path.isEmpty else { return }
        let panel = NSOpenPanel()
        panel.canChooseFiles = true
        panel.canChooseDirectories = false
        panel.allowsMultipleSelection = false
        panel.allowedContentTypes = DiscussionGuide.contentTypes
        panel.message = i18n.t("desktop.discussion.choosePanelMessage")
        panel.adoptHostAppearance()
        panel.begin { response in
            Task { @MainActor in
                guard response == .OK, let url = panel.url else { return }
                let installed: URL
                do {
                    installed = try DiscussionGuide.install(url, into: URL(fileURLWithPath: project.path))
                } catch {
                    let alert = NSAlert()
                    alert.messageText = i18n.t("desktop.discussion.copyFailed")
                    // Our own refusal reads in the app's language; a system
                    // error keeps the sentence macOS already localised.
                    alert.informativeText = (error as? DiscussionGuide.InstallError)
                        .map { i18n.t($0.localeKey) } ?? error.localizedDescription
                    if let host = PanelHost.window {
                        alert.beginSheetModal(for: host)
                    } else {
                        alert.runModal()
                    }
                    return
                }
                if pipelineRunner.analyseForNewGuide(project) {
                    // The guide tab says "Reading your guide…" until the run ends;
                    // the report reloads then (finished, failed or stopped), which
                    // clears it. Name only, never the path.
                    bridgeHandler.menuAction("discussionGuidePending",
                                             payload: ["file": installed.lastPathComponent])
                }
            }
        }
    }

    // MARK: - Selection change

    /// Open this window's seeded study if it has none selected yet.
    private func applySeedSelection() {
        if let wanted = WindowSeed.projectToOpen(
            seed: seed, selectionIsEmpty: selection.isEmpty,
            knownProjects: Set(projectIndex.projects.map(\.id))) {
            selection = [.project(wanted)]
        }
    }

    /// Resolve a sidebar selection — wires bridge state and orchestrates the
    /// serve sidecar lifecycle via `switchProject`. Called directly from
    /// `.onChange(of: selection)`. Switching the viewed project never blocks on
    /// or cancels a background pipeline run — the run is an independent
    /// subprocess (the cancel-on-switch confirm modal was removed in A1).
    private func applySelectionChange(_ newSelection: Set<SidebarSelection>,
                                      outgoing: UUID? = nil) {
        bridgeHandler.reset()

        let sole = newSelection.count == 1 ? newSelection.first : nil

        switch sole {
        case .project(let id):
            PerfSignpost.begin(.projectSelect, scope: bridgeHandler.perfScope)
            bridgeHandler.selectedFolderName = ""
            if let project = projectIndex.projects.first(where: { $0.id == id }) {
                persistedProjectID = id.uuidString
                // …and into this window's scene value, so restoration brings it
                // back on the study it was SHOWING, not the one it opened on.
                if seed?.project != id {
                    // Keep this window's own token — replacing it would change
                    // the window's identity mid-life. Clear the seeded lens once
                    // consumed, so a later switch honours the study's own memory.
                    seed = WindowSeed(token: seed?.token ?? UUID(), project: id, lens: nil)
                }
                bridgeHandler.selectedProjectPath = project.path
                bridgeHandler.selectedProjectAvailable = project.isAvailable
                bridgeHandler.selectedProjectRevealablePath = revealPath(for: project) ?? ""
                bridgeHandler.hasSelectedProject = true
                bridgeHandler.mirrorSelectedProjectRun(
                    project: project, state: pipelineRunner.state[id],
                    data: projectIndex.unanalysed[id],
                    runIsOwnedElsewhere: !pipelineRunner.canStop(id),
                    autocode: serveFleet.screenReading.autocode[id],
                    autocodeStopping: serveFleet.screenReading.autocodeStopping[id] != nil)
                projectIndex.updateLastOpened(id: id)
                // Gate serve on consent + availability — nothing is sent to a
                // provider before the user has seen the AI data disclosure
                // (Apple 5.1.2(i)). ("No data leaves the machine" is not the
                // claim: the analysis IS an outbound call. See SECURITY.md.)
                if hasConsent && !project.path.isEmpty && project.isAvailable {
                    let path = project.path
                    // No switch: under the fleet a window *observes a different
                    // manager*, and that manager starts its own sidecar. The old
                    // `switchProject`'s same-path no-op, generation bump and
                    // liveness probe all guarded ONE shared serve from concurrent
                    // switchers; none has a per-project analogue.
                    //
                    // `switchTask` stays, and stays per-window: it serialises
                    // *this window's* async work, not the serve. That distinction
                    // is what keeps one epoch counter per instance rather than two
                    // ownership axes accreting.
                    switchTask?.cancel()
                    switchTask = Task { @MainActor in
                        guard !Task.isCancelled else { return }
                        // **Lazy: a background window does not spawn a sidecar.**
                        //
                        // The appliance copes rather than asking the researcher
                        // to. Select twelve projects and open them all and you
                        // get twelve windows and one or two serves — the rest
                        // start when you look at them. Which is why the folder
                        // command needs no "are you sure" dialog counting
                        // servers at you: Finder lets you select-all-and-open
                        // without a word, and the cost
                        // should be ours to manage.
                        //
                        // `design-workspace.md`'s memory model already said this
                        // — live-if-visible, discarded-if-occluded — and
                        // `ServeReaping` is the other half.
                        //
                        // **Live question, parked 20 Aug — judge by feel first.**
                        // This gates on `isKeyWindow`, which is live-if-*focused*
                        // and stricter than the model's live-if-*visible*: three
                        // windows side by side on a big screen are all visible,
                        // only one is key, so two sit unstarted while you look
                        // straight at them. `NSWindow.occlusionState` is the
                        // honest signal and switching is cheap.
                        //
                        // Whether any of it is tolerable depends on **cold-start
                        // time**, which nobody has measured since the A2 warm
                        // pool was deleted — and that pool existed precisely
                        // because cold start was "multi-second". Under ~500 ms
                        // lazy is invisible; at multi-second it grates on every
                        // switch regardless of the predicate. Measure before
                        // tuning, and be willing to revert to eager and pay the
                        // memory: the researcher expects to switch context and
                        // see their work.
                        //
                        // The row's path as it is NOW, not as captured: a copy made by
                        // Work on a Copy is selected in its staging folder and has moved
                        // by the time this runs, and a start on the old path tore down
                        // the copy's engine (owner's walk, 18 Dec 2026).
                        let path = projectIndex.projects.first(where: { $0.id == id })?.path ?? path
                        guard windowIsKey else {
                            pendingStart = (id: id, path: path)
                            return
                        }
                        serveFleet.manager(for: id).start(projectPath: path)
                        // App-level windows (System Health, Run Inspector) and
                        // the boot log are about "the serve you are looking at".
                        // The window that most recently adopted a study is it —
                        // and `front` also restarts it if a preference or the
                        // consent state changed while nobody was looking at it.
                        serveFleet.front(id)
                    }
                } else {
                    // Not serving this project (empty path, unavailable, or
                    // consent not yet granted) — stop the prior sidecar so it
                    // doesn't linger. Symmetric with the .folder / default arms;
                    // the detail pane shows the onboarding / Locate state, not the
                    // old project's report. Safe in the no-consent case: serve is
                    // consent-gated (never running pre-consent), and granting
                    // consent (re)starts via the .onChange(of: consentVersion) →
                    // start() path, not this one.
                    stopServeIfLastProjectWindow(outgoing: outgoing)
                }
            }
        case .folder(let id):
            pendingStart = nil
            persistedProjectID = ""
            bridgeHandler.selectedProjectPath = ""
            bridgeHandler.selectedProjectRevealablePath = ""
            bridgeHandler.selectedProjectIsRunning = false
            bridgeHandler.selectedProjectCanStop = false
            bridgeHandler.selectedProjectStopTarget = .none
            bridgeHandler.selectedProjectIsAnalysed = false
            bridgeHandler.hasSelectedProject = false
            bridgeHandler.selectedFolderName =
                projectIndex.folders.first { $0.id == id }?.name ?? ""
            stopServeIfLastProjectWindow(outgoing: outgoing)
        default:
            // Multi-select or empty — stop serve, clear state.
            pendingStart = nil
            persistedProjectID = ""
            bridgeHandler.selectedProjectPath = ""
            bridgeHandler.selectedProjectRevealablePath = ""
            bridgeHandler.selectedProjectIsRunning = false
            bridgeHandler.selectedProjectCanStop = false
            bridgeHandler.selectedProjectStopTarget = .none
            bridgeHandler.selectedProjectIsAnalysed = false
            bridgeHandler.hasSelectedProject = false
            bridgeHandler.selectedFolderName = ""
            stopServeIfLastProjectWindow(outgoing: outgoing)
        }
    }

    /// The one project a selection shows, or nil for a folder, several items,
    /// or nothing — the shape `applySelectionChange` switches on, extracted so
    /// the outgoing selection can be read the same way.
    private static func soleProject(in selection: Set<SidebarSelection>) -> UUID? {
        guard selection.count == 1, case .project(let id)? = selection.first else { return nil }
        return id
    }

    /// Stop the sidecar — but only if this window is the last one that needed it.
    ///
    /// Selection is per window; the sidecar is not. Every arm of
    /// `applySelectionChange` that isn't "serve this project" used to call
    /// `serveManager.stop()` on everyone's behalf, and the blast radius was
    /// total: killing the serve mints a new port on the next start, every
    /// window's web view is keyed on the port (`ServeSession.viewID`), so they
    /// all remount and land back on the Project dashboard.
    ///
    /// That made two ordinary acts destructive as soon as a second window
    /// existed — **opening a new window** (it starts with no selection and hits
    /// the default arm before restoring its project) and **going to the welcome
    /// screen** (deselecting). Both reset every other window. Reported from the
    /// first real multi-window run, 16 Aug 2026.
    ///
    /// The cancel stays unconditional: `switchTask` is this window's own.
    ///
    /// `outgoing` is the project the selection just LEFT. It used to read
    /// `serveManager`, which derives from the *new* selection — nil for a
    /// folder, several items or nothing, and the new project's own (idle)
    /// manager when the new project could not be served — so the prior serve
    /// was never the one stopped here; only the 90 s reaper ever got it.
    private func stopServeIfLastProjectWindow(outgoing: UUID?) {
        switchTask?.cancel()
        guard !windowRoster.anyProjectShown(excluding: windowID) else { return }
        guard let outgoing else { return }
        serveFleet.managers[outgoing]?.stop()
    }

    // MARK: - Notification receivers (extracted to reduce body complexity)
    // Split into a ViewModifier to keep the main body within type-checker limits.

    // MARK: - Window-scoped menu commands

    /// Run a menu command in **this** window.
    ///
    /// The single door the menu bar reaches this window through, published as
    /// `WindowCommandSink`. Replaces fourteen `NotificationCenter` receivers
    /// that every open window answered — see `WindowCommandFocus.swift` for the
    /// taxonomy and `docs/design-workspace.md` §"P1's taxonomy".
    private func perform(_ command: WindowCommand) {
        switch command {
        case .newProject:
            createNewProject()
        case .newFolder:
            createNewFolder()

        case .showAIConsent:
            aiConsentReviewMode = true
            showingAIConsent = true
        case .showMiro:
            // The native sheet drives the same Python REST endpoints the web
            // panel uses, so it needs a live serve. The entry is only reachable
            // with a project open; this is the belt.
            if serveManager?.runningPort != nil { showingMiroSheet = true }
        case .showFigJam:
            if serveManager?.runningPort != nil { showingFigJamSheet = true }
        case .showSessionsSwitcher:
            sessionsSwitcherRequest += 1
        case .showFeedback:
            showingFeedbackSheet = true
        case .applyDebugFixture(let scenario):
            applyDebugFixture(named: scenario)

        case .addFiles:
            addFilesToSelectedProject()
        case .renameProject:
            // Both paths, deliberately: the AppKit outline is the shipping
            // sidebar and answers `renameRequest`; `renamingProjectID` drives
            // the SwiftUI sidebar, which is inert while the outline renders.
            if case .project(let id) = soleSelection { renamingProjectID = id }
            renameRequest += 1
        case .renameFolder:
            if case .folder(let id) = soleSelection { renamingFolderID = id }
            renameRequest += 1
        case .getInfo:
            getInfoRequest += 1
        case .deleteFolder:
            deleteSelectedFolders()
        case .moveProject(let folderID):
            guard case .project(let projectID) = soleSelection else { return }
            projectIndex.moveProject(projectId: projectID, toFolder: folderID)
        case .revealTranscripts:
            guard let target = TranscriptsRevealTarget.resolve(
                projectPath: bridgeHandler.selectedProjectPath
            ) else { return }
            NSWorkspace.shared.selectFile(nil, inFileViewerRootedAtPath: target)
        case .locateProject:
            if let project = selectedProject { locateProject(project) }
        case .stopProject:
            // The run when the app can stop one, else a running AutoCode pass (`StopTarget`,
            // Phase 5a review): one decision, shared with the menu's label and the row's menu.
            guard let project = selectedProject else { return }
            switch StopTarget.resolve(
                pipelineCanStop: pipelineRunner.canStop(project.id),
                autocode: serveFleet.screenReading.autocode[project.id],
                stopping: serveFleet.screenReading.autocodeStopping[project.id] != nil) {
            case .pipeline: pipelineRunner.cancel(project: project)
            case .autocode(let framework):
                serveFleet.screenReading.stopAutoCode(project.id, framework: framework)
            case .none: break
            }
        case .reAnalyseProject:
            // `--clean` moves `bristlenose-output/` aside — the whole directory,
            // database included — and discards it once the new run succeeds
            // (since 30 Aug 2026; an `rmtree` before that), so this discards the
            // analysis and every edit made on top of it. `askToReAnalyse`
            // always confirms: with the counted list, with none when there is
            // no curation to lose, or with a sentence when it could not be
            // counted (`ReAnalyseDecision`).
            if let project = selectedProject { askToReAnalyse(project) }
        case .removeFromSidebar:
            removeSelectedProjectsFromSidebar()
        }
    }

    /// Delete every selected folder. Projects inside them are unaffected —
    /// `removeFolder` re-parents rather than cascading — and the delete is one undo
    /// (R54), so it asks nothing.
    private func deleteSelectedFolders() {
        let folderIds = selection.compactMap { sel -> UUID? in
            if case .folder(let id) = sel { return id }
            return nil
        }
        deleteFolders(folderIds)
    }

    /// The one path every folder delete takes: the selection forgets the folders, and
    /// `UndoableRemovalStore` records the delete so Edit ▸ Undo brings them back.
    private func deleteFolders(_ ids: [UUID]) {
        let prior = selection
        for id in ids { selection.remove(.folder(id)) }
        removalStore.deleteFolders(ids, priorSelection: prior)
    }

    /// Diagnostics ▸ Diagnostic fixtures — inject a synthesised state into this
    /// window's selected project. No-op outside DEBUG, where the harness that
    /// applies it doesn't ship.
    private func applyDebugFixture(named scenario: String) {
        #if DEBUG
        guard let id = selectedProjectID else { return }
        pipelineRunner.applyDebugFixture(named: scenario, to: id)
        #endif
    }

    /// Take whatever `NewItemFallback` staged for the next window to appear.
    /// One-shot: `consumePendingSelection` clears as it reads, so a second
    /// window opening in the same run loop doesn't also grab it.
    private func consumePendingSelection() {
        guard let pending = projectIndex.consumePendingSelection() else { return }
        selection = [pending]
    }

    // MARK: - Project and folder creation

    /// Create a new project and put it in inline rename mode.
    private func createNewProject() {
        let project = projectIndex.addProject(name: i18n.t("desktop.chrome.newProject"), path: "")
        selection = [.project(project.id)]
        renamingProjectID = project.id            // SwiftUI sidebar path (flag-off)
        projectIndex.pendingRename = project.id   // AppKit sidebar path (shipping)
    }

    /// Create a new folder and put it in inline rename mode.
    private func createNewFolder() {
        let folder = projectIndex.addFolder(name: i18n.t("desktop.chrome.newFolder"))
        selection = [.folder(folder.id)]
        renamingFolderID = folder.id            // SwiftUI sidebar path (flag-off)
        projectIndex.pendingRename = folder.id  // AppKit sidebar path (shipping)
    }

    /// Folder-context-menu delete. Both kinds of removal route via
    /// `UndoableRemovalStore`: projects through
    /// `removeFromSidebarContextMenu(targetingProject:)`, folders through
    /// `deleteFolders(_:)`.
    private func deleteFromContextMenu(targetingFolder id: UUID) {
        if selection.contains(.folder(id)) {
            deleteSelectedFolders()
        } else {
            // Right-clicked row is not in the current selection — leave
            // selection alone (Finder behaviour) and act only on the target.
            removalStore.deleteFolders([id], priorSelection: selection)
        }
    }

    /// Best path to reveal in Finder. For `.ready` projects use the live path;
    /// for `.cantFind`, fall back to `lastSeenPath` so Finder can show its
    /// own dead-alias UX (HANDOFF §7). Returns nil when there is no path to
    /// hand to Finder, which is the signal to dim the menu item.
    private func revealPath(for project: Project) -> String? {
        if project.isAvailable, !project.path.isEmpty { return project.path }
        let fallback = project.lastSeenPath
        return fallback.isEmpty ? nil : fallback
    }

    private func canRevealInFinder(_ project: Project) -> Bool {
        revealPath(for: project) != nil
    }

    private func revealInFinder(_ project: Project) {
        guard let path = revealPath(for: project) else { return }
        NSWorkspace.shared.selectFile(nil, inFileViewerRootedAtPath: path)
    }

    /// Ask before rebuilding. The sheet lists what the researcher would lose,
    /// and draws no list when that is nothing.
    ///
    /// The counts come off the project database at the moment of asking rather
    /// than from anything cached: a sheet that measures has to measure now. The
    /// read is a handful of `COUNT(*)`s over an already-open-and-closed
    /// connection, and it happens once per menu click.
    private func askToReAnalyse(_ project: Project) {
        // Off the main actor: the read opens the database file, and on an
        // iCloud-evicted or sleeping-volume project that is a materialisation
        // the menu click would beachball for. Nothing here is time-critical —
        // the sheet appears when the count does.
        let root = URL(fileURLWithPath: project.path)
        Task { @MainActor in
            let counts = await Task.detached { CurationCountsReader.read(projectRoot: root) }.value
            let shown: CurationCounts?
            switch ReAnalyseDecision.decide(counts) {
            case .confirm(let measured):
                shown = measured
            case .confirmUnreadable:
                // Could not count: ask, and say so. Never proceed on a read
                // that failed — that ran --clean unasked until 21 Oct 2026.
                shown = nil
            }
            reAnalyseConfirm = PendingReAnalyse(
                project: project,
                sessionCount: projectIndex.unanalysed[project.id]?.sessionCount ?? 0,
                counts: shown
            )
        }
    }

    /// The sheet's primary action, or `nil` when **Analyse** is not on offer
    /// for this project right now.
    ///
    /// Asks `SidebarOutlineController.analyseIsOffered` — the same predicate
    /// the context menu asks — rather than re-deriving "has a path, reachable,
    /// pipeline free". Two copies of that reasoning is how a sheet comes
    /// to offer a run the menu says is unavailable.
    private func analyseActionForSheet(_ sheet: NewFilesSheetState) -> (() -> Void)? {
        guard let project = projectIndex.projects.first(where: { $0.id == sheet.projectID })
        else { return nil }
        guard SidebarOutlineController.analyseIsOffered(
            hasPath: !project.path.isEmpty,
            isAvailable: project.isAvailable,
            state: pipelineRunner.state[project.id],
            data: projectIndex.unanalysed[project.id]
        ) else { return nil }
        return { pipelineRunner.start(project: project) }
    }

    /// Open the watcher-mode unanalysed-files sheet for a project. No-op if
    /// the watcher hasn't reported any deltas yet (shouldn't be reachable
    /// from the subtitle Button, but defended for safety).
    private func openUnanalysedSheet(for project: Project) {
        guard let state = projectIndex.unanalysed[project.id], state.hasDeltas
        else { return }
        newFilesSheet = NewFilesSheetState(
            projectID: project.id,
            projectName: project.name,
            newFiles: state.newFiles,
            missingFiles: state.missingFiles
        )
    }

    /// Re-read the manifest once a Locate has re-anchored the project. When the
    /// folder was already at its path (a re-grant), availability does not
    /// change, so nothing else would clear a "Can't be read" row until the
    /// next launch.
    private func rescanAfterRelocate(_ id: UUID) {
        guard let fresh = projectIndex.projects.first(where: { $0.id == id }) else { return }
        pipelineRunner.scan(project: fresh)
    }

    private func locateProject(_ project: Project) {
        // The folder is where the project says it is, so the location is not
        // the question — the permission is. Spotlight can only return a URL
        // with no sandbox grant, from which no security-scoped bookmark can be
        // made; the open panel is the grant. Open it on the folder itself so
        // one click on Open re-grants.
        if !project.path.isEmpty,
           FileManager.default.fileExists(atPath: project.path) {
            chooseDifferentFolder(for: project,
                                  startingAt: URL(fileURLWithPath: project.path, isDirectory: true))
            return
        }
        let flow = LocateFlow(project: project, i18n: i18n)
        flow.run(
            confirm: { candidate in
                await withCheckedContinuation { (cont: CheckedContinuation<SpotlightConfirmChoice, Never>) in
                    Task { @MainActor in
                        spotlightConfirm = SpotlightConfirmState(
                            project: project, candidate: candidate, resume: { choice in
                                cont.resume(returning: choice)
                            }
                        )
                    }
                }
            },
            completion: { [self] result in
                switch result {
                case .located(let url)
                    where projectIndex.otherProject(holding: url, excluding: project.id) != nil:
                    // Another row's folder: never two rows on one study.
                    locateError = LocateErrorState(
                        project: project, pickedURL: url, differentStudy: true
                    )
                case .located(let url):
                    projectIndex.relocateProject(id: project.id, newPath: url.path)
                    rescanAfterRelocate(project.id)
                    bridgeHandler.selectedProjectPath = url.path
                    bridgeHandler.selectedProjectAvailable = true
                    bridgeHandler.selectedProjectRevealablePath = url.path
                    if selection.contains(.project(project.id)), hasConsent {
                        serveFleet.manager(for: project.id).start(projectPath: url.path)
                    }
                case .invalidFolder(let pickedURL):
                    locateError = LocateErrorState(project: project, pickedURL: pickedURL)
                case .differentStudy(let pickedURL):
                    locateError = LocateErrorState(
                        project: project, pickedURL: pickedURL, differentStudy: true
                    )
                case .needsGrant(let pickedURL):
                    // Spotlight found it but this process may not read its study
                    // id yet: the panel at that folder is the grant, and its pick
                    // is checked again with the id readable.
                    chooseDifferentFolder(for: project, startingAt: pickedURL)
                case .cancelled:
                    break
                }
            }
        )
    }

    /// Remove the selected project(s) from the sidebar via the undoable store.
    /// All selected projects go into a single Pending batch — undo restores
    /// the whole batch at once, toast reads "N projects removed" when N>1.
    /// Projects whose pipeline is .running / .queued are skipped with a
    /// per-project toast (symmetric with `handleDropOnProject`).
    private func removeSelectedProjectsFromSidebar() {
        let candidates: [Project] = selection.compactMap { sel in
            guard case .project(let id) = sel else { return nil }
            return projectIndex.projects.first { $0.id == id }
        }
        // A running project is not removable, and both menus now decline to
        // offer the command for one — so this partition is the multi-select
        // case. The removable rows go and the running one stays, selected and
        // visible, which is the feedback: the thing that changed is the
        // message. There used to be a toast naming the blocked project; it was
        // telling the researcher something the sidebar was about to show them.
        let (removable, _) = partitionRemovable(candidates)
        guard !removable.isEmpty else { return }
        // Puff the rows before they leave the model — the rect is only
        // computable while the row exists. See `handleWillRemoveProjects`.
        NotificationCenter.default.post(
            name: .bristlenoseWillRemoveProjects,
            object: nil,
            userInfo: ["ids": removable.map(\.id)]
        )
        // Don't leave a warm sidecar serving a project the user just removed.
        for project in removable { serveFleet.discard(project.id) }
        let priorSelection = selection
        for project in removable {
            selection.remove(.project(project.id))
        }
        removalStore.removeFromSidebar(removable, priorSelection: priorSelection)
    }

    /// Same logic but for the context-menu single-row case (Finder pattern —
    /// applies to all selected rows if the clicked row is part of the selection,
    /// otherwise to only that row).
    private func removeFromSidebarContextMenu(targetingProject id: UUID) {
        if selection.contains(.project(id)) {
            removeSelectedProjectsFromSidebar()
            return
        }
        guard let project = projectIndex.projects.first(where: { $0.id == id }) else { return }
        // Unreachable while running — the context menu omits the item entirely
        // for a running project (`buildProjectMenu`). Kept as a guard, without
        // a message: there is nothing to tell someone who was never offered it.
        let (removable, _) = partitionRemovable([project])
        guard !removable.isEmpty else { return }
        for project in removable { serveFleet.discard(project.id) }
        removalStore.removeFromSidebar(removable, priorSelection: selection)
    }

    /// Split candidates into (removable, blocked-by-running-pipeline).
    /// Pipeline-state coupling avoids the "remove + sidecar keeps writing for
    /// hours" footgun. Symmetric with `handleDropOnProject`'s `.running` /
    /// `.queued` rejection.
    private func partitionRemovable(_ projects: [Project]) -> (removable: [Project], blockedNames: [String]) {
        var removable: [Project] = []
        var blocked: [String] = []
        for project in projects {
            switch pipelineRunner.state[project.id] {
            case .running, .queued:
                blocked.append(project.name)
            default:
                removable.append(project)
            }
        }
        return (removable, blocked)
    }

    // MARK: - Drag and drop

    /// File extensions accepted by the Bristlenose pipeline.
    /// Matches `ALL_EXTENSIONS` in `bristlenose/models.py` (includes `.txt` transcripts).
    /// Directories are always accepted (they become project roots).
    /// Also what the AppKit sidebar refuses a drag by, and what File ▸ Add
    /// Files… offers (R48), so all three answer from this one list.
    static let acceptedExtensions: Set<String> = [
        // Audio
        "wav", "mp3", "m4a", "flac", "ogg", "wma", "aac",
        "aiff", "aif", "caf",
        // Video
        "mp4", "m4v", "mov", "avi", "mkv", "webm",
        "wmv", "asf", "mts", "m2ts", "3gp", "flv", "mpg", "mpeg",
        // Subtitles
        "srt", "vtt",
        // Documents
        "docx", "txt",
    ]

    /// The Add Files panel's types, from the same list. A type is offered
    /// with everything that conforms to it, so `.txt` also lets a `.md`
    /// through, which the drop path then filters out.
    static var addFilesContentTypes: [UTType] {
        acceptedExtensions.sorted().compactMap { UTType(filenameExtension: $0) }
    }

    /// Whether the Add Files panel lets `url` be picked: a folder to open, or a
    /// file whose own extension the drop path keeps. The types above match by
    /// conformance, which let a `.md` through as plain text.
    static func addFilesShouldEnable(_ url: URL) -> Bool {
        if (try? url.resourceValues(forKeys: [.isDirectoryKey]))?.isDirectory == true { return true }
        return acceptedExtensions.contains(url.pathExtension.lowercased())
    }

    /// The Add Files panel's delegate. Held here because a panel's delegate is weak.
    final class AddFilesPanelFilter: NSObject, NSOpenSavePanelDelegate {
        static let shared = AddFilesPanelFilter()
        func panel(_ sender: Any, shouldEnable url: URL) -> Bool {
            ContentView.addFilesShouldEnable(url)
        }
    }

    /// Filter URLs to only accepted media types. Directories always pass.
    static func filterAcceptedURLs(_ urls: [URL]) -> [URL] {
        urls.filter { url in
            if url.hasDirectoryPath { return true }
            let ext = url.pathExtension.lowercased()
            return acceptedExtensions.contains(ext)
        }
    }

    /// Shallow check: does any direct child of `folder` itself look like an
    /// analysed Bristlenose project? If yes, returns that child's basename.
    /// Used to reject drops of a folder that *contains* a project (per
    /// plan §11 drop-matrix row).
    private static func containedAnalysedProjectName(in folder: URL) -> String? {
        let fm = FileManager.default
        guard let entries = try? fm.contentsOfDirectory(
            at: folder,
            includingPropertiesForKeys: [.isDirectoryKey],
            options: [.skipsHiddenFiles, .skipsSubdirectoryDescendants]
        ) else { return nil }
        for entry in entries where entry.hasDirectoryPath {
            if LocateFlow.folderLooksAnalysed(url: entry) {
                return entry.lastPathComponent
            }
        }
        return nil
    }

    /// Format the disk-space alert body using a ByteCountFormatter.
    /// Extracted from the alert closure to keep the body type-checker
    /// expression-size manageable.
    private func diskSpaceMessage(for alert: CopyDiskSpaceAlertState) -> String {
        let formatter = ByteCountFormatter()
        formatter.countStyle = .file
        let needed = formatter.string(fromByteCount: alert.needed)
        let available = formatter.string(fromByteCount: alert.available)
        return String(
            format: i18n.t("desktop.chrome.copyDiskSpaceMessage"),
            needed, available
        )
    }

    /// Handle files/folders dropped from Finder onto the sidebar free space,
    /// or onto the empty "Drop a folder" pane (one route for both doors, R46).
    /// - Folder: create project pointing to that directory (scan all files)
    /// - File(s), several folders or a mix: ask where a new study folder goes
    ///   and copy them into it (`createProjectFromURLs`)
    /// De-duplicates by path — if a project already exists for that folder, selects it.
    /// `.dropDestination(for: URL.self)` hands us pre-resolved URLs — no
    /// NSItemProvider loading dance. Empty-sidebar drop → create/locate
    /// project; per-row drops route to `handleDropOnProject`.
    private func handleDrop(urls: [URL]) {
        let accepted = Self.filterAcceptedURLs(urls)
        if !accepted.isEmpty { PerfSignpost.begin(.dropAck, scope: bridgeHandler.perfScope) }
        processDroppedURLs(accepted)
    }

    /// Handle Finder content dropped onto a project-sidebar-folder row.
    /// Routes through the same `processDroppedURLs` machinery as the empty-
    /// sidebar path, with `intoFolder:` set so the new project lands inside
    /// the target folder. Auto-expands the folder so the user sees the row
    /// they just created (Q4=a in plan Decisions block).
    ///
    /// Vocabulary discipline (Gruber pass, 19 May 2026): in *code comments*
    /// distinguish "project-sidebar-folder" (the `Folder` model in our
    /// sidebar) from "Finder folder" (a directory on disk). User-facing
    /// strings still collapse to "folder" — sidebar context disambiguates.
    private func handleDropOnFolder(id folderID: UUID, urls: [URL]) {
        let accepted = Self.filterAcceptedURLs(urls)
        guard !accepted.isEmpty else { return }
        PerfSignpost.begin(.dropAck, scope: bridgeHandler.perfScope)
        projectIndex.setFolderCollapsed(id: folderID, collapsed: false)
        processDroppedURLs(accepted, intoFolder: folderID)
    }

    /// Process collected URLs from a sidebar drop. `intoFolder` is non-nil
    /// for drops on a project-sidebar-folder row (see `handleDropOnFolder`);
    /// nil for empty-sidebar and empty-pane drops, which create at root.
    private func processDroppedURLs(_ urls: [URL], intoFolder folderID: UUID? = nil) {
        Task {
            let payload = await Task.detached(priority: .userInitiated) {
                SidebarFinderDrop.resolve(
                    urls, acceptedExtensions: Self.acceptedExtensions,
                    folderLooksAnalysed: SidebarFinderDrop.locallyLooksAnalysed
                )
            }.value
            let selectionBefore = selection
            processDroppedURLs(urls, intoFolder: folderID, payload: payload)
            endDropAck(selectionBefore: selectionBefore)
        }
    }

    /// Ends `drop-ack` once the drop's acknowledgement is written: the row selected and, for files,
    /// "Adding N interviews…" set. AppKit draws it from the republish that follows on the main
    /// thread, which is not timed separately. `selection-same` also covers a drop of loose files
    /// (a save panel opens first and nothing is selected yet), a re-drop on the selected row, and a
    /// drop the handler refuses. A wrapper folder of studies has already ended as `wrapper-rewalk`.
    /// No-op when no drop began.
    private func endDropAck(selectionBefore: Set<SidebarSelection>) {
        PerfSignpost.end(.dropAck, scope: bridgeHandler.perfScope,
                         outcome: selection == selectionBefore ? "selection-same" : "selection-changed")
    }

    private func processDroppedURLs(_ urls: [URL], intoFolder folderID: UUID?,
                                    payload: SidebarFinderDrop.Payload) {
        guard !urls.isEmpty else { return }
        guard payload != .irrelevant, payload != .indeterminate else { return }

        let directories = urls.filter { $0.hasDirectoryPath }
        let files = urls.filter { !$0.hasDirectoryPath }

        // A wrapper full of prior Bristlenose work is an import/open gesture,
        // not a request to create one new study from the wrapper's loose media.
        // Resolve this only after release: the AppKit hover path stays bounded
        // and metadata-only (see SidebarFinderDrop).
        let isDirectProject = directories.count == 1 && files.isEmpty
            && LocateFlow.folderLooksAnalysed(url: directories[0])
        if !isDirectProject {
            switch payload {
            case .projects(let projects):
                // Process each project through the existing marker-aware path:
                // known folders select, moved folders relocate, copies remint,
                // and imported projects scan rather than start. Loose siblings
                // are intentionally ignored once a wrapper contains a project.
                // Each one is walked again in its own task, after this returns,
                // so `drop-ack` stops here at the first walk and says so.
                PerfSignpost.end(.dropAck, scope: bridgeHandler.perfScope, outcome: "wrapper-rewalk")
                for project in projects {
                    processDroppedURLs([project], intoFolder: folderID)
                }
                return
            case .irrelevant, .indeterminate:
                // Structural refusal. The AppKit path says this during the
                // drag; release-time guards keep SwiftUI and races harmless.
                return
            case .source:
                break
            }
        }

        // Single folder already in the index: route by whether it's actually
        // been analysed, not merely tracked. Drop means "analyse these
        // interviews unless I already did — then show me the analysis." A
        // tracked-but-unanalysed folder (run interrupted before output, or
        // added-and-never-run) must still honour drag-to-analyse; a tracked +
        // analysed folder is a navigation gesture ("show me this one"), so it
        // selects + flashes, never re-runs and never prompts. See
        // design-sidebar-drop-behaviour.md action table and DroppedFolderState.
        if directories.count == 1 && files.isEmpty {
            let folder = directories[0]
            let existing = projectIndex.findByPath(folder.path)
                ?? projectIndex.findSameFolder(folder)
            switch DroppedFolderState.classify(
                isTracked: existing != nil,
                folderLooksAnalysed: LocateFlow.folderLooksAnalysed(url: folder)
            ) {
            case .untracked:
                // No row holds this path. Its study may still be in the
                // sidebar: the same folder moved, or a copy of one
                // (docs/design-project-identity.md §9). Identity is the
                // marker the folder carries, never the path.
                let droppedStudy = StudyMarker.read(folder: folder)
                switch StudyDropMatch.resolve(
                    droppedStudyID: droppedStudy,
                    candidates: projectIndex.studyCandidates(),
                    droppedPath: folder.resolvingSymlinksInPath().standardizedFileURL.path,
                    folderExists: { FileManager.default.fileExists(atPath: $0) }
                ) {
                case .moved(let id):
                    // The study's own folder, somewhere new: its row follows,
                    // with its curation, its lens memory and its agent access.
                    projectIndex.relocateProject(id: id, newPath: folder.path)
                    selection = [.project(id)]
                    dropTargetProjectID = id
                    Task { @MainActor in
                        try? await Task.sleep(nanoseconds: 400_000_000)
                        if dropTargetProjectID == id { dropTargetProjectID = nil }
                    }
                    return
                case .copy:
                    // An independent duplicate: its own id before its own row.
                    // A folder that cannot be written keeps the id it carries;
                    // the next availability refresh sees two rows sharing it and
                    // re-mints the later one (`captureStudyID`).
                    if let droppedStudy {
                        _ = try? StudyMarker.remint(folder: folder, copiedFrom: droppedStudy)
                    }
                case .none:
                    break
                case .unsure:
                    // There is a project marker but it cannot yet prove
                    // whether this is a move or a copy. Do not create a
                    // second sidebar entry on ambiguous identity evidence.
                    return
                }
                // fall through to createProjectFromURLs
            case .trackedUnanalysed:
                if let existing {
                    selection = [.project(existing.id)]
                    // start() is safe if a run is already in flight (no
                    // double-spawn); if there's no media / no provider it
                    // fails with a reason in the detail pane ("say why not").
                    pipelineRunner.start(project: existing)
                }
                return
            case .trackedAnalysed:
                if let existing {
                    // Re-drop of an already-analysed project: navigate to it
                    // (selecting starts serve, which shows the existing
                    // report) with a 0.4s accent flash. No re-run, no modal —
                    // design-sidebar-drop-behaviour.md: "Select existing entry
                    // + 0.4s accent flash. No model change."
                    selection = [.project(existing.id)]
                    dropTargetProjectID = existing.id
                    Task { @MainActor in
                        try? await Task.sleep(nanoseconds: 400_000_000)
                        if dropTargetProjectID == existing.id {
                            dropTargetProjectID = nil
                        }
                    }
                }
                return
            }
        }

        createProjectFromURLs(directories: directories, files: files, intoFolder: folderID)
    }

    /// Create a project from classified URLs (after duplicate check passes).
    private func createProjectFromURLs(directories: [URL], files: [URL],
                                       intoFolder folderID: UUID? = nil) {
        // All drops create one folder study.
        // - Single folder: path = folder (the pipeline scans all of it)
        // - Anything else (loose files, several folders, a mix): the user names
        //   and places a new folder, the items are copied in, and it is a
        //   folder study like any other
        if directories.count == 1 && files.isEmpty {
            // Single folder — classic mode, scan everything in it.
            let url = directories[0]
            // An analysed study keeps the name it was given; a copy, or a
            // folder of interviews, takes the folder's (StudyName).
            let project = projectIndex.addProject(
                name: StudyName.forNewRow(folder: url), path: url.path, intoFolder: folderID
            )
            projectIndex.captureStudyID(id: project.id, folder: url)
            selection = [.project(project.id)]
            if LocateFlow.folderLooksAnalysed(url: url) {
                // If this study asks before an update, Cancel undoes the add.
                rowAddedByDrop = project.id
                // Dropped folder already contains a Bristlenose project —
                // re-open it instead of starting a fresh analysis. Skip
                // inline rename mode: this is an adoption, not a creation,
                // and the folder name was the project name on the prior
                // run. The manifest scan resolves the actual state (.ready
                // / .partial / .stopped / .failed); the user resumes from
                // the row's affordances if the run was interrupted.
                //
                // Asymmetry note: `establishEmptyProject` and
                // `handleDropOnProject` reject analysed-folder drops —
                // they'd corrupt an existing project. The empty-sidebar
                // path adopts instead because there's no project to
                // pollute. Legitimate cases: clone across machines, prior
                // CLI run, removed-then-re-dropped.
                pipelineRunner.scan(project: project)
            } else {
                // Adopt the folder's own name — no inline rename. A researcher
                // who dropped a folder of interviews organised + named it
                // deliberately (often after hours of conducting and fishing
                // files out of Downloads), so it's already the name they want.
                // Contrast "+ New Project", which DOES open rename because its
                // placeholder name is never the intended one. Mirrors the
                // analysed-folder adoption path above (also rename-free).
                // Folder-drop is the explicit signal to analyse — auto-run.
                // Plan §Phase 3 point 2 (the ~90% happy path).
                pipelineRunner.start(project: project)
            }
        } else if !directories.isEmpty || !files.isEmpty {
            // Loose files / multi-folder / mixed — no single clean folder, so
            // there's no natural project location. Ask via NSSavePanel (the
            // sandbox-clean way to a write-granted spot): the user names +
            // places the project, we create the folder, copy the files in, and
            // it analyses like any folder-shaped project. Replaces the old
            // file-subset project the CLI's `discover_files` couldn't run.
            let looseURLs = directories + files
            // Prefill the standard "New project" placeholder (what "+ New
            // Project" gives), deduped against existing sidebar project names so
            // we don't suggest one that already exists → "New project 2", etc.
            // The *disk* path can't be pre-checked under App Sandbox (~/Documents
            // isn't granted until the user picks it), so a folder clash there is
            // handled by NSSavePanel's own "replace?" prompt at Create.
            let base = i18n.t("desktop.chrome.newProject")
            var suggestedName = base
            var n = 2
            while projectIndex.projects.contains(where: { $0.name == suggestedName }) {
                suggestedName = "\(base) \(n)"
                n += 1
            }
            createFolderProjectViaSavePanel(
                looseURLs: looseURLs, suggestedName: suggestedName,
                intoFolder: folderID
            )
        }
    }

    /// Loose files / multi-folder / mixed drops don't resolve to a single
    /// folder, so there's no natural project location. Under App Sandbox the
    /// app can't silently create one (Home-root isn't user-selected/entitled),
    /// so we ask via `NSSavePanel` — the user names + places the project, which
    /// grants write access to that spot. We create the folder, copy the files
    /// in, and it becomes a normal folder-shaped project that analyses like any
    /// other. Cancel → nothing created, nothing moved (copy runs only after
    /// Create). §7 storyboard + `docs/private/handoffs/incremental-swift-step4.md`.
    private func createFolderProjectViaSavePanel(
        looseURLs: [URL], suggestedName: String,
        intoFolder folderID: UUID? = nil, relocating relocateID: UUID? = nil
    ) {
        // One copy at a time. Refuse before the sheet: once the researcher has
        // named a folder, the directory and an empty study row would be created
        // and the copy then refused, leaving both behind with no message.
        guard copyMachinery.inFlight == nil else { return }
        let panel = NSSavePanel()
        panel.nameFieldStringValue = suggestedName
        panel.directoryURL = ProjectFolderDefaults.suggestedDirectory()
        panel.canCreateDirectories = true
        panel.title = i18n.t("desktop.chrome.newProjectSaveTitle")
        panel.prompt = i18n.t("desktop.chrome.newProjectSavePrompt")
        panel.message = i18n.plural(
            "desktop.chrome.newProjectSaveMessage", count: looseURLs.count
        )
        // Resolve the host window for the sheet. A drop-initiated present runs
        // just after the drag's modal event loop, when keyWindow is momentarily
        // nil — `PanelHost` owns that fallback chain. Without a host the panel
        // lands via the free-floating `begin` fallback, which follows the
        // *system* theme (light on a dark app) and isn't window-modal.
        let host = PanelHost.window
        panel.adoptHostAppearance(host)
        // Window-modal sheet: the drop can't complete without a name + location,
        // so block the initiating window until the user decides — the HIG
        // modality for a window-scoped decision (a sheet, not an app-modal dialog
        // that freezes the whole app). A sheet also inherits the window's dark
        // appearance; the free-floating panel is the fallback only when there's
        // genuinely no window to attach to.
        func present(_ handler: @escaping (NSApplication.ModalResponse) -> Void) {
            if let host {
                panel.beginSheetModal(for: host, completionHandler: handler)
            } else {
                panel.begin(completionHandler: handler)
            }
        }
        present { response in
            Task { @MainActor in
                guard response == .OK, let target = panel.url else { return }
                do {
                    try FileManager.default.createDirectory(
                        at: target, withIntermediateDirectories: true
                    )
                    // Where studies live, learned rather than configured — the
                    // next New Project panel starts here instead of Documents.
                    ProjectFolderDefaults.remember(projectFolder: target)
                    // A folder study → analysable. The project
                    // name follows the panel filename (single source of truth).
                    let project: Project
                    if let relocateID {
                        // Adopt the existing "New Project" placeholder rather than
                        // spawn a duplicate — relocate it into the chosen folder and
                        // take the panel name (keeps its id / position / icon).
                        projectIndex.relocateProject(id: relocateID, newPath: target.path)
                        projectIndex.renameProject(
                            id: relocateID, newName: StudyName.ofFolder(target)
                        )
                        guard let relocated = projectIndex.projects
                            .first(where: { $0.id == relocateID }) else { return }
                        project = relocated
                    } else {
                        project = projectIndex.addProject(
                            name: StudyName.ofFolder(target), path: target.path,
                            intoFolder: folderID
                        )
                    }
                    selection = [.project(project.id)]
                    pipelineRunner.beginAddingInterviews(
                        projectID: project.id, count: looseURLs.count
                    )
                    let copied = try await copyMachinery.copy(
                        urls: looseURLs, into: target,
                        projectID: project.id, projectName: project.name,
                        acceptedExtensions: Self.acceptedExtensions
                    )
                    projectIndex.seedKnownBasenames(
                        projectID: project.id,
                        basenames: Set(copied.map { $0.lastPathComponent })
                    )
                    // Folder-shaped: the CLI rescans the folder at run time and
                    // folds the copied files in — the incremental-add machinery
                    // on a fresh project.
                    pipelineRunner.start(project: project)
                } catch is CancellationError {
                    // Copy cancelled via the row ring; pill rolled back. No toast.
                } catch CopyMachinery.CopyError.insufficientDiskSpace(
                    let needed, let available
                ) {
                    copyDiskSpaceAlert = CopyDiskSpaceAlertState(
                        needed: needed, available: available
                    )
                } catch CopyMachinery.CopyError.noItemsAfterFiltering,
                    CopyMachinery.CopyError.alreadyInFlight {
                    // Unsupported material and a second concurrent copy both
                    // bounce without a cognitive detour. The latter can only
                    // race with the save sheet; visible drops are refused
                    // before the sheet opens.
                    return
                } catch {
                    // Every `CopyError` case renders through its `errorDescription`
                    // (the type is `LocalizedError`), so this reads the same sentence
                    // the drop-onto-project site destructures. Pinned by
                    // CopyErrorSurfacingTests; history in design-copy-error-surfacing.md.
                    toast.show(Self.copyToastText(error, i18n))
                }
            }
        }
    }

    /// What a failed copy says in the toast.
    ///
    /// `CopyError` carries a key for the cases we author and `nil` for
    /// `.underlying`, whose system error macOS has already localised. Both drop
    /// sites go through here so they cannot drift apart —
    /// `CopyErrorSurfacingTests.permissionFailureReadsTheSameAtBothSites` pins
    /// that they agree, and it pinned it when both read `localizedDescription`.
    static func copyToastText(_ error: Error, _ i18n: I18n) -> String {
        if let key = (error as? CopyMachinery.CopyError)?.localeKey {
            return i18n.t(key)
        }
        return error.localizedDescription
    }

    /// Handle files/folders dropped onto an existing project row.
    /// Adds the dropped interviews to that project's input list and — when
    /// appropriate — kicks off a pipeline run on them.
    ///
    /// Drop-policy matrix (plan §Phase 5 finding 40; the refusals moved into
    /// the drag on 19 Aug 2026, `docs/design-analysis-lifecycle.md` §4.2):
    /// - target `.failed` / `.failedWithDiagnostic` / `.unreachable`: refused
    ///   during the drag on both sidebars (`StudyFinderDrop`, R47); a drop
    ///   that still arrives returns silently
    /// - target `.running` / `.queued`: copy the files and start nothing; they
    ///   read "+N unanalysed" once that run ends (decision #100, 22 Oct 2026)
    /// - anything else: copy the files, then run (incrementally if already
    ///   analysed; `PipelineRunner` queues it behind another run)
    /// `fromPanel`: File ▸ Add Files… reuses this path, and is not a drop, so it begins no `drop-ack`.
    private func handleDropOnProject(id: UUID, urls: [URL], fromPanel: Bool = false) {
        if !fromPanel { PerfSignpost.begin(.dropAck, scope: bridgeHandler.perfScope) }
        Task {
            let payload = await Task.detached(priority: .userInitiated) {
                SidebarFinderDrop.resolve(
                    urls, acceptedExtensions: Self.acceptedExtensions,
                    folderLooksAnalysed: SidebarFinderDrop.locallyLooksAnalysed
                )
            }.value
            let selectionBefore = selection
            handleDropOnProject(id: id, urls: urls, payload: payload)
            endDropAck(selectionBefore: selectionBefore)
        }
    }

    private func handleDropOnProject(id: UUID, urls: [URL], payload: SidebarFinderDrop.Payload) {
        // The AppKit validator and SwiftUI closure reject while this is known;
        // repeat it at commit for a drop whose hover pre-dated another batch.
        guard copyMachinery.inFlight == nil else { return }
        let accepted = Self.filterAcceptedURLs(urls)
        guard let project = projectIndex.projects.first(where: { $0.id == id }) else {
            return
        }

        // Empty placeholder ("+ New Project" with no folder yet): the drop
        // establishes the project's location instead of copying files into a
        // nonexistent target. Same end-state as a drop on empty sidebar:
        // single folder → adopt path + auto-run; multi-item → ask where a new
        // study folder goes and copy the items into it.
        if project.path.isEmpty {
            establishEmptyProject(id: id, accepted: accepted, payload: payload)
            return
        }

        // Plan §11 data-integrity guards:
        // 1. Silently dedupe a drop of the project's own folder
        //    (researcher dragged the project root back onto itself).
        // 2. Reject a drop that contains a *different* folder which
        //    is itself a Bristlenose project — adding it as files
        //    would corrupt directory structure / leak its outputs.
        let projectPath = URL(fileURLWithPath: project.path)
            .standardizedFileURL.path
        // A populated project never accepts another BN project, whether it is
        // dropped directly or buried in a wrapper.  This is a structural
        // refusal: AppKit presents the prohibited cursor during validation;
        // this release-time check covers SwiftUI and TOCTOU without a toast.
        switch payload {
        case .projects(let projects):
            let allAreSelf = !projects.isEmpty && projects.allSatisfy {
                $0.standardizedFileURL.path == projectPath
            }
            if !allAreSelf { return }
        case .irrelevant, .indeterminate:
            // Do not hand a structurally invalid or over-limit folder to the
            // copy planner. It would eventually do no work, but the accepted
            // drop would already have broken the spring-back contract.
            return
        case .source:
            break
        }
        var filteredURLs: [URL] = []
        var selfDropDetected = false
        for url in accepted {
            let path = url.standardizedFileURL.path
            if url.hasDirectoryPath, path == projectPath {
                // Self-drop — plan §11 calls for a 0.4s accent flash
                // on the project's own row, then no-op. We re-set the
                // hover-highlight state (cleared by isTargeted=false
                // when the drop completed) and schedule a clear.
                selfDropDetected = true
                continue
            }
            filteredURLs.append(url)
        }

        if selfDropDetected {
            dropTargetProjectID = id
            Task { @MainActor in
                try? await Task.sleep(nanoseconds: 400_000_000)
                if dropTargetProjectID == id { dropTargetProjectID = nil }
            }
        }

        let paths = filteredURLs.map { $0.path }
        guard !paths.isEmpty else { return }

        // State guards — fail-fast for states where copy doesn't make sense.
        // `.ready` is intentionally NOT an early return; we copy the files
        // into the project folder (so they live alongside the analysed
        // sources) but don't auto-run — re-analysis is post-TF.
        // Belt-and-braces only. Both sidebars refuse these states during the
        // drag (`SidebarOutlineController.acceptsFinderDrop`, which the
        // SwiftUI row asks through `StudyFinderDrop`): no row highlight, the
        // item springing back, and on the AppKit outline the
        // operation-not-allowed pointer. So a drop in these states should
        // never arrive here (the empty study's pane asks the same, R47). It is
        // kept because File ▸ Add Files… is another door, and because a
        // silent return is the correct answer either way.
        //
        // The three toasts that used to live here are gone. They announced at
        // drop-time what the drag now says, and one of them ("Use Retry on the
        // toolbar") signposted a control that is one right-click away.
        // `docs/design-analysis-lifecycle.md` §4.2.
        guard SidebarOutlineController.acceptsFinderDrop(
            state: pipelineRunner.state[id],
            folder: projectIndex.projects.first(where: { $0.id == id })?.path ?? "")
        else {
            // Reachable from Add Files… when the study fails or its folder
            // stops answering while the panel is open: the menu item was lit
            // when it opened. Say so in the log.
            Logger(subsystem: "app.bristlenose", category: "drop").notice(
                "files for a study that can't take them now were not added: \(filteredURLs.count, privacy: .public)")
            return
        }
        // Asked at the gesture and again when the copy lands: files dropped
        // on a running or queued study join the folder and wait as "+N
        // unanalysed" (decision #100), even if that run ends while they copy.
        let droppedOn = pipelineRunner.state[id]

        // A study scans its folder at run time, so the freshly-copied files
        // become visible to the CLI automatically.
        selection = [.project(id)]

        // Immediate "Adding N interviews…" ack (Phase 2), held for a ~2 s floor
        // so it can't flash on a near-instant clonefile copy; yields to the
        // copy/scan states and then the stage ladder once the run starts.
        pipelineRunner.beginAddingInterviews(projectID: id, count: filteredURLs.count)

        // Copy is async (cross-volume runs off the main thread). The
        // toolbar pill self-shows while `copyMachinery.inFlight != nil`.
        Task {
            do {
                // Borrow the project's open security scope rather than rebuilding a
                // URL from the stored path string. `ProjectBookmarkLease` names the
                // copy worker as a borrower: a raw path URL carries no sandbox
                // extension, so when no lease is held for this project — no
                // bookmark, or past `maxConcurrentWatchers` — createDirectory and
                // copyItem fail EPERM and surface as a generic copy error. Falls
                // back to the path so behaviour is unchanged where no lease exists;
                // same shape as CloudImportWindow.swift.
                let destination = projectIndex.leaseURL(projectID: id)
                    ?? URL(fileURLWithPath: project.path)
                let copied = try await copyMachinery.copy(
                    urls: filteredURLs,
                    into: destination,
                    projectID: id,
                    projectName: project.name,
                    acceptedExtensions: Self.acceptedExtensions
                )
                // Over a run under way or queued — at the drop, or now the
                // copy has ended (Analyse pressed mid-batch: that run may have
                // scanned past them) — nothing starts for them: unseeded, they
                // are the "+N unanalysed" the row shows once it ends (#100).
                guard SidebarOutlineController.startsRunAfterCopy(
                    droppedOn: droppedOn, copyEnded: pipelineRunner.state[id]
                ) else { return }
                // Seed the watcher with the copied names so the "+N
                // unanalysed" pill stays hidden — a run starts immediately
                // below, so they are "known", not surprise drops. Handoff
                // §Watcher lifecycle / Stacking rule.
                projectIndex.seedKnownBasenames(
                    projectID: id,
                    basenames: Set(copied.map { $0.lastPathComponent })
                )
                // Analysed or not: the CLI rescans the folder at run time, so
                // the freshly-copied files fold in incrementally — the
                // per-session cache re-transcribes only the new sessions +
                // re-clusters, and curation is preserved on re-import. This is
                // the incremental-add path (Phase 1).
                // NB Beta-must: #post-TF gating (destructive re-analyse +
                // warning modal is the TF path) is a product decision — see
                // docs/private/handoffs/incremental-swift-step4.md.
                pipelineRunner.start(project: project)
            } catch is CancellationError {
                // Pill already showed "Cancelling…" and rolled back. No toast.
            } catch CopyMachinery.CopyError.insufficientDiskSpace(let needed, let available) {
                copyDiskSpaceAlert = CopyDiskSpaceAlertState(
                    needed: needed, available: available
                )
            } catch CopyMachinery.CopyError.noItemsAfterFiltering {
                // Should not happen — we filtered above. Silent.
            } catch CopyMachinery.CopyError.alreadyInFlight {
                // Commit-time race; no toast and no false success.
                return
            } catch {
                // `.underlying` and every other case render through `errorDescription`
                // — the same sentence the loose-files site above reads.
                toast.show(Self.copyToastText(error, i18n))
            }
        }
    }

    /// Handle a drop onto an empty placeholder project (path == ""). This
    /// is the "+ New Project then drag here" flow — the drop *establishes*
    /// the project's folder rather than copying files into a non-folder.
    /// Mirrors `createProjectFromURLs` semantics but updates the existing
    /// project in place (preserves ID, user-typed name, position).
    private func establishEmptyProject(id: UUID, accepted: [URL], payload: SidebarFinderDrop.Payload) {
        guard payload != .irrelevant, payload != .indeterminate else { return }
        let directories = accepted.filter { $0.hasDirectoryPath }
        let files = accepted.filter { !$0.hasDirectoryPath }
        guard !directories.isEmpty || !files.isEmpty else { return }

        // A project already listed in this sidebar wins over the placeholder,
        // even when its folder has output. The sidebar-level drop route treats
        // that as navigation; checking for an analysed folder first made the
        // placeholder alone show the "drag its source files" rejection toast.
        // In practice this is easy to hit: the empty New Project row sits
        // directly above the project a researcher is dragging back in.
        if directories.count == 1, files.isEmpty,
           case .existing(let holderID) = PlaceholderDrop.resolve(
               folder: directories[0], placeholder: id, in: projectIndex
           ) {
            selection = [.project(holderID)]
            dropTargetProjectID = holderID
            Task { @MainActor in
                try? await Task.sleep(nanoseconds: 400_000_000)
                if dropTargetProjectID == holderID {
                    dropTargetProjectID = nil
                }
            }
            return
        }

        // New Project is deliberately unlike a populated project: an existing
        // BN project establishes this entry.  Opening analysis from another
        // Mac must preserve its report, not copy its output into a fresh run.
        if directories.count == 1, files.isEmpty,
           LocateFlow.folderLooksAnalysed(url: directories[0]) {
            let folder = directories[0]
            let droppedStudy = StudyMarker.read(folder: folder)
            switch StudyDropMatch.resolve(
                droppedStudyID: droppedStudy,
                candidates: projectIndex.studyCandidates(),
                droppedPath: folder.resolvingSymlinksInPath().standardizedFileURL.path,
                folderExists: { FileManager.default.fileExists(atPath: $0) }
            ) {
            case .moved(let holderID):
                // The same study changed location; its established sidebar row
                // follows it rather than turning this empty placeholder into a
                // duplicate.
                projectIndex.relocateProject(id: holderID, newPath: folder.path)
                selection = [.project(holderID)]
                dropTargetProjectID = holderID
                Task { @MainActor in
                    try? await Task.sleep(nanoseconds: 400_000_000)
                    if dropTargetProjectID == holderID { dropTargetProjectID = nil }
                }
                return
            case .copy:
                // The imported copy needs its own marker before it becomes a
                // second sidebar entry; otherwise a later drop would mistake
                // it for a move of the original.
                if let droppedStudy {
                    _ = try? StudyMarker.remint(folder: folder, copiedFrom: droppedStudy)
                }
            case .none:
                break
            case .unsure:
                // Do not guess when identity evidence is incomplete.
                return
            }
            projectIndex.relocateProject(id: id, newPath: folder.path)
            // Only a row still called by its placeholder name takes a new one: a name the
            // researcher typed stays (ruling 10). It takes the study's own name, or for a
            // copy the folder's (StudyName).
            if let current = projectIndex.projects.first(where: { $0.id == id })?.name,
               PlaceholderName.isDefault(current, base: i18n.t("desktop.chrome.newProject")) {
                projectIndex.renameProject(id: id, newName: StudyName.forNewRow(folder: folder))
            }
            projectIndex.captureStudyID(id: id, folder: folder)
            selection = [.project(id)]
            if let imported = projectIndex.projects.first(where: { $0.id == id }) {
                // This reads the imported manifest so its existing report and
                // state are shown. It is not evidence that an already-known
                // project's remote/foreign-run status has changed: known and
                // moved projects returned above without scanning.
                pipelineRunner.scan(project: imported)
            }
            return
        }

        // A wrapper with BN projects is a batch-open gesture.  Use the first
        // project to establish this placeholder, then register the rest via
        // the marker-aware root route.  Any loose media beside those projects
        // is intentionally ignored.
        if case .projects(let projects) = payload, let first = projects.first {
            establishEmptyProject(id: id, accepted: [first], payload: .projects([first]))
            for project in projects.dropFirst() { processDroppedURLs([project]) }
            return
        }

        if directories.count == 1 && files.isEmpty {
            // Single folder — adopt as project path; folder-shaped → auto-run.
            let folder = directories[0]
            projectIndex.relocateProject(id: id, newPath: folder.path)
            selection = [.project(id)]
            if let updated = projectIndex.projects.first(where: { $0.id == id }) {
                pipelineRunner.start(project: updated)
            }
        } else {
            // Loose files / multi-folder / mixed dropped onto the "New Project"
            // placeholder — no single clean folder to adopt. Route to the same
            // NSSavePanel create flow as a sidebar drop, but *relocate* this
            // placeholder into the chosen folder instead of spawning a duplicate.
            // Replaces the old file-subset "can't be analysed" dead-end.
            let placeholderName = projectIndex.projects
                .first(where: { $0.id == id })?.name
                ?? i18n.t("desktop.chrome.newProject")
            createFolderProjectViaSavePanel(
                looseURLs: directories + files,
                suggestedName: placeholderName, relocating: id
            )
        }
    }

    // MARK: - Toolbar

    /// Per-tab label for the left-panel toolbar button.
    ///
    /// Per-tab label for the left-panel toggle. `.sessions` is absent: that
    /// lens's toolbar slot is the session-switcher popover
    /// (`SessionsSwitcherButton`), not a panel toggle.
    private var leftPanelToolbarLabel: String {
        switch bridgeHandler.activeTab {
        case .quotes:   return i18n.t("desktop.toolbar.contents")
        // v2 is the same lens; without this it falls to `default` and the
        // toggle reads "Contents". A `default:` arm sealing a new case into
        // the wrong string is how the sidebar acquired five unlocalised
        // labels once already.
        case .codebook: return i18n.t("desktop.toolbar.codes")
        case .signals: return i18n.t("desktop.toolbar.signals")
        case .discussion: return i18n.t("desktop.toolbar.discussionGuide")
        case .screens:  return i18n.t("desktop.toolbar.screens")
        default:        return i18n.t("desktop.toolbar.contents")
        }
    }

    /// Per-tab tooltip for the left-panel toolbar button.
    private var leftPanelToolbarHelp: String {
        switch bridgeHandler.activeTab {
        case .quotes:   return i18n.t("desktop.toolbar.showContents")
        case .codebook: return i18n.t("desktop.toolbar.showCodes")
        case .signals: return i18n.t("desktop.toolbar.showSignals")
        case .discussion: return i18n.t("desktop.toolbar.showDiscussionGuide")
        case .screens:  return i18n.t("desktop.toolbar.showScreens")
        default:        return i18n.t("desktop.toolbar.showContents")
        }
    }

    @ToolbarContentBuilder
    private var toolbarLeading: some ToolbarContent {
        // Project name + subtitle render NATIVELY — `.navigationTitle` /
        // `.navigationSubtitle` on the detail view (see `body`), not a toolbar
        // item (the old chip sat where the system back affordance lives, the
        // wrong real estate). `.navigationTitle` drives NSWindow.title too, so
        // Mission Control / window-menu / Cmd+~ still show the project name.
        // The old `WindowTitleManager` is gone — its forced
        // `titleVisibility = .hidden` was what had suppressed the subtitle.

        // Contextual — Sessions: the native session-switcher popover.
        // Same glyph, same slot as the panel toggles below, but a different
        // KIND (momentary chooser, not a stateful toggle) — the accepted
        // list.bullet double-meaning; the menu twin is what keeps it honest.
        if bridgeHandler.activeTab == .sessions {
            ToolbarItem(placement: .navigation) {
                if let serveManager {
                    SessionsSwitcherButton(bridgeHandler: bridgeHandler,
                                           serveManager: serveManager,
                                           i18n: i18n,
                                           presentRequest: sessionsSwitcherRequest)
                }
            }
        }

        // Contextual — Quotes/Codebook/Analysis: left panel toggle
        // The native sidebar toggle (for the project list) is provided by
        // NavigationSplitView automatically — Mail-style: lives inside the
        // sidebar column when open, snaps left to traffic lights when closed.
        // This standalone button controls the web navigation sidebar
        // (sections/themes on Quotes, codebooks on Codebook, signals on
        // Analysis). Gestalt proximity: each toggle is near the thing it
        // controls.
        // No tab yet means no lens, which means no panel to toggle.
        if bridgeHandler.activeTab?.hasLeftPanel == true {
            ToolbarItem(placement: .navigation) {
                Button {
                    bridgeHandler.menuAction("toggleLeftPanel")
                } label: {
                    Label(leftPanelToolbarLabel, systemImage: "list.bullet")
                }
                .help(leftPanelToolbarHelp)
            }
        }

        // Back / forward as a joined Finder-style control group.
        // .controlGroupStyle(.navigation) renders the chevrons in a single
        // bordered pill — the same appearance as Finder and Safari.
        ToolbarItem(placement: .navigation) {
            ControlGroup {
                Button(action: { bridgeHandler.goBack() }) {
                    Image(systemName: "chevron.backward")
                }
                .disabled(!bridgeHandler.canGoBack)
                .keyboardShortcut("[", modifiers: .command)
                .help(i18n.t("desktop.toolbar.back"))

                Button(action: { bridgeHandler.goForward() }) {
                    Image(systemName: "chevron.forward")
                }
                .disabled(!bridgeHandler.canGoForward)
                .keyboardShortcut("]", modifiers: .command)
                .help(i18n.t("desktop.toolbar.forward"))
            }
            .controlGroupStyle(.navigation)
        }

        // Project name + subtitle render natively now — `.navigationTitle` /
        // `.navigationSubtitle` on the detail view (see `body`), NOT a custom
        // `.navigation` ToolbarItem. The old pill put the title "in a button",
        // off the Mac grain; the convention is window title = scope (project) +
        // subtitle = count ("16 Sessions · 18h 23m"). See desktop CLAUDE.md.
    }

    // MARK: - Toolbar trailing (contextual — menus dim, toolbars morph)

    /// The pane the detail column shows — one resolution shared by `detail`'s
    /// view switch and by `lensAvailability`, so the pane and the affordances
    /// gated on it cannot disagree. The conditions (and their rationale) live
    /// in `DetailPaneKind.resolve`, a pure, table-tested helper.
    private var detailPaneKind: DetailPaneKind {
        DetailPaneKind.resolve(
            hasProject: windowProject != nil,
            isAvailable: windowProject?.isAvailable ?? false,
            showShoal: windowProject.map(shouldShowShoal) ?? false,
            pathIsEmpty: windowProject?.path.isEmpty ?? true,
            pipelineState: windowProject.flatMap { pipelineRunner.state[$0.id] },
            folderRefused: windowProject.map { p in
                !p.path.isEmpty && ScanSelection.refusal(for: URL(fileURLWithPath: p.path)) != nil
            } ?? false
        )
    }

    /// One availability truth for every lens affordance — the sidebar lens
    /// rows, the flag-off `LensRail`, the View menu's ⌘1–⌘5 (mirrored onto
    /// the bridge), and the report-only toolbar items. Replaces
    /// `selectedProjectShowsReport`, which *predicted* the serve's decision
    /// from pipeline state and drifted from it — five lit lens rows over a
    /// status page that could answer none of them. Document identity wins;
    /// while the document is loading, the prior answers (D1-C). See
    /// `LensAvailability`.
    private var lensAvailability: LensAvailability {
        LensAvailability.derive(
            pane: detailPaneKind,
            serveState: windowProject.map { serveFleet.manager(for: $0.id).state } ?? .idle,
            documentState: bridgeHandler.documentState,
            priorPredictsViewableDocument: ArtifactPrior.predictsViewableDocument(
                pipelineState: windowProject.flatMap { pipelineRunner.state[$0.id] },
                sessionCount: windowProject.flatMap { projectIndex.unanalysed[$0.id]?.sessionCount }
            )
        )
    }

    /// The gap that puts Search in its own glass capsule. `ToolbarSpacer` is
    /// macOS 26; on 15 there is nothing to split and the builder emits nothing.
    /// Gated here, once, the way `withoutSharedBackground()` is.
    @ToolbarContentBuilder
    private var searchSeparator: some ToolbarContent {
        if #available(macOS 26.0, *) {
            ToolbarSpacer(.fixed, placement: .primaryAction)
        }
    }

    #if DEBUG
    /// DEBUG experiment: the provider-problem pill as the first trailing item,
    /// split from the actions capsule by a fixed spacer on 26. Defined only in
    /// Debug: a builder body that is empty in Release does not compile.
    @ToolbarContentBuilder
    private var trailingPill: some ToolbarContent {
        if debugPillTrailing {
            ToolbarItem(placement: .primaryAction) {
                ProviderProblemPill(model: ProviderProblemModel.shared)
            }
            .withoutSharedBackground()
            searchSeparator
        }
    }
    #endif

    @ToolbarContentBuilder
    private var toolbarTrailing: some ToolbarContent {
        #if DEBUG
        trailingPill
        #endif
        // Report-only actions — hidden when the lens surface can't act, on the
        // same availability truth as the lens rows. Covers the old cases (a
        // never-run project no longer shows a Search field + Export button
        // with nothing behind them) plus the one the old predicate missed:
        // Export/Search can no longer float over a failed run's status page.
        if lensAvailability.isAvailable {
            // Universal — Export menu (contents morph per tab)
            ToolbarItem(placement: .primaryAction) {
                ExportMenuButton(bridgeHandler: bridgeHandler, i18n: i18n,
                                 onMiro: { perform(.showMiro) },
                                 onFigJam: { perform(.showFigJam) })
            }

            // Contextual — Quotes tab: starred filter toggle + tag sidebar toggle
            if bridgeHandler.activeTab == .quotes {
                ToolbarItem(placement: .primaryAction) {
                    QuotesStarredToggle(bridgeHandler: bridgeHandler, i18n: i18n)
                }
                // Layout, Density, Break long paragraphs, Focus Mode. The web toolbar
                // renders nothing in the app, so this is the only Display control.
                ToolbarItem(placement: .primaryAction) {
                    DisplayMenuButton(bridgeHandler: bridgeHandler, i18n: i18n)
                }
                ToolbarItem(placement: .primaryAction) {
                    Button { bridgeHandler.menuAction("toggleRightPanel") } label: {
                        Label(i18n.t("desktop.toolbar.tags"), systemImage: "sidebar.right")
                    }
                    // Show or Hide, as the View menu's row says: the web
                    // panel's state arrives through `panel-state`.
                    .help(i18n.t(bridgeHandler.rightPanelOpen
                                 ? "desktop.toolbar.hideTags" : "desktop.toolbar.showTags"))
                }
            }

            // Contextual — Codebook tab: the Codebook Library picker. Promotes
            // the existing `Codes ▸ Browse Codebooks…` menu command (same
            // action string, same `books.vertical` symbol) into the toolbar,
            // which is the standard macOS promotion for a command the lens is
            // about. The web SPA keeps its own in-pane button; `ct()` in
            // CodebookPanel.tsx suppresses that copy here so the action appears
            // once per surface, not twice on one screen.
            if bridgeHandler.activeTab == .codebook {
                ToolbarItem(placement: .primaryAction) {
                    // The help string is reused, not minted — it is the menu
                    // command's own label, already reviewed in all 21 locales.
                    // The label is a new key because neither candidate twin
                    // worked: `codebook.browseCodebooks` is a verb phrase up to
                    // 31 chars ("Parcourir les grilles de codage"), and
                    // `codebook.frameworks` still reads "Frameworks" in all 20
                    // non-en locales — its English value drifted to "Library"
                    // without a re-seed, which no locale gate can detect.
                    Button { bridgeHandler.menuAction("browseCodebooks") } label: {
                        Label(i18n.t("desktop.toolbar.library"), systemImage: "books.vertical")
                    }
                    .help(i18n.t("desktop.menu.codes.browseCodebooks"))
                }
            }

            // Contextual — Analysis tab: heatmap inspector toggle
            if bridgeHandler.activeTab == .signals {
                ToolbarItem(placement: .primaryAction) {
                    Button { bridgeHandler.menuAction("toggleInspectorPanel") } label: {
                        Label(i18n.t("desktop.toolbar.heatmap"), systemImage: "square.grid.2x2")
                    }
                    .help(i18n.t(bridgeHandler.inspectorOpen
                                 ? "desktop.toolbar.hideHeatmap" : "desktop.toolbar.showHeatmap"))
                }
            }

            // Search — rightmost, and on its own (NetNewsWire / Mail): a fixed
            // spacer splits it out of the actions capsule on macOS 26, so it
            // keeps its own glass and its input affordance when the window is
            // wide, and stays its own thing when narrow. On 15 the items sit
            // together, as they always did. One control for the four lenses
            // that will have search; it only filters on Quotes (toolbar rev 3,
            // 3 Oct 2026). The Project dashboard has nothing to search, so no
            // item and no spacer there. NOT a `.searchable` field — see the
            // `.searchable` gotcha in desktop/CLAUDE.md.
            if let tab = bridgeHandler.activeTab,
               [.quotes, .sessions, .codebook, .signals].contains(tab) {
                searchSeparator
                // Measured 3 Oct 2026: `.status` was tried for this item, to see
                // whether that zone lands after the overflow chevron the way
                // AppKit places NSSearchToolbarItem in Photos. It is the
                // toolbar's centre on macOS 26, and when tight it folds into `»`
                // like anything else — the magnifier inoperable in a menu. So
                // `.primaryAction`, and the chevron sits after search when the
                // toolbar is tight; only an NSSearchToolbarItem gets the other
                // order, and SwiftUI reaches that only via `.searchable`.
                ToolbarItem(placement: .primaryAction) {
                    // When the toolbar is tight the open field wins and the
                    // actions capsule folds into `»` (Photos): the control
                    // raises its own NSToolbarItem priority — see
                    // `ToolbarItemPriority`.
                    QuotesSearchToolbarControl(bridgeHandler: bridgeHandler, i18n: i18n)
                }
            }
        }

        // App-wide ambient pills share `placement: .status` (macOS-only) so they
        // sit in their own zone, separate from the `.primaryAction` capsule
        // (Export + contextual toggles + Search) — otherwise macOS 26's unified
        // trailing-actions capsule absorbs them into the search-shaped chrome.
        //
        // Per-project activity lives on the project's sidebar row, not here —
        // status lives where its subject lives. Both pipeline progress (the
        // determinate ring + hover-× Stop, the failure glyph → diagnostic
        // popover) AND copy-in-flight (ring + hover-× Cancel, "Copying · N%")
        // are per-project, so they ride the row. The toolbar `.status` zone is
        // reserved for genuinely app-global concerns — now a multi-pill shelf
        // sharing the `StatusPill` envelope: Ollama model-download, the
        // provider-problem pill, and the alpha-expiry notice. (Per-project vs app-global
        // is the placement axis: `docs/design-desktop-project-status.md` §4.)
        //
        // All three opt out of macOS 26's shared toolbar-item background
        // (`withoutSharedBackground()`, in StatusPill.swift). The pills draw
        // their own capsule — deliberately flat and quiet — so the glass bubble
        // the system wraps every toolbar item in nests a second, brighter
        // capsule around the first. One pill, one chrome.
        ToolbarItem(placement: .status) {
            OllamaDownloadPill(model: ollamaDownload)
        }
        .withoutSharedBackground()
        // Sibling app-global pill: the one Whisper download, which starts in the
        // background from launch (self-hides unless bytes are moving or it failed).
        ToolbarItem(placement: .status) {
            WhisperDownloadPill(model: WhisperDownloadModel.shared)
        }
        .withoutSharedBackground()
        // Sibling app-global pill: the active cloud provider is refusing us (key
        // rejected, or out of credit), lit by a refused call and held to the
        // key's verdict. Cloud-only, so it never co-occurs with the Ollama
        // (local) pill above.
        #if DEBUG
        if !debugPillTrailing {
            ToolbarItem(placement: .status) {
                ProviderProblemPill(model: ProviderProblemModel.shared)
            }
            .withoutSharedBackground()
        }
        #else
        ToolbarItem(placement: .status) {
            ProviderProblemPill(model: ProviderProblemModel.shared)
        }
        .withoutSharedBackground()
        #endif
        // Sibling app-global pill: an expiring `.dmg` alpha build in its final
        // week. Self-gates (nil off the .developerID channel / outside the last
        // 7 days), so it renders nothing on App Store / TestFlight / CLI builds.
        ToolbarItem(placement: .status) {
            AlphaExpiryPill()
        }
        .withoutSharedBackground()
    }

    // MARK: - Sidebar

    /// The sidebar with its footer: version on the left, Send Feedback on the
    /// right (`docs/design-desktop-sidebar-footer.md`). Wraps `sidebar`, so it
    /// covers the SwiftUI list and the AppKit outline alike.
    ///
    /// On macOS 26 the list slides under the footer behind the system's soft
    /// scroll edge, as it does under the toolbar at the top. How depends on the
    /// sidebar: the SwiftUI list gets the edge from `.safeAreaBar`; the AppKit
    /// outline is an `NSScrollView`, which `.safeAreaBar` cannot reach (it cut
    /// dead at the footer), so it gets a split view item accessory instead —
    /// `SidebarFooterAccessory.swift`. macOS 15 has no soft edge, so the text
    /// would run behind text; there the footer stacks below the list.
    @ViewBuilder
    private var sidebarWithFooter: some View {
        // Sets THIS window's sheet flag. The menu item's old app-wide
        // broadcast opened a sheet in every window.
        let footer = SidebarFooter(i18n: i18n) {
            showingFeedbackSheet = true
        }
        if #available(macOS 26, *) {
            if BristlenoseFlags.appKitSidebar {
                // The outline runs under the accessory, as it already runs up
                // under the toolbar; the accessory sits over it.
                sidebar
                    .ignoresSafeArea(.container, edges: .bottom)
                    .background(SidebarFooterAccessoryInstaller(footer: footer))
            } else {
                sidebar.safeAreaBar(edge: .bottom, spacing: 0) { footer }
            }
        } else {
            VStack(spacing: 0) {
                sidebar
                footer
            }
        }
    }

    @ViewBuilder
    private var sidebar: some View {
        if BristlenoseFlags.appKitSidebar {
            // Native AppKit NSOutlineView source-list sidebar (flag-gated, in
            // progress). Selection state stays in SwiftUI so the existing serve
            // wiring is reused. design-desktop-sidebar-appkit.md.
            ProjectSidebarOutline(
                projectIndex: projectIndex,
                i18n: i18n,
                selection: $selection,
                // Not `LensItem.all`: this window's rows, which carry Screens
                // while Read shared screens is on, dimmed on a project with no
                // shared screens to show.
                lenses: shownLenses,
                activeTab: bridgeHandler.activeTab,
                lensesEnabled: lensAvailability.isAvailable,
                disabledLenses: dimmedLenses,
                onActivateLens: { bridgeHandler.activateLens($0) },
                onExternalDrop: { target, urls in
                    // Route to the same substrate-independent handlers the SwiftUI
                    // sidebar's `.dropDestination` closures use — drop policy lives
                    // there, not in the AppKit view.
                    switch target {
                    case .root:               handleDrop(urls: urls)
                    case .folder(let id):     handleDropOnFolder(id: id, urls: urls)
                    case .project(let id):    handleDropOnProject(id: id, urls: urls)
                    }
                },
                onLocate: { id in
                    if let p = projectIndex.projects.first(where: { $0.id == id }) { locateProject(p) }
                },
                onReAnalyse: { id in
                    // Targets the *clicked* project, not the selection — a
                    // right-click on a row the user hasn't selected must not
                    // wipe the one they had selected.
                    if let p = projectIndex.projects.first(where: { $0.id == id }) {
                        askToReAnalyse(p)
                    }
                },
                onShowInFinder: { id in
                    if let p = projectIndex.projects.first(where: { $0.id == id }) { revealInFinder(p) }
                },
                canShowInFinder: { id in
                    projectIndex.projects.first(where: { $0.id == id }).map(canRevealInFinder) ?? false
                },
                canShareWithAgents: { id in
                    projectIndex.projects.first(where: { $0.id == id }).map {
                        AgentAccessPolicy.canShare(
                            $0, sessionCount: projectIndex.unanalysed[id]?.sessionCount)
                    } ?? false
                },
                mcpMounted: serveFleet.mcpMounted,
                onRemoveProject: { id in removeFromSidebarContextMenu(targetingProject: id) },
                // Passes the project as the scene value, so per-value window
                // dedup applies deliberately: on a study that already has a
                // window this reveals it rather than opening a duplicate, which
                // is what a reveal-or-open command should do. ⌥⌘N is the one
                // that must always spawn, and it passes a fresh token instead.
                onOpenInNewWindow: { id in
                    openWindow(id: "main", value: WindowSeed.revealing(project: id))
                },
                onOpenLensInNewWindow: { lens in
                    // This study, that lens, over there — one gesture. Fresh
                    // token so it always opens, even alongside a window already
                    // on this study, which is the entire point.
                    openWindow(id: "main",
                               value: WindowSeed.fresh(project: selectedProject?.id,
                                                       lens: LensMemory.remember(lens)))
                },
                onRemoveFolder: { id in deleteFromContextMenu(targetingFolder: id) },
                pipelineRunner: pipelineRunner,
                liveData: pipelineRunner.liveData,
                copyMachinery: copyMachinery,
                cloudImport: cloudImport,
                screenReading: serveFleet.screenReading,
                // Exposure, not activity (§5a-bis). Read the handshake
                // writer's own answer rather than re-deriving it: "serve is
                // up" is that predicate minus mcpInstanceID and mcpToken,
                // and the gap is reachable on every start and switch.
                handshakeProjectPaths: serveFleet.handshakeProjectPaths,
                lastAgentCallAt: serveFleet.lastAgentCallAt,
                // The crash belongs to this window's document, so it is the
                // sole-selected study's and no other's; the bridge clears it
                // on the next successful render or a project switch. Paired
                // at render time: this depends on `reset()` running from
                // `.onChange(of: selection)` before any pass that would be
                // drawn — a pass between the selection changing and the reset
                // would pair the old crash with the new study (open item;
                // stamping the study onto the crash at receipt is the
                // structural alternative).
                reportCrash: selectedProject.flatMap { p in
                    bridgeHandler.reportCrash.map { (projectID: p.id, crash: $0) }
                },
                startupRefusals: serveFleet.startupRefusals,
                needsUpdating: serveFleet.needsUpdating,
                serveFailures: serveFleet.serveFailures,
                renameRequest: renameRequest,
                getInfoRequest: getInfoRequest,
                // Export Report acts on this window's document, so the row
                // is the sole-selected study's, paired as the crash is (#24).
                exportingReportProjectID: bridgeHandler.isExportingReport ? selectedProject?.id : nil,
                // The same pairing for the Signals report being built: the
                // window's bridge says it, so only the study it shows.
                preparingSignalsProjectID: bridgeHandler.isPreparingSignals ? selectedProject?.id : nil,
                flashProjectID: dropTargetProjectID
            )
            // Run the list up under the toolbar, as a SwiftUI `List` sidebar
            // does by itself. Hosted without this, the scroll view stopped at
            // the toolbar's bottom edge: a hard clip, no soft scroll edge, and
            // `automaticallyAdjustsContentInsets` with no titlebar to adjust
            // for. The insets keep the first row clear of the traffic lights.
            .ignoresSafeArea(.container, edges: .top)
            .navigationTitle(i18n.t("desktop.chrome.projects"))
        } else {
            swiftUISidebar
        }
    }

    /// The sidebar. In a child this is the *same* view with the project list
    /// omitted — same width, same metrics, the lens rail simply sitting where it
    /// always sat. An omission, not a second control, which is what keeps the
    /// child one flag rather than a window type of its own.
    private var swiftUISidebar: some View {
        VStack(spacing: 0) {
        // Lens rail — relocates the former toolbar tab Picker into the top of the
        // sidebar (spec §2, §3.1). Dimmed until a project is ready, exactly as the
        // Picker's `.disabled(...)` was. All List modifiers below stay ON the List,
        // unchanged — only this wrap is new (review F3; the project List is reused
        // verbatim per §2.2).
        LensRail(
            bridgeHandler: bridgeHandler,
            i18n: i18n,
            // Same availability truth as the AppKit lens rows and ⌘1–⌘5 —
            // this rail used to run its own formula (`windowProject != nil &&
            // isReady`), and `isReady` is force-set 2s after ANY load, status
            // page included, so the two sidebars could disagree about the
            // same project. (`lensAvailability` derives from `windowProject`,
            // preserving the child-window semantics the old formula had.)
            isEnabled: lensAvailability.isAvailable,
            // The same rows and dimming as the AppKit outline: Screens drawn
            // whenever Read shared screens is on, dimmed where unusable.
            lenses: shownLenses,
            dimmed: dimmedLenses
        )
        .padding(.horizontal, 8)
        .padding(.top, 6)
        .padding(.bottom, 2)

        projectList
        }
    }

    /// The studies list — a master's half of the sidebar.
    ///
    /// Extracted from `swiftUISidebar` unchanged so the child gate is one
    /// `if` rather than an indentation change over seventy lines.
    private var projectList: some View {
        List(selection: $selection) {
            // No "+ New Project" row here any more (toolbar rev 3, 3 Oct 2026):
            // it shipped grey and scrolled away with the list, and a user
            // interview found it unfound. New Project lives in the sidebar
            // title bar's `+⌄` and in File ▸ New Project. The Section still
            // contains only the ForEach — desktop/CLAUDE.md's macOS-26 trap
            // (`Section + Button + ForEach.onMove + conditional Text` dropping
            // Section content when the list is empty) was about a Button
            // *inside* the Section. An empty sidebar shows nothing: the
            // detail pane, File ▸ New Project and the `+` already say how to
            // start (the "Drag a folder here" hint was removed 15 Dec 2026).
            Section {
                ForEach(projectIndex.sidebarItems) { item in
                    switch item {
                    case .folder(let folder):
                        folderSection(folder)

                    case .project(let project):
                        projectRow(project)
                    }
                }
                .onMove { source, destination in
                    projectIndex.moveSidebarItems(from: source, to: destination)
                }
            } header: {
                Text(i18n.t("desktop.chrome.projects"))
            }
        }
        .accessibilityLabel(i18n.t("desktop.chrome.projects"))
        // Empty-space Finder drops (drops not consumed by a project row or
        // folder row) create a new project. Per-row .dropDestination
        // takes precedence — SwiftUI delivers the drop to the innermost
        // valid target, so this only fires when no row was hit.
        .dropDestination(for: URL.self) { urls, _ in
            guard SidebarFinderDrop.quicklyMayContain(
                urls, acceptedExtensions: Self.acceptedExtensions
            ) else { return false }
            handleDrop(urls: urls)
            return true
        }
        .focusSection()
        // Empty-space deselection is handled by SidebarDeselectMonitor (NSEvent
        // local monitor on the NavigationSplitView background) — no SwiftUI
        // gesture needed here, which avoids macOS 26 List selection conflicts.
        .navigationTitle(i18n.t("desktop.chrome.projects"))
    }

    // MARK: - Sidebar rows

    /// A collapsible folder with its child projects.
    @ViewBuilder
    private func folderSection(_ folder: Folder) -> some View {
        DisclosureGroup(
            isExpanded: Binding(
                get: { !folder.collapsed },
                set: { projectIndex.setFolderCollapsed(id: folder.id, collapsed: !$0) }
            )
        ) {
            ForEach(projectIndex.projectsInFolder(folder.id)) { project in
                projectRow(project)
            }
            .onMove { source, destination in
                projectIndex.moveProjectsInFolder(folder.id, from: source, to: destination)
            }
        } label: {
            FolderRow(
                folder: folder,
                isRenaming: Binding(
                    get: { renamingFolderID == folder.id },
                    set: { newValue in
                        renamingFolderID = newValue ? folder.id : nil
                    }
                ),
                onRename: { newName in
                    projectIndex.renameFolder(id: folder.id, newName: newName)
                },
                onDelete: {
                    deleteFolders([folder.id])
                }
            )
            // Single `.dropDestination(for: SidebarDrop.self)` handles both
            // internal project drags (String payload) and Finder URL drops.
            // Stacking two `.dropDestination` modifiers is unsupported and
            // silently breaks on List rows / DisclosureGroup hosts
            // (FB12980427) — see `SidebarDrop.swift` for the rationale.
            // Attached to FolderRow (the drawn content), not the
            // DisclosureGroup container, per Apple's recommendation.
            .dropDestination(for: SidebarDrop.self) { items, _ in
                var finderURLs: [URL] = []
                for item in items {
                    switch item {
                    case .project(let id):
                        projectIndex.moveProject(projectId: id, toFolder: folder.id)
                    case .url(let url):
                        finderURLs.append(url)
                    }
                }
                if !finderURLs.isEmpty {
                    guard SidebarFinderDrop.quicklyMayContain(
                        finderURLs, acceptedExtensions: Self.acceptedExtensions
                    ) else { return false }
                    handleDropOnFolder(id: folder.id, urls: finderURLs)
                }
                return true
            } isTargeted: { isOver in
                if isOver {
                    dropTargetFolderID = folder.id
                } else if dropTargetFolderID == folder.id {
                    dropTargetFolderID = nil
                }
            }
            .contextMenu {
                Button(i18n.t("desktop.menu.folder.rename")) {
                    renamingFolderID = folder.id
                }
                // Archive withdrawn 20 Oct 2026 (R66) — unimplemented, not
                // ungated. See Folder ▸ Archive in `ProjectMenuContent`.
                Divider()
                Button(i18n.t("desktop.menu.folder.delete"), role: .destructive) {
                    deleteFromContextMenu(targetingFolder: folder.id)
                }
            }
        }
        .tag(SidebarSelection.folder(folder.id))
        .overlay(
            RoundedRectangle(cornerRadius: 4)
                .stroke(Color.accentColor, lineWidth: 2)
                .opacity(dropTargetFolderID == folder.id ? 1 : 0)
        )
    }

    /// True when a run is active (or queued) for this project — gates the
    /// context-menu Stop item.
    private func isRunningOrQueued(_ s: PipelineState?) -> Bool {
        switch s {
        case .running, .queued: return true
        default: return false
        }
    }

    /// A run's terminus — any state whose serve surface changed with it. A
    /// failed or stopped run rewrites the status page's cause, so it needs the
    /// same reload a completed one does; without it the pane went back to the
    /// PREVIOUS run's failure once a re-run failed.
    /// A project actively mid-analysis. Used to distinguish a real run
    /// completion (analysing → ready) from the launch-time disk read of an
    /// already-finished project (nil → ready), which must not trigger a reload.
    private func isAnalysing(_ s: PipelineState?) -> Bool {
        switch s {
        case .scanning, .running: return true
        default: return false
        }
    }

    /// Whether the decorative shoal animation takes the detail pane — while
    /// analysing, when the user hasn't switched it off, and when Reduce Motion
    /// is off. Falls through to the boot / "drop interviews" screens otherwise
    /// (the same surfaces it replaces), so the off-switch needs no separate UI.
    private func shouldShowShoal(_ project: Project) -> Bool {
        DetailPaneKind.shoalTakesPane(
            animationOn: showAnalysisAnimation,
            reduceMotion: reduceMotion,
            analysing: isAnalysing(pipelineRunner.state[project.id]),
            sessionsReadable: pipelineRunner.sessionsReadable[project.id]
        )
    }

    /// Reload the report after a run finishes. The serve re-imports the finished
    /// report on the run_completed terminus within ~1s (verified in
    /// bristlenose.log) and `last_run` is set — but the detail WebView, loaded
    /// earlier on the empty status page, never reloads itself, so the report only
    /// appears after a manual project switch (which recreates the WebView).
    ///
    /// Fire on the selected project's transition from analysing INTO a
    /// settled state (`isSettledAfterRun` — a failure changes the page too)
    /// — the one moment an in-place WebView (no switch, so not
    /// recreated) is left on stale content. (Gating on the analysing origin, not
    /// just `!ready → ready`, keeps the launch-time disk read of an
    /// already-finished project from triggering a spurious reload.) Then
    /// `reloadFromOrigin` it directly: a real WKWebView
    /// reload that bypasses the cache and doesn't depend on SwiftUI recreating
    /// the view. The earlier `.id`-token approach was silently defeated by
    /// updateNSView's same-URL guard (the serve URL never changes).
    ///
    /// `isReady` can't gate this: the status page never posts `ready`, and
    /// didFinish force-sets isReady true 2s after any load — so it stays true on
    /// stale content. Instead retry only until one real reload lands (webView
    /// present + serve running), riding out the ~1s re-import and the brief
    /// webView-nil window during a concurrent switch. One reloadFromOrigin is
    /// then enough; the loop self-limits (it returns on the first reload).
    private static let reloadLog = Logger(
        subsystem: "app.bristlenose", category: "report-reload"
    )

    private func scheduleReportReloadOnCompletion(
        old: [UUID: PipelineState], new: [UUID: PipelineState]
    ) {
        // Taken afresh at every run start, so an earlier run's value can never outlive it.
        if let id = selectedProjectID, case .running = new[id] {
            var wasRunning = false
            if case .running = old[id] { wasRunning = true }
            if !wasRunning {
                lensAtRunStart[id] = bridgeHandler.activeTab.flatMap { $0 == .project ? nil : $0 }
            }
        }
        guard CompletionRescan.shouldReloadReport(selected: selectedProjectID, old: old, new: new),
              let id = selectedProjectID else { return }
        Self.reloadLog.info("completion id=\(id.uuidString, privacy: .public)")
        // A run may have renumbered the positional session ids — a remembered
        // `s3` would then restore *successfully* to a different participant's
        // transcript. Clearing beats validating: renumbering only happens via
        // a run, and this is the transition that marks one (SessionsRouteMemory).
        bridgeHandler.clearSessionsRouteMemory()
        reportReloadTask?.cancel()
        guard DetailPaneKind.reloadsOnCompletion(
            documentState: bridgeHandler.documentState, settled: new[id],
            // Set only by a run that delivered sessions as it went.
            progressive: pipelineRunner.sessionsReadable[id] != nil
        ) else {
            Self.reloadLog.info("completion under a live report — no reload")
            return
        }
        reportReloadTask = Task { @MainActor in
            defer { lensAtRunStart[id] = nil }
            // Ride out the serve's ~1s re-import and any brief serve-restart or
            // webView-nil window. Wait through a not-yet-running serve rather
            // than bailing; abandon only if the user navigates away or the
            // project stops being settled. One real reload is enough.
            for attempt in 0..<6 {
                try? await Task.sleep(for: .seconds(1.5))
                guard selectedProjectID == id,
                      CompletionRescan.isSettledAfterRun(pipelineRunner.state[id]) else {
                    Self.reloadLog.info("reload abandon attempt=\(attempt)")
                    return
                }
                guard case .running = serveManager?.state else {
                    Self.reloadLog.info("reload wait attempt=\(attempt)")
                    continue
                }
                // Phase 6 — idle-flag hold: never reload the report out from
                // under an in-progress edit. A WKWebView reload destroys unsaved
                // text in a focused field, the exact collision §9 exists to
                // prevent. Ride out the edit like we ride out the re-import; if
                // still editing when attempts run out, skip the reload — a stale
                // report is recoverable, a clobbered edit is not (it refreshes on
                // the next selection/run). NB the SPA is assumed authoritative for
                // applying fresh /quotes once idle; this only stops Swift from
                // blunt-reloading over the user.
                if bridgeHandler.isEditing {
                    Self.reloadLog.info("reload defer (editing) attempt=\(attempt)")
                    continue
                }
                // Only a lens usable now: a withheld, dimmed or switched-off one is not replayed.
                bridgeHandler.holdLensAcrossReload(
                    remembered: lensAtRunStart[id].flatMap {
                        LensMemory.restore($0.rawValue, rail: usableLenses)
                    })
                let didReload = bridgeHandler.reloadWebView()
                Self.reloadLog.info("reload attempt=\(attempt) didReload=\(didReload)")
                if didReload { return }
                bridgeHandler.cancelHeldLens()
            }
            Self.reloadLog.info("reload gave up")
        }
    }

    /// Refresh a project's sidebar session count after its run finishes.
    ///
    /// The count (sessions in `bristlenose.db`) is written by the serve
    /// sidecar's importer, which polls the events log (~1s) then imports and
    /// checkpoints the WAL — so it lands ~1s+ AFTER the pipeline-exit signal
    /// that set this project `.ready` and drove the caller here. A single
    /// rescan fired now would read the pre-import count. So ride out the import
    /// with a few spaced rescans, exactly as `scheduleReportReloadOnCompletion`
    /// rides out the same re-import for the report WebView. `performScanLocked`'s
    /// `lastPublished` dedup makes the redundant scans free once the count
    /// settles — so, unlike the report reload, these need no cancellation: a
    /// late or duplicate rescan is a harmless idempotent no-op, never a
    /// stale-content write.
    private func scheduleCountRescan(projectID id: UUID) {
        // A first run mints the study marker; read it while the run's end is
        // fresh, so a move or copy of this folder is recognised from now on.
        if let project = projectIndex.projects.first(where: { $0.id == id }), project.studyID == nil {
            let folder = projectIndex.leaseURL(projectID: id) ?? URL(fileURLWithPath: project.path)
            projectIndex.captureStudyID(id: id, folder: folder)
        }
        Task { @MainActor in
            for _ in 0..<5 {
                try? await Task.sleep(for: .seconds(1.5))
                projectIndex.rescan(projectID: id)
            }
        }
    }

    /// Mirror the sole-selected project's run state into the bridge so the
    /// Project menu's Stop Analysis (⌘.) and Re-analyse… follow the run.
    /// Called on pipeline-state change and when a session count lands;
    /// selection-time sync is in `applySelectionChange`. Both go through
    /// `mirrorSelectedProjectRun`, so neither can skip a field (R64).
    /// Re-mirror the run gates only when an AutoCode change moves what Stop would stop. The
    /// count ticks every few seconds; mirroring on each tick would publish to the menu bar every
    /// time, which collapses an open menu (the 20 Sep 2026 incident `ScreenReadingStore` notes).
    private func refreshStopTarget() {
        guard case .project(let id) = (selection.count == 1 ? selection.first : nil) else { return }
        let target = StopTarget.resolve(
            pipelineCanStop: bridgeHandler.selectedProjectIsRunning && pipelineRunner.canStop(id),
            autocode: serveFleet.screenReading.autocode[id],
            stopping: serveFleet.screenReading.autocodeStopping[id] != nil)
        guard target != bridgeHandler.selectedProjectStopTarget else { return }
        updateSelectedProjectRunState()
    }

    private func updateSelectedProjectRunState() {
        if case .project(let id) = (selection.count == 1 ? selection.first : nil),
           let project = projectIndex.projects.first(where: { $0.id == id }) {
            bridgeHandler.mirrorSelectedProjectRun(
                project: project, state: pipelineRunner.state[id],
                data: projectIndex.unanalysed[id],
                runIsOwnedElsewhere: !pipelineRunner.canStop(id),
                autocode: serveFleet.screenReading.autocode[id],
                autocodeStopping: serveFleet.screenReading.autocodeStopping[id] != nil)
        } else {
            bridgeHandler.selectedProjectNeedsFolderAccess = false
            bridgeHandler.selectedProjectIsRunning = false
            bridgeHandler.selectedProjectCanStop = false
            bridgeHandler.selectedProjectStopTarget = .none
            bridgeHandler.selectedProjectIsAnalysed = false
            bridgeHandler.hasSelectedProject = false
            bridgeHandler.selectedProjectTakesFiles = false
        }
    }

    /// True for failure-shaped states that have a diagnostic to show.
    private func isFailureState(_ s: PipelineState?) -> Bool {
        switch s {
        case .failed, .completedPartial, .failedWithDiagnostic: return true
        default: return false
        }
    }

    /// A single project row with context menu (used at root level and inside folders).
    @ViewBuilder
    private func projectRow(_ project: Project) -> some View {
        ProjectRow(
            project: project,
            isRenaming: Binding(
                get: { renamingProjectID == project.id },
                set: { newValue in
                    renamingProjectID = newValue ? project.id : nil
                }
            ),
            isDropTarget: dropTargetProjectID == project.id,
            liveData: pipelineRunner.liveData,
            startupRefusal: serveFleet.startupRefusals[project.id],
            unanalysed: projectIndex.unanalysed[project.id],
            // Computed inline (not captured once) so the row re-renders as the
            // byte fraction ticks. Matched to THIS project, both phases — the
            // row is copy's only progress + cancel surface now (the toolbar copy
            // pill was removed; per-project ops live on the row).
            copyState: copyMachinery.inFlight.flatMap { f -> CopyDisplay? in
                guard f.projectID == project.id else { return nil }
                switch f.phase {
                case .copying: return .copying(fraction: f.progress)
                case .cancelling: return .cancelling
                }
            },
            onCancelCopy: { copyMachinery.cancel() },
            onRename: { newName in
                projectIndex.renameProject(id: project.id, newName: newName)
            },
            onShowInFinder: { revealInFinder(project) },
            onDelete: {
                removeFromSidebarContextMenu(targetingProject: project.id)
            },
            onLocate: { locateProject(project) },
            onOpenUnanalysed: { openUnanalysedSheet(for: project) },
            onShowDiagnostics: {
                selection = [.project(project.id)]
                diagnosticProjectID = project.id
            },
            isShowingDiagnostics: Binding(
                get: { diagnosticProjectID == project.id },
                set: { diagnosticProjectID = $0 ? project.id : nil }
            )
        )
        // Finder file drops onto this project row — add files or surface
        // the reject-toast if the dropped folder is itself a project.
        // SwiftUI's per-row .dropDestination handles all hit-testing —
        // no GeometryReader frame capture, no coordinate-space gymnastics.
        // isTargeted drives the hover-highlight on the row. A study that is
        // running, queued, failed or unreachable neither lights nor takes the
        // drop, and a drag of nothing it can ingest is sprung back, as on the
        // AppKit outline (`StudyFinderDrop`, R47, R48). The destination stays:
        // without it the List's own would take the drop and make a new study.
        .dropDestination(for: URL.self) { urls, _ in
            guard copyMachinery.inFlight == nil else { return false }
            guard StudyFinderDrop.takesDrop(state: pipelineRunner.state[project.id],
                                            folder: project.path, urls: urls)
            else { return false }
            handleDropOnProject(id: project.id, urls: urls)
            return true
        } isTargeted: { isOver in
            dropTargetProjectID = StudyFinderDrop.highlight(
                isOver: isOver, study: project.id, current: dropTargetProjectID,
                state: pipelineRunner.state[project.id], folder: project.path)
        }
        .tag(SidebarSelection.project(project.id))
        .draggable(ProjectDragID(id: project.id))
        .contextMenu {
            // Run / copy lifecycle, most contextually-relevant first. Hidden
            // (not dimmed) when N/A — context-menu HIG.
            if pipelineRunner.canStop(project.id) {
                Button(i18n.t("desktop.menu.project.stopAnalysis")) {
                    pipelineRunner.cancel(project: project)
                }
                Divider()
            }
            // Copy cancel — the keyboard/VoiceOver path for the row ring's
            // hover-× (which is mouse-only), mirroring Stop Analysis above.
            if let f = copyMachinery.inFlight, f.projectID == project.id, f.phase == .copying {
                Button(i18n.t("desktop.menu.project.cancelCopy")) {
                    copyMachinery.cancel()
                }
                Divider()
            }
            if isFailureState(pipelineRunner.state[project.id]) {
                Button(i18n.t("desktop.menu.project.showDiagnostics")) {
                    selection = [.project(project.id)]
                    diagnosticProjectID = project.id
                }
                Divider()
            }

            // "Locate…" for moved/deleted projects — actionable first — and for
            // a folder that is there but can't be read (a lost permission).
            if case .cantFind = project.availability {
                Button(i18n.t("desktop.chrome.locate")) {
                    locateProject(project)
                }
                Divider()
            } else if pipelineRunner.state[project.id]?.needsFolderAccess == true {
                Button(i18n.t("desktop.chrome.locate")) {
                    locateProject(project)
                }
                Divider()
            }

            Button(i18n.t("desktop.menu.project.showInFinder")) {
                revealInFinder(project)
            }
            .disabled(!canRevealInFinder(project))

            Button(i18n.t("desktop.menu.project.rename")) {
                renamingProjectID = project.id
            }

            Button(i18n.t("desktop.menu.project.chooseIcon")) {
                iconPickerProjectID = project.id
            }

            // "Move to" submenu — lists all folders + "No Folder" for root.
            if !projectIndex.folders.isEmpty {
                Menu(i18n.t("desktop.menu.project.moveTo")) {
                    Button(i18n.t("desktop.menu.project.noFolder")) {
                        projectIndex.moveProject(projectId: project.id, toFolder: nil)
                    }
                    .disabled(project.folderId == nil)

                    Divider()

                    ForEach(projectIndex.folders) { folder in
                        Button(folder.name) {
                            projectIndex.moveProject(projectId: project.id, toFolder: folder.id)
                        }
                        .disabled(project.folderId == folder.id)
                    }
                }
            }

            Divider()
            // Not `.destructive` — Remove from Sidebar is undoable (8s toast)
            // and leaves the on-disk folder untouched. The role would lie
            // about the action's blast radius if Apple ever paints it red.
            Button(i18n.t("desktop.menu.project.removeFromSidebar")) {
                removeFromSidebarContextMenu(targetingProject: project.id)
            }
        }
        .popover(
            isPresented: Binding(
                get: { iconPickerProjectID == project.id },
                set: { if !$0 { iconPickerProjectID = nil } }
            ),
            arrowEdge: .trailing
        ) {
            IconPickerPopover(
                selectedIcon: project.icon,
                onSelect: { icon in
                    projectIndex.setIcon(id: project.id, icon: icon)
                    iconPickerProjectID = nil
                }
            )
        }
    }

    // MARK: - Detail

    @ViewBuilder
    private var detail: some View {
        if let project = windowProject {
            // One switch over the shared pane resolution. The branch
            // conditions — and the rationale that used to live on them (the
            // idle-vs-scanning distinction) —
            // moved to `DetailPaneKind.resolve`, which `lensAvailability`
            // reads too, so the pane and the affordances gated on it cannot
            // disagree.
            switch detailPaneKind {
            case .noProject:
                // Unreachable: `windowProject` is non-nil on this branch.
                EmptyView()
            case .unavailable:
                unavailableProjectView(project)
            case .shoal:
                // Decorative; the real progress signal is the sidebar row's
                // ring + subtitle.
                ShoalRunView(
                    projectID: project.id,
                    liveData: pipelineRunner.liveData,
                    feedURL: ShoalFeed.feedURL(projectPath: project.path)
                )
            case .dragInterviews:
                dragInterviewsPane(project)
            case .unsuitableFolder:
                // `run` refuses the home folder and system roots by name, so
                // "Drag Interviews Here" would ask for files that could never
                // be analysed. The status page's sentence, as its headline
                // there and here, with the warning kind's own symbol (#110).
                ContentUnavailableView(
                    i18n.t("desktop.chrome.unsuitableFolder"),
                    systemImage: MessageKind.warning.symbolName
                )
            case .report:
                ZStack {
                    // This pane renders ONE project, so it reads that
                    // project's serve — not `serveManager`, which is derived
                    // from the window's selection. Under the fleet they agree
                    // in every normal state, and where they could diverge the
                    // project is the honest source: it is what the pane is
                    // about. Non-optional by construction, which is why this
                    // switch needs no nil arm.
                    switch serveFleet.manager(for: project.id).state {
                    // `.idle` used to mean "about to start" and mapped to the
                    // same view as `.starting`. Under lazy start it also means
                    // "deliberately deferred", and those must not look alike.
                    case .idle:
                        BootView(phase: .deferred, project: project.id)

                    case .starting:
                        BootView(phase: .startingSidecar, project: project.id)

                    // **The window's project is not what the sidecar is serving.**
                    //
                    // Only a master can reach this: it owns a `selection`, and
                    // between "clicked study B" and "sidecar for B is up" its
                    // title already says B while the pane would still show A.
                    // Rendering the boot state is the honest answer; rendering
                    // the running serve would put another study's participant
                    // data under this window's name, which is the failure
                    // `design-workspace.md` constraint 5 describes and the one
                    // that reaches an outbound edge — `Send to Miro` would
                    // export the wrong study's quotes to a board named for the
                    // right one.
                    //
                    // A child cannot arrive here mismatched: `windowProject` is
                    // *derived* from `currentProjectPath`, so the two agree by
                    // construction. The guard is the master's alone.
                    case .running where serveFleet.manager(for: project.id)
                        .currentProjectPath != project.path:
                        BootView(phase: .startingSidecar, project: project.id)

                    case .running(let port):
                        // Key on project id AND serve port. A warm-pool re-point
                        // (Phase A2) keeps the same project id but hands off to a
                        // sidecar on a different port — keying on id alone would
                        // NOT re-mount, so updateNSView would reload the new port
                        // while reusing the previous sidecar's injected auth token
                        // → silent 401s / blank report. The port in the key forces
                        // a fresh makeNSView that re-injects the right token.
                        // `viewID` is also the storage-partition key, so the
                        // re-mount and the re-key can't drift apart.
                        WebView(url: serveURLWithLocale,
                                bridgeHandler: bridgeHandler,
                                session: ServeSession(projectID: project.id, port: port),
                                authToken: serveManager?.authToken)
                            .id(ServeSession(projectID: project.id, port: port).viewID)
                            .accessibilityLabel(i18n.t("desktop.chrome.reportContent"))
                            .accessibilityHidden(!bridgeHandler.isReady)
                            .focusSection()
                            // Translucent chrome (spike): extend the WebView
                            // behind the unified toolbar so the toolbar frost
                            // samples real report content, matching the
                            // Notes/Mail idiom on macOS 26 Tahoe. The SPA gets
                            // the toolbar inset via the bridge on `ready`
                            // (BridgeHandler.syncToolbarInset) and pads its
                            // top so first-of-content isn't cropped.
                            .ignoresSafeArea(.container, edges: .top)

                        // Boot surface stays visible until the React SPA posts "ready"
                        // — same icon + tagline as the sidecar-starting phase, just
                        // with a different status line, so the eye doesn't relocate.
                        if !bridgeHandler.isReady {
                            ZStack {
                                Color(nsColor: .windowBackgroundColor)
                                BootView(phase: .loadingReport)
                            }
                            .transition(.opacity)
                        }

                        // A status page describes the LAST run; once a new one
                        // is queued or under way it is stale, and one that
                        // ended unfinished, failed or was refused the Mac says
                        // better. See `DetailPaneKind.runCover`.
                        if let cover = DetailPaneKind.runCover(
                            pipelineState: pipelineRunner.state[project.id],
                            documentState: bridgeHandler.documentState
                        ) {
                            ZStack {
                                Color(nsColor: .windowBackgroundColor)
                                RunCoverPane(
                                    cover: cover,
                                    project: project,
                                    liveData: pipelineRunner.liveData,
                                    onAnalyse: { pipelineRunner.start(project: project) },
                                    onRetryStartup: {
                                        serveFleet.manager(for: project.id).recheckStudyStartup(projectPath: project.path) {
                                            [weak pipelineRunner, bridgeHandler] in
                                            pipelineRunner?.clearStartupRefusal(project: project)
                                            // The refused serve's document is still on screen; the
                                            // report-reload gate no longer treats this scan as a run.
                                            _ = bridgeHandler.reloadWebView()
                                        }
                                    }
                                )
                                // A Show details opened on one study stays there.
                                .id(project.id)
                            }
                        }

                    case .failed(let error):
                        BootView(phase: .failed(message: error, retry: {
                            serveFleet.manager(for: project.id)
                                .start(projectPath: project.path, isRetry: true)
                        }, sendFeedback: {
                            // THIS window's sheet (R82), not a broadcast, opened as a
                            // problem report with the pane's own sentence and no engine
                            // output (`BootView.problemReportMessage`).
                            feedbackSheetMode = .problem(initialMessage:
                                BootView.problemReportMessage(for: error, i18n: i18n))
                            showingFeedbackSheet = true
                        }), project: project.id,
                        projectFolder: URL(fileURLWithPath: project.path, isDirectory: true))
                    }
                }
                .animation(reduceMotion ? nil : .easeInOut(duration: 0.2), value: bridgeHandler.isReady)
            }
        } else if selectionCount > 1 {
            ContentUnavailableView(
                i18n.plural("desktop.chrome.multipleSelected", count: selectionCount),
                systemImage: "square.stack",
                description: Text(i18n.t("desktop.chrome.multipleSelectedHint"))
            )
        } else {
            // No project selected, or none yet: the drop target, in the same native
            // empty-state idiom as an empty project's pane (`dragInterviewsPane`) —
            // stock `ContentUnavailableView`, system greys, accent ring while a
            // Finder drag hovers. Welcome is its own window since Model 2
            // (design-welcome-screen.md, 3 Oct 2026), opened at launch or from
            // Help — never by a deselect.
            ContentUnavailableView(
                i18n.t("desktop.welcome.dropFolderTitle"),
                systemImage: "tray.and.arrow.down",
                description: Text(i18n.t("desktop.welcome.dropFolderHint"))
            )
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            .overlay {
                if noSelectionDropTargeted {
                    RoundedRectangle(cornerRadius: 10)
                        .strokeBorder(Color.accentColor, lineWidth: 2)
                        .padding(12)
                }
            }
            // A selected project-sidebar-folder is a real destination too,
            // not merely an absence of a project selection. This keeps its
            // main pane aligned with dropping directly on the sidebar row.
            .dropDestination(for: URL.self) { urls, _ in
                guard SidebarFinderDrop.quicklyMayContain(
                    urls, acceptedExtensions: Self.acceptedExtensions
                ) else { return false }
                if let folder = selectedFolder {
                    handleDropOnFolder(id: folder.id, urls: urls)
                } else {
                    handleDrop(urls: urls)
                }
                return true
            } isTargeted: { noSelectionDropTargeted = $0 }
        }
    }

    /// How many files a run would ingest — the number the pane promises.
    ///
    /// Reads the same field the Analyse predicate gates on, so the pane and the
    /// menu cannot disagree about whether there is anything here. Absent state
    /// (no watcher yet) counts as zero: `hasWorkToDo` resolves unknown to
    /// *offer* because hiding a control leaves no way forward, but the pane's
    /// alternative is not a dead end — it is the drop target, which is the
    /// right thing to show when we do not yet know what the folder holds.
    nonisolated static func filesToAnalyse(_ data: UnanalysedState?) -> Int {
        data?.ingestableFileCount ?? 0
    }

    /// Detail pane for a project with nothing to show yet — no folder at all, a
    /// folder that has never produced a report, or one holding recordings that
    /// have not been analysed.
    ///
    /// Two states, because "add some interviews" is a lie to a researcher who
    /// has already added six. With files present the pane counts them and
    /// carries the same **Analyse** the sidebar offers; the description line is
    /// dropped, since a sentence about how to get started only restates the
    /// button beneath it.
    ///
    /// **Files, not sessions.** Files are what we know before stage 1; sessions
    /// are what `group_into_sessions` decides, and six files from a Teams export
    /// can be three sessions. A session count here would be a prediction the
    /// sidebar then contradicts — the app disagreeing with itself about the size
    /// of the study.
    ///
    /// Accepts a Finder drop in both states, routed through the same
    /// `handleDropOnProject` as the project's sidebar row (→
    /// `establishEmptyProject` for the no-folder case, → auto-run for a folder
    /// drop), so the "Drag interviews here" copy is a promise the pane can keep.
    @ViewBuilder
    private func dragInterviewsPane(_ project: Project) -> some View {
        let waiting = Self.filesToAnalyse(projectIndex.unanalysed[project.id])
        Group {
            if waiting > 0 {
                ContentUnavailableView {
                    Label(i18n.plural("desktop.chrome.filesToAnalyse", count: waiting),
                          systemImage: "tray.and.arrow.down")
                } description: {
                    EmptyView()
                } actions: {
                    Button(i18n.t("desktop.menu.project.analyse")) {
                        pipelineRunner.start(project: project)
                    }
                }
            } else {
                ContentUnavailableView(
                    i18n.t("desktop.chrome.dragInterviews"),
                    systemImage: "tray.and.arrow.down",
                    description: Text(i18n.t("desktop.chrome.dragInterviewsDescription"))
                )
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .overlay {
            if emptyProjectDropTargeted {
                RoundedRectangle(cornerRadius: 10)
                    .strokeBorder(Color.accentColor, lineWidth: 2)
                    .padding(12)
            }
        }
        .dropDestination(for: URL.self) { urls, _ in
            // The pane shows only for an idle study (`DetailPaneKind`), but the
            // study can start under the drag; refuse as the sidebar does (R47).
            guard StudyFinderDrop.takesDrop(state: pipelineRunner.state[project.id],
                                            folder: project.path, urls: urls)
            else { return false }
            handleDropOnProject(id: project.id, urls: urls)
            return true
        } isTargeted: { emptyProjectDropTargeted = $0 }
    }

    /// Detail pane for an unavailable project — shows why and offers Locate action.
    @ViewBuilder
    private func unavailableProjectView(_ project: Project) -> some View {
        switch project.availability {
        case .cantFind(let reason):
            switch reason {
            // One body for both: reconnect and the project comes back by itself
            // (`ProjectAvailability`), so there is no button to offer.
            case .unmountedVolume(let name):
                ContentUnavailableView {
                    Label(i18n.t("desktop.chrome.projectUnavailable", ["name": name]),
                          systemImage: "externaldrive.badge.xmark")
                } description: {
                    Text(i18n.t("desktop.chrome.projectUnavailableHint"))
                }
            case .networkUnreachable(let host):
                ContentUnavailableView {
                    Label(i18n.t("desktop.chrome.shareUnreachable", ["host": host]),
                          systemImage: "network.slash")
                } description: {
                    Text(i18n.t("desktop.chrome.projectUnavailableHint"))
                }
            case .moved, .missingBookmark:
                ContentUnavailableView {
                    Label(i18n.t("desktop.chrome.projectMoved"),
                          systemImage: "questionmark.folder")
                } description: {
                    Text(i18n.t("desktop.chrome.projectMovedDescription"))
                } actions: {
                    Button(i18n.t("desktop.chrome.locate")) {
                        locateProject(project)
                    }
                }
            }
        case .ready:
            EmptyView()
        }
    }
}

// MARK: - Export toolbar menu

// (`ProjectNotificationReceivers` lived here until 16 Aug 2026 — nine
// `NotificationCenter` receivers for the Project menu, every one of which every
// open window answered. They are now `ContentView.perform(_:)` cases, reached
// through this window's `WindowCommandSink`.)

/// Toolbar export button — the macOS surface of the canonical export list,
/// at parity with the SPA dropdown (see docs/mockups/export-menu-comparison.html).
///
/// Rendered as a **richer popover** (Variant Ⓑ) rather than a plain `NSMenu`,
/// so each action carries a descriptive subtitle — matching the SPA dropdown's
/// information density. Layout: a global Anonymise pill toggle, a divider, then
/// "Export Report…" followed by the quote actions (Copy Quotes · Save as
/// Spreadsheet · Extract Video Clips) shown only on the Quotes tab. No group
/// headers — the subtitles carry the grouping.
///
/// Every item dispatches through `bridgeHandler.menuAction(_:payload:)`, which
/// the web layer (`AppLayout` `bn:menu-action`) routes into `utils/exportActions`
/// — the single source of truth shared with the SPA dropdown. Anonymise rides
/// no payload: it is the researcher-wide preference (`AnonymisePreference`),
/// pushed to the serve, which resolves it for whichever export the user picks.
///
/// Parked (future ideas, not shown): PowerPoint quote slides. (Send to Miro is
/// now shipped — the "Send to Miro…" row below; see docs/design-miro-bridge.md.)
struct ExportMenuButton: View {
    @ObservedObject var bridgeHandler: BridgeHandler
    @ObservedObject var i18n: I18n
    /// Present the Miro sheet, which `ContentView` owns. A closure rather than
    /// the `.showMiroSheet` broadcast it used to post — this button is in one
    /// window's toolbar, and the sheet belongs to that window.
    let onMiro: () -> Void
    /// Present the FigJam sheet, which `ContentView` owns. Behind
    /// `BristlenoseFlags.figjamExport`; the row is absent while it is off.
    let onFigJam: () -> Void

    @State private var isPresented = false

    var body: some View {
        Button {
            isPresented.toggle()
        } label: {
            Label(i18n.t("desktop.toolbar.export"), systemImage: "square.and.arrow.up")
        }
        .help(i18n.t("desktop.toolbar.exportShortcut"))
        .popover(isPresented: $isPresented, arrowEdge: .bottom) {
            ExportPopoverContent(bridgeHandler: bridgeHandler, i18n: i18n, onMiro: onMiro, onFigJam: onFigJam) {
                isPresented = false
            }
        }
    }
}

/// Contents of the export popover. Shows the Anonymise preference, renders the
/// grouped action rows, and dismisses the popover after a pick.
private struct ExportPopoverContent: View {
    @ObservedObject var bridgeHandler: BridgeHandler
    @ObservedObject var i18n: I18n
    let onMiro: () -> Void
    let onFigJam: () -> Void
    let dismiss: () -> Void

    /// Global Anonymise — strips participant *names* (display names) from every
    /// export and from what agents see; participant codes (p1, p2) are kept.
    /// Persisted and sticky (owner ruling, 18 Dec 2026; this reversed the old
    /// "deliberately not persisted" rule): the same `mcpAnonymise` key as
    /// Settings, pushed to every serve, and the switch shows its state on every
    /// open. Every surface that sends names out says which way it is.
    @AppStorage(AnonymisePreference.key) private var anonymise = false

    /// Dispatch a canonical export action with any per-action extras (e.g. the
    /// spreadsheet `format`). No `anonymise`: the serve resolves the preference.
    private func dispatch(_ action: String, _ extra: [String: Any] = [:]) {
        bridgeHandler.menuAction(action, payload: extra)
        dismiss()
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            // Global toggle — applies to whichever export the user picks next.
            Toggle(isOn: $anonymise) {
                VStack(alignment: .leading, spacing: 1) {
                    Text(i18n.t("desktop.menu.quotes.anonymise"))
                    Text(i18n.t("desktop.menu.quotes.anonymiseHint"))
                        .font(.caption)
                        .foregroundStyle(.secondary)
                }
            }
            .toggleStyle(.switch)
            .padding(.horizontal, 12)
            .padding(.vertical, 8)

            Divider().padding(.horizontal, 10)

            ExportPopoverRow(
                icon: "square.and.arrow.up",
                title: i18n.t("desktop.menu.file.exportReport"),
                subtitle: i18n.t("desktop.menu.quotes.reportHint")
            ) { dispatch("exportReport") }
            // The File menu's twin gate (R61): the SPA refuses a partial report.
            .disabled(!bridgeHandler.canExportReport)

            if bridgeHandler.activeTab == .quotes {
                // Copy Quotes: a plain "copy all visible" action by default; it
                // grows into a scope disclosure only when there's something to
                // narrow to (a selection or starred quotes). Zero-count scopes
                // are hidden here (toolbar morphs); the menu bar keeps them dimmed.
                if bridgeHandler.selectedQuoteCount > 0 || bridgeHandler.starredQuoteCount > 0 {
                    ExportPopoverDisclosureRow(
                        icon: "doc.on.clipboard",
                        title: i18n.t("desktop.menu.quotes.copyQuotes"),
                        subtitle: i18n.t("desktop.menu.quotes.copyHint")
                    ) {
                        ExportPopoverSubRow(
                            title: i18n.t(
                                "desktop.menu.quotes.copyScopeAll",
                                ["count": String(bridgeHandler.totalQuoteCount)]
                            )
                        ) { dispatch("copyQuotes", ["scope": "all"]) }
                        if bridgeHandler.selectedQuoteCount > 0 {
                            ExportPopoverSubRow(
                                title: i18n.t(
                                    "desktop.menu.quotes.copyScopeSelected",
                                    ["count": String(bridgeHandler.selectedQuoteCount)]
                                )
                            ) { dispatch("copyQuotes", ["scope": "selected"]) }
                        }
                        if bridgeHandler.starredQuoteCount > 0 {
                            ExportPopoverSubRow(
                                title: i18n.t(
                                    "desktop.menu.quotes.copyScopeStarred",
                                    ["count": String(bridgeHandler.starredQuoteCount)]
                                )
                            ) { dispatch("copyQuotes", ["scope": "starred"]) }
                        }
                    }
                } else {
                    ExportPopoverRow(
                        icon: "doc.on.clipboard",
                        title: i18n.t("desktop.menu.quotes.copyQuotes"),
                        subtitle: i18n.t("desktop.menu.quotes.copyHint")
                    ) { dispatch("copyQuotes", ["scope": "all"]) }
                }
                // Spreadsheet is a disclosure: pick CSV or XLSX. Both endpoints
                // exist server-side; the `format` extra selects which.
                ExportPopoverDisclosureRow(
                    icon: "tablecells",
                    title: i18n.t("desktop.menu.quotes.saveSpreadsheet"),
                    subtitle: i18n.t("desktop.menu.quotes.spreadsheetHint")
                ) {
                    ExportPopoverSubRow(title: i18n.t("desktop.menu.quotes.formatCSV")) {
                        dispatch("saveSpreadsheet", ["format": "csv"])
                    }
                    ExportPopoverSubRow(title: i18n.t("desktop.menu.quotes.formatXLSX")) {
                        dispatch("saveSpreadsheet", ["format": "xlsx"])
                    }
                }
                ExportPopoverRow(
                    icon: "film",
                    title: i18n.t("desktop.menu.quotes.extractClips"),
                    subtitle: i18n.t("desktop.menu.quotes.clipsHint")
                ) { dispatch("extractClips") }
                // The setting Extract Video Clips reads, beside it — the one
                // place a researcher looks when about to extract. It doesn't
                // close the popover; the checkmark mirrors the SPA's setting,
                // like Quotes ▸ Burn Subtitles into Clips.
                Toggle(i18n.t("desktop.menu.quotes.burnSubtitles"), isOn: Binding(
                    get: { bridgeHandler.burnSubtitlesInClips },
                    set: { _ in bridgeHandler.menuAction("toggleBurnSubtitles") }
                ))
                .toggleStyle(.checkbox)
                .controlSize(.small)
                .padding(.leading, 38)
                .padding(.trailing, 12)
                .padding(.bottom, 6)
            }

            // Screens lens: every screengrab, as files to paste into Miro or FigJam, or as a
            // folder (docs/design-screens-export.md §4–§5). Copy writes the folder first.
            if bridgeHandler.activeTab == .screens {
                ExportPopoverRow(
                    icon: "doc.on.clipboard",
                    title: i18n.t("desktop.menu.file.copyScreens"),
                    subtitle: i18n.t("desktop.menu.file.copyScreensHint")
                ) { dispatch("copyScreens") }
                ExportPopoverRow(
                    icon: "photo.on.rectangle",
                    title: i18n.t("desktop.menu.file.exportScreens"),
                    subtitle: i18n.t("desktop.menu.file.exportScreensHint")
                ) { dispatch("exportScreens") }
            }

            // Sessions lens: the transcripts already live on disk in the
            // project's bristlenose-output/ — reveal them in Finder rather than
            // re-exporting what's already a folder of files (local-first). The
            // drag-to-sidebar affordance hides where the folder lives, so the
            // macOS surface needs a way back to it (CLI users are already there).
            if bridgeHandler.activeTab == .sessions {
                ExportPopoverRow(
                    icon: "folder",
                    title: i18n.t("desktop.menu.quotes.revealTranscripts"),
                    subtitle: i18n.t("desktop.menu.quotes.revealTranscriptsHint")
                ) { revealTranscripts() }
            }

            // Send to Miro — any lens (uploads the project's quotes as a new
            // board of sticky notes). Presents the native MiroSheet, which
            // drives the same Python REST endpoints the web panel uses; this
            // window's ContentView owns the .sheet (via `onMiro`). The Quotes
            // menu's twin gate (R62): dimmed without this window's report server.
            Divider().padding(.horizontal, 10)
            ExportPopoverRow(
                icon: "square.grid.2x2",
                title: i18n.t("common.miro.menuLabel"),
                subtitle: i18n.t(bridgeHandler.activeTab == .screens
                                 ? "common.miro.screensPopoverSubtitle" : "common.miro.popoverSubtitle")
            ) {
                dismiss()
                onMiro()
            }
            .disabled(!MiroSheet.offered(hasKeyWindow: true,
                                         runningPort: bridgeHandler.reportServerPort))
            // Send to FigJam — a board file for the Bristlenose FigJam plugin
            // (FigJam has no way to be written to from outside). The quotes
            // board only, so not on the Screens lens. Parked until the plugin
            // is published.
            if BristlenoseFlags.figjamExport && bridgeHandler.activeTab != .screens {
                ExportPopoverRow(
                    icon: "square.and.arrow.down",
                    title: i18n.t("common.figjam.menuLabel"),
                    subtitle: i18n.t("common.figjam.popoverSubtitle")
                ) {
                    dismiss()
                    onFigJam()
                }
                .disabled(!FigJamSheet.offered(hasKeyWindow: true,
                                               runningPort: bridgeHandler.reportServerPort))
            }
        }
        .frame(width: 308)
        .padding(.vertical, 6)
    }

    /// Open a Finder window on the project's transcripts. Prefers the
    /// PII-redacted `transcripts-cooked/` (present only when `--redact-pii`
    /// ran), else `transcripts-raw/`, else the output / project folder. This is
    /// a native action — it reveals files already on disk, so it does NOT honour
    /// the Anonymise toggle (an anonymised transcript bundle is a separate,
    /// deferred export). Output lives at `<project>/bristlenose-output/`.
    private func revealTranscripts() {
        dismiss()
        guard let target = TranscriptsRevealTarget.resolve(
            projectPath: bridgeHandler.selectedProjectPath
        ) else { return }
        NSWorkspace.shared.selectFile(nil, inFileViewerRootedAtPath: target)
    }
}

/// A single action row in the export popover: leading SF Symbol, title, and a
/// muted subtitle. Highlights on hover (the popover is not a system menu, so
/// the hover affordance is hand-rolled).
private struct ExportPopoverRow: View {
    let icon: String
    let title: String
    let subtitle: String
    let action: () -> Void

    @State private var hovered = false

    var body: some View {
        Button(action: action) {
            HStack(alignment: .top, spacing: 10) {
                Image(systemName: icon)
                    .font(.body)
                    .foregroundStyle(.tint)
                    .frame(width: 18)
                VStack(alignment: .leading, spacing: 1) {
                    Text(title)
                    Text(subtitle)
                        .font(.caption)
                        .foregroundStyle(.secondary)
                }
                Spacer(minLength: 0)
            }
            .padding(.horizontal, 12)
            .padding(.vertical, 6)
            .frame(maxWidth: .infinity, alignment: .leading)
            .contentShape(Rectangle())
            .background(hovered ? Color.primary.opacity(0.06) : Color.clear)
            .clipShape(RoundedRectangle(cornerRadius: 6))
        }
        .buttonStyle(.plain)
        .onHover { hovered = $0 }
        .padding(.horizontal, 6)
    }
}

/// An export row that expands in place to reveal sub-options (e.g. the
/// spreadsheet format chooser). Same visual language as `ExportPopoverRow`
/// plus a trailing chevron that rotates when expanded. Tapping the row toggles
/// the disclosure rather than dispatching — the leaf `ExportPopoverSubRow`s do.
private struct ExportPopoverDisclosureRow<Content: View>: View {
    let icon: String
    let title: String
    let subtitle: String
    @ViewBuilder let content: () -> Content

    @State private var expanded = false
    @State private var hovered = false
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            Button {
                expanded.toggle()
            } label: {
                HStack(alignment: .top, spacing: 10) {
                    Image(systemName: icon)
                        .font(.body)
                        .foregroundStyle(.tint)
                        .frame(width: 18)
                    VStack(alignment: .leading, spacing: 1) {
                        Text(title)
                        Text(subtitle)
                            .font(.caption)
                            .foregroundStyle(.secondary)
                    }
                    Spacer(minLength: 0)
                    Image(systemName: "chevron.right")
                        .font(.caption2.weight(.semibold))
                        .foregroundStyle(.secondary)
                        .rotationEffect(.degrees(expanded ? 90 : 0))
                }
                .padding(.horizontal, 12)
                .padding(.vertical, 6)
                .frame(maxWidth: .infinity, alignment: .leading)
                .contentShape(Rectangle())
                .background(hovered ? Color.primary.opacity(0.06) : Color.clear)
                .clipShape(RoundedRectangle(cornerRadius: 6))
            }
            .buttonStyle(.plain)
            .onHover { hovered = $0 }

            if expanded {
                content()
            }
        }
        .padding(.horizontal, 6)
        .animation(reduceMotion ? nil : .easeInOut(duration: 0.15), value: expanded)
    }
}

/// A leaf option inside an `ExportPopoverDisclosureRow` — indented under the
/// parent's icon column, no icon of its own.
private struct ExportPopoverSubRow: View {
    let title: String
    let action: () -> Void

    @State private var hovered = false

    var body: some View {
        Button(action: action) {
            HStack(spacing: 0) {
                Spacer().frame(width: 28)
                Text(title)
                Spacer(minLength: 0)
            }
            .padding(.horizontal, 12)
            .padding(.vertical, 5)
            .frame(maxWidth: .infinity, alignment: .leading)
            .contentShape(Rectangle())
            .background(hovered ? Color.primary.opacity(0.06) : Color.clear)
            .clipShape(RoundedRectangle(cornerRadius: 6))
        }
        .buttonStyle(.plain)
        .onHover { hovered = $0 }
    }
}

// MARK: - Spotlight confirm sheet

/// Confirms a unique Spotlight match for a `.cantFind` project. Rendered as a
/// SwiftUI sheet so it inherits the window centring + Escape-to-cancel that
/// HIG expects. Three buttons mirror Finder's "Use This / Choose Different /
/// Cancel" pattern.
struct SpotlightConfirmSheet: View {
    let project: Project
    let candidate: URL
    let onChoose: (SpotlightConfirmChoice) -> Void

    @EnvironmentObject var i18n: I18n

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            Text(String(format: i18n.t("desktop.chrome.spotlight.title"), project.name))
                .font(.headline)

            Text(breadcrumb(for: candidate))
                .font(.callout)
                .foregroundStyle(.secondary)
                .lineLimit(2)
                .truncationMode(.middle)
                .textSelection(.enabled)
                // VoiceOver reads `›` literally ("right pointing angle
                // quotation mark") — comma-separated segments read cleanly.
                .accessibilityLabel(String(
                    format: i18n.t("desktop.chrome.spotlight.breadcrumbA11y"),
                    breadcrumbSegments(for: candidate).joined(separator: ", ")
                ))

            // One row when the labels fit, a stack when a longer language does
            // not (Catalan needs ~450 pt of the 380): a button never truncates.
            // The stacked form reads the default first, as a stacked NSAlert
            // does. Pattern: ProviderProblemPill.
            ViewThatFits(in: .horizontal) {
                HStack {
                    cancelButton
                    Spacer()
                    chooseDifferentButton
                    useThisFolderButton
                }
                VStack(alignment: .trailing, spacing: 8) {
                    useThisFolderButton
                    chooseDifferentButton
                    cancelButton
                }
            }
        }
        .padding(20)
        .frame(width: 420)
    }

    private var cancelButton: some View {
        Button(i18n.t("common.buttons.cancel"), role: .cancel) { onChoose(.cancel) }
            .keyboardShortcut(.cancelAction)
            .fixedSize(horizontal: true, vertical: false)
    }

    private var chooseDifferentButton: some View {
        Button(i18n.t("desktop.chrome.spotlight.chooseDifferent")) { onChoose(.chooseDifferent) }
            .fixedSize(horizontal: true, vertical: false)
    }

    private var useThisFolderButton: some View {
        Button(i18n.t("desktop.chrome.spotlight.useThisFolder")) { onChoose(.useThisFolder) }
            .keyboardShortcut(.defaultAction)
            .fixedSize(horizontal: true, vertical: false)
    }

    /// Finder-style breadcrumb: `~ › Research › 2026 › Project Ikea`.
    private func breadcrumb(for url: URL) -> String {
        breadcrumbSegments(for: url).joined(separator: " › ")
    }

    /// Path segments suitable for a comma-joined VoiceOver label.
    ///
    /// `UserHome`, not `NSHomeDirectory()` — the latter returns the sandbox
    /// container, so the home prefix never matched and the crumb read
    /// `Users › cassio › Work › Studies`, making VoiceOver speak two junk
    /// components before the useful ones.
    private func breadcrumbSegments(for url: URL) -> [String] {
        UserHome.abbreviatedSegments(url.path)
    }
}

// SidebarDropDelegate removed 14 May 2026 — replaced with per-row
// `.dropDestination(for:action:isTargeted:)` modifiers on `ProjectRow`
// and `FolderRow`. SwiftUI handles hit-testing per-row natively; no
// GeometryReader frame capture, no coordinate-space translation, no
// drift between `.global` (bottom-left on macOS Cocoa) and named or
// local spaces (top-left in SwiftUI). The canonical Mac pattern.
//
// The original SidebarDropDelegate is preserved in git history at
// commits 2d3a019 (pre-branch) through 31c5eb2; future archaeology
// should start there if the per-row approach ever needs to be reverted.
