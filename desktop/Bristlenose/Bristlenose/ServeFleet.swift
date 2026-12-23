import Combine
import Foundation
import os

private let log = Logger(subsystem: "app.bristlenose", category: "fleet")

/// One serve per project, and the concerns that belong to the app rather than
/// to any single sidecar.
///
/// **The decomposition, corrected.** The plan said "make `ServeManager`
/// multi-instance", which read as untangling ~1,000 lines of singleton state.
/// It is the wrong framing: `ServeManager` already manages exactly one sidecar
/// correctly — spawn, readiness parse, generation guard, termination, teardown.
/// What was singleton was not the *manager*, it was that the app held one of
/// them. So the fleet holds one manager per project, and the manager barely
/// changes.
///
/// What genuinely does move up here is the small set of facts that are about
/// the app, not about a sidecar:
///
/// - **The MCP handshake.** One global file naming at most one project
///   (`design-mcp-extension.md` §5a-bis: *"only one row can carry it"*). Left on
///   the manager it would have seven delete edges per instance, so one
///   project's start would delete another's handshake — the defect `3ac773fa`
///   closed, rebuilt one layer up.
/// - **`mcpMounted`**, which answers "does this build have the `mcp` extra" and
///   is identical for every instance by construction.
/// - **Prefs / consent / termination observers.** One app, one notification;
///   the *action* becomes a fan-out (`ServeEnvStaleness`).
///
/// Keyed on `Project.ID`, never on the path: bookmark healing respells
/// `Project.path` while a manager holds the spawn-time spelling, so a
/// path-keyed fleet could mint two sidecars for one study — two ports, two
/// partitions, two windows on one project unable to share a `BroadcastChannel`.
@MainActor
final class ServeFleet: ObservableObject {

    /// One manager per project.
    ///
    /// Deliberately **not** `@Published`. `manager(for:)` mints on first use and
    /// is called from `body` (`ContentView.serveManager`, the detail pane), so a
    /// published write there would fire `objectWillChange` mid-view-update —
    /// *"Publishing changes from within view updates is not allowed; this will
    /// cause undefined behavior."* The `observations` fan-out already notifies
    /// on anything a view can see, so nothing is lost by dropping it.
    private(set) var managers: [UUID: ServeManager] = [:]

    var startupRefusals: [UUID: StudyStartupRefusal] {
        managers.compactMapValues { $0.startupRefusal }
    }

    /// Projects whose study this beta or Debug build would update and that have not opened
    /// since it stopped to ask: their sidebar row reads "Needs updating".
    var needsUpdating: Set<UUID> {
        Set(managers.compactMap { id, manager in manager.needsUpdating ? id : nil })
    }

    /// Projects whose report server failed to start (not a startup refusal,
    /// which has its own line): their sidebar row reads "Couldn’t open".
    var serveFailures: Set<UUID> {
        Set(managers.compactMap { id, manager in
            if case .failed = manager.state, manager.startupRefusal == nil { return id }
            return nil
        })
    }


    /// The project whose serve is fronted — what app-level surfaces
    /// (`MenuCommands`, Settings ▸ MCP Agents) resolve "which instance" to.
    @Published var frontedProject: UUID?

    /// Whether this build mounted the MCP endpoint (the optional `mcp` extra).
    ///
    /// Fleet-level because it is per-**build**, not per-serve: every instance
    /// spawns the same sidecar binary, so the answer is identical for all of
    /// them. Per-instance it would force the sidebar's agent-access gate and the
    /// Settings pane to pick an instance and read `false` when none is running.
    @Published var mcpMounted: Bool = false

    /// The project paths the handshake currently names — the sidebar's solid
    /// antenna tier, and a set rather than one designated winner.
    ///
    /// Fleet-level for the sharper reason: the handshake is **one global file**
    /// with seven independent delete edges. Per-instance, one project's start
    /// would delete another's file while the first still published "exposed" —
    /// the antenna lying, which is the defect `3ac773fa` closed.
    @Published private(set) var handshakeProjectPaths: Set<String> = []

    /// Seam for tests that need a derived set without a window server behind
    /// them. Production writes it only through `syncHandshake`.
    func setHandshakeProjectPathsForTest(_ paths: Set<String>) { handshakeProjectPaths = paths }

    /// When an agent last asked about each project. A **map**, because scope
    /// is plural: a cross-study question lights several antennas in sequence,
    /// and collapsing it to one would pick an arbitrary winner.
    ///
    /// Fleet-level and read from the derived set, never from `frontedProject`
    /// — you can be looking at one study while an agent reads another, and the
    /// antenna that radiates has to be the one that was asked about.
    @Published private(set) var lastAgentCallAt: [UUID: Date] = [:]

    /// The projects **in scope** for an agent — `syncHandshake`'s own gate set,
    /// republished rather than re-derived. The audit surface and the gate then
    /// cannot disagree, because there is only one derivation.
    ///
    /// Scope, not reachability: this is what Settings ▸ MCP Agents counts under
    /// "Open to agents", and the distinction is decided in
    /// `design-mcp-extension.md` §5a-ter.
    @Published private(set) var readableProjects: Set<UUID> = []

    /// Nested `ObservableObject`s do not propagate through `@EnvironmentObject`,
    /// and the failure is silent — so every manager's change is re-published as
    /// the fleet's own. Same contract `ServeManager` holds over `ServeInstance`,
    /// one level up, and pinned by the same style of test.
    private var observations: [UUID: AnyCancellable] = [:]

    /// Where each manager's screen-reading poll writes — the sidebar observes
    /// this directly, never the fleet, so a progress tick republishes nothing
    /// a window or the menu bar is subscribed to.
    let screenReading: ScreenReadingStore

    /// How a manager is made. Production takes the default; a test passes one
    /// resolved to `.external`, so a restart runs to completion without
    /// spawning the bundle's real sidecar from the test host.
    private let makeManager: @MainActor () -> ServeManager

    /// The one pre-booted sidecar a study can take instead of paying for a boot.
    let standby = StandbyPool()

    /// Where a sweep the fleet starts itself (the grace timer, a memory-pressure event) reads
    /// which projects a window shows. `WindowRoster.shared` in the app; a test passes its own.
    private let currentlyShown: @MainActor () -> Set<UUID>

    /// The system's "short of memory" events, held so they keep arriving. Nil for a fleet a
    /// test or the review gallery makes, which must not hear the real ones.
    private let memoryPressure: MemoryPressureSignal?

    /// `screenReading` defaults to a fresh store that persists nothing: the app passes `.shared`,
    /// whose ended AutoCode lines live in the app's own defaults, so a fleet made by a test never
    /// writes there (desktop/CLAUDE.md § Testing; Phase 5a review). `memoryPressure` is the same
    /// shape: nil by default, and the app passes `SystemMemoryPressure()`.
    init(screenReading: ScreenReadingStore? = nil,
         memoryPressure: MemoryPressureSignal? = nil,
         currentlyShown: @escaping @MainActor () -> Set<UUID> = { WindowRoster.shared.shownProjects },
         makeManager: @escaping @MainActor () -> ServeManager = { ServeManager() }) {
        let store = screenReading ?? ScreenReadingStore()
        self.screenReading = store
        self.makeManager = makeManager
        self.currentlyShown = currentlyShown
        self.memoryPressure = memoryPressure
        store.onStopAutoCode = { [weak self] project, framework in
            self?.stopAutoCode(project: project, frameworkID: framework)
        }
        memoryPressure?.start { [weak self] level in self?.memoryPressureRose(level) }
    }

    /// The system is short of memory: stop window-less study servers now rather than at the
    /// end of their grace. `ServeReaping.verdict` decides by level: a warning stops idle ones
    /// only, and a server with paid or unrecoverable work in flight is held as it would be
    /// without pressure; critical stops busy ones too. A study a window shows is kept whatever
    /// the pressure.
    func memoryPressureRose(_ level: ServeReaping.MemoryPressure) {
        sweep(shownProjects: currentlyShown(), memoryPressure: level)
    }

    /// Stop `project`'s running AutoCode pass on `frameworkID` (the row ring's hover × and its
    /// menu twin). A project with no running server has nothing to stop.
    func stopAutoCode(project: UUID, frameworkID: String) {
        guard let manager = managers[project] else {
            screenReading.autoCodeStopFailed(for: project)
            return
        }
        Task { @MainActor in await manager.cancelAutoCode(frameworkID: frameworkID) }
    }

    /// The manager for `project`, creating one on first use.
    ///
    /// Creating is deliberately cheap and does **not** spawn: a manager with no
    /// sidecar is idle state, so "does this project have a manager" never means
    /// "is this project running". Ask `isRunning(_:)` for that.
    @discardableResult
    func manager(for project: UUID) -> ServeManager {
        if let existing = managers[project] { return existing }
        let created = makeManager()
        created.agentAccessResolver = agentAccessResolver
        created.takeKeptUpgradeAnswer = takeKeptUpgradeAnswer
        created.standbyPool = standby
        managers[project] = created
        created.onHandshakeDirty = { [weak self] in self?.syncHandshake() }
        created.onScreensProgress = { [weak self] progress in
            self?.screenReading.set(progress, for: project)
        }
        created.onAutoCodeProgress = { [weak self] progress in
            self?.screenReading.setAutoCode(progress, for: project)
        }
        created.onAutoCodeEnded = { [weak self] answer in
            switch answer {
            case .listed(let lines): self?.screenReading.noteAutoCodeEnded(lines, for: project)
            case .unavailable: self?.screenReading.noteAutoCodeUnavailable(for: project)
            }
        }
        created.onAutoCodeStopFailed = { [weak self] in
            self?.screenReading.autoCodeStopFailed(for: project)
        }
        created.onScreensAvailability = { [weak self] isAvailable in
            self?.screenReading.setAvailable(isAvailable, for: project)
        }
        observations[project] = created.objectWillChange.sink { [weak self] _ in
            guard let self else { return }
            self.objectWillChange.send()
            // The mirrored facts follow the managers rather than being pushed
            // from call sites, so no site can forget to update them.
            Task { @MainActor in self.refreshAppLevelFacts() }
        }
        return created
    }

    /// Stop a project's sidecar and drop its manager.
    ///
    /// **Stops first.** An earlier version left teardown to the caller and was
    /// bookkeeping only — which meant `ContentView`'s project-removal path
    /// (the successor to `dropParked`) forgot the manager while its sidecar
    /// kept running: ~140 MB and a live port serving a study the researcher had
    /// just deleted, with nothing reporting it. Strictly worse than the
    /// behaviour it replaced.
    ///
    /// `forgettingAgentActivity` is true for a study leaving the sidebar and
    /// false for a reap: a reaped study is still in the sidebar and still in
    /// Settings ▸ MCP Agents, where "Never" would be a claim that no agent
    /// ever asked (N158 — the reap used to come through here and clear it).
    func discard(_ project: UUID, forgettingAgentActivity: Bool = true) {
        managers[project]?.stop()
        SharedConfigStore.shared.release(projectID: project)
        unshownSince[project] = nil
        busySince[project] = nil
        managers[project] = nil
        observations[project] = nil
        // The project is leaving the sidebar entirely, so its activity record
        // goes with it — unlike a reap, which keeps it (see the merge in
        // `refreshAppLevelFacts`). A removed project has no row to render it.
        if forgettingAgentActivity { lastAgentCallAt[project] = nil }
        screenReading.set(nil, for: project)
        screenReading.setAutoCode(nil, for: project)
        screenReading.setAvailable(false, for: project)
        // An ended AutoCode line outlives a reap (a failure seen before it must still be on the
        // row after it, landing plan Phase 5); a study leaving the sidebar takes it along.
        if forgettingAgentActivity { screenReading.forgetAutoCode(for: project) }
        readableProjects.remove(project)
        if frontedProject == project { frontedProject = nil }
        // Through `setExposed`, not a bare assignment: the project is being
        // removed from the sidebar, so the stored id must go too or a later
        // launch would try to re-expose something that no longer exists.
        // The project is going; re-derive so its row leaves the handshake.
        syncHandshake()
    }

    /// The fronted project's manager, if there is one.
    ///
    /// For app-level windows — System Health, Run Inspector — and for the boot
    /// pane's log tail. They are about "the serve you are looking at", which is
    /// a real notion at N and the honest replacement for the app-wide
    /// `ServeManager` that used to be injected into them.
    var fronted: ServeManager? {
        frontedProject.flatMap { managers[$0] }
    }

    /// A never-started manager, handed to app-level surfaces when nothing is
    /// fronted.
    ///
    /// This is **not** the "null manager" the optional `ContentView.serveManager`
    /// exists to avoid. That one would have been a second source of truth about
    /// *a window's* serve. This one answers a different question — "what is the
    /// fronted serve doing?" — and when nothing is fronted, `.idle` is the
    /// truthful answer rather than a stand-in for one. It never spawns, and no
    /// window can reach it.
    private let idle = ServeManager()

    /// The fronted manager for surfaces that must always have one: the menu bar
    /// and Settings, which exist with no window open.
    var frontedOrIdle: ServeManager { fronted ?? idle }

    /// Injected once and applied to every manager the fleet creates — the
    /// handshake writer's policy input. Set on the fleet rather than on each
    /// manager so a project whose serve starts later cannot miss it.
    ///
    /// Path-keyed, and kept for the per-manager consumers that only hold a
    /// path. `syncHandshake` no longer uses it — see `agentAccessByID`.
    var agentAccessResolver: ((String) -> Bool)? {
        didSet { managers.values.forEach { $0.agentAccessResolver = agentAccessResolver } }
    }

    /// The answer a copy keeps until its first open, for every manager (see
    /// `ServeManager.takeKeptUpgradeAnswer`).
    var takeKeptUpgradeAnswer: ((String) -> Bool)? {
        didSet { managers.values.forEach { $0.takeKeptUpgradeAnswer = takeKeptUpgradeAnswer } }
    }

    /// The same permission, keyed the way every other consumer keys it.
    ///
    /// The Settings register reads `Project.agentAccess` by `UUID`; so does
    /// this. One lookup, one answer, and the register's claim that its groups
    /// cannot disagree with the handshake becomes structural rather than
    /// coincidental.
    var agentAccessByID: ((UUID) -> Bool)?

    /// The sidebar row's own name for a study, so the handshake says what the researcher sees.
    /// Folder basenames collide (two clients' `interviews`); the sidebar already tells them apart
    /// (`interviews`, `interviews 2`), and the agent was offered the same name twice with only
    /// opaque keys to tell them apart (N195, owner call 7 Nov 2026). Nil falls back to the folder.
    var nameByID: ((UUID) -> String?)?

    func isRunning(_ project: UUID) -> Bool {
        managers[project]?.runningPort != nil
    }

    /// Every project with a live sidecar.
    var runningProjects: Set<UUID> {
        Set(managers.filter { $0.value.runningPort != nil }.keys)
    }

    /// When each running project last had no window. `ServeReaping` turns this
    /// plus the roster into a verdict; nothing here is a refcount.
    private var unshownSince: [UUID: ContinuousClock.Instant] = [:]
    /// Reap `id`'s server, reading its AutoCode runs one last time first when it can still answer,
    /// so a run that ended while no window was visible leaves its line on the row (Phase 5a
    /// review). The read is bounded by the request's 5 s timeout; a study that regained a window
    /// meanwhile is not reaped. A server with no token (never booted, or a test's) goes at once.
    ///
    /// `askingIfBusy` is for a memory warning's reap of a server that read idle: the busy flag is
    /// from the last 20 s poll, and a warning skips the 90 s grace that made that staleness
    /// harmless, so an AutoCode pass started a moment ago would be cut off. The server is asked
    /// once more; if it is busy now it is kept, and swept again without pressure so its grace
    /// timer runs (review, 23 Dec 2026).
    private func reap(_ id: UUID, askingIfBusy: Bool = false) {
        guard let manager = managers[id], manager.runningPort != nil, manager.authToken != nil else {
            discard(id, forgettingAgentActivity: false)
            return
        }
        Task { @MainActor [weak self] in
            if askingIfBusy {
                await manager.pollBackgroundWork()
                if manager.instance.backgroundBusy {
                    guard let self, self.managers[id] === manager else { return }
                    log.notice("kept a window-less study's server through a memory warning: work in flight")
                    self.sweep(shownProjects: self.currentlyShown())
                    return
                }
            }
            await manager.pollAutoCode(force: true)
            guard let self, self.managers[id] === manager, !self.lastShown.contains(id) else { return }
            self.discard(id, forgettingAgentActivity: false)
        }
    }

    /// The projects a window showed at the last sweep, so the next can tell which were just opened.
    private var lastShown: Set<UUID> = []

    /// A study a window has just started showing has been opened: its ended AutoCode lines are
    /// seen, and clear (landing plan Phase 5). Every roster change sweeps, so this sees every open
    /// — a window that opens on a study, and a window switched to one. A study already on screen
    /// when its run fails keeps the line until it is next opened or its codebook started again.
    private func acknowledgeNewlyShown(_ shown: Set<UUID>) {
        for id in shown.subtracting(lastShown) { screenReading.acknowledgeAutoCode(for: id) }
        lastShown = shown
    }

    /// When each held-for-being-busy study was first held (`sweep`); its ceiling runs from the
    /// later of this and its server's last progress.
    private var busySince: [UUID: ContinuousClock.Instant] = [:]
    private var reapTask: Task<Void, Never>?

    /// Re-judge every running sidecar against the windows that exist now.
    ///
    /// Call on any roster change. It is a **sweep, not a reaction to one
    /// window**: the verdict is a function of `shownProjects`, so a missed
    /// `.onDisappear` delays an answer by one sweep instead of stranding a
    /// sidecar forever — which a paired acquire/release cannot promise, and a
    /// tab merged into another window may not fire at all.
    func sweep(shownProjects: Set<UUID>, memoryPressure: ServeReaping.MemoryPressure? = nil,
               grace: Duration = ServeReaping.defaultGrace,
               busyCeiling: Duration = ServeReaping.busyCeiling,
               busyRecheck: Duration = ServeReaping.busyRecheck) {
        // Scope is a function of this roster, so every sweep re-derives it.
        // Without this the only path to a re-derivation was some manager's
        // 20-second health poll, which made "closing a window is immediately
        // safe" mean "within twenty seconds, if that poll succeeds" — the
        // claim the whole change exists to make true. `deferred` so it runs
        // after the reaping decisions below, on every exit.
        defer { syncHandshake() }
        acknowledgeNewlyShown(shownProjects)
        let now = ContinuousClock.now
        for id in runningProjects where !shownProjects.contains(id) {
            if unshownSince[id] == nil { unshownSince[id] = now }
        }
        for id in shownProjects { unshownSince[id] = nil }

        let running = Dictionary(uniqueKeysWithValues: runningProjects.map { id in
            (id, unshownSince[id].map { now - $0 })
        })
        // A study whose server reported paid or unrecoverable work on its last poll is held rather
        // than reaped, while its progress counter moves, and for at most `busyCeiling` once it
        // stops (`ServeReaping.stalledFor`; landing plan D16, refined).
        var busyFor: [UUID: Duration] = [:]
        for id in runningProjects where managers[id]?.instance.backgroundBusy == true {
            busyFor[id] = busySince[id].map {
                ServeReaping.stalledFor(heldSince: $0,
                                        progressMovedAt: managers[id]?.instance.backgroundProgressMovedAt,
                                        now: now)
            } ?? .zero
        }
        let verdicts = ServeReaping.sweep(running: running,
                                          shownProjects: shownProjects,
                                          grace: grace,
                                          memoryPressure: memoryPressure,
                                          busyFor: busyFor,
                                          busyCeiling: busyCeiling)
        for (id, verdict) in verdicts {
            switch verdict {
            case .reapNow:
                busySince[id] = nil
                reap(id, askingIfBusy: memoryPressure == .warning && busyFor[id] == nil)
            case .keepWhileBusy:
                if busySince[id] == nil {
                    busySince[id] = now
                    log.notice("holding a window-less study's server: it has work in flight")
                }
            case .keep:
                // A window is showing it: the hold is over, so a later close starts the
                // ceiling afresh (a continuous window-less hold is what it bounds).
                busySince[id] = nil
            case .reapAfterGrace:
                if busyFor[id] == nil { busySince[id] = nil }
            }
        }
        for id in busySince.keys where busyFor[id] == nil { busySince[id] = nil }
        // Something is waiting out its grace period, or is held for being busy — come back and
        // finish the job. Without this the reap would only ever happen on the *next*
        // roster change, so closing the last window and walking away would
        // leave the sidecar up indefinitely: the timer is the decision.
        reapTask?.cancel()
        reapTask = nil
        var comeBack: Duration?
        if verdicts.values.contains(.reapAfterGrace) { comeBack = ServeReaping.defaultGrace }
        if verdicts.values.contains(.keepWhileBusy) {
            comeBack = min(comeBack ?? busyRecheck, busyRecheck)
        }
        if let comeBack {
            reapTask = Task { [weak self] in
                try? await Task.sleep(for: comeBack)
                guard !Task.isCancelled, let self else { return }
                // Re-read the roster rather than replaying the snapshot: a study
                // that regained a window during the grace period must not be
                // reaped out from under it.
                self.sweep(shownProjects: self.currentlyShown(), grace: grace,
                           busyCeiling: busyCeiling, busyRecheck: busyRecheck)
            }
        }
    }

    /// A preference or the consent state changed, so every running sidecar's
    /// baked environment is stale. Fan out per `ServeEnvStaleness`.
    ///
    /// Restarting all N would be N cold report remounts in windows nobody is
    /// looking at; restarting only the fronted one would leave the rest serving
    /// under a consent the researcher just changed. So: lazy, except the
    /// exposed instances, which an agent can read while unattended, and any
    /// serve still reading shared screens after Read shared screens went off.
    /// A serve still booting restarts if its spawn env differs from the env it
    /// would get now (R35): nothing re-checks when it reaches `.running`, so a
    /// key or provider change made while a study opened was lost. (Anonymise is
    /// not one of these since 18 Dec 2026: it is pushed, never restarted for,
    /// and left out of the fingerprint; see `pushAnonymise`.) A
    /// screens restart spawns with an explicit `BRISTLENOSE_SCREEN_TEXT=0`,
    /// which is what tells the server to delete what it read.
    func applyEnvChange(defaults: UserDefaults = .standard) {
        // The waiting standby baked the old environment in too.
        standby.environmentChanged()
        // Read once, from the same source `overlayPreferences` builds the env
        // from, so "the new env would not read screens" is the env's own rule.
        var nextEnv: [String: String] = [:]
        BristlenoseShared.overlayPreferences(into: &nextEnv, defaults: defaults)
        let screensAllowed = ServeManager.readsScreens(nextEnv)
        for (id, manager) in managers {
            let starting = manager.state == .starting
            // Only a booting serve needs the comparison, and building the env
            // reads the keychain (quietly), so it is done for those alone.
            let spawnedOnCurrentEnv = starting
                && manager.spawnedEnvFingerprint != nil
                && manager.spawnedEnvFingerprint == manager.mode.map {
                    ServeEnvStaleness.fingerprint(BristlenoseShared.childEnvironment(for: $0))
                }
            switch ServeEnvStaleness.action(project: id,
                                            isRunning: manager.runningPort != nil,
                                            isFronted: id == frontedProject,
                                            isExposed: isExposed(id),
                                            readsWithdrawnScreens: manager.spawnedReadsScreens
                                                && !screensAllowed,
                                            isStarting: starting,
                                            spawnedOnCurrentEnv: spawnedOnCurrentEnv) {
            case .restartNow:          manager.restartIfRunning(orStarting: starting)
            case .restartOnNextFront:  staleProjects.insert(id)
            case .nothing:             break
            }
        }
    }

    /// Marked stale by `applyEnvChange`, restarted when a window fronts them.
    private(set) var staleProjects: Set<UUID> = []

    /// Call when a window adopts `project`. Restarts it if its environment went
    /// stale while nobody was looking.
    func front(_ project: UUID) {
        frontedProject = project
        if staleProjects.remove(project) != nil {
            managers[project]?.restartIfRunning()
            return
        }
        // The other way a running serve goes stale: the sidecar binary was
        // rebuilt under it. The same-path `start()` guard does the comparison
        // and restarts only when the file differs, so this is a no-op on the
        // common path. Pinned by `ServeFleetLifecycleTests`.
        if let manager = managers[project], manager.sidecarBinaryChangedOnDisk,
           let path = manager.currentProjectPath {
            manager.start(projectPath: path)
        }
    }

    /// Is this project reachable by an agent right now?
    ///
    /// EVERY member of the exposed set gets the eager restart, not one
    /// arbitrary member: an in-scope serve left on the old environment answers
    /// agents unattended until someone fronts its window. (Written for
    /// Anonymise, which since 18 Dec 2026 is pushed instead and no longer posts
    /// a preferences change; the arm still serves every other env change.)
    func isExposed(_ project: UUID) -> Bool {
        guard let path = managers[project]?.currentProjectPath else { return false }
        return handshakeProjectPaths.contains(path)
    }

    /// Where `syncHandshake` writes the handshake. Nil in the app (the data
    /// container and the group copy); a test points it at a temp directory so a
    /// sync never touches the real file of a running app.
    var handshakeDirectory: URL?

    /// How the readable gate reaches a serve. A test records the calls rather
    /// than PUTting to a port.
    var applyAgentScope: (ServeManager, Bool) -> Void = { $0.setAgentScope(readable: $1) }

    /// How the Anonymise preference reaches a serve, and where it is read. A
    /// test records the calls and supplies the value rather than PUTting to a
    /// port or reading the app's defaults. The last argument is told, on any
    /// queue, whether the serve took the value (a 200 whose echo matches).
    var applyAnonymise: (ServeManager, Bool, Int, @escaping @Sendable (AnonymiseAck?) -> Void) -> Void = {
        $0.setAnonymise($1, revision: $2, done: $3)
    }
    var anonymiseValue: () -> Bool = { AnonymisePreference.isOn() }
    /// Which projects have a window shown, for a sync with no override. A test
    /// supplies its own rather than the app's window roster.
    var shownProjectsForSync: () -> Set<UUID> = { WindowRoster.shared.shownProjects }
    /// The number of the value the app holds now. It rises only when the value
    /// changes, so a sync re-sends the same number and a serve takes it again; two
    /// PUTs that arrive out of order can't let a late Off undo a newer On (a serve
    /// refuses an older number). It starts at the launch time in milliseconds, so a
    /// serve that somehow outlived an earlier launch can't hold a higher one.
    private(set) var anonymiseRevision = Int(Date().timeIntervalSince1970 * 1000)
    private var anonymiseRevisionValue: Bool?

    /// The app-level observer's whole body: the switch moved. The sync pushes the
    /// new value to every running serve, for its exports. Agents are not gated on
    /// it: the serve gives them codes whatever it says (`MCP_ALWAYS_ANONYMISED`,
    /// owner, 19 Dec 2026, for 0.50.0).
    func anonymiseChanged(_ on: Bool) {
        syncHandshake()
        NotificationCenter.default.post(
            name: .bristlenoseAnonymiseChanged, object: nil, userInfo: ["anonymise": on])
    }

    /// Push the Anonymise preference to every running serve. Called on every sync,
    /// as the agent-scope gate is sent: a sync follows each serve reaching
    /// `.running` (its first health read), so a serve that was down or booting when
    /// the researcher changed it, and a failed push, are put right within one poll.
    /// Never a restart: the serve resolves the pushed value at each export and
    /// agent call (docs/design-user-preferences.md slice 3).
    func pushAnonymise() {
        let on = anonymiseValue()
        if anonymiseRevisionValue != on {
            if anonymiseRevisionValue != nil { anonymiseRevision += 1 }
            anonymiseRevisionValue = on
        }
        let revision = anonymiseRevision
        for manager in managers.values where manager.runningPort != nil {
            // The manager logs a push that was not taken; the next sync re-sends it.
            applyAnonymise(manager, on, revision) { _ in }
        }
    }

    /// How the sidebar's name reaches a serve. A test records the calls rather
    /// than PATCHing a port. A stored change is announced so the window showing
    /// the project tells its report (docs/design-project-name.md §3).
    var applyProjectName: (UUID, ServeManager, String) -> Void = { id, manager, name in
        manager.pushProjectName(name) { stored in
            NotificationCenter.default.post(
                name: .bristlenoseProjectNameStored, object: nil,
                userInfo: ["id": id, "name": stored])
        }
    }

    /// Re-derive the handshake from the window roster and write it.
    ///
    /// One file, one writer, and no owner to designate. Called whenever any
    /// manager's contribution may have changed and on every roster sweep —
    /// derivation is cheap and cannot drift, which a designated slot could and
    /// did (five different answers across five consecutive tool calls, 20 Aug).
    func syncHandshake(shown shownOverride: Set<UUID>? = nil) {
        let shown = shownOverride ?? shownProjectsForSync()
        var candidates: [UUID: HandshakeExposure.Candidate] = [:]
        for (id, manager) in managers {
            guard let path = manager.currentProjectPath else { continue }
            candidates[id] = HandshakeExposure.Candidate(
                path: path,
                name: nameByID?(id) ?? URL(fileURLWithPath: path).lastPathComponent,
                state: manager.state,
                instanceID: manager.mcpInstanceID,
                token: manager.mcpToken,
                key: manager.projectKey)
        }
        // By **id**, not by path. The resolver takes a path and answers
        // `projects.first { samePath($0.path, path) }?.agentAccess` — first
        // match wins — while the Settings register reads `agentAccess` keyed
        // on `UUID`. Two lookups for one predicate, and they can disagree:
        // two sidebar entries whose paths standardise equal (A on, B off)
        // make this resolve B's serve through A's flag, so B is exposed while
        // the register omits it entirely, because access-off means absent.
        // That is the one state where the pane says "not shared" and an agent
        // can read. `findByPath` dedupes on exact `==` and `relocateProject`
        // has no duplicate guard, so it is narrow rather than closed.
        //
        // The mirror case is bookmark healing: it respells `project.path`
        // while the manager holds the spawn-time spelling, so `samePath`
        // fails, the gate closes, and the register still shows the row
        // exposed. Over-claim rather than under-claim, but the same defect.
        //
        // Keying on the id both sides already have makes them read one value.
        let byID = agentAccessByID
        let access: (UUID) -> Bool = { id in byID?(id) ?? false }

        // A study that became readable while marked stale (N191, sweep 2): its
        // environment went stale in a background window with its access off,
        // so it is still on the OLD key and provider (and, before 18 Dec 2026,
        // Anonymise, which is now pushed on every sync and never makes a serve
        // stale).
        // Turning its access on from another window, or re-ticking it in
        // Settings where no content window is fronted, never fronts it, so
        // `front()` would restart it only when someone clicked its window,
        // and until then agents read it with the old setting. Restart it now,
        // and neither name it in the handshake nor open its gate until the new
        // serve is up: `restartIfRunning` tears down asynchronously, so the
        // old serve still reads `.running` for a beat. The next sync, driven
        // by the restarted serve reaching `.running`, offers it as usual.
        let inScope = HandshakeExposure.readableProjects(
            candidates: candidates, shown: shown, agentAccess: access)
        // Every manager with a restart in flight, wherever the restart began
        // (this sync, `applyEnvChange`, `front()`), is held until it is done,
        // not only for the pass that started it: the teardown is a Task queued
        // behind the other syncs one change schedules, so a sync in that gap
        // sees the old serve, no longer stale, still `.running` with its old
        // port and token, and would offer it and open its gate. Read back from
        // `ServeManager.restartPending`, so it empties by itself.
        var restarting = Set(managers.filter { $0.value.restartPending }.keys)
        for id in staleProjects.intersection(inScope) {
            guard let manager = managers[id], manager.runningPort != nil else { continue }
            staleProjects.remove(id)
            manager.restartIfRunning()
            if manager.restartPending { restarting.insert(id) }
        }
        let offered = candidates.filter { !restarting.contains($0.key) }

        let entries = HandshakeExposure.entries(
            candidates: offered, shown: shown, agentAccess: access)
        var wrote = true
        if entries.isEmpty {
            MCPHandshake.remove(directory: handshakeDirectory)
        } else {
            wrote = MCPHandshake.write(entries: entries, directory: handshakeDirectory)
        }

        // The antenna follows what a proxy can read (N194, owner call 7 Nov 2026). A write that
        // failed leaves no file (it fails closed), so the extension and the plugin are told
        // Bristlenose isn't open: showing the study as shared then claimed something they could
        // not see. The gate below is unchanged, so hand-connected agents still read it, and the
        // next sync (the 20 s poll) retries the write.
        let paths = wrote ? Set(entries.map(\.path)) : []
        if paths != handshakeProjectPaths { handshakeProjectPaths = paths }

        // The gate. This is what makes closing a window safe NOW rather than
        // when the sidecar is reaped 90 s later — and safe against an agent
        // holding a cached port and bearer, not only against a proxy that
        // politely re-reads the file.
        let readable = inScope
        pushAnonymise()
        for (id, manager) in managers {
            applyAgentScope(manager, readable.contains(id) && !restarting.contains(id))
        }
        // Published so Settings ▸ MCP Agents can print the gate set itself
        // rather than computing a second opinion of it. "Open to agents: N"
        // is then the same set the gate closes on, by construction.
        if readable != readableProjects { readableProjects = readable }

        // The sidebar's name, to every running serve on every sync, as the gate
        // above is sent: one sync covers a rename, a serve that was down when
        // the researcher renamed, a failed push, and a restored `--clean`
        // output that put the old name back. An unchanged name costs the serve
        // nothing (docs/design-project-name.md §3).
        for (id, manager) in managers where manager.runningPort != nil {
            guard let name = nameByID?(id) else { continue }
            applyProjectName(id, manager, name)
        }

    }

    /// Mirror the facts that are about the app rather than a sidecar.
    ///
    /// They are `@Published` on the fleet and read by the sidebar, and they had
    /// **no writer at all** when the fleet first landed — so `mcpMounted` was
    /// permanently false, which hides *Turn On Agent Access* entirely, and the
    /// antenna could never go solid. A declared-and-read-but-never-written
    /// property reads exactly like a truthful "no", which is why it survived a
    /// green suite.
    func refreshAppLevelFacts() {
        // Per-build, so any instance answers for all of them.
        let mounted = managers.values.contains { $0.mcpMounted }
        if mounted != mcpMounted { mcpMounted = mounted }

        // Merged, not rebuilt. `refreshAppLevelFacts` is only ever called from
        // a manager's own change sink, and `discard` drops the manager without
        // recomputing — so a rebuilt-from-scratch map lost a reaped project's
        // timestamp the moment SOME OTHER manager's 20 s poll fired. Close a
        // window, wait out the 90 s grace, and the cell rendered "Never": a
        // positive claim that no agent ever asked, about a project asked about
        // twelve minutes ago, appearing only when a second serve happened to
        // be running. The scope note under the table promises the times last
        // for the session; the session is not over when a sidecar is reaped.
        var calls = lastAgentCallAt
        for (id, manager) in managers {
            if let at = manager.lastAgentCallAt { calls[id] = at }
        }
        if calls != lastAgentCallAt { lastAgentCallAt = calls }
    }
}
