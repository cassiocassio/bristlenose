// AppKit is here for exactly one symbol — `NSApplication.willTerminateNotification`,
// which this object observes so the sidecar's shutdown belongs to the object that
// owns the process rather than to whichever view happens to be on screen. Nothing
// else in this file touches UI; keep it that way.
import AppKit
import Combine
import Darwin
import Foundation
import OSLog

private let log = Logger(subsystem: "app.bristlenose", category: "serve")

/// State machine for the `bristlenose serve` subprocess.
/// What `ServeManager` records about the sidecar binary at spawn, and compares
/// against disk later. Size + mtime: a rebuild changes at least one; a
/// re-sign that changes neither is not a reason to restart.
struct SidecarBinaryStamp: Equatable, Sendable {
    let size: UInt64
    let modified: Date

    /// Read from disk. Nil when the file is unreadable or absent.
    static func read(at url: URL, fileManager: FileManager = .default) -> SidecarBinaryStamp? {
        guard let attrs = try? fileManager.attributesOfItem(atPath: url.path),
              let size = (attrs[.size] as? NSNumber)?.uint64Value,
              let modified = attrs[.modificationDate] as? Date else { return nil }
        return SidecarBinaryStamp(size: size, modified: modified)
    }
}

enum ServeState: Equatable {
    case idle
    case starting
    case running(port: Int)
    /// The subprocess could not start, or died. The payload is a
    /// `FailureMessage`, not a sentence: `ServeManager` is not a view and has
    /// no `I18n`, and this is the **boot screen** — the one surface a
    /// researcher reads when nothing else in the app works, so it must be in
    /// their language. `BootView` resolves it.
    case failed(error: FailureMessage)
}

/// Manages the `bristlenose serve` subprocess lifecycle.
///
/// Starts the Python serve process for a given project path, monitors stdout
/// for the "Report: http://..." readiness signal, parses the kernel-assigned
/// port from that URL, and exposes the serve URL as a published property for
/// the WKWebView to load.
///
/// Sidecar resolution happens once at `init()` via `SidecarMode.resolve`:
/// the resolved `mode` is stored and every downstream call site switches on
/// it. See `SidecarMode.swift` for the three modes + the Debug-only dev
/// env vars, and `desktop/CLAUDE.md` "Dev workflow" for the scheme table.
///
/// Port allocation: the host passes `--port 0` and the sidecar binds via
/// `bind(0)` (kernel-assigned). The actual port is read from the
/// "Report: http://127.0.0.1:NNNN/" stdout line. This means every host
/// launch gets a fresh port — orphan-sidecar cleanup is delegated to the
/// sidecar itself (parent-death watcher, see lifecycle.py), so the host
/// never has to enumerate processes (impossible under sandbox anyway).
@MainActor
final class ServeManager: ObservableObject {

    /// Key prefix for the boot screen's failure sentences. Spelled once so a
    /// rename is one edit and `tests/test_pipeline_failure_keys.py` has
    /// something to grep for.
    fileprivate static let B = "desktop.boot.failure."


    /// The one sidecar, today. Stage 3b turns this into a dictionary keyed on
    /// `Project.ID`; everything below forwards, so the ~50 existing call sites
    /// do not move when it does.
    ///
    /// Its `objectWillChange` is re-published by `init` — a nested
    /// `ObservableObject` does NOT propagate through `@EnvironmentObject` on
    /// its own, and the failure is silent (a boot spinner that never clears).
    @Published private(set) var instance = ServeInstance()
    private var instanceObservation: AnyCancellable?

    var state: ServeState {
        get { instance.state }
        set {
            instance.state = newValue
            if case .failed = newValue { startupRecheckSucceeded = nil }
            if case .running = newValue, let admitted = startupRecheckSucceeded {
                startupRecheckSucceeded = nil
                admitted()
            }
        }
    }
    /// Only an explicit refusal Retry installs this; ordinary opens keep their
    /// existing shared-server/no-restart behavior.
    private var startupRecheckSucceeded: (() -> Void)?
    private var startupProbe: StudyStartupProbe?

    /// Test-visible completion fact for the bounded Retry check. Waiting on the
    /// admission callback is insufficient when a superseded probe must finish
    /// without admitting anything.
    var startupProbeIsRunning: Bool { startupProbe != nil }

    func recheckStudyStartup(projectPath: String, onAdmitted: @escaping () -> Void) {
        if case .starting = state { return }
        if case .running = state, let currentProjectPath,
           AgentActivity.samePath(currentProjectPath, projectPath) {
            guard startupProbe == nil, let mode, let executable = mode.executableURL else { return }
            let probe = StudyStartupProbe()
            startupProbe = probe
            let checkedGeneration = generation
            let arguments = Self.arguments(for: mode, projectPath: projectPath) + ["--check-startup-only"]
            probe.start(executable: executable, arguments: arguments,
                        environment: BristlenoseShared.childEnvironment(for: mode)) { [weak self] result in
                guard let self, self.startupProbe === probe else { return }
                self.startupProbe = nil
                guard self.generation == checkedGeneration,
                      self.currentProjectPath == currentProjectPath,
                      case .running = self.state else { return }
                if case .admitted = result { onAdmitted() }
                // Any failure preserves the existing refusal and live document.
            }
        } else {
            startupRecheckSucceeded = onAdmitted
            start(projectPath: projectPath, isRetry: true)
        }
    }

    var startupRefusal: StudyStartupRefusal? {
        instance.confirmedStartupRefusal
    }
    var outputLines: [String] {
        get { instance.outputLines }
        set { instance.outputLines = newValue }
    }

    /// Bristlenose version from `/api/health` — fetched after server starts.
    /// Shown in the About panel alongside the Xcode build number.
    var serverVersion: String? {
        get { instance.serverVersion }
        set { instance.serverVersion = newValue }
    }
    /// Whether this sidecar mounted the MCP endpoint (the optional `mcp`
    /// extra). Drives the Connect Agent sheet's unavailable state.
    @Published var mcpMounted: Bool = false
    /// True while an MCP agent has called a tool on the fronted sidecar
    /// within `Self.agentActivityWindow`. Stateless HTTP has no connection
    /// to observe, so "connected" is defined as recent tool activity —
    /// drives the sidebar's antenna badge.
    var agentActiveNow: Bool {
        get { instance.agentActiveNow }
        set { instance.agentActiveNow = newValue }
    }

    /// The `.mcpb` proxy build that last called the fronted serve. Nil until
    /// an agent actually asks something — "not heard from" is not "stale".
    var agentProxyVersion: String? {
        get { instance.agentProxyVersion }
        set { instance.agentProxyVersion = newValue }
    }

    /// Per-host proxy builds (native helper). See `AgentActivity.proxyVersions`.
    var agentProxyVersions: [String: String] {
        get { instance.agentProxyVersions }
        set { instance.agentProxyVersions = newValue }
    }

    /// Tool-call freshness (seconds) that still counts as "connected".
    /// Wider than the poll so a conversation with thinking gaps between
    /// tool calls doesn't flicker the badge.
    static let agentActivityWindow = 120
    private var agentPollTask: Task<Void, Never>?

    /// When an agent last asked this serve something — the sidebar antenna's
    /// animation trigger. See `ServeInstance.lastAgentCallAt`.
    var lastAgentCallAt: Date? { instance.lastAgentCallAt }

    /// Fast poll for the antenna animation, distinct from the 20-second
    /// `agentPollTask` that drives the coarse `agentActiveNow` bool.
    ///
    /// Two polls rather than one fast one, deliberately. This one reads the
    /// AUTHED `/api/agent-activity` and only runs while the app is frontmost
    /// — nobody is watching an animation in a background window, and a
    /// permanent 1.5s request would be a wasteful idle cost on battery for a
    /// signal with no viewer. The 20-second poll keeps running regardless,
    /// because `mounted` / `instance_id` / the handshake self-heal ride on it
    /// and those matter whether or not anyone is looking.
    private var agentPulseTask: Task<Void, Never>?

    /// Cadence of the fast poll. The blur this imposes is real and accepted:
    /// several tool calls inside one interval collapse to a single edge, so
    /// the animation says "an agent asked something", never "it asked six
    /// times". Measured traffic makes that the right unit anyway — a single
    /// question fired six calls inside one second.
    static let agentPulseInterval = Duration.milliseconds(1500)

    /// Poll for the Screens lens's background reading, while Read shared screens is on.
    /// Same one-owner loop shape as `agentPulseTask`, and the same "nobody is
    /// looking, so don't ask" guard.
    private var screensPollTask: Task<Void, Never>?

    /// Cadence of the screens poll. A recording takes minutes to read, so a
    /// count that moves every few seconds at most needs no faster poll.
    static let screensPollInterval = Duration.seconds(3)

    /// Where screen-reading progress goes — set by `ServeFleet` to a write into
    /// `ScreenReadingStore` for this manager's project. **Never through
    /// `instance`**: a per-tick publish via `ServeInstance` → `ServeManager` →
    /// `ServeFleet` reaches every window and collapsed an open Window menu
    /// once (20 Sep 2026). `nil` clears the row.
    var onScreensProgress: ((ScreenReadingProgress?) -> Void)?

    /// Where a running AutoCode pass's progress goes — the same route as `onScreensProgress`
    /// and for the same reason (never through `instance`). `nil` clears the row.
    var onAutoCodeProgress: ((AutoCodeProgress?) -> Void)?

    /// Where the ended first applies of an answer go, by the same route. Called only with an
    /// answer: no running serve says nothing, so a reaped study keeps its line (landing plan
    /// Phase 5). A 404 is `.unavailable`, which drops what was listed and keeps what was seen.
    var onAutoCodeEnded: ((AutoCodeEndedAnswer) -> Void)?

    /// The AutoCode Stop's request found no server or no answer, so the run goes on.
    var onAutoCodeStopFailed: (() -> Void)?

    /// Each AutoCode read takes the next number; a reply is used only if no later read has
    /// started since, so a slow reply can never overwrite a newer one (Phase 5a review).
    private var autoCodePollSequence = 0

    /// Where "does this project have a Screens lens?" goes — set by
    /// `ServeFleet` to a write into `ScreenReadingStore.available`, by the same
    /// route and for the same reason as `onScreensProgress`. Called only with
    /// an answer: the preference off, or what the serve said. A serve that is
    /// not running (a restart, a boot) says nothing, so a window on the Screens
    /// lens is not moved off it by a settings restart.
    var onScreensAvailability: ((Bool) -> Void)?

    /// Bearer token for localhost API access control.
    /// Parsed from stdout line: `[bristlenose] auth-token: <token>`
    /// Injected into WKWebView via WKUserScript.
    var authToken: String? {
        get { instance.authToken }
        set { instance.authToken = newValue }
    }

    /// See `ServeInstance.mcpToken`. Forwarded so `MCPAgentsSettingsView` and
    /// the handshake writer keep one spelling while the state moves.
    private(set) var mcpToken: String? {
        get { instance.mcpToken }
        set { instance.mcpToken = newValue }
    }

    /// See `ServeInstance.mcpInstanceID`.
    private(set) var mcpInstanceID: String? {
        get { instance.mcpInstanceID }
        set { instance.mcpInstanceID = newValue }
    }

    /// May this instance write or delete the handshake file?
    ///
    /// There is **one** handshake naming **one** project, so exactly one manager
    /// Set by the fleet when this manager's contribution to the handshake
    /// may have changed.
    var onHandshakeDirty: (() -> Void)?

    /// The project path the MCP handshake currently names, or nil when no
    /// handshake exists. **Written by `syncHandshake()` and nowhere else** —
    /// it is that function's own answer, published rather than re-derived.
    ///
    /// The sidebar antenna's solid tier reads this. It used to read
    /// "serve is up + this is the fronted project", which is `syncHandshake`'s
    /// predicate minus `mcpInstanceID` and `mcpToken` — and `mcpInstanceID` is
    /// nilled on every start, park and warm re-point, refilled only by an
    /// `/api/health` read that lands *after* `state` reaches `.running`. So the
    /// badge went solid with no handshake on every start and every switch, and
    /// stayed that way if the health read kept failing. §5a-bis always
    /// specified "shared && handshake live"; this is that value.
    ///
    /// Publishing it also makes the badge correct when there is more than one
    /// serve, which is why the independent-windows stage needs nothing here.
    /// This serve's stable project key, from `/api/health`'s
    /// `mcp.project_key`. **Carried, never computed:** Python owns the digest,
    /// and two implementations of it would diverge and break every citation
    /// that crosses the language boundary.
    @Published private(set) var projectKey: String?

    /// A `restartIfRunning` has been accepted and has not finished: the serve
    /// is being torn down and respawned, though its state may still read
    /// `.running` for a moment. Cleared when the respawn has been issued (the
    /// state is then `.starting`) or the restart was superseded.
    private(set) var restartPending = false

    /// How long a restart's teardown waits for the old serve to exit before
    /// SIGKILL. Nothing in the app changes it.
    private(set) var restartTeardownTimeout: Duration = .seconds(2)

    /// Test seam: a test that must look at a restart's teardown while it waits
    /// sets this long, so the look never races the kill.
    func setRestartTeardownTimeoutForTest(_ timeout: Duration) { restartTeardownTimeout = timeout }

    /// Test seam: a real serve learns its key from `/api/health`.
    func setProjectKeyForTest(_ key: String?) { projectKey = key }

    /// Where `setAgentScope` sends its PUT: a running serve that is not being
    /// torn down, else nil.
    ///
    /// `shutdown` detaches `process` before it interrupts the sidecar, so a
    /// spawned serve still reading `.running` with no process is going away. A
    /// PUT there fails with "Could not connect to the server" and logged a false
    /// ERROR on every restart (100days §2). An external server was never ours
    /// to spawn: it has no process and is never going away.
    var agentScopeURL: URL? {
        guard case .running(let port) = state else { return nil }
        if case .external? = mode {} else if process == nil { return nil }
        return URL(string: "http://127.0.0.1:\(port)/api/agent-scope")
    }

    /// Put this serve in or out of agent scope. Scope is a permission and
    /// serve lifetime is a cache: a project whose window just closed must stop
    /// answering NOW, not when its sidecar is reaped 90 s later, and not merely
    /// because a polite proxy stopped routing to it.
    func setAgentScope(readable: Bool) {
        guard let url = agentScopeURL else { return }
        guard let token = authToken else {
            // Loud, not silent: a `.running` serve with no token means the
            // revocation cannot be sent at all, and the fleet has already
            // told the sidebar it happened.
            log.error("agent-scope \(readable ? "open" : "CLOSE", privacy: .public) skipped — no auth token")
            return
        }
        var request = URLRequest(url: url)
        request.httpMethod = "PUT"
        request.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.httpBody = try? JSONSerialization.data(withJSONObject: ["readable": readable])

        // Read the echo back. `CredentialStore.set()` returning cleanly is not
        // evidence anything was stored — the same rule one layer over. A PUT
        // that 401s or is refused leaves the serve on its previous value, and
        // for `readable: false` that previous value is "open": the exact
        // property this call exists to establish, failing silently.
        //
        // It self-heals — every sync re-pushes to every manager, and the 20s
        // poll drives a sync — but a systematically-failing serve must be
        // greppable rather than invisible.
        URLSession.shared.dataTask(with: request) { data, response, error in
            let status = (response as? HTTPURLResponse)?.statusCode ?? -1
            let echoed = data
                .flatMap { try? JSONSerialization.jsonObject(with: $0) as? [String: Any] }
                .flatMap { $0["readable"] as? Bool }
            if let error {
                Self.scopeLog.error("agent-scope PUT failed: \(error.localizedDescription, privacy: .public)")
            } else if status != 200 || echoed != readable {
                Self.scopeLog.error(
                    "agent-scope PUT not honoured — status=\(status, privacy: .public) echoed=\(String(describing: echoed), privacy: .public) wanted=\(readable, privacy: .public)")
            }
        }.resume()
    }

    /// Where `setAnonymise` sends its PUT: on the terms of `agentScopeURL`, and
    /// never to an external server. That one is a developer's own CLI serve,
    /// not hosted, so the PUT would write the CLI's `preferences.json`; the two
    /// channels' stores do not sync (docs/design-user-preferences.md).
    var preferencesURL: URL? {
        if case .external? = mode { return nil }
        guard case .running(let port) = state, process != nil else { return nil }
        return URL(string: "http://127.0.0.1:\(port)/api/preferences")
    }

    /// The PUT `setAnonymise` sends, apart so a test can read it.
    nonisolated static func anonymiseRequest(
        url: URL, token: String, on: Bool, revision: Int
    ) -> URLRequest {
        var request = URLRequest(url: url)
        request.httpMethod = "PUT"
        request.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.httpBody = try? JSONSerialization.data(
            withJSONObject: ["anonymise": on, "revision": revision])
        return request
    }

    /// Did the serve take the value? A 200 whose echo resolves to what was sent,
    /// for the push sent, and names the serve that took it (its instance nonce).
    nonisolated static func anonymiseAck(
        status: Int, data: Data?, wanted: Bool, revision: Int
    ) -> AnonymiseAck? {
        guard status == 200,
              let echo = data.flatMap({ try? JSONSerialization.jsonObject(with: $0) as? [String: Any] }),
              echo["anonymise"] as? Bool == wanted,
              (echo["revision"] as? NSNumber)?.intValue == revision,
              let instance = echo["instance"] as? String, !instance.isEmpty else { return nil }
        return AnonymiseAck(instance: instance, revision: revision)
    }

    /// Tell this serve the Anonymise preference (`PUT /api/preferences`). A
    /// hosted serve records the pushed value, which wins over the start-time
    /// `BRISTLENOSE_MCP_ANONYMISE`, so a change reaches its exports and its
    /// agents without a restart. Modelled on `setAgentScope`: loud on a missing
    /// token and on an echo that disagrees, because a serve left on "names
    /// included" after the researcher chose otherwise is the failure this call
    /// exists to prevent. It self-heals: every fleet sync re-pushes.
    func setAnonymise(_ on: Bool, revision: Int, done: @escaping @Sendable (AnonymiseAck?) -> Void) {
        guard let url = preferencesURL else { return }
        guard let token = authToken else {
            log.error("anonymise push (\(on ? "on" : "OFF", privacy: .public)) skipped — no auth token")
            done(nil)
            return
        }
        let request = Self.anonymiseRequest(url: url, token: token, on: on, revision: revision)
        URLSession.shared.dataTask(with: request) { data, response, error in
            let status = (response as? HTTPURLResponse)?.statusCode ?? -1
            let ack = error == nil
                ? Self.anonymiseAck(status: status, data: data, wanted: on, revision: revision) : nil
            let honoured = ack != nil
            if let error {
                Self.scopeLog.error("preferences PUT failed: \(error.localizedDescription, privacy: .public)")
            } else if status == 409 {
                // A newer push reached this serve first: expected, and that one counts.
                Self.scopeLog.debug("preferences PUT \(revision, privacy: .public) overtaken by a newer push")
            } else if !honoured {
                Self.scopeLog.error(
                    "preferences PUT not honoured — status=\(status, privacy: .public) wanted anonymise=\(on, privacy: .public)")
            }
            done(ack)
        }.resume()
    }

    /// Where the rename goes, on the same terms as `agentScopeURL`: only while
    /// the serve is running and is not going away. Project 1, as every other
    /// call here: the serve holds one study.
    var projectNameURL: URL? {
        guard case .running(let port) = state else { return nil }
        if case .external? = mode {} else if process == nil { return nil }
        return URL(string: "http://127.0.0.1:\(port)/api/projects/1")
    }

    /// Send the sidebar's name for this serve's project
    /// (`PATCH /api/projects/1`, docs/design-project-name.md §3). Sent on
    /// every fleet sync, as the agent-scope PUT is: the serve does nothing for
    /// an unchanged name, and the next sync retries a failure, so a rename
    /// made while the serve was down, a failed push or a restored `--clean`
    /// output is put right within one poll. `onStored` runs on the main actor
    /// with the stored name when the serve changed something.
    ///
    /// Trimmed as the serve trims, so the two store the same name; an empty
    /// name is not sent (the serve would refuse it on every sync).
    func pushProjectName(_ name: String, onStored: @escaping @Sendable @MainActor (String) -> Void) {
        let trimmed = name.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty, let url = projectNameURL, let token = authToken else { return }
        var request = URLRequest(url: url)
        request.httpMethod = "PATCH"
        request.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.httpBody = try? JSONSerialization.data(withJSONObject: ["name": trimmed])
        URLSession.shared.dataTask(with: request) { data, response, error in
            let status = (response as? HTTPURLResponse)?.statusCode ?? -1
            let answer = data.flatMap { try? JSONSerialization.jsonObject(with: $0) as? [String: Any] }
            if let error {
                Self.scopeLog.error("project-name PATCH failed: \(error.localizedDescription, privacy: .public)")
                return
            }
            guard status == 200, let stored = answer?["name"] as? String else {
                Self.scopeLog.error("project-name PATCH not honoured — status=\(status, privacy: .public)")
                return
            }
            if answer?["changed"] as? Bool == true {
                Task { @MainActor in onStored(stored) }
            }
        }.resume()
    }

    /// Non-isolated so the `URLSession` completion (which runs off the main
    /// actor) can log without hopping.
    private static let scopeLog = Logger(subsystem: "app.bristlenose", category: "serve")

    /// Injected at app level: does the project at this path have Agent
    /// Access on? Kept as a closure so ServeManager doesn't grow a
    /// ProjectIndex dependency. Unset (nil) reads as access-off: no
    /// handshake is ever written on a build that forgot the wiring.
    var agentAccessResolver: ((String) -> Bool)?

    /// Observer for Agent Access flips (Turn On/Off Agent Access) — re-syncs
    /// the handshake so turning access off deletes the file immediately.
    private var agentAccessObserver: Any?

    /// Resolved sidecar mode for this process. Decided once at init from env
    /// + bundle layout. If resolution fails, `mode` is nil and `state` is
    /// `.failed` — every downstream call becomes a no-op.
    let mode: SidecarMode?

    /// On init, resolve the sidecar mode. Orphan cleanup is delegated to
    /// the sidecar — see `desktop/CLAUDE.md` "Zombie process cleanup".
    ///
    /// - Parameter resolvedMode: tests only. Left nil, the mode is resolved
    ///   from the environment and the app bundle — which makes any test that
    ///   calls `start()` depend on whether the build embedded a sidecar: with
    ///   one it spawns a real process, without one `start()` returns at the
    ///   `mode` guard. Pass `.success(.external(port:))` for a `start()` that
    ///   runs to completion and spawns nothing.
    ///
    /// - Parameter notificationCenter: where the app-wide observers (Agent
    ///   Access flips, Quit) are registered. The app takes `.default`; a
    ///   manager that must not answer the app's notifications — Review
    ///   Gallery's, whose handshake sync would otherwise reconcile the real
    ///   handshake file — passes its own (`PipelineRunner`'s shape).
    init(resolvedMode: Result<SidecarMode, SidecarResolveError>? = nil,
         notificationCenter: NotificationCenter = .default) {
        self.notificationCenter = notificationCenter
        // The env-var string literals for the dev escape hatch live only
        // inside `#if DEBUG`-guarded code so the Release Mach-O has no
        // reference to them. `desktop/scripts/check-release-binary.sh`
        // verifies this at archive time.
        #if DEBUG
        let externalPortRaw = ProcessInfo.processInfo.environment["BRISTLENOSE_DEV_EXTERNAL_PORT"]
        let sidecarPathRaw = ProcessInfo.processInfo.environment["BRISTLENOSE_DEV_SIDECAR_PATH"]
        #else
        let externalPortRaw: String? = nil
        let sidecarPathRaw: String? = nil
        #endif

        let resolved = resolvedMode ?? SidecarMode.resolve(
            externalPortRaw: externalPortRaw,
            sidecarPathRaw: sidecarPathRaw,
            bundleResourceURL: Bundle.main.resourceURL
        )
        switch resolved {
        case .success(let resolvedMode):
            self.mode = resolvedMode
            log.info("Mode: \(resolvedMode.logDescription, privacy: .public)")
            #if DEBUG
            if case .devSidecar(let path) = resolvedMode {
                log.warning(
                    "spawning dev sidecar from env var: \(path.path, privacy: .public)"
                )
            }
            #endif
        case .failure(let error):
            self.mode = nil
            log.error("sidecar mode resolution failed: \(error.description, privacy: .public)")
            self.state = .failed(error: error.failureMessage)
        }

        // Re-publish the instance's changes as our own. A nested
        // `ObservableObject` does NOT propagate through `@EnvironmentObject`:
        // without this every `serveManager.state` read still returns the right
        // value, but no view is ever told to re-read it. The failure is silent
        // — boot spinner never clears, antenna never updates, toolbar never
        // enables — which is why the forwarding is established here, at one
        // instance, rather than discovered at N.
        //
        // Placed after the `mode` switch, not at the top: Swift forbids using
        // `self` before every stored property is initialised, and the switch's
        // failure arm writes `self.state`, which is itself a forwarder.
        instanceObservation = instance.objectWillChange.sink { [weak self] _ in
            self?.objectWillChange.send()
        }

        // One long-lived poll, not per-start tasks: it re-reads `state` each
        // cycle, so serve lifecycle churn can't leak or race it (the same
        // reasoning as the single `generation` token — one owner, no epochs).
        agentPollTask = Task { [weak self] in
            while !Task.isCancelled {
                try? await Task.sleep(for: .seconds(20))
                await self?.pollAgentActivity()
            }
        }

        // Same one-owner shape as `agentPollTask`: re-reads `state` and the
        // frontmost flag each cycle rather than being started and stopped by
        // lifecycle events, so serve churn and app activation can't race it.
        agentPulseTask = Task { [weak self] in
            while !Task.isCancelled {
                try? await Task.sleep(for: Self.agentPulseInterval)
                await self?.pollAgentPulse()
            }
        }

        // The Screens lens's reading progress and availability, beside the
        // pulse and shaped like it. Asks nothing unless Read shared screens is
        // on (the only state in which a serve reads screens at all).
        screensPollTask = Task { [weak self] in
            while !Task.isCancelled {
                try? await Task.sleep(for: Self.screensPollInterval)
                await self?.pollScreens()
                // Its own call, never from inside `pollScreens`, which returns early when Read
                // shared screens is off: a codebook applies whatever that preference says.
                await self?.pollAutoCode()
            }
        }

        // NO per-instance prefs observer. One existed here while there was one
        // manager; with one per project it becomes "restart all N" — N cold
        // report remounts in windows nobody is looking at, which is precisely
        // the arm `ServeEnvStaleness` declines. The fan-out is the fleet's
        // (`ServeFleet.applyEnvChange`), which restarts the fronted and exposed
        // instances now, and any serve still reading shared screens after
        // Read shared screens went off, and marks the rest to restart when someone
        // looks at them.

        agentAccessObserver = notificationCenter.addObserver(
            forName: .bristlenoseAgentAccessChanged,
            object: nil,
            queue: .main
        ) { [weak self] _ in
            Task { @MainActor in
                self?.syncHandshake()
            }
        }

        // Stop the sidecar on quit. This lived on `ContentView` until 16 Aug
        // 2026, which was survivable while a window was always open — but the
        // serve now deliberately outlives its windows (closing the last one
        // keeps it up, so reopening is instant), and with no window there is no
        // ContentView to run the handler. Quitting from that state left the
        // teardown to the sidecar's own parent-death watcher: a backstop, not a
        // shutdown path. The object that owns the process owns its shutdown.
        terminationObserver = notificationCenter.addObserver(
            forName: NSApplication.willTerminateNotification,
            object: nil,
            queue: .main
        ) { [weak self] _ in
            MainActor.assumeIsolated { self?.stop() }
        }

        // Sweep a SIGKILL leftover (force quit, OOM, the Xcode stop button —
        // none of which run the delete-on-stop path). The fleet re-derives:
        // it was unconditional while there was one manager per app, and with one
        // per project it meant minting a second project's manager deleted the
        // FIRST project's live handshake. Only the designated owner may touch
        // the file — one global fact, one writer.
        dropHandshake()
    }

    /// The URL to load in WKWebView when serve is running.
    var serveURL: URL? {
        guard case .running(let port) = state else { return nil }
        return URL(string: "http://127.0.0.1:\(port)/report/")
    }

    /// The kernel-assigned port when serve is running (nil otherwise). Used by
    /// native localhost API clients (e.g. `MiroAPI`) alongside `authToken`.
    var runningPort: Int? { instance.runningPort }

    /// Whether the current start attempt came from the boot pane's Retry. See
    /// `ServeInstance.startedByRetry`.
    var startedByRetry: Bool { instance.startedByRetry }

    #if DEBUG
    /// Review Gallery seam: a manager that has never started reads as one whose
    /// Retry failed, so `BootView` offers Send Feedback… (the sibling of
    /// `PipelineRunner._debugSetState`). Never started, so nothing resets it.
    func debugMarkStartedByRetry() {
        instance.startedByRetry = true
    }

    /// Review Gallery seam: lines for the boot pane's Show details, which reads
    /// `outputLines`. Redacted as `handleLine` redacts, so the buffer holds
    /// nothing a real stdout line could not.
    func debugAppendOutput(_ lines: [String]) {
        outputLines.append(contentsOf: lines.map { BristlenoseShared.redactKeys(in: $0) })
    }
    #endif

    private var process: Process? {
        get { instance.process }
        set {
            instance.process = newValue
            // The adopted standby is held exactly as long as its process is the serve's. Its reader
            // and termination handler hold it weakly, so without this owner the first claim frees it
            // and every line and exit of the adopted process goes nowhere.
            if newValue == nil || newValue !== adoptedStandby?.process { adoptedStandby = nil }
        }
    }
    /// The standby this serve took over, kept alive while it is the serve's process.
    private var adoptedStandby: StandbySidecar?
    private var readTask: Task<Void, Never>? {
        get { instance.readTask }
        set { instance.readTask = newValue }
    }
    private var timeoutTask: Task<Void, Never>? {
        get { instance.timeoutTask }
        set { instance.timeoutTask = newValue }
    }
    /// Incremented on each start() AND on each warm re-point — late completions
    /// (a superseded readiness wait) check this before writing terminal state.
    private var generation: Int {
        get { instance.generation }
        set { instance.generation = newValue }
    }

    /// Last project path passed to start() — used by restartIfRunning() and the
    /// DEBUG menu's reveal/log/provenance actions (the served project is the one
    /// whose report is on screen). Read-only outside ServeManager.
    /// **Observable since 19 Aug 2026, and it has to be.** Peer windows sync
    /// their selection from this, and it was a plain stored property — the sync
    /// appeared to work only because `state` happens to be written in the same
    /// synchronous block. That is a coincidence, not a design, and the first
    /// reordering of those two lines would have broken every sibling window
    /// silently. Now stored on `ServeInstance`, whose change notification the
    /// fleet re-publishes; the observability survives the move.
    private(set) var currentProjectPath: String? {
        get { instance.currentProjectPath }
        set { instance.currentProjectPath = newValue }
    }

    /// How the binary's stamp is read. A seam for tests, which have no sidecar
    /// to rebuild; production reads the file.
    var sidecarStampReader: (URL) -> SidecarBinaryStamp? = { SidecarBinaryStamp.read(at: $0) }

    /// Was this serve spawned reading shared screens? See
    /// `ServeInstance.spawnedReadsScreens`.
    var spawnedReadsScreens: Bool { instance.spawnedReadsScreens }

    /// See `ServeInstance.spawnedEnvFingerprint`.
    var spawnedEnvFingerprint: String? { instance.spawnedEnvFingerprint }

    /// Does a spawn environment read shared screens? The one place that
    /// answers it, so `start()` records exactly what `overlayPreferences` wrote.
    nonisolated static func readsScreens(_ env: [String: String]) -> Bool {
        env["BRISTLENOSE_SCREEN_TEXT"] == "1"
    }

    /// Is the sidecar binary on disk no longer the one this serve was spawned
    /// from? False when nothing was spawned, for `.external`, or when the
    /// binary cannot be read (an absent file is not a newer one).
    var sidecarBinaryChangedOnDisk: Bool {
        guard let spawned = instance.spawnedSidecarStamp,
              let url = mode?.executableURL,
              let now = sidecarStampReader(url) else { return false }
        return now != spawned
    }

    /// The most-recently-fronted project's sidecar, kept warm so switching
    /// back is an instant hand-off (Phase A2 warm-sidecar pool, single-slot).
    /// At most one. See `ParkedSidecar.swift` for the design + why one slot.
    private var parked: ParkedSidecar?

    /// Observer for preference changes that require a serve restart.
    private var prefsObserver: Any?

    /// Observer for app termination — stops the sidecar. Held so it lives as
    /// long as this object does, which is the app's lifetime.
    private var terminationObserver: Any?

    /// Where `agentAccessObserver` and `terminationObserver` are registered.
    let notificationCenter: NotificationCenter

    deinit {
        // ServeManager is app-lifetime today, but the poll loop shouldn't
        // outlive its owner if that ever changes.
        agentPollTask?.cancel()
        agentPulseTask?.cancel()
        screensPollTask?.cancel()
        // A block observer's token outlives its object unless removed; a
        // short-lived manager (Review Gallery's) would leave one per build.
        if let agentAccessObserver { notificationCenter.removeObserver(agentAccessObserver) }
        if let terminationObserver { notificationCenter.removeObserver(terminationObserver) }
    }

    /// Start serving a project. Callers must call `stop()` or
    /// `shutdown(timeout:)` first if a sidecar is already running — `start()`
    /// only forwards to `stop()` defensively when a `process` reference
    /// lingers. Direct callers without a prior sidecar (cold launch,
    /// post-Locate resume, post-failure retry) skip the teardown entirely.
    /// `switchProject(to:)` is the orchestrator for the prior-running case.
    ///
    /// - Parameters:
    ///   - projectPath: Absolute path to the project directory.
    ///   - isRetry: true only from the boot pane's Retry. Recorded as
    ///     `ServeInstance.startedByRetry`, so a retry that fails offers Send
    ///     Feedback… rather than another Retry. Every other caller leaves it false,
    ///     which clears the bit.
    /// This serve's key for `PerfSignpost`: one per study, so two studies booting at once do not
    /// close each other's `serve-ready`.
    private var perfScope: String { String(UInt(bitPattern: ObjectIdentifier(self).hashValue)) }

    /// The variable the engine reads the researcher's answer from (`db.UPGRADE_CONSENT_ENV`).
    static let upgradeConsentVariable = "_BRISTLENOSE_UPGRADE_CONSENT"

    /// Whether the engine stopped to ask before updating this study (plan step 6).
    var asksBeforeUpgrade: Bool { instance.asksBeforeUpgrade }

    /// The study stopped to ask and has not opened since: its row reads "Needs updating".
    var needsUpdating: Bool { instance.needsUpdating }

    /// The window takes the question: true for the one caller that got it, so two windows
    /// on the study never both ask.
    func takeUpgradeQuestion() -> Bool {
        guard instance.asksBeforeUpgrade else { return false }
        instance.asksBeforeUpgrade = false
        return true
    }

    /// Answers waiting for their start, by project path. One-shot: the next start of
    /// exactly that path takes it, whoever makes it (the copy's row moving to its final
    /// folder starts the serve too, and must not start it without the answer).
    private var upgradeAnswers: Set<String> = []

    /// The researcher chose Work on a Copy (for the copy) or Update This Project (for the
    /// original): let the next start of `projectPath` update it.
    func answerNextStart(forProjectPath projectPath: String) {
        upgradeAnswers.insert(ProjectCopy.pathKey(projectPath))
    }

    /// Injected at app level: the answer a copy's sidebar entry keeps until its first open
    /// (`ProjectIndex.takeUpdatesOnFirstOpen`). Taking it clears it.
    var takeKeptUpgradeAnswer: ((String) -> Bool)?

    /// Whether this start carries the answer; taking it uses it up. The kept answer is
    /// always taken too, so it never outlives the copy's first start.
    func takeUpgradeAnswer(forProjectPath projectPath: String) -> Bool {
        let kept = takeKeptUpgradeAnswer?(projectPath) ?? false
        return upgradeAnswers.remove(ProjectCopy.pathKey(projectPath)) != nil || kept
    }

    /// The value the engine matches against the study it opens: the output folder, the
    /// tree `db._answered_for` compares (the database's grandparent).
    nonisolated static func upgradeConsentValue(forProjectPath projectPath: String) -> String {
        URL(fileURLWithPath: projectPath, isDirectory: true)
            .appendingPathComponent(ProjectCopy.outputFolder, isDirectory: true).path
    }

    func start(projectPath: String, isRetry: Bool = false) {
        // Expired alpha `.dmg` builds never start the sidecar (AlphaBuild is a
        // no-op on Debug / App Store / TestFlight). The expiry flow blocks the
        // window with modals, but guard here too so no start path — launch
        // restore, consent grant, retry — can serve behind them.
        guard !AlphaBuild.isExpired() else {
            log.notice("serve start refused — alpha build expired")
            return
        }
        // A folder still being copied is not a project yet: an engine on it would write
        // into a half-made copy (docs/mockups/beta-copy-flow-logic.html, COPY).
        guard !ProjectCopy.isBeingMade(projectPath) else {
            log.notice("serve start deferred — the project is still being copied")
            return
        }
        // **Already serving, or starting, exactly this project? Nothing to do.**
        //
        // This guard used to live in `switchProject(to:)`, whose comment said
        // plainly that re-pointing at the same project "is actively harmful".
        // Stage 3b deleted `switchProject` — a window observes a different
        // manager rather than switching one — and the guard did not come with
        // it, which put the harm back with nothing to catch it.
        //
        // Reachable the moment two windows show one study: each window's
        // selection path calls `start()` on the SAME manager, and the second
        // call hits the `stop()` below, SIGINTs a sidecar that is still booting,
        // and the first window's readiness watcher reports the corpse —
        // "Server exited before becoming ready (code 2)". Observed on screen
        // 20 Aug 2026.
        //
        // `.failed` and `.idle` deliberately fall through: Retry must work, and
        // so must a first start. `samePath` because bookmark healing can respell
        // `Project.path` while this holds the spawn-time spelling.
        if let current = currentProjectPath,
           AgentActivity.samePath(current, projectPath) {
            switch state {
            case .starting:
                return
            case .running:
                // Same project, healthy serve — unless the binary it was spawned
                // from has been replaced on disk, in which case this serve is
                // running yesterday's code and the runs it imports are not. A
                // same-path start is how a window re-fronts a project, so it is
                // the moment to catch up; fall through to the stop-and-respawn
                // below. Pinned by `ServeManagerFreshnessTests`.
                guard sidecarBinaryChangedOnDisk else { return }
                log.notice("sidecar binary changed on disk since this serve was spawned — restarting")
            case .idle, .failed:
                break
            }
        }

        // After the same-path return above, so a window re-fronting the study
        // while a retry boots does not clear it; before the `mode` guard below,
        // so a Retry with no sidecar to run (start returns at once, the state
        // stays failed) still counts as a retry that failed.
        instance.startedByRetry = isRetry

        if process != nil {
            stop()
        }

        guard let mode = self.mode else {
            // Resolution failed at init; state is already .failed.
            return
        }

        currentProjectPath = projectPath
        // Old project's agent activity must not light the new project's
        // badge for a poll tick (same class as the authToken reset below).
        agentActiveNow = false
        // Same argument, same tick: a fresh project must not claim an agent
        // build it has never been told about. Sticky is scoped to a serve —
        // without this the field is the only one on ServeInstance no
        // lifecycle transition clears, and its own doc-comment says it must
        // not survive a switch.
        agentProxyVersion = nil
        agentProxyVersions = [:]
        generation += 1
        state = .starting
        PerfSignpost.begin(.serveReady, scope: perfScope)
        outputLines = []
        instance.pendingStartupRefusal = nil
        instance.asksBeforeUpgrade = false
        // Clean slate for this sidecar's stdout captures. Critical for the cold
        // path of switchProject(to:), which *parks* the outgoing sidecar rather
        // than stop()-ing it — so `process` is nil here, the defensive stop()
        // above doesn't fire, and a non-nil authToken from the previous sidecar
        // would make handleLine's `if authToken == nil` guard SKIP the new
        // sidecar's `[bristlenose] auth-token:` line. The native MiroAPI then
        // sends the stale bearer to the fresh sidecar → 401 Unauthorized (the
        // WebView survives on cookie auth, masking it). The warm re-point path
        // sets authToken directly via adoptFronted and never reaches here.
        authToken = nil
        serverVersion = nil
        instance.noteBackgroundBusy(false)   // a new serve has said nothing yet
        instance.resetBackgroundProgress()
        // Nothing spawned yet; the spawn below records what it is given. An
        // external server was not spawned by us, so it stays false.
        instance.spawnedReadsScreens = false
        instance.spawnedEnvFingerprint = nil
        instance.spawnedKeyFingerprints = [:]
        // The old sidecar's handshake names an instance that is going away;
        // remove it now so the proxy reports honestly during the boot gap.
        // The new one is written when this serve reaches .running and its
        // instance_id has been read from /api/health (syncHandshake).
        mcpInstanceID = nil
        dropHandshake()

        // External mode: no subprocess. Just point at the existing server.
        // No handshake either — we didn't spawn it, so we don't know its
        // scoped token; a stale `mcpToken` from a previous bundled serve
        // must not be advertised against a server that would 401 it.
        if case .external(let port) = mode {
            mcpToken = nil
            log.info("connecting to external server on port \(port, privacy: .public)")
            state = .running(port: port)
            PerfSignpost.end(.serveReady, scope: perfScope, outcome: "external")
            return
        }

        let executableURL: URL
        switch mode {
        case .bundled(let path), .devSidecar(let path):
            executableURL = path
        case .external:
            return  // handled above
        }
        // What we are about to run, so `sidecarBinaryChangedOnDisk` has a
        // baseline to compare against.
        instance.spawnedSidecarStamp = sidecarStampReader(executableURL)

        let proc = Process()
        self.process = proc
        proc.executableURL = executableURL
        // --port 0 → sidecar binds via bind(0); we read the actual port
        // from the "Report:" stdout line in handleLine(_:).
        proc.arguments = Self.arguments(for: mode, projectPath: projectPath)

        // Complete subprocess environment — minimal var allowlist, prefs, TLS
        // certs, bundled FFmpeg/ffprobe, parent-death handshake, and the active
        // provider's API key. Single source of truth shared with PipelineRunner
        // so the two spawn sites can't drift. See BristlenoseShared.childEnvironment.
        var env = BristlenoseShared.childEnvironment(for: mode)

        // Stable per-project MCP bearer token, SCOPED: the server validates
        // /mcp against _BRISTLENOSE_MCP_TOKEN alone, so the one credential
        // that leaves the trust boundary (handshake file, agent configs)
        // opens the four read-only tools and nothing else — not /api/*
        // writes, not participant names. The server's own rotating auth
        // token keeps gating /api as before. Durable across restarts
        // because the value comes from the Keychain, so an agent config
        // made today doesn't 401 tomorrow. Keychain refusal (always on
        // ad-hoc builds, -34018) mints an EPHEMERAL scoped token instead —
        // never fall back to `authToken`: the handshake writer publishes
        // this value into a file another vendor's process reads, and the
        // unscoped token would open /api/* on every local QA build
        // (design §3.1, review Finding 3). Cost of the ephemeral path is
        // durability only.
        mcpToken = mcpTokenResolver(
            projectPath,
            StudyMarker.read(folder: URL(fileURLWithPath: projectPath))
        ) ?? MCPTokenStore.mintEphemeral()
        env["_BRISTLENOSE_MCP_TOKEN"] = mcpToken
        // The researcher's answer to "Work on a copy of this project?", for this one
        // start of this one study: named by its output folder, never in
        // `childEnvironment`, so no restart and no other study inherits it (leaks L1
        // and L2, docs/mockups/beta-copy-flow-logic.html).
        let answered = takeUpgradeAnswer(forProjectPath: projectPath)
        if answered {
            env[Self.upgradeConsentVariable] = Self.upgradeConsentValue(forProjectPath: projectPath)
        }
        proc.environment = env
        instance.spawnedReadsScreens = Self.readsScreens(env)
        instance.spawnedEnvFingerprint = ServeEnvStaleness.fingerprint(env)
        instance.spawnedKeyFingerprints = Self.keyFingerprints(in: env)

        // A standby sidecar already booted and waiting takes this study if it can: the same
        // process, the same pipe protocol and the same watchdog, minus the boot. Anything that
        // stops it (no standby, stale environment, a study it could not read) is the cold spawn
        // below, exactly as before. See docs/design-standby-sidecar.md.
        // A start carrying the answer is always a cold spawn: a standby was booted with the
        // generic environment and would not carry it.
        if !answered, let adopted = claimStandby(projectPath: projectPath, mcpToken: mcpToken ?? "") {
            self.process = adopted.process
            adoptedStandby = adopted
            readTask = adopted.readTask
            adopted.replayHeld()
            PerfSignpost.step("serve-claimed-standby")
            armStartWatchdog()
            return
        }

        let pipe = Pipe()
        proc.standardOutput = pipe
        proc.standardError = pipe

        // Identity token for routing this process's stdout/termination. Stays
        // valid when the process later moves to the parked slot — handleLine
        // and handleTermination compare it against the *current* fronted vs
        // parked process to decide the role dynamically. ObjectIdentifier is
        // Sendable (Process is not), so it's safe to carry into the reader.
        let procID = ObjectIdentifier(proc)

        // The read itself is on its own thread (`ProcessOutputLines.lines`); this
        // task only delivers, on the main actor, and holds no pool thread while
        // it waits for the next line.
        let lines = ProcessOutputLines.lines(from: pipe.fileHandleForReading)
        readTask = Task { [weak self] in
            for await line in lines { self?.handleLine(line, fromProcessID: procID) }
        }

        proc.terminationHandler = { [weak self] p in
            // Runs off-main. Carry only Sendable values across to MainActor
            // (status + the process identity) — never the non-Sendable Process.
            let status = p.terminationStatus
            let terminatedID = ObjectIdentifier(p)
            Task { @MainActor in
                self?.handleTermination(processID: terminatedID, status: status)
            }
        }

        do {
            try proc.run()
            PerfSignpost.step("serve-spawned")
        } catch {
            state = .failed(error: .keyed(
                Self.B + "launchFailed",
                vars: ["reason": error.localizedDescription]
            ))
            return
        }

        armStartWatchdog()
    }

    /// The durable per-study token, from the Keychain. A property only so a test of `start()` can
    /// run without writing a real keychain item.
    var mcpTokenResolver: (String, String?) -> String? = {
        MCPTokenStore.token(forProjectPath: $0, studyID: $1)
    }

    /// Set by the fleet: where a booted standby sidecar waits.
    weak var standbyPool: StandbyPool?

    /// Take the pool's standby for `projectPath` if it is ready and still current. The checks and
    /// the adoption are one synchronous step on the main actor, with no `await` between them.
    func claimStandby(projectPath: String, mcpToken: String) -> StandbySidecar? {
        guard let pool = standbyPool,
              let sidecar = pool.claimable(projectPath: projectPath,
                                           fingerprint: instance.spawnedEnvFingerprint ?? "",
                                           stamp: instance.spawnedSidecarStamp) else { return nil }
        let procID = ObjectIdentifier(sidecar.process)
        let claimed = sidecar.claim(
            projectPath: projectPath, mcpToken: mcpToken,
            sink: { [weak self] line in self?.handleLine(line, fromProcessID: procID) },
            onTerminated: { [weak self] status in
                self?.handleTermination(processID: procID, status: status)
            })
        if claimed {
            pool.didClaim(sidecar)
            return sidecar
        }
        pool.claimFailed(sidecar)
        return nil
    }

    /// Watch the start, not the wall clock (R31). Shared by the cold spawn and a claimed standby.
    private func armStartWatchdog() {
        // A first launch can spend well over 15 s in code-signature checks before
        // Python prints a line. An exit is `handleTermination`'s to report; a live process gets
        // `ServeStartPolicy.ceiling`, measured on a clock that stops while the
        // Mac sleeps. `generation` keeps a watchdog from an earlier start from
        // failing this one.
        timeoutTask?.cancel()
        let launched = SuspendingClock.now
        let startGeneration = generation
        timeoutTask = Task { [weak self] in
            while !Task.isCancelled {
                try? await Task.sleep(for: ServeStartPolicy.pollInterval)
                guard !Task.isCancelled, let self,
                      self.generation == startGeneration else { return }
                let verdict = ServeStartPolicy.verdict(for: .init(
                    elapsed: SuspendingClock.now - launched,
                    stillStarting: self.state == .starting,
                    processAlive: self.process?.isRunning ?? false
                ))
                switch verdict {
                case .keepWaiting, .processExited:
                    continue
                case .settled:
                    return
                case .timedOut:
                    log.warning("serve did not report its port within \(Int(ServeStartPolicy.ceiling.components.seconds), privacy: .public)s — giving up")
                    self.state = .failed(error: .keyed(Self.B + "startTimeout"))
                    self.process?.terminate()
                    return
                }
            }
        }
    }

    /// Build the argument list for the sidecar subprocess.
    ///
    /// - Bundled: `sidecar_entry.py` auto-injects "serve", so pass flags only.
    /// - Dev sidecar: user's venv-installed `bristlenose`, needs "serve"
    ///   prepended.
    ///
    /// `--port 0` triggers the sidecar's `bind(0)` path; the kernel-assigned
    /// port is read from the "Report:" stdout line by `handleLine(_:)`.
    private static func arguments(for mode: SidecarMode, projectPath: String) -> [String] {
        let flags = ["--no-open", "--port", "0", projectPath]
        switch mode {
        case .bundled:
            return flags
        case .devSidecar:
            return ["serve"] + flags
        case .external:
            return []
        }
    }

    /// Stop the serve process and reset state.
    func stop() {
        // A stop supersedes any lifecycle driver in flight, exactly as a
        // start() does: a restart awaiting teardown must not bring back a
        // serve that was stopped meanwhile (a window leaving the study, or
        // `ServeFleet.discard`, which then drops this manager and would leave
        // the respawned sidecar tracked by nothing).
        generation += 1
        timeoutTask?.cancel()
        timeoutTask = nil
        drainParked()  // tear down any warm sidecar (Cmd+Q, folder/empty selection)

        // The serve is going away — an agent must not find a live-looking
        // handshake naming a port about to be freed.
        mcpInstanceID = nil
        // …and the pane must not go on naming the build of an agent that has
        // nothing left to talk to. Without this, a stopped serve still reads
        // "agent using 0.25.3+abc".
        agentProxyVersion = nil
        agentProxyVersions = [:]
        dropHandshake()

        // External mode: no subprocess was spawned — just reset state.
        if case .external = mode, process == nil {
            readTask?.cancel()
            readTask = nil
            state = .idle
            serverVersion = nil
            authToken = nil
            return
        }

        if let proc = process, proc.isRunning {
            proc.interrupt()  // SIGINT — lets Uvicorn shut down gracefully
        }
        readTask?.cancel()
        readTask = nil
        process = nil
        state = .idle
        serverVersion = nil
        authToken = nil
    }

    /// Restart the serve process if one is running, using the same project path.
    /// Called when user preferences change (provider, model, API key, etc.).
    /// Uses the same escalating teardown as `switchProject(to:)` so a Whisper-wedged
    /// sidecar doesn't survive a prefs save (William's parsimony pass, Finding 32).
    /// - Parameter orStarting: also restart a serve that is still booting.
    ///   `ServeFleet.applyEnvChange` passes it for a booting serve whose spawn
    ///   env differs from the current one (`ServeEnvStaleness`, R35): nothing
    ///   re-checks the env when it reaches `.running`.
    func restartIfRunning(orStarting: Bool = false) {
        // A parked sidecar baked its provider/model/API-key/prefs env at spawn
        // time (BristlenoseShared.childEnvironment). A prefs OR consent change
        // (both post .bristlenosePrefsChanged) makes that env stale, so the
        // warm slot must be invalidated — otherwise switching back would
        // re-point to a sidecar serving with the old config (review F6/F7).
        drainParked()
        let live: Bool
        switch state {
        case .running:  live = true
        case .starting: live = orStarting
        case .idle, .failed: live = false
        }
        guard live, let path = currentProjectPath else { return }
        log.info("preferences changed — restarting serve")
        // Said synchronously, before the teardown Task runs: until then the old
        // serve still reads `.running`, and anything that decides by state (the
        // handshake, the readable gate) cannot tell it is about to go.
        restartPending = true
        // Ownership token, captured now rather than inside the Task: a start()
        // that lands before the Task runs, or while it awaits teardown, owns
        // the serve from then on. Without the re-checks this restart tore that
        // serve down and started the path captured above in its place. The one
        // `generation` token, per desktop/CLAUDE.md — not a second epoch.
        let myGeneration = generation
        Task { @MainActor in
            defer { restartPending = false }
            guard generation == myGeneration else { return }
            await shutdown(timeout: restartTeardownTimeout)
            guard generation == myGeneration else {
                log.info("restart superseded mid-teardown — leaving the serve to the new owner")
                return
            }
            start(projectPath: path)
        }
    }

    /// Synchronously kill the running sidecar with signal escalation.
    /// SIGINT first (Uvicorn graceful shutdown), wait up to `timeout` seconds,
    /// then SIGKILL if the process is still alive.
    ///
    /// Async because the wait is non-blocking. Safe to call when no process
    /// is running (no-op).
    ///
    /// This is the teardown half of `switchProject(to:)`. `stop()` is the
    /// fire-and-forget version used by Cmd+Q and selection-cleared paths —
    /// it sends SIGINT and returns immediately without waiting for exit.
    func shutdown(timeout: Duration) async {
        timeoutTask?.cancel()
        timeoutTask = nil
        drainParked()  // a full teardown reclaims the warm slot too

        // Ownership token captured at entry. If a newer start() (a superseding
        // switch, or restartIfRunning) bumps `generation` while we await teardown
        // below, our terminal state-writes must NOT clobber the new owner's
        // process/state/readTask. Same counter that start()/terminationHandler
        // use. Only the post-await main path needs this — the early-return arms
        // run synchronously from entry, before any owner change can interleave.
        let myGeneration = generation

        // Full teardown — the handshake must not outlive the serve it names.
        // Safe before the supersession guard below: a superseding start()
        // already removed + will rewrite its own on .running.
        mcpInstanceID = nil
        dropHandshake()

        if case .external = mode, process == nil {
            readTask?.cancel()
            readTask = nil
            state = .idle
            serverVersion = nil
            authToken = nil
            currentProjectPath = nil
            return
        }

        guard let proc = process, proc.isRunning else {
            readTask?.cancel()
            readTask = nil
            process = nil
            state = .idle
            serverVersion = nil
            authToken = nil
            currentProjectPath = nil
            return
        }

        // Detach before signalling. This exit is one we asked for, and while
        // `process` still names it `handleTermination` reads it as the fronted
        // serve dying and writes `.failed` — "stopped before it finished
        // starting" on a booting serve — until the restart's `start()` lands
        // (R35). Detached, the termination and any late stdout line route to
        // nobody; `proc` stays in hand for the escalation below.
        process = nil

        // Polite signal — Uvicorn handles SIGINT as graceful shutdown.
        proc.interrupt()

        // Wait up to `timeout`, polling every 50ms. Uvicorn typically exits
        // in <100ms; the timeout protects against a wedged event loop or a
        // C extension holding the GIL through the shutdown signal.
        let deadline = ContinuousClock.now.advanced(by: timeout)
        while proc.isRunning && ContinuousClock.now < deadline {
            try? await Task.sleep(for: .milliseconds(50))
        }

        if proc.isRunning {
            // SIGKILL — bypasses Python signal handling entirely; always wins.
            // Side effect: no `sidecar_exit` log line (handler never runs).
            log.warning("sidecar didn't exit within timeout; sending SIGKILL")
            kill(proc.processIdentifier, SIGKILL)
            // Best-effort grace for kernel to reap. The `generation` counter
            // protects state writes against a late terminationHandler callback
            // if the kernel hasn't yet reaped by the time we clear `process`
            // below — see `start()` for that guard.
            try? await Task.sleep(for: .milliseconds(100))
        }

        // A newer owner took over while we awaited teardown — leave its
        // process/state/readTask intact and bail. Our captured `proc` was
        // already SIGINT'd above, which is correct: it's the one being torn
        // down. Closes Finding 18 (a superseded switch's shutdown could
        // otherwise overwrite the winner's process=proc/state=.starting with
        // nil/.idle → orphaned sidecar, detail pane stuck on the boot spinner);
        // also bounds the restartIfRunning-vs-switch terminal-state clobber
        // (Finding 19). Reuses the existing `generation` token — no second epoch.
        guard generation == myGeneration else {
            log.info("shutdown superseded mid-teardown — leaving published state to the new owner")
            return
        }
        readTask?.cancel()
        readTask = nil
        process = nil
        state = .idle
        serverVersion = nil
        authToken = nil
        currentProjectPath = nil
    }

    /// Switch the loaded project. **Warm-pool fast path (Phase A2):** if the
    /// most-recently-fronted project is still parked + alive, this is a near
    /// hand-off — park the outgoing sidecar, re-point to the warm one, no
    /// teardown+restart. Otherwise it parks the outgoing sidecar and cold-starts
    /// a fresh one (the previous behaviour, minus the teardown of the project
    /// you might switch straight back to).
    ///
    /// Crucially the fast path does **no teardown on the hot path** — that is
    /// what dissolves the rapid-switch crash race (a switch-N teardown racing a
    /// switch-N+1 boot). The race survives ONLY for cold starts (a 3rd distinct
    /// project, or one whose warm slot was evicted), where the existing
    /// `generation`-guarded supersession (A1) still applies. So the reliability
    /// win is total for warm hits, partial for cold — see the review log F13.
    ///
    /// **Choreography:**
    /// 1. (caller) UI skeleton — sidebar selection updates immediately.
    /// 2. (here) `detachFronted()` parks the outgoing sidecar (no signal).
    /// 3. (caller) Resolve new bookmark + `ProjectBookmarkLease` — if it throws,
    ///    mark project `cantFind` and don't call this.
    /// 4. (here) Re-point to the warm slot, or `start()` a fresh sidecar.
    /// 5. (automatic) WKWebView re-mount — `ContentView` keys the WebView on
    ///    `project.id` + serve port, so a re-point (port change) forces a fresh
    ///    `makeNSView` with a fresh `WKWebsiteDataStore.nonPersistent()` AND
    ///    re-injects the warm sidecar's own bearer token. Keying on id alone
    ///    would NOT re-mount on a same-project switch-back at a new port, which
    ///    would reuse the previous project's token → silent 401s (review F1).
    ///
    /// **Cache leak defence:** the server adds `Cache-Control: no-store` to
    /// every `/api/projects/*` response (`bristlenose/server/app.py`).
    ///
    /// - Parameter path: filesystem path to the project root.
    /// - Returns: when the sidecar reaches `.running` or `.failed`. Does NOT
    ///   throw — callers inspect `state`; `.failed` flows to `BootView(.failed)`.
    ///
    /// **Security-scoped bookmark lifecycle.** `ProjectIndex.syncWatchers()`
    /// holds a `ProjectBookmarkLease` for every `.ready` project for the app's
    /// lifetime, so every (fronted or parked) sidecar inherits an already-open
    /// security scope. No explicit lease handoff is needed here.
    func switchProject(to path: String) async {
        // Already serving exactly this? Then there is nothing to switch, and
        // doing it anyway is actively harmful: a re-point mints a new port, and
        // every window's web view is keyed on the port (`ServeSession.viewID`),
        // so all of them remount and land back on the Project dashboard.
        //
        // Reachable the moment a second window exists — a new window restores
        // the same project and asks for it again — which is exactly how
        // multi-window first behaved: opening a window reset every other window
        // to the dashboard (16 Aug 2026). Preference changes take
        // `restartIfRunning()`, not this path, so a same-path no-op loses
        // nothing.
        if case .running = state, currentProjectPath == path { return }

        let decision = RepointDecision.evaluate(
            target: path,
            parkedPath: parked?.projectPath,
            parkedAlive: parked?.isAlive ?? false
        )

        if case .repoint = decision, let incoming = parked {
            // Warm fast path. Take the warm entry out of the slot, park the
            // outgoing sidecar in its place (instant A↔B keeps both warm), and
            // hand off. Bump `generation` FIRST: the re-point is a fronted-state
            // write, so a late in-flight cold-start readiness completion (gated
            // on `generation`, handleLine) must not be able to land afterward
            // and clobber us with its stale port (review F2).
            parked = nil
            let outgoing = detachFronted()
            generation += 1
            state = .starting  // brief — the liveness probe is a sub-100ms localhost round-trip

            // Liveness backstop: `isRunning` (already checked by .evaluate) does
            // not catch a wedged-but-alive or about-to-die sidecar. A short
            // /api/health probe does (connection-refused = dead, timeout =
            // wedged). On failure, drop the stale entry and cold-start so the
            // user sees a real boot, never a silent blank pane (review F1/F3).
            let alive = await probeHealth(port: incoming.port, token: incoming.authToken)
            guard !Task.isCancelled else {
                // Superseded mid-probe — don't leak either candidate's process.
                tearDownEntry(incoming)
                if let outgoing { tearDownEntry(outgoing) }
                return
            }
            if alive {
                adoptFronted(incoming, path: path)
                parked = outgoing  // the project we just left stays warm
                log.info("sidecar_repointed project=\(path, privacy: .public) port=\(incoming.port, privacy: .public) health=ok")
                Task { await self.fetchServerVersion(port: incoming.port) }
                return
            }
            log.info("sidecar_repointed project=\(path, privacy: .public) health=failed — cold starting")
            tearDownEntry(incoming)
            parked = outgoing
            start(projectPath: path)
        } else {
            // Cold start. Park the outgoing sidecar (evicting any *other* warm
            // entry — single slot), then spawn fresh. detachFronted() clears
            // `process` first, so start()'s defensive stop() won't fire and the
            // freshly-parked slot survives.
            guard !Task.isCancelled else {
                log.info("switchProject superseded — abandoning before start()")
                return
            }
            if let outgoing = detachFronted() {
                if let existing = parked {
                    log.info("sidecar_evicted project=\(existing.projectPath, privacy: .public) reason=park")
                    tearDownEntry(existing)
                }
                parked = outgoing
            }
            log.info("starting new sidecar")
            start(projectPath: path)
        }

        // Wait for transition out of .starting (to .running or .failed) so
        // callers can await the switch. Bounded at 20 s: a cold start may still
        // be starting then (its watchdog allows `ServeStartPolicy.ceiling`), and
        // the wait just returns. Bail if a newer switch cancels us.
        let deadline = ContinuousClock.now.advanced(by: .seconds(20))
        while case .starting = state, !Task.isCancelled, ContinuousClock.now < deadline {
            try? await Task.sleep(for: .milliseconds(50))
        }
    }

    // MARK: - Warm-sidecar pool (single parked slot, Phase A2)

    /// Detach the current fronted sidecar so it can be parked WITHOUT signalling
    /// it. Returns a `ParkedSidecar` when the fronted sidecar was `.running`
    /// (worth keeping warm); otherwise tears down any half-started process and
    /// returns nil. Does not write `state` — the caller transitions it.
    private func detachFronted() -> ParkedSidecar? {
        timeoutTask?.cancel()
        timeoutTask = nil
        // The outgoing project stops being fronted; its handshake goes with
        // it ("delete on adoptFronted for the outgoing project"). v1 scope:
        // the handshake follows the fronted serve only — a parked-but-alive
        // sidecar is deliberately not advertised (design §3.6 records the
        // parked-badge question as scope for the UI pass).
        mcpInstanceID = nil
        dropHandshake()
        if case .running(let port) = state, let proc = process, let path = currentProjectPath {
            let entry = ParkedSidecar(
                projectPath: path, port: port, authToken: authToken,
                mcpToken: mcpToken,
                serverVersion: serverVersion, process: proc, readTask: readTask, buffer: outputLines,
                readsScreens: instance.spawnedReadsScreens
            )
            log.info("sidecar_parked project=\(path, privacy: .public) port=\(port, privacy: .public)")
            process = nil
            readTask = nil  // ownership moves to the entry; the task keeps draining
            return entry
        }
        // Not running (idle / starting / failed) — not worth keeping warm.
        if let proc = process {
            tearDownProcess(proc, readTask: readTask, label: currentProjectPath ?? "")
        }
        process = nil
        readTask = nil
        return nil
    }

    /// Promote a parked sidecar back to fronted, restoring its port, token, and
    /// version atomically before the WebView re-mounts. `generation` is bumped
    /// by the caller before the liveness probe.
    private func adoptFronted(_ entry: ParkedSidecar, path: String) {
        agentActiveNow = false
        // Not restored from the parked entry: ParkedSidecar doesn't carry it,
        // and re-deriving it here would be a guess. The next poll re-learns it
        // from the serve itself within one interval, which is the honest
        // answer — nil reads as "no extension build has said yet", never as
        // the previous project's.
        agentProxyVersion = nil
        agentProxyVersions = [:]
        // Restore the token the parked sidecar was SPAWNED with — not a
        // fresh Keychain read. On the Keychain-refusal path the spawn-time
        // value is an ephemeral mint; re-minting here would produce a token
        // the parked process's env doesn't hold, and every handshake this
        // instance then advertises would 401.
        mcpToken = entry.mcpToken
        // instance_id is re-read from /api/health (fetchServerVersion below
        // the re-point) — syncHandshake writes the adopted project's
        // handshake once it lands.
        mcpInstanceID = nil
        process = entry.process
        readTask = entry.readTask
        authToken = entry.authToken
        serverVersion = entry.serverVersion
        instance.spawnedReadsScreens = entry.readsScreens  // unreachable path, see ParkedSidecar
        currentProjectPath = path
        outputLines = entry.buffer
        state = .running(port: entry.port)
    }

    /// Tear down a parked entry: cancel its read task, SIGINT → (bounded wait)
    /// → SIGKILL. Silent to the user — never writes `state`, never surfaces
    /// `.failed`, never a toast (it's housekeeping for a project the user isn't
    /// looking at, review F12). The host-side `sidecar_evicted` log line is
    /// emitted by the caller *before* this, so even the SIGKILL branch — which
    /// produces no Python `sidecar_exit` line — leaves a trace (review F8).
    private func tearDownEntry(_ entry: ParkedSidecar) {
        tearDownProcess(entry.process, readTask: entry.readTask, label: entry.projectPath)
    }

    private func tearDownProcess(_ proc: Process, readTask: Task<Void, Never>?, label: String) {
        readTask?.cancel()
        guard proc.isRunning else { return }
        proc.interrupt()  // SIGINT — Uvicorn graceful shutdown
        // Escalate to SIGKILL off the hot path. A GIL-wedged sidecar
        // (whisper/torch mid-call) ignores SIGINT; without escalation it would
        // leak as an orphan the sandboxed host can never enumerate (review F5).
        // Runs on MainActor (sleeps yield) but switchProject does not await it.
        Task { @MainActor in
            for _ in 0..<40 {  // up to ~2s, polling every 50ms
                if !proc.isRunning { return }
                try? await Task.sleep(for: .milliseconds(50))
            }
            if proc.isRunning {
                log.warning("parked sidecar didn't exit; SIGKILL project=\(label, privacy: .public)")
                kill(proc.processIdentifier, SIGKILL)
            }
        }
    }

    /// Tear down the warm slot, if any. Used by stop()/shutdown() (Cmd+Q,
    /// folder selection) and restartIfRunning() (prefs/consent change — parked
    /// env is stale, review F6/F7). Silent.
    func drainParked() {
        guard let entry = parked else { return }
        log.info("sidecar_evicted project=\(entry.projectPath, privacy: .public) reason=drain")
        tearDownEntry(entry)
        parked = nil
    }

    /// Tear down the warm slot iff it serves one of `paths`. Called when a
    /// project is removed from the sidebar so a warm sidecar isn't left serving
    /// an explicitly-deleted project (review F16).
    func dropParked(forPaths paths: Set<String>) {
        guard let entry = parked, paths.contains(entry.projectPath) else { return }
        log.info("sidecar_evicted project=\(entry.projectPath, privacy: .public) reason=removed")
        tearDownEntry(entry)
        parked = nil
    }

    /// Liveness probe for a re-point: confirm the warm sidecar is actually
    /// serving (not dead, not wedged) before handing the WebView to it. NOTE:
    /// `/api/health` is auth-EXEMPT (`bristlenose/server/middleware.py`), so this
    /// validates *liveness*, not the token — token correctness on re-point is
    /// guaranteed structurally (the WebView re-mounts on the port change and
    /// re-injects the restored per-instance token; pinned by RepointDecision
    /// tests). The bearer header is attached anyway so the probe upgrades for
    /// free if /api/health ever becomes auth-required.
    private func probeHealth(port: Int, token: String?, timeout: TimeInterval = 3) async -> Bool {
        guard let url = URL(string: "http://127.0.0.1:\(port)/api/health") else { return false }
        var req = URLRequest(url: url, timeoutInterval: timeout)
        if let token { req.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization") }
        do {
            let (_, resp) = try await URLSession.shared.data(for: req)
            guard let http = resp as? HTTPURLResponse else { return false }
            return (200..<300).contains(http.statusCode)
        } catch {
            return false  // connection refused (dead) or timeout (wedged)
        }
    }

    /// Route a process's termination by identity to the fronted-death path
    /// (transition `state` to `.failed`) or the parked-death path (drop the warm
    /// slot silently, review F9). A process that is neither (already superseded
    /// and torn down) is a no-op — identity subsumes the old generation guard.
    /// Internal so a test can stand in for the handler `start()` installs.
    func handleTermination(processID procID: ObjectIdentifier, status: Int32) {
        if let fronted = process, ObjectIdentifier(fronted) == procID {
            timeoutTask?.cancel()
            // The serve died — its handshake must not keep naming the freed
            // port. (The sidecar deletes its own on a graceful exit; this
            // covers the crash where its atexit never ran.)
            mcpInstanceID = nil
            dropHandshake()
            if status == StudyStartupRefusal.exitCode {
                // A question, not a failure: the window asks, and the row reads
                // "Needs updating" until the study opens.
                if instance.pendingStartupRefusal?.reason == .upgradeNeedsConsent {
                    instance.asksBeforeUpgrade = true
                    instance.needsUpdating = true
                    state = .idle
                    return
                }
                state = .failed(error: (instance.pendingStartupRefusal ?? .unverified).failureMessage)
                return
            }
            let lastLines = outputLines.suffix(5).joined(separator: "\n")
            if case .running = state {
                state = .failed(error: .keyed(
                    Self.B + "exitedWithCode",
                    vars: ["status": String(status), "details": lastLines]
                ))
            } else if case .starting = state {
                state = .failed(error: .keyed(
                    Self.B + "exitedBeforeReady",
                    vars: ["status": String(status), "details": lastLines]
                ))
            }
        } else if let entry = parked, ObjectIdentifier(entry.process) == procID {
            // Death-while-parked: drop the stale slot so a later switch-back
            // cold-starts instead of re-pointing into a dead port.
            log.info("sidecar_parked_died project=\(entry.projectPath, privacy: .public) port=\(entry.port, privacy: .public)")
            entry.readTask?.cancel()
            parked = nil
        }
        // else: stale process from a superseded run — nothing to do.
    }

    // MARK: - Private

    /// One immediate badge poll — called when the researcher copies a
    /// config, the moment they are most likely to be watching the sidebar.
    func refreshAgentActivity() async {
        await pollAgentActivity()
    }

    /// One poll cycle for the sidebar's antenna badge. Quiet at runtime —
    /// a failed health read just clears the badge (absence is information;
    /// the serve dying has its own, louder signals). Deliberately NOT gated
    /// on `mcpMounted`: this poll re-reads `mcp.mounted` every cycle, so a
    /// raced or failed startup fetch self-corrects within one tick instead
    /// of leaving the Connect sheet claiming "not available in this build"
    /// for the whole session.
    private func pollAgentActivity() async {
        guard case .running(let port) = state,
              let url = URL(string: "http://127.0.0.1:\(port)/api/health") else {
            if agentActiveNow { agentActiveNow = false }
            return
        }
        var parsed: (mounted: Bool, active: Bool) = (mcpMounted, false)
        if let (data, _) = try? await URLSession.shared.data(from: url),
           let json = try? JSONSerialization.jsonObject(with: data) as? [String: Any] {
            parsed = AgentActivity.parse(json)
            if let key = AgentActivity.projectKey(json), key != projectKey { projectKey = key }
            if let iid = AgentActivity.instanceID(json) {
                mcpInstanceID = iid
            }
            // Self-heal UNCONDITIONALLY, not only on an instance_id change:
            // a one-off write failure at the .running transition (dir
            // momentarily unwritable) would otherwise be terminal for the
            // whole serve, because the id never changes again. The sync is
            // idempotent and the file is sub-1KB — a 20s rewrite is free.
            syncHandshake()
        }
        if parsed.mounted != mcpMounted { mcpMounted = parsed.mounted }
        if parsed.active != agentActiveNow { agentActiveNow = parsed.active }
        await pollBackgroundWork()
    }

    /// Does this serve have paid or unrecoverable work in flight? Behind the bearer (health is
    /// auth-exempt and publishes nothing about when the researcher is working). The fleet's reap
    /// decision reads the answer from `instance.backgroundBusy`; the 90 s grace is longer than this
    /// poll's 20 s, so the answer it reads is never stale by more than a cycle. A memory warning
    /// skips the grace, so its reap asks once more first (`ServeFleet.reap(_:askingIfBusy:)`). A failed reading
    /// changes nothing: a server that is really gone is `handleTermination`'s to report.
    func pollBackgroundWork() async {
        guard case .running(let port) = state, let token = authToken,
              let url = URL(string: "http://127.0.0.1:\(port)/api/background-work") else { return }
        var request = URLRequest(url: url, timeoutInterval: 5)
        request.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        request.cachePolicy = .reloadIgnoringLocalCacheData
        guard let json = await backgroundWorkReader(request),
              let busy = AgentActivity.parseBackgroundBusy(json) else { return }
        // A reading that lands after a restart must not describe the new serve.
        guard case .running(let current) = state, current == port else { return }
        let wasBusy = instance.backgroundBusy
        instance.noteBackgroundBusy(busy)
        if let progress = AgentActivity.parseBackgroundProgress(json) {
            instance.noteBackgroundProgress(progress)
        }
        // Paid work just ended: read how AutoCode ended now, window or no window, so the row's
        // line is in hand before the idle server can be reaped (Phase 5a review: a run that
        // failed while nobody looked would otherwise lose its line with the server).
        if wasBusy, !busy { await pollAutoCode(force: true) }
    }

    /// How `/api/background-work` is read. A property only so the poll has a test that does not
    /// open a socket; nil is "no usable answer", which changes nothing.
    var backgroundWorkReader: (URLRequest) async -> [String: Any]? = { request in
        guard let (data, response) = try? await URLSession.shared.data(for: request),
              (response as? HTTPURLResponse)?.statusCode == 200 else { return nil }
        return try? JSONSerialization.jsonObject(with: data) as? [String: Any]
    }

    /// One cycle of the antenna-animation poll.
    ///
    /// Silent by design: every arm that can't produce a reading simply
    /// returns. A failed read must not animate (that would claim activity
    /// that didn't happen) and must not clear anything either — the envelope
    /// decays on its own from `lastAgentCallAt`, so a dropped poll costs at
    /// most one interval of latency, never a false state.
    /// Is any Bristlenose window actually on screen?
    ///
    /// **Not `NSApp.isActive`.** That was the first gate and it was precisely
    /// backwards: the scenario this animation exists for is a Claude window
    /// covering everything except the sidebar strip — which means Bristlenose
    /// is NOT frontmost exactly when the researcher is watching the antenna.
    /// Gating on frontmost would have switched the feature off during its
    /// primary use.
    ///
    /// `occlusionState` answers the question actually being asked: is any
    /// pixel of any window on screen? It is false for minimised windows, for
    /// windows fully covered by another app, and for windows on another
    /// Space — all cases where nobody can see the antenna and the poll is
    /// pure battery cost.
    @MainActor
    fileprivate static func anyWindowVisible() -> Bool {
        NSApp.windows.contains { $0.isVisible && $0.occlusionState.contains(.visible) }
    }

    @MainActor
    private func pollAgentPulse() async {
        guard Self.anyWindowVisible(),
              case .running(let port) = state,
              let token = authToken,
              let url = URL(string: "http://127.0.0.1:\(port)/api/agent-activity") else { return }
        var request = URLRequest(url: url)
        request.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        request.cachePolicy = .reloadIgnoringLocalCacheData
        guard let (data, response) = try? await URLSession.shared.data(for: request),
              (response as? HTTPURLResponse)?.statusCode == 200,
              let json = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              let calls = json["calls"] as? Int else { return }
        // A completion that lands after a project switch must not attribute
        // the old serve's count to the new one — the same ownership check
        // `fetchServerVersion` makes, for the same reason.
        guard case .running(let current) = state, current == port else { return }
        _ = instance.noteAgentCallCount(calls)
        // Sticky within a serve: a later poll can't UNSAY which proxy called.
        // Clearing on a nil would flap the label between polls for a serve
        // whose agent has simply gone quiet.
        if let version = AgentActivity.proxyVersion(json), version != agentProxyVersion {
            agentProxyVersion = version
        }
        // Merged, not replaced, for the same sticky-within-a-serve reason.
        let merged = agentProxyVersions.merging(AgentActivity.proxyVersions(json)) { _, new in new }
        if merged != agentProxyVersions { agentProxyVersions = merged }
    }

    /// Read the screen-reading job's progress and the lens's availability,
    /// and hand both to the sidebar store.
    ///
    /// Guards in the pulse's order, plus one: Read shared screens off clears
    /// the row and the lens (there is nothing reading, and either left over
    /// from before would lie). No running serve clears the row but leaves the
    /// lens alone: a serve between spawns — any preference restart — has not
    /// changed whether its project has screens, and moving a window off the
    /// lens for it would be the app second-guessing a restart. No visible
    /// window skips the request but keeps both, since nobody can see them and
    /// the next visible tick corrects them. A failed request also keeps both —
    /// a flicker is worse than a count one tick old — and so does any status
    /// but 200 or 404 (a 5xx while a re-analyse reattaches the database). Screen
    /// text off, the route answers 200 with `enabled: false`, which `parse` and
    /// `isAvailable` turn into nil and false — so both clear; a 404 (no such
    /// project, an older serve) clears both too.
    @MainActor
    func pollScreens(defaults: UserDefaults = .standard) async {
        guard ScreenTextPreference.isEnabled(defaults) else {
            onScreensProgress?(nil)
            onScreensAvailability?(false)
            return
        }
        guard case .running(let port) = state,
              let token = authToken,
              let url = URL(string: "http://127.0.0.1:\(port)/api/projects/1/screens/status")
        else {
            onScreensProgress?(nil)
            return
        }
        guard Self.anyWindowVisible() else { return }
        var request = URLRequest(url: url)
        request.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        request.cachePolicy = .reloadIgnoringLocalCacheData
        guard let (data, response) = try? await URLSession.shared.data(for: request) else { return }
        // Same ownership check as the pulse: a completion that lands after the
        // serve restarted must not report the old one's progress.
        guard case .running(let current) = state, current == port else { return }
        let status = (response as? HTTPURLResponse)?.statusCode
        // Only a 404 (no such route or project: an older serve) says there is
        // nothing here. Anything else — a 5xx while a --clean re-analyse
        // reattaches the database — keeps both, or a window on the lens is
        // moved off it mid-run.
        if status == 404 {
            onScreensProgress?(nil)
            onScreensAvailability?(false)
            return
        }
        guard status == 200,
              let json = try? JSONSerialization.jsonObject(with: data) as? [String: Any]
        else { return }
        onScreensProgress?(ScreenReadingProgress.parse(json))
        onScreensAvailability?(ScreenReadingProgress.isAvailable(json))
    }

    /// Read the project's AutoCode runs for its row — a running pass's count and the ended first
    /// applies' lines — beside `pollScreens` and with its guards: no running serve clears the
    /// count and says nothing about ended runs (a reaped study keeps its line); no visible window
    /// skips the request and keeps what is there, unless `force` (paid work has just ended, or the
    /// server is about to be reaped); a failed request or any status but 200 or 404 keeps it (a
    /// flicker is worse than a count one tick old); a 404 (an older serve) clears the count and
    /// what was listed, never what was seen. A reply that a later read overtook is dropped.
    @MainActor
    func pollAutoCode(force: Bool = false) async {
        guard case .running(let port) = state,
              let token = authToken,
              let url = URL(string:
                "http://127.0.0.1:\(port)/api/projects/1/autocode/jobs?include_ended=true")
        else {
            onAutoCodeProgress?(nil)
            return
        }
        guard force || autoCodeWindowVisible() else { return }
        autoCodePollSequence += 1
        let sequence = autoCodePollSequence
        var request = URLRequest(url: url, timeoutInterval: 5)
        request.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        request.cachePolicy = .reloadIgnoringLocalCacheData
        guard let (status, json) = await autoCodeJobsReader(request) else { return }
        guard sequence == autoCodePollSequence,
              case .running(let current) = state, current == port else { return }
        if status == 404 {
            onAutoCodeProgress?(nil)
            onAutoCodeEnded?(.unavailable)
            return
        }
        guard status == 200, let json else { return }
        onAutoCodeProgress?(AutoCodeProgress.parse(json))
        onAutoCodeEnded?(.listed(AutoCodeEndedLine.parseAll(json)))
    }

    /// Whether a window is on screen, for the AutoCode read's guard (`anyWindowVisible`). A
    /// property so a test can say "nobody is looking" in a host that has windows.
    var autoCodeWindowVisible: @MainActor () -> Bool = { ServeManager.anyWindowVisible() }

    /// How `…/autocode/jobs` is read: the status and, for a 200, the body. A property so the poll
    /// has a test that opens no socket; nil is no answer at all, which changes nothing.
    var autoCodeJobsReader: (URLRequest) async -> (status: Int, json: [String: Any]?)? = { request in
        guard let (data, response) = try? await URLSession.shared.data(for: request),
              let status = (response as? HTTPURLResponse)?.statusCode else { return nil }
        return (status, try? JSONSerialization.jsonObject(with: data) as? [String: Any])
    }

    /// Stop a running AutoCode pass: the existing cancel route, the act the ring's hover × and the
    /// row menu's Stop Analysis share (landing plan D38). Then read the row again at once, so
    /// "Stopped" replaces the count without waiting for the next tick. A refusal (409: it had
    /// already ended) changes nothing; the next read says how it ended.
    @MainActor
    func cancelAutoCode(frameworkID: String) async {
        guard let request = Self.autoCodeCancelRequest(state: state, token: authToken,
                                                       frameworkID: frameworkID) else {
            onAutoCodeStopFailed?()
            return
        }
        let status = (try? await URLSession.shared.data(for: request))
            .flatMap { ($0.1 as? HTTPURLResponse)?.statusCode }
        // 200 stopped it; 409 means it had already ended, which the read below shows. Anything
        // else left it running, so the × comes back.
        if status != 200, status != 409 { onAutoCodeStopFailed?() }
        await pollAutoCode(force: true)
    }

    /// The cancel request, or nil with no running serve, no token, or no codebook. Pure, so the
    /// route and the bearer are testable without a socket.
    static func autoCodeCancelRequest(state: ServeState, token: String?,
                                      frameworkID: String) -> URLRequest? {
        guard case .running(let port) = state, let token, !frameworkID.isEmpty,
              let escaped = frameworkID.addingPercentEncoding(
                withAllowedCharacters: CharacterSet.urlPathAllowed.subtracting(CharacterSet(charactersIn: "/"))),
              let url = URL(string:
                "http://127.0.0.1:\(port)/api/projects/1/autocode/\(escaped)/cancel")
        else { return nil }
        var request = URLRequest(url: url, timeoutInterval: 10)
        request.httpMethod = "POST"
        request.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        return request
    }

    /// Fetch the Bristlenose version (and MCP availability) from the serve
    /// health endpoint. Non-critical — if it fails, both stay at their
    /// defaults. `/api/health` is auth-exempt, so this needs no token.
    private func fetchServerVersion(port: Int) async {
        guard let url = URL(string: "http://127.0.0.1:\(port)/api/health") else { return }
        do {
            let (data, _) = try await URLSession.shared.data(from: url)
            PerfSignpost.step("serve-health-answered")
            if let json = try JSONSerialization.jsonObject(with: data) as? [String: Any] {
                // A completion that arrives after a project switch must not
                // write the OLD serve's identity over the new one — with the
                // handshake in play that would advertise the new port under
                // the old instance_id (proxy reads it as stale → "isn't
                // open" until the 20s poll heals it). Port equality is the
                // ownership check: only the still-fronted serve may land.
                guard case .running(let current) = self.state, current == port else { return }
                if let version = json["version"] as? String {
                    self.serverVersion = version
                }
                self.mcpMounted = AgentActivity.parse(json).mounted
                // This runs right after .running (cold start or warm
                // re-point) — the moment the handshake becomes writable:
                // port answering, instance_id known. Write-on-.running is
                // the §5b corollary ("handshake exists" implies "port
                // answers").
                self.mcpInstanceID = AgentActivity.instanceID(json)
                self.projectKey = AgentActivity.projectKey(json)
                self.syncHandshake()
            }
        } catch {
            // Degraded, not broken: version stays nil (About shows build
            // number only) and mcpMounted stays put until the 20s badge
            // poll re-reads it. Logged because a silent miss here used to
            // pin the Connect sheet on "unavailable" for a whole session.
            log.info("health fetch failed (poll will retry): \(error.localizedDescription, privacy: .public)")
        }
    }

    /// Delete the handshake file AND clear the path the sidebar reads. One
    /// function because the two must not drift: a bare `MCPHandshake.remove()`
    /// would leave the antenna solid for a project no agent can reach, which is
    /// the exact defect publishing the path was meant to close. Every lifecycle
    /// edge that used to call `remove()` directly calls this.
    /// Same derivation, opposite intent. This manager no longer decides
    /// whether the file should exist — it says "my contribution changed" and
    /// the fleet recomputes from the window roster.
    private func dropHandshake() { onHandshakeDirty?() }

    /// Reconcile the MCP handshake file with the current serve state: write
    /// it when the fronted project is `.running` with Agent Access on and
    /// the serve's `instance_id` is known; delete it otherwise. Idempotent —
    /// safe to call from every lifecycle edge and the 20s poll.
    ///
    /// The predicate lives in `HandshakeExposure.write` so the sidebar and
    /// this writer cannot hold different opinions about what "exposed" means
    /// — the badge reads the fleet's derived set, which only the fleet
    /// sets, from that one decision.
    ///
    /// The gate order is deliberate: `mcpToken` here is always the SCOPED
    /// token (`start()` never leaves it nil while a sidecar is spawned, and
    /// never falls back to `authToken`), so nothing this writes can open
    /// `/api/*`. No `mcpMounted` gate: on a build without the mcp extra the
    /// proxy's health probe / 404 path produces the honest "built without
    /// agent support" sentence, which beats a missing-file "isn't open".
    /// The handshake is one file listing every in-scope project, so the
    /// **fleet** owns it — a per-manager writer would have N writers racing
    /// over one path. These call sites stay where they are: they encode when
    /// the answer can change (start, stop, adopt, re-point, health read), and
    /// re-deriving the whole set is cheap.
    private func syncHandshake() { onHandshakeDirty?() }

    /// Strip ANSI escape sequences and OSC 8 hyperlinks for clean display.
    private static let ansiRegex = try! NSRegularExpression(
        pattern: "\\x1b\\[[0-9;]*m|\\x1b\\]8;;[^\\x1b]*\\x1b\\\\",
        options: []
    )

    /// Regex captures the kernel-assigned port from a "Report: http://..."
    /// stdout line (e.g. `  Report: http://127.0.0.1:54321/report/`). The
    /// port is whatever the OS handed the sidecar via `bind(0)`, and it
    /// changes every launch — never cache it across runs.
    private static let reportPortRegex = try! NSRegularExpression(
        // Anchored to start of line — a Python traceback containing
        // the literal substring `Report: http://...` shouldn't be
        // mistaken for the canonical readiness print.
        pattern: #"^\s*Report:\s*http://127\.0\.0\.1:(\d+)/"#,
        options: [.anchorsMatchLines]
    )

    /// Exact prefix of the sidecar's bearer-token stdout line
    /// (`bristlenose/server/app.py`, printed only for a desktop host).
    static let authTokenLinePrefix = "[bristlenose] auth-token: "

    /// What of an ANSI-stripped sidecar line may be kept in `outputLines` or
    /// a parked buffer: `nil` for the auth-token line, otherwise the line with
    /// key shapes redacted. Those buffers are shown selectable in the
    /// boot-failure pane and their tail goes into exit errors, and
    /// `redactKeys` matches provider keys only — not the bearer.
    static func displayableLine(_ clean: String) -> String? {
        if clean.hasPrefix(authTokenLinePrefix) { return nil }
        // Never output: a parked sidecar's refusal line is buffered by this path, and a warm
        // re-point would then hand it to the exit-error and stderr readers.
        if clean.hasPrefix(LLMRefusalLine.prefix) { return nil }
        return BristlenoseShared.redactKeys(in: clean)
    }

    /// Where a refusal the sidecar reported goes. The default is the pill's model; a test
    /// substitutes its own so no defaults or Keychain are touched.
    var llmRefusalRecorder: (ProviderProblemCondition, LLMProvider, String?) -> Void = {
        ProviderProblemModel.recordRefusal($0, provider: $1, explicit: false, keyFingerprint: $2)
    }

    /// `LLMValidator.keyFingerprint` of every provider key in a spawn environment, by the
    /// provider's slug (`BRISTLENOSE_<SLUG>_API_KEY`).
    nonisolated static func keyFingerprints(in env: [String: String]) -> [String: String] {
        var out: [String: String] = [:]
        for slug in BristlenoseShared.cloudProviders {
            if let key = env["BRISTLENOSE_\(slug.uppercased())_API_KEY"], !key.isEmpty {
                out[slug] = LLMValidator.keyFingerprint(key)
            }
        }
        return out
    }

    /// Act on a refusal line. Only the provider's own answer counts (no credit, a rejected
    /// key), and only for a key this sidecar was spawned with: with none on record there is
    /// nothing to say it is still the key in force, so the refusal is dropped. Every drop is
    /// logged.
    func noteLLMRefusal(_ line: LLMRefusalLine) {
        guard let provider = line.llmProvider else {
            log.notice("llm-refusal \(line.kind, privacy: .public) for a provider this build cannot read (\(line.provider, privacy: .public)): not recorded")
            return
        }
        guard let fingerprint = instance.spawnedKeyFingerprints[provider.rawValue] else {
            log.notice("llm-refusal \(line.kind, privacy: .public) on \(provider.rawValue, privacy: .public): this sidecar was not given that provider's key: not recorded")
            return
        }
        if let condition = line.condition {
            llmRefusalRecorder(condition, provider, fingerprint)
        } else if line.isNetworkBlockCandidate {
            // Not the account's doing, and perhaps this network's: ask once whether the
            // internet works before saying so.
            networkRefusalRecorder(provider)
        } else {
            log.notice("llm-refusal kind=\(line.kind, privacy: .public) not acted on")
        }
    }

    /// Where a refusal that may be the network's goes. The default asks the pill's model
    /// to look; a test substitutes its own so nothing touches the network.
    var networkRefusalRecorder: (LLMProvider) -> Void = {
        ProviderProblemModel.shared.noteNetworkRefusal(provider: $0)
    }

    func handleLine(_ line: String, fromProcessID procID: ObjectIdentifier) {
        let clean = Self.ansiRegex.stringByReplacingMatches(
            in: line,
            range: NSRange(line.startIndex..., in: line),
            withTemplate: ""
        )

        PerfSignpost.sidecarStage(fromLine: clean)   // opt-in stamps from the sidecar's own start

        // Route by identity. A line from a PARKED (or already-superseded)
        // process must NOT run any fronted logic — not token capture, not the
        // published `outputLines`, not readiness/state. Otherwise a late stdout
        // line from the parked sidecar could overwrite the fronted instance's
        // auth token (the same 401 class as the re-point token bug, review F10).
        // Parked lines are buffered on their own entry (capped) so the pipe
        // keeps draining and can't block the writer.
        guard let fronted = process, ObjectIdentifier(fronted) == procID else {
            if var entry = parked, ObjectIdentifier(entry.process) == procID,
               let shown = Self.displayableLine(clean) {
                entry.buffer.append(shown)
                if entry.buffer.count > 50 { entry.buffer.removeFirst(entry.buffer.count - 50) }
                parked = entry
            }
            return
        }

        // An LLM call this sidecar made was refused. Taken before anything can publish the
        // line: it is not output for the boot pane or an exit error.
        switch LLMRefusalLine.disposition(of: clean) {
        case .refusal(let refusal):
            noteLLMRefusal(refusal)
            return
        case .malformed:
            // Ours and unreadable: consumed, and said, so a schema drift is not a dead pill.
            log.error("llm-refusal line could not be read (\(clean.utf8.count, privacy: .public) bytes): dropped")
            return
        case .notOurs:
            break
        }

        if let refusal = StudyStartupRefusal.fromLine(clean) {
            instance.pendingStartupRefusal = refusal
            // Termination may beat the final pipe read. Enrich an already
            // confirmed refusal, but never let an arbitrary output line fail a run.
            if case .failed(let current) = state, current.startupRefusal != nil {
                state = .failed(error: refusal.failureMessage)
            }
            return
        }

        // Parse auth token FIRST — before redaction. The token format is
        // base64url (secrets.token_urlsafe), extremely unlikely to match the
        // key shapes above, but we want the unredacted source regardless so
        // the parser's exact-prefix match is never interfered with.
        if authToken == nil, clean.hasPrefix(Self.authTokenLinePrefix) {
            let token = String(clean.dropFirst(Self.authTokenLinePrefix.count))
                .trimmingCharacters(in: .whitespaces)
            // Validate URL-safe characters only (safety invariant from secrets.token_urlsafe)
            if token.range(of: "^[A-Za-z0-9_-]+$", options: .regularExpression) != nil {
                authToken = token
                // .private redacts in Release unified logging; still visible
                // in Debug for local inspection.
                log.info("captured auth token (prefix=\(token.prefix(8), privacy: .private))")
            }
        }

        // Redact key-shaped substrings for everything published downstream:
        // outputLines (displayed, exposed in error messages, suffix used in
        // termination failure reporting). The token line is never published.
        guard let shown = Self.displayableLine(clean) else { return }
        outputLines.append(shown)

        // Detect readiness AND extract the port: bristlenose serve prints
        // "  Report: http://127.0.0.1:NNNN/report/" *after* the socket is
        // bound (when --port 0 is in use), so the port is guaranteed open
        // by the time we see this line. Poll briefly anyway as belt-and-
        // braces against any future ordering changes.
        guard case .starting = state else { return }
        let range = NSRange(clean.startIndex..., in: clean)
        guard let match = Self.reportPortRegex.firstMatch(in: clean, range: range),
              match.numberOfRanges >= 2,
              let portRange = Range(match.range(at: 1), in: clean),
              let parsedPort = Int(clean[portRange]) else {
            return
        }

        PerfSignpost.step("serve-port-parsed")
        timeoutTask?.cancel()
        let readyGeneration = self.generation
        Task { [weak self] in
            await self?.waitForPort(parsedPort, timeout: 10)
            PerfSignpost.step("serve-port-open")
            await MainActor.run {
                guard let self, self.generation == readyGeneration,
                      case .starting = self.state else { return }
                self.state = .running(port: parsedPort)
                PerfSignpost.step("serve-state-running")
                PerfSignpost.end(.serveReady, scope: self.perfScope)
                Task { await self.fetchServerVersion(port: parsedPort) }
            }
        }
    }

    /// Poll until the port is accepting TCP connections, or timeout.
    private func waitForPort(_ port: Int, timeout: Int) async {
        for _ in 0..<(timeout * 10) {  // check every 100ms
            if Self.isPortOpen(port) {
                log.debug("port \(port, privacy: .public) is accepting connections")
                return
            }
            try? await Task.sleep(for: .milliseconds(100))
        }
        log.warning("port \(port, privacy: .public) poll timed out — proceeding anyway")
    }

    /// Quick TCP connect check to see if a port is accepting connections.
    private static func isPortOpen(_ port: Int) -> Bool {
        let sock = socket(AF_INET, SOCK_STREAM, 0)
        guard sock >= 0 else { return false }
        defer { close(sock) }

        var addr = sockaddr_in()
        addr.sin_family = sa_family_t(AF_INET)
        addr.sin_port = UInt16(port).bigEndian
        addr.sin_addr.s_addr = inet_addr("127.0.0.1")

        let result = withUnsafePointer(to: &addr) { ptr in
            ptr.withMemoryRebound(to: sockaddr.self, capacity: 1) { sockPtr in
                Darwin.connect(sock, sockPtr, socklen_t(MemoryLayout<sockaddr_in>.size))
            }
        }
        return result == 0
    }

    // Zombie cleanup + djb2 port allocation moved out of this file
    // (Apr 2026, A6 redesign). See `bristlenose/server/lifecycle.py` and
    // `desktop/CLAUDE.md` "Zombie process cleanup".
}
