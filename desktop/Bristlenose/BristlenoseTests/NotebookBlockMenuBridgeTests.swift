import AppKit
import Testing
import WebKit
@testable import Bristlenose

/// The notebook's block menu across the bridge, in a real web view
/// (docs/design-notebook-margin-states.md §9, ruled 7 Dec 2026): the page
/// answers the app's `menuAction` (bridge.ts returns a handler's
/// `detail.result`), and the app reads the answer as the menu needs it. Cut
/// and Copy answer the blocks' HTML and text for the pasteboard; Paste answers
/// whether the page has a place for it, and only `true` lets `paste:` go.
/// What JavaScript hands Swift is WebKit's bridging, so it is proven here, not
/// assumed: an object arrives as a dictionary, `true` as a Bool.
@MainActor
struct NotebookBlockMenuBridgeTests {
    /// A page whose `window.__bristlenose.menuAction` is the bridge's own shape:
    /// it dispatches `bn:menu-action` and returns `detail.result`. Its listener
    /// answers as the notebook lens does.
    private func page() async throws -> WKWebView {
        let web = WKWebView(frame: .zero)
        let script = """
        <script>
        window.__bristlenose = { menuAction(action, payload) {
          const detail = { action, payload };
          window.dispatchEvent(new CustomEvent("bn:menu-action", { detail }));
          return detail.result;
        } };
        window.addEventListener("bn:menu-action", (e) => {
          const d = e.detail;
          if (d.action !== "notebookBlock") return;
          const c = d.payload.command;
          if (c === "copy" || c === "cut") d.result = { html: "<p>One</p>", text: "One" };
          else if (c === "paste") d.result = window.pastePlace;
          else if (c === "moveUp") d.result = true;
        });
        window.pastePlace = true;
        </script>
        """
        web.loadHTMLString("<html><body>\(script)</body></html>", baseURL: nil)
        for _ in 0..<200 {
            // Its bridge, not just a document: `readyState` reads "complete" on
            // the blank page before the load has started.
            if (try? await web.evaluateJavaScript("typeof window.__bristlenose")) as? String == "object" { return web }
            try await Task.sleep(for: .milliseconds(20))
        }
        Issue.record("page never loaded")
        return web
    }

    /// The page's answer to one block-menu command, as `menuAction` hands it on.
    private func answer(_ command: String, on web: WKWebView) async -> Any?? {
        let bridge = BridgeHandler()
        bridge.webView = web
        return await withCheckedContinuation { done in
            var settled = false
            bridge.menuAction("notebookBlock", payload: ["command": command]) { answer in
                settled = true
                done.resume(returning: .some(answer))
            }
            // A call that never answers would hang the test: give up after 2 s.
            Task { @MainActor in
                try? await Task.sleep(for: .seconds(2))
                if !settled { done.resume(returning: .none) }
            }
        }
    }

    @Test func copyAndCutAnswerTheBlocksForThePasteboard() async throws {
        let web = try await page()
        for command in ["copy", "cut"] {
            let got = try #require(await answer(command, on: web), "no answer to \(command)")
            let words = try #require(ReportContextMenu.clipboardWords(got), "\(command): \(String(describing: got))")
            #expect(words.html == "<p>One</p>")
            #expect(words.text == "One")
        }
    }

    @Test func pasteGoesOnlyOnThePagesYes() async throws {
        let web = try await page()
        let yes = try #require(await answer("paste", on: web))
        #expect((yes as? Bool) == true)
        _ = try await web.evaluateJavaScript("window.pastePlace = false")
        let no = try #require(await answer("paste", on: web))
        #expect((no as? Bool) != true)
        // A page with no place says nothing at all: still not a yes.
        _ = try await web.evaluateJavaScript("window.pastePlace = undefined")
        let none = try #require(await answer("paste", on: web))
        #expect((none as? Bool) != true)
    }

    @Test func otherCommandsAnswerNothingThePasteboardWouldTake() async throws {
        let web = try await page()
        let move = try #require(await answer("moveUp", on: web))
        #expect(ReportContextMenu.clipboardWords(move) == nil)
    }
}
