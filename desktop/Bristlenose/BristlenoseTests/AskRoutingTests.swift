#if DEBUG
import Testing
@testable import Bristlenose

@MainActor
struct AskRoutingTests {
    @Test(arguments: [
        ("did anyone mention delivery dates?", "date"),
        ("how long did delivery take?", "duration"),
        ("did participants trust the researcher?", "moderator"),
        ("search the transcripts for delivery", "transcript"),
        ("did people mention the screen size?", "screens"),
    ])
    func unrelatedFactsAreNotSelected(question: String, wrong: String) {
        #expect(AskSession.factKind(question, tags: []) != wrong)
    }

    @Test func studyFactsRemainRecognised() {
        #expect(AskSession.factKind("how long was session 2?", tags: []) == "duration")
        #expect(AskSession.factKind("who moderated the sessions?", tags: []) == "moderator")
        #expect(AskSession.factKind("open p2's transcript", tags: []) == "transcript")
    }

    @Test func hiddenQuoteClearsOldAutocodeCountsWithoutBreakingToolPairs() {
        let history: [[String: Any]] = [
            ["role": "user", "content": "How many suggestions?"],
            ["role": "assistant", "content": [["type": "text", "text": "Three."],
                ["type": "tool_use", "id": "t1", "name": "get_autocode", "input": [:]]]],
            ["role": "user", "content": [["type": "tool_result", "tool_use_id": "t1", "content": "{\"pending\":3}"]]],
            ["role": "assistant", "content": [["type": "text", "text": "Three suggestions."]]],
        ]
        let clean = AskSession.redactAutocodeHistory(history)
        let toolCalls = clean[1]["content"] as? [[String: Any]] ?? []
        let results = clean[2]["content"] as? [[String: Any]] ?? []
        #expect(toolCalls.count == 1 && toolCalls[0]["id"] as? String == "t1")
        #expect(results.count == 1 && results[0]["tool_use_id"] as? String == "t1")
        #expect(!String(describing: clean).contains("pending\":3"))
        #expect(!String(describing: clean).contains("Three"))
    }
}
#endif
