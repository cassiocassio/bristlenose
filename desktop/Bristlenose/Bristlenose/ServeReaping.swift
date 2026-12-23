import Foundation

/// Which sidecars should still be running, given which projects have windows.
///
/// Stage 3b's teardown decision, pulled out as a pure function because the
/// review named refcounted teardown under SwiftUI's unordered `.onDisappear`
/// as the stage's largest remaining risk — and because a stranded sidecar is
/// ~140 MB and a live port, not a stale ordinal.
///
/// **Derived, not paired.** The obvious shape is acquire-on-open /
/// release-on-close, and it is the wrong one: it needs every `.onDisappear` to
/// fire exactly once, which is precisely what nobody can guarantee (a tab
/// merged into another window may not fire it at all — `design-workspace.md`
/// flags this and it is still unmeasured). A missed release then strands a
/// sidecar forever, silently.
///
/// So nothing is counted. `WindowRoster` already knows which projects are on
/// screen; this answers "what should be running" from that set every time it
/// changes. A missed notification delays a reap until the next roster change
/// rather than losing it — self-healing instead of accumulating.
///
/// **Reaped on a delay, not immediately** (§1e Q4). Stopping the instant the
/// last window closes reintroduces the multi-second cold boot that the warm
/// pool shipped to remove, on the commonest gesture in the app: one window,
/// ⌘W, Dock icon. The delay is the warm pool's one good idea, kept — a single
/// parked slot becoming a per-project grace period.
enum ServeReaping {

    /// What to do with one running instance.
    enum Verdict: Equatable {
        /// A window shows this project — keep it, and cancel any pending reap.
        case keep
        /// No window shows it. Reap when the grace period expires.
        case reapAfterGrace
        /// Grace expired, or memory pressure — stop it now.
        case reapNow
        /// Grace expired, but the server says it has paid or unrecoverable work in flight
        /// (`bristlenose/server/busy.py`). Leave it, and look again in `busyRecheck`.
        case keepWhileBusy
    }

    /// How short of memory the system says it is (`MemoryPressureSignal`).
    ///
    /// The two levels are judged apart because a busy server's work is paid or unrecoverable
    /// (`bristlenose/server/busy.py`): an AutoCode or Signals pass reaped mid-flight is money
    /// spent and a job to start again. A warning is routine on an 8 GB Mac (our own Whisper run
    /// can raise one), so it costs a warm cache only: idle window-less servers go without their
    /// grace, busy ones are held as they would be anyway. Critical is the system about to swap
    /// or kill, and there a busy server goes too (found by review, 23 Dec 2026).
    enum MemoryPressure: Equatable {
        case warning
        case critical
    }

    /// How often to look again at a study held for being busy.
    static let busyRecheck: Duration = .seconds(60)

    /// The longest a window-less study is held for being busy **without its progress moving**,
    /// counted from the later of the first hold and the last time the server's progress counter
    /// moved (`stalledFor`). A run that keeps answering batches is held however long it takes
    /// (landing plan D16, refined); a job that has wedged must not keep a server (about 140 MB,
    /// and a port) alive for ever.
    static let busyCeiling: Duration = .seconds(30 * 60)

    /// How long a held study has gone without progress: from the later of when the hold began and
    /// when its server's progress counter last moved. A counter that moved before the hold began
    /// buys nothing; one that keeps moving keeps this near zero.
    static func stalledFor(heldSince: ContinuousClock.Instant,
                           progressMovedAt: ContinuousClock.Instant?,
                           now: ContinuousClock.Instant) -> Duration {
        now - max(heldSince, progressMovedAt ?? heldSince)
    }

    /// Default grace period. **A guess until measured** — pick it against how
    /// often testers close-and-reopen, not by taste. Long enough that ⌘W then
    /// Dock-click is free; short enough that a forgotten study is not holding
    /// ~140 MB an hour later.
    static let defaultGrace: Duration = .seconds(90)

    /// - Parameters:
    ///   - project: the instance's project.
    ///   - shownProjects: every project a live window is showing. From
    ///     `WindowRoster`, which is the one place that knows.
    ///   - unshownFor: how long it has had no window, or nil if it still has one
    ///     or has only just lost it.
    ///   - grace: the period before reaping.
    ///   - memoryPressure: nil when the system is not short of memory. At `.warning` an idle
    ///     window-less server skips its grace (a warm cache is not worth a swap), and a busy one
    ///     is judged as without pressure; at `.critical` every window-less server goes now.
    ///   - busyFor: nil when the server reports no work in flight; otherwise how long it has been
    ///     held for being busy without progress (`stalledFor`; zero at the first hold). Past
    ///     `busyCeiling` it is reaped anyway.
    static func verdict(project: UUID,
                        shownProjects: Set<UUID>,
                        unshownFor: Duration?,
                        grace: Duration = defaultGrace,
                        memoryPressure: MemoryPressure? = nil,
                        busyFor: Duration? = nil,
                        busyCeiling: Duration = ServeReaping.busyCeiling) -> Verdict {
        if shownProjects.contains(project) { return .keep }
        switch memoryPressure {
        case .critical: return .reapNow                    // not even a busy job is worth a swap storm
        case .warning where busyFor == nil: return .reapNow  // a warm cache is not worth a swap
        case .warning, nil: break                          // a busy job is held, as without pressure
        }
        guard let unshownFor else { return .reapAfterGrace }
        guard unshownFor >= grace else { return .reapAfterGrace }
        if let busyFor, busyFor < busyCeiling { return .keepWhileBusy }
        return .reapNow
    }

    /// The whole fleet at once — every running instance judged against the
    /// roster in a single pass, which is how the caller should use it: on any
    /// roster change, re-judge everything, rather than reacting to one window.
    static func sweep(running: [UUID: Duration?],
                      shownProjects: Set<UUID>,
                      grace: Duration = defaultGrace,
                      memoryPressure: MemoryPressure? = nil,
                      busyFor: [UUID: Duration] = [:],
                      busyCeiling: Duration = ServeReaping.busyCeiling) -> [UUID: Verdict] {
        running.reduce(into: [:]) { out, entry in
            out[entry.key] = verdict(project: entry.key,
                                     shownProjects: shownProjects,
                                     unshownFor: entry.value,
                                     grace: grace,
                                     memoryPressure: memoryPressure,
                                     busyFor: busyFor[entry.key],
                                     busyCeiling: busyCeiling)
        }
    }
}
