import Testing
import WebKit

/// A project's windows tell each other when they write to the notebook, over a
/// `BroadcastChannel` (ConditionStore.ts, docs/design-notebook.md §4.5), so a
/// second window catches up at once. That works only between web views sharing
/// one data-store *instance*, which is what `SharedConfigStore` hands every
/// window on one serve session. `SharedConfigStoreTests` pins the identity; this
/// pins the delivery itself, in real web views, so the claim is WebKit's
/// behaviour and not a reading of the docs.
@MainActor
struct CrossWindowChannelTests {
    /// A page at the serve origin that records what it hears on the channel.
    private func page(_ store: WKWebsiteDataStore) async throws -> WKWebView {
        let config = WKWebViewConfiguration()
        config.websiteDataStore = store
        let web = WKWebView(frame: .zero, configuration: config)
        let script = """
        <script>
        window.heard = [];
        window.channel = new BroadcastChannel("bn-condition:1");
        window.channel.onmessage = (e) => window.heard.push(e.data);
        window.ready = true;
        </script>
        """
        web.loadHTMLString("<html><body>\(script)</body></html>", baseURL: URL(string: "http://127.0.0.1:8150/report/"))
        for _ in 0..<200 {
            if (try? await web.evaluateJavaScript("window.ready === true")) as? Bool == true { return web }
            try await Task.sleep(for: .milliseconds(20))
        }
        Issue.record("page never loaded")
        return web
    }

    private func heard(_ web: WKWebView, within seconds: Double) async throws -> [String] {
        let deadline = Date().addingTimeInterval(seconds)
        while Date() < deadline {
            if let got = try? await web.evaluateJavaScript("window.heard") as? [String], !got.isEmpty { return got }
            try await Task.sleep(for: .milliseconds(20))
        }
        return []
    }

    @Test func windowsOnOneSessionHearEachOther() async throws {
        let store = WKWebsiteDataStore.nonPersistent()
        let writer = try await page(store)
        let reader = try await page(store)
        _ = try await writer.evaluateJavaScript("window.channel.postMessage('notebook')")
        #expect(try await heard(reader, within: 2) == ["notebook"])
        // A page never hears its own message.
        #expect(try await heard(writer, within: 0.2).isEmpty)
    }

    @Test func aWindowOnAnotherStoreHearsNothing() async throws {
        let writer = try await page(.nonPersistent())
        let island = try await page(.nonPersistent())
        _ = try await writer.evaluateJavaScript("window.channel.postMessage('notebook')")
        #expect(try await heard(island, within: 0.5).isEmpty)
    }
}
