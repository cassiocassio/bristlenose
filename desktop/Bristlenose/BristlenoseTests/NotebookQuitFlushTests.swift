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
        // The page never answers, so returning at all is the timeout deciding; the
        // bound is loose because a loaded suite stretches main-actor hops (3 s seen).
        #expect(clock.now - start < .seconds(30))
    }

    @Test func aPageOnItsWayOutSavesAndIsKeptUntilItHas() async throws {
        let page = try await self.page("new Promise((ok) => setTimeout(() => { window.__saved = true; ok(true); }, 150))")
        NotebookQuitFlush.saveOnTheWayOut(page)
        NotebookQuitFlush.saveOnTheWayOut(page) // once per page
        #expect(NotebookQuitFlush.isLeaving(page))
        for _ in 0..<100 where NotebookQuitFlush.isLeaving(page) {
            try await Task.sleep(for: .milliseconds(20))
        }
        #expect(!NotebookQuitFlush.isLeaving(page)) // let go once saved
        #expect((try? await page.evaluateJavaScript("window.__saved === true")) as? Bool == true)
    }

    @Test func aServeIsStoppedOnlyAfterTheLeavingPageHasSaved() async throws {
        var stopped = false
        NotebookQuitFlush.afterLeavingPagesSave { stopped = true }
        #expect(stopped) // nothing leaving: at once
        stopped = false
        let page = try await self.page("new Promise((ok) => setTimeout(() => ok(true), 150))")
        NotebookQuitFlush.saveOnTheWayOut(page)
        NotebookQuitFlush.afterLeavingPagesSave { stopped = true }
        #expect(!stopped) // its save goes to that serve first
        for _ in 0..<100 where !stopped {
            try await Task.sleep(for: .milliseconds(20))
        }
        #expect(stopped)
        #expect(!NotebookQuitFlush.isLeaving(page))
    }

    @Test func aQuitAsksThePagesOnTheirWayOutToo() async throws {
        let page = try await self.page("new Promise((ok) => setTimeout(() => ok(false), 100))")
        NotebookQuitFlush.saveOnTheWayOut(page, timeout: .seconds(5))
        var asked = false
        let reply: Bool = await withCheckedContinuation { done in
            let answer = NotebookQuitFlush.shouldTerminate(
                timeout: .milliseconds(500),
                confirm: { asked = true; return false },
                next: { _ in .terminateNow },
                reply: { done.resume(returning: $0) })
            if answer == .terminateNow { done.resume(returning: true) }
        }
        #expect(asked) // the leaving page couldn't say saved: the quit asked
        #expect(reply == false)
    }
}
