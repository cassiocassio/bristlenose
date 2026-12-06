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
}
#endif
