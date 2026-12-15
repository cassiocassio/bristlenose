import Foundation

/// One sidecar's observable state.
///
/// Extracted from `ServeManager` on the way to Stage 3b, where the app runs one
/// of these **per project** rather than one in total. Today the fleet holds
/// exactly one and every existing call site reads it through `ServeManager`'s
/// forwarding properties, so this step is behaviour-identical by construction.
///
/// **What is deliberately NOT here**, per the 19 Aug plan review — both were
/// misclassified as per-serve on the first pass:
///
/// - **`mcpMounted`** is per-*build*: it answers "does this sidecar have the
///   `mcp` extra", which is identical across every instance. Per-instance it
///   would force the sidebar's agent-access gate and the Settings pane to pick
///   an instance and read `false` when none is running.
/// - **`handshakeProjectPath`** is one global file. `dropHandshake()` fires on
///   seven independent lifecycle edges, so per-instance, instance B's *start*
///   would delete the file instance A wrote while A still published "exposed" —
///   the antenna lying again, which is the defect `3ac773fa` closed. One global
///   fact must have one owner.
///
/// The observation contract is the thing this step exists to prove: nested
/// `ObservableObject`s do **not** propagate through `@EnvironmentObject`, so the
/// fleet re-publishes this object's `objectWillChange`. If that forwarding is
/// wrong the symptom is silent — a boot spinner that never clears — which is
/// why it is proven here rather than discovered at N.
@MainActor
final class ServeInstance: ObservableObject {

    /// Lifecycle of this sidecar's process.
    ///
    /// Reaching `.running` clears `startedByRetry` here, the one site every
    /// `.running` writer passes through (a fresh spawn's readiness line, an
    /// external server, a warm re-point), so none of them can forget it.
    @Published var state: ServeState = .idle {
        didSet {
            if case .running = state, startedByRetry { startedByRetry = false }
            switch state {
            case .failed(let message):
                // A generic sidecar-start failure does not tell us that the
                // protected study's foreign/uncertain attempt resolved. Keep
                // the most specific confirmed project fact until a new
                // startup refusal replaces it or admission succeeds.
                if let refusal = message.startupRefusal { confirmedStartupRefusal = refusal }
            case .running:
                confirmedStartupRefusal = nil
                if needsUpdating { needsUpdating = false }
            case .idle, .starting: break
            }
        }
    }

    /// A process teardown when switching studies does not resolve the study's
    /// refusal. Keep its confirmed cause until a new attempt is admitted or a
    /// fresh startup refusal confirms a replacement. This is display state,
    /// never admission authority.
    /// Mutated only by the published `state` observer above, so that single
    /// notification covers both values without publishing a second change.
    private(set) var confirmedStartupRefusal: StudyStartupRefusal?

    /// True while the current start attempt is one the researcher asked for
    /// with the boot pane's Retry. Set by `ServeManager.start(projectPath:isRetry:)`,
    /// cleared by every other start and on reaching `.running`. A `.failed`
    /// state with this set is a retry that failed, and the boot pane then offers
    /// Show details and Send Feedback… instead of another Retry
    /// (`BootView.failureButtons`).
    @Published var startedByRetry = false

    /// Captured stdout/stderr, for the diagnostics pane and failure summaries.
    @Published var outputLines: [String] = []

    /// Untrusted display facts; only the dedicated process exit confirms refusal.
    var pendingStartupRefusal: StudyStartupRefusal?

    /// The engine stopped before updating the study, because this beta or Debug build
    /// asks first: the window asks "Work on a copy of this project?" (plan step 6). Set
    /// only by the refusal's exit, cleared by the next start and when the window has
    /// taken the question.
    @Published var asksBeforeUpgrade = false

    /// The same refusal, kept after the question is answered with Cancel: the study has not
    /// been updated, and its sidebar row reads "Needs updating" until it opens (owner, 14 Dec
    /// 2026, `docs/mockups/beta-copy-needs-updating.html`). Unlike `asksBeforeUpgrade`, a new
    /// start does not clear it; reaching `.running` does. Display state, in memory only: after
    /// a relaunch the row is quiet until the study is selected again and asks again.
    @Published var needsUpdating = false

    /// Bristlenose version from `/api/health`, shown in the About panel.
    @Published var serverVersion: String?

    /// True while an MCP agent has called a tool on this serve within
    /// `ServeManager.agentActivityWindow`.
    @Published var agentActiveNow: Bool = false

    /// Monotonic MCP tool-call count from the authed `/api/agent-activity`.
    /// The sidebar antenna animates on the EDGE (any increase), never on the
    /// absolute value — so a serve restart, which resets the server's counter
    /// to 0, must read as "new serve" rather than as a burst of activity.
    /// `noteAgentCallCount` owns that rule.
    @Published var agentCallCount: Int = 0

    /// The build of the `.mcpb` proxy that last called this serve, as it
    /// reported itself. Per-serve because it is a property of the agent
    /// talking to THIS sidecar, and it must not survive a project switch.
    @Published var agentProxyVersion: String?

    /// Per-host proxy builds, for proxies that name their host (the native
    /// helper). See `AgentActivity.proxyVersions`. Same lifetime as
    /// `agentProxyVersion`: per serve, cleared when it is.
    @Published var agentProxyVersions: [String: String] = [:]

    /// When the count last INCREASED. The sidebar's envelope is computed from
    /// this — a retriggerable hold, so a burst of calls is one animation
    /// rather than one per call. Nil = no activity observed on this serve.
    @Published var lastAgentCallAt: Date?

    /// Fold a fresh reading into `agentCallCount`, returning true if this was
    /// real activity. A decrease means the sidecar restarted and the server's
    /// counter went back to 0: adopt the new baseline silently, because
    /// animating there would claim an agent asked something when nothing did.
    /// Whether this serve said, on its last reading, that it has paid or unrecoverable work in
    /// flight (`/api/background-work`). Deliberately not `@Published`: it is read by the fleet's
    /// reap decision, not drawn, and a publish per poll would reach the menu bar (see
    /// `noteAgentCallCount`). A failed reading leaves it as it was.
    private(set) var backgroundBusy = false

    func noteBackgroundBusy(_ busy: Bool) {
        if busy != backgroundBusy { backgroundBusy = busy }
    }

    /// The last `progress` count `/api/background-work` reported: quotes AutoCode batches have had
    /// answered since this serve started (`bristlenose/server/busy.py`). Nil before the first
    /// reading of a serve. Not `@Published`, for `backgroundBusy`'s reason.
    private(set) var backgroundProgress: Int?
    /// When that count last moved, or nil if it has not moved on this serve. The fleet holds a
    /// busy study's server while this keeps moving, and counts its no-progress ceiling from here
    /// (landing plan D16, refined: a stuck run cannot keep a server alive for ever).
    private(set) var backgroundProgressMovedAt: ContinuousClock.Instant?

    /// Fold a fresh `progress` reading in. The first reading of a serve is a baseline, not
    /// movement; any change after it is (a decrease is a new serve, whose counter began again).
    func noteBackgroundProgress(_ count: Int, at now: ContinuousClock.Instant = .now) {
        if let last = backgroundProgress, count != last { backgroundProgressMovedAt = now }
        if backgroundProgress != count { backgroundProgress = count }
    }

    /// A new serve has reported nothing yet.
    func resetBackgroundProgress() {
        backgroundProgress = nil
        backgroundProgressMovedAt = nil
    }

    func noteAgentCallCount(_ fresh: Int) -> Bool {
        // Write only on change. A `@Published` setter publishes on every
        // assignment, moved or not, and this runs every 1.5 s
        // (`ServeManager.agentPulseInterval`). The unconditional write reached
        // the menu bar through `ServeManager` and collapsed an open Window
        // menu to its short form within a pulse of opening (20 Sep 2026).
        let increased = fresh > agentCallCount
        if fresh != agentCallCount { agentCallCount = fresh }
        if increased { lastAgentCallAt = Date() }
        return increased
    }

    /// Bearer token for localhost API access control, parsed from stdout and
    /// injected into the WKWebView. Unscoped — it opens `/api/*`, so it is
    /// never what the handshake carries.
    @Published var authToken: String?

    /// The project this sidecar was spawned for. Holds the **spawn-time**
    /// spelling: bookmark healing can respell `Project.path` afterwards, which
    /// is why every comparison goes through `AgentActivity.samePath` rather
    /// than `==`.
    @Published var currentProjectPath: String?

    /// Size and mtime of the sidecar binary **as it was when this serve was
    /// spawned**. `ServeManager.sidecarBinaryChangedOnDisk` compares it with
    /// the file now: a sidecar rebuild under a long-lived serve (measured
    /// 12 Oct 2026 — a 23:25 serve on 0.36.0 outlived a 00:10 rebuild to
    /// 0.37.0 and served all morning, while every run re-resolved the new
    /// binary per spawn, so an old serve imported new runs' output) is
    /// otherwise invisible to the same-path start guard. Nil until a spawn,
    /// and for `.external`, which has no binary of ours.
    var spawnedSidecarStamp: SidecarBinaryStamp?

    /// Whether this sidecar was spawned reading participants' shared screens
    /// (`BRISTLENOSE_SCREEN_TEXT=1`, the Read shared screens preference).
    /// Spawn-time, like `spawnedSidecarStamp`, because the env is baked then: it
    /// is what lets `ServeFleet.applyEnvChange` restart every serve still
    /// reading screens when the preference is turned off, not only the fronted
    /// one. Not
    /// `@Published` — nothing renders it.
    var spawnedReadsScreens = false

    /// `ServeEnvStaleness.fingerprint` of the env this sidecar was spawned
    /// with, nil before a spawn. Lets a preference change landing while the
    /// serve boots restart it only when its env really is stale (R35), not when
    /// it was spawned a moment after the change with the new env already in it.
    var spawnedEnvFingerprint: String?

    /// `LLMValidator.keyFingerprint` of each provider key this sidecar was spawned
    /// with, by the provider's slug. A refusal the sidecar reports is about the key
    /// it holds, baked at spawn; if the key held now is another one, it says nothing
    /// about it (`ProviderProblemModel.recordRefusal`'s replaced-key guard). Empty
    /// before a spawn and for a keyless provider.
    var spawnedKeyFingerprints: [String: String] = [:]

    /// The MCP-scoped token this sidecar was spawned with — what the Connect
    /// Agent sheet hands out and what the handshake carries. Durable (Keychain,
    /// per project) normally; an *ephemeral process-lifetime scoped* token when
    /// the Keychain refuses. Never nil while a sidecar is spawned, and NEVER the
    /// unscoped `authToken`, which opens `/api/*`.
    ///
    /// Per-serve because it is per-*project*: two projects must not be able to
    /// read each other through one bearer.
    var mcpToken: String?

    /// This serve's `mcp.instance_id` from `/api/health`, minted fresh by the
    /// server each start, so the proxy can verify it is talking to *this* serve
    /// before the bearer leaves memory.
    ///
    /// Nil until the first health read lands — which is *after* `state` reaches
    /// `.running`, and the gap that made the antenna over-claim before
    /// `3ac773fa`.
    var mcpInstanceID: String?

    /// The sidecar process and the tasks draining it.
    var process: Process?
    var readTask: Task<Void, Never>?
    var timeoutTask: Task<Void, Never>?

    /// Epoch for this instance's start attempts. A late completion from a
    /// superseded attempt checks it before writing terminal state.
    ///
    /// **One counter per instance, and no second one** — `desktop/CLAUDE.md`'s
    /// standing rule against scattering ad-hoc cancellation checks. It becomes
    /// simpler at N, not harder: today one counter guards two distinct events (a
    /// cold start and a warm re-point), and the re-point is what Stage 3b
    /// deletes.
    var generation: Int = 0

    /// The kernel-assigned port while running (nil otherwise).
    var runningPort: Int? {
        guard case .running(let port) = state else { return nil }
        return port
    }
}
