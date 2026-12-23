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
    /// Start listening. `onPressure` runs on the main actor once per event.
    func start(_ onPressure: @escaping @MainActor () -> Void)
}

/// The system's memory-pressure events, warning and critical alike.
///
/// Both levels count: a study server with no window is about 150 MB that nobody
/// is looking at, and the warning is the point at which macOS starts asking apps
/// to give memory back, before it compresses and swaps. The event fires on a
/// change of level, not continuously, so a long stretch at one level is one
/// sweep (found 23 Dec 2026: sixteen scripted closes peaked at 2,962 MB because
/// nothing called this path).
final class SystemMemoryPressure: MemoryPressureSignal {
    private var source: DispatchSourceMemoryPressure?

    func start(_ onPressure: @escaping @MainActor () -> Void) {
        guard source == nil else { return }
        let source = DispatchSource.makeMemoryPressureSource(eventMask: [.warning, .critical],
                                                             queue: .main)
        source.setEventHandler { [weak source] in
            let level = source?.data.contains(.critical) == true ? "critical" : "warning"
            log.notice("memory pressure (\(level, privacy: .public)): reaping window-less study servers")
            MainActor.assumeIsolated { onPressure() }
        }
        source.activate()
        self.source = source
    }

    deinit { source?.cancel() }
}
