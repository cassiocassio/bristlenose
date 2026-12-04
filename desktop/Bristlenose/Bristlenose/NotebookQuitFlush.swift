import AppKit
import OSLog
import WebKit

/// ⌘Q with notebook writing not yet on the server (docs/design-notebook.md §4.5).
///
/// The notebook saves 800 ms after the last change, so a quit straight after
/// typing would lose those words: AppKit closes no window on terminate, and a
/// page torn down with the app gets no `pagehide` it can still save in. So the
/// quit first asks every report page to save its open notebook
/// (`window.bnFlushNotebook`, `notebookFlush.ts`) and waits for the answer, at
/// most `timeout`. If any page could not say "saved", an alert asks before
/// quitting; there is no other copy of those words to fall back on.
///
/// **No default button** (the house rule for confirmations, 22 Aug 2026; §4.5
/// drew Cancel as the default, which that rule forbids): Return must not lose
/// the writing, and Cancel must not wear the accent. Escape cancels.
@MainActor
enum NotebookQuitFlush {
    static var i18n: I18n?
    private static let log = Logger(subsystem: "app.bristlenose", category: "notebook")

    /// Every report page open in the app's windows.
    static func reportWebViews() -> [WKWebView] {
        NSApp.windows.flatMap { window in window.contentView.map(webViews(in:)) ?? [] }
    }

    private static func webViews(in view: NSView) -> [WKWebView] {
        if let web = view as? WKWebView { return [web] }
        return view.subviews.flatMap(webViews(in:))
    }

    /// The script each page runs: its notebook's save, or "saved" when the page
    /// never opened a notebook (the function is installed with the lens's code).
    static let script = """
        return typeof window.bnFlushNotebook === "function" ? await window.bnFlushNotebook() : true;
        """

    /// True when every page says its notebook is on the server within `timeout`.
    static func flushAll(_ pages: [WKWebView], timeout: Duration = .seconds(2)) async -> Bool {
        var all = true
        for page in pages where !(await flush(page, timeout: timeout)) { all = false }
        return all
    }

    /// One page's answer, or false once `timeout` passes: a hung page is not a saved one.
    static func flush(_ page: WKWebView, timeout: Duration) async -> Bool {
        await withCheckedContinuation { continuation in
            let answer = Once(continuation)
            Task { @MainActor in
                do {
                    let result = try await page.callAsyncJavaScript(
                        script, arguments: [:], in: nil, contentWorld: .page)
                    answer.resume((result as? Bool) ?? false)
                } catch {
                    log.error("notebook flush failed: \(error.localizedDescription, privacy: .public)")
                    answer.resume(false)
                }
            }
            Task { @MainActor in
                try? await Task.sleep(for: timeout)
                answer.resume(false)
            }
        }
    }

    /// Pages kept alive while they save on their way out (a study switch that
    /// builds a new web view). Without this the page went with only its own
    /// unload save, which a browser may cut short.
    private static var leaving: Set<WKWebView> = []
    /// Waiting for the leaving pages' saves: a serve's stop (its page saves to it).
    private static var afterLeaving: [() -> Void] = []
    static func isLeaving(_ page: WKWebView) -> Bool { leaving.contains(page) }

    /// Run `then` once no page is still saving on its way out (at once if none is).
    static func afterLeavingPagesSave(_ then: @escaping () -> Void) {
        if leaving.isEmpty { then() } else { afterLeaving.append(then) }
    }

    /// Keep `page` until its notebook is saved (at most `timeout`), then let it
    /// go. Nothing to ask: the window has already moved on, so a failure is
    /// logged (§4.5's sheet covers close and quit, not this).
    static func saveOnTheWayOut(_ page: WKWebView, timeout: Duration = .seconds(2)) {
        guard !leaving.contains(page) else { return }
        leaving.insert(page)
        Task { @MainActor in
            if !(await flush(page, timeout: timeout)) {
                log.error("notebook not saved as its page left (study switch)")
            }
            leaving.remove(page)
            if leaving.isEmpty {
                let waiting = afterLeaving
                afterLeaving = []
                waiting.forEach { $0() }
            }
        }
    }

    /// Asked when a page could not save: true to quit anyway.
    static func confirmQuitAnyway() -> Bool {
        let t = { (key: String) in i18n?.t(key) ?? key }
        let alert = NSAlert()
        alert.messageText = t("notebook.quit.message")
        alert.informativeText = t("notebook.quit.detail")
        alert.addButton(withTitle: t("notebook.quit.quitAnyway"))
        alert.addButton(withTitle: t("common.buttons.cancel"))
        alert.buttons[0].keyEquivalent = ""
        alert.buttons[1].keyEquivalent = "\u{1b}"
        return alert.runModal() == .alertFirstButtonReturn
    }

    /// `applicationShouldTerminate`: save the notebooks, ask if one couldn't,
    /// then hand on to `next` (the API-key save), whose answer is the quit's.
    static func shouldTerminate(
        pages given: [WKWebView]? = nil,
        timeout: Duration = .seconds(2),
        confirm: @escaping @MainActor () -> Bool = confirmQuitAnyway,
        next: @escaping @MainActor (@escaping (Bool) -> Void) -> NSApplication.TerminateReply,
        reply: @escaping (Bool) -> Void
    ) -> NSApplication.TerminateReply {
        // Pages on their way out of a study switch are in no window: asked too.
        let open = reportWebViews()
        let pages = given ?? (open + leaving.filter { !open.contains($0) })
        if pages.isEmpty { return next(reply) }
        Task { @MainActor in
            let saved = await flushAll(pages, timeout: timeout)
            if !saved, !confirm() {
                reply(false)
                return
            }
            switch next(reply) {
            case .terminateNow: reply(true)
            case .terminateCancel: reply(false)
            case .terminateLater: break  // `next` replies itself
            @unknown default: reply(true)
            }
        }
        return .terminateLater
    }

    /// Resumes its continuation once: the first of the answer and the timeout wins.
    @MainActor
    final class Once {
        private var continuation: CheckedContinuation<Bool, Never>?
        init(_ continuation: CheckedContinuation<Bool, Never>) { self.continuation = continuation }
        func resume(_ value: Bool) {
            continuation?.resume(returning: value)
            continuation = nil
        }
    }
}
