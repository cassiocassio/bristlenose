import SwiftUI
import WebKit

/// The page: a WKWebView loading page.html from the bundle. The page reports
/// its own drag events through the `spike` message handler into the shared log.
struct PageView: NSViewRepresentable {
    func makeCoordinator() -> Coordinator { Coordinator() }

    func makeNSView(context: Context) -> WKWebView {
        let config = WKWebViewConfiguration()
        config.userContentController.add(context.coordinator, name: "spike")
        let web = WKWebView(frame: .zero, configuration: config)
        web.isInspectable = true
        if let url = Bundle.main.url(forResource: "page", withExtension: "html") {
            web.loadFileURL(url, allowingReadAccessTo: url.deletingLastPathComponent())
        }
        let types = web.registeredDraggedTypes.map(\.rawValue)
        spikeLog("WKWebView registeredDraggedTypes (\(types.count)): \(types.joined(separator: ", "))")
        return web
    }

    func updateNSView(_ nsView: WKWebView, context: Context) {}

    final class Coordinator: NSObject, WKScriptMessageHandler {
        func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage) {
            let text = (message.body as? String) ?? "\(message.body)"
            MainActor.assumeIsolated { spikeLog("page: \(text)") }
        }
    }
}
