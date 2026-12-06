import Foundation
import Testing
@testable import Bristlenose

struct ReportEntryURLTests {
    @Test func addsTokenAndKeepsURLParts() {
        let original = URL(string: "http://127.0.0.1:8484/report/quotes/?filter=open#quote-1")!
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
        let original = URL(string: "http://127.0.0.1:8484/report/?filter=open#quote-1")!
        #expect(ReportEntryURL.make(original, token: token) == original)
    }
}
