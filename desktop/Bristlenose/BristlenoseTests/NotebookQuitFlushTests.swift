import AppKit
import Testing
import WebKit
@testable import Bristlenose

/// ⌘Q with notebook writing not yet saved (docs/design-notebook.md §4.5): the
/// quit waits for each page's save, asks when one can't say "saved", and a
/// page that never answers is not taken as saved.
@MainActor
struct NotebookQuitFlushTests {
    /// A page whose notebook save answers with `body` (a JS expression).
    private func page(_ body: String?) async throws -> WKWebView {
        let web = WKWebView(frame: .zero)
        let script = body.map { "<script>window.bnFlushNotebook = () => \($0);</script>" } ?? ""
        web.loadHTMLString("<html><body>\(script)</body></html>", baseURL: nil)
        for _ in 0..<200 {
            if (try? await web.evaluateJavaScript("document.readyState")) as? String == "complete" { return web }
            try await Task.sleep(for: .milliseconds(20))
        }
        Issue.record("page never loaded")
        return web
    }

    /// Runs `shouldTerminate` to its reply.
    private func quit(_ pages: [WKWebView], confirm: Bool,
                      timeout: Duration = .milliseconds(300)) async -> (reply: Bool, asked: Bool, next: Bool) {
        var asked = false
        var nextCalled = false
        return await withCheckedContinuation { done in
            let answer = NotebookQuitFlush.shouldTerminate(
                pages: pages, timeout: timeout,
                confirm: { asked = true; return confirm },
                next: { _ in nextCalled = true; return .terminateNow },
                reply: { done.resume(returning: ($0, asked, nextCalled)) })
            if answer == .terminateNow { done.resume(returning: (true, asked, nextCalled)) }
        }
    }

    @Test func noPagesHandsStraightOn() {
        var nextCalled = false
        let answer = NotebookQuitFlush.shouldTerminate(
            pages: [], confirm: { Issue.record("asked"); return false },
            next: { _ in nextCalled = true; return .terminateNow }, reply: { _ in })
        #expect(answer == .terminateNow)
        #expect(nextCalled)
    }

    @Test func savedPagesQuitWithoutAsking() async throws {
        let result = await quit([try await page("Promise.resolve(true)"), try await page(nil)], confirm: false)
        #expect(result == (reply: true, asked: false, next: true))
    }

    @Test func anUnsavedPageAsksAndCancelKeepsTheApp() async throws {
        let result = await quit([try await page("Promise.resolve(false)")], confirm: false)
        #expect(result == (reply: false, asked: true, next: false))
    }

    @Test func aPageThatNeverAnswersIsNotTakenAsSaved() async throws {
        let hung = try await page("new Promise(() => {})")
        let clock = ContinuousClock()
        let start = clock.now // after the page has loaded: WebKit's start-up is not the quit's
        let result = await quit([hung], confirm: true)
        #expect(result == (reply: true, asked: true, next: true))
        #expect(clock.now - start < .seconds(2)) // the timeout, not the page, decided
    }
}
