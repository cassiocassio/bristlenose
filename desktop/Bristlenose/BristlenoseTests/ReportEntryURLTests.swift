import Foundation
import Testing
@testable import Bristlenose

struct ReportEntryURLTests {
    @Test func addsTokenAndKeepsURLParts() {
        let original = URL(string: "http://127.0.0.1:18181/report/quotes/?filter=open#quote-1")!
        let result = ReportEntryURL.make(original, token: "abc_123-X")
        let components = URLComponents(url: result, resolvingAgainstBaseURL: false)!
        #expect(components.path == "/report/quotes/")
        #expect(components.fragment == "quote-1")
        #expect(components.queryItems == [
            URLQueryItem(name: "filter", value: "open"),
            URLQueryItem(name: "t", value: "abc_123-X"),
        ])
    }

    @Test(arguments: [nil, "not a token", "bad?token"])
    func leavesURLAloneWithoutAValidToken(token: String?) {
        let original = URL(string: "http://127.0.0.1:18181/report/?filter=open#quote-1")!
        #expect(ReportEntryURL.make(original, token: token) == original)
    }

    @Test func initialWebViewLoadUsesTheEntryURL() throws {
        let source = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
            .deletingLastPathComponent().appendingPathComponent("Bristlenose/WebView.swift")
        let text = try String(contentsOf: source, encoding: .utf8)
        let initial = try #require(text.components(separatedBy: "func makeNSView(context:").last?
            .components(separatedBy: "func updateNSView(").first)
        #expect(initial.contains("ReportEntryURL.make(url, token: authToken)"))
        #expect(initial.contains("webView.load(URLRequest(url: entryURL))"))
        let update = try #require(text.components(separatedBy: "func updateNSView(").last?
            .components(separatedBy: "func dismantleNSView(").first)
        #expect(update.contains("ReportEntryURL.make(url, token: authToken)"))
        #expect(update.contains("webView.load(URLRequest(url: entryURL))"))
    }
}
