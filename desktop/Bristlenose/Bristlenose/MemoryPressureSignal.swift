import Dispatch
import os

private let log = Logger(subsystem: "app.bristlenose", category: "fleet")

/// Something that says "the system is short of memory", so the fleet can stop
/// window-less study servers without waiting out their grace (`ServeReaping`).
///
/// A protocol so a test can fire the event: the system's source cannot be made
/// to fire on demand, and a fleet a test builds must never hear the real one
/// (it would reap that test's serves at a moment of the machine's choosing).
@MainActor
protocol MemoryPressureSignal: AnyObject {
    /// Start listening. `onPressure` runs on the main actor once per event, with its level:
    /// a warning reaps only idle window-less servers, critical busy ones too (`ServeReaping`).
    func start(_ onPressure: @escaping @MainActor (ServeReaping.MemoryPressure) -> Void)
}

/// The system's memory-pressure events, warning and critical, each passed on with its level.
///
/// Both levels count: a study server with no window is about 150 MB that nobody
/// is looking at, and the warning is the point at which macOS starts asking apps
/// to give memory back, before it compresses and swaps. They count differently: a
/// warning is routine on an 8 GB Mac, so it never stops a server with paid work in
/// flight; only critical does (`ServeReaping.MemoryPressure`). The event fires on a
/// change of level, not continuously, so a long stretch at one level is one
/// sweep (found 23 Dec 2026: sixteen scripted closes peaked at 2,962 MB because
/// nothing called this path).
final class SystemMemoryPressure: MemoryPressureSignal {
    private var source: DispatchSourceMemoryPressure?

    func start(_ onPressure: @escaping @MainActor (ServeReaping.MemoryPressure) -> Void) {
        guard source == nil else { return }
        let source = DispatchSource.makeMemoryPressureSource(eventMask: [.warning, .critical],
                                                             queue: .main)
        source.setEventHandler { [weak source] in
            let level: ServeReaping.MemoryPressure =
                source?.data.contains(.critical) == true ? .critical : .warning
            let name = level == .critical ? "critical" : "warning"
            let scope = level == .critical ? "every window-less study server" : "idle window-less study servers"
            log.notice("memory pressure (\(name, privacy: .public)): reaping \(scope, privacy: .public)")
            MainActor.assumeIsolated { onPressure(level) }
        }
        source.activate()
        self.source = source
    }

    deinit { source?.cancel() }
}
