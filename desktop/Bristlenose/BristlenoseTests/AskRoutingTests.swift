#if DEBUG
import Testing
import WebKit
@testable import Bristlenose

@MainActor
struct AskRoutingTests {
    @Test func discussionReferencesUseAppLabelsAndAccessibleFallbacks() {
        let question = AskRef(handle: "r7", raw: ["kind": "discussion_item", "label": "  Shopping habits  "])
        #expect(question.label == "Shopping habits")
        #expect(question.spokenLabel == "Shopping habits, discussion question")
        let section = AskRef(handle: "r8", raw: ["kind": "discussion_section", "label": "Experience"])
        #expect(section.label == "Experience")
        #expect(section.spokenLabel == "Experience, discussion section")
        let blankQuestion = AskRef(handle: "r9", raw: ["kind": "discussion_item", "label": "  \n  "])
        #expect(blankQuestion.label == "Discussion question")
        #expect(blankQuestion.spokenLabel == "Discussion question")
        let missingSection = AskRef(handle: "r10", raw: ["kind": "discussion_section"])
        #expect(missingSection.label == "Discussion section")
        #expect(missingSection.spokenLabel == "Discussion section")
    }

    @Test func screenReferencesUseNeutralTimeLabels() {
        let timed = AskRef(handle: "r7", raw: ["kind": "screen", "timecode": "  01:42  ", "screen": "opaque", "session": "s1"])
        #expect(timed.label == "Screen 01:42")
        #expect(timed.spokenLabel == "Screen 01:42")
        let missing = AskRef(handle: "r8", raw: ["kind": "screen"])
        #expect(missing.label == "Screen")
    }

    @Test func screenReferenceUsesTheNativeClickPathAndHonoursAvailability() async throws {
        let bridge = BridgeHandler()
        bridge.currentPath = "/report/screens/"
        bridge.screensLensAvailable = true
        let config = WKWebViewConfiguration()
        config.websiteDataStore = .nonPersistent()
        let web = WKWebView(frame: .zero, configuration: config)
        bridge.webView = web
        web.loadHTMLString("""
            <script>window.calls=[]; window.__bristlenoseAgent = {
              revealWithStatus: async (target) => { calls.push(target); return {id:'screens-ask-heading', cancelled:false}; }
            };</script>
            """, baseURL: nil)
        var ready = false
        for _ in 0..<100 {
            ready = (try? await web.callAsyncJavaScript("return !!window.__bristlenoseAgent", arguments: [:], in: nil, contentWorld: .page) as? Bool) ?? false
            if ready { break }
            try await Task.sleep(for: .milliseconds(50))
        }
        try #require(ready)
        let session = AskSession(bridge: bridge)
        let ref = AskRef(handle: "r7", raw: ["kind": "screen", "screen": "opaque", "session": "s2"])
        session.open(ref)
        var calls: [[String: Any]] = []
        for _ in 0..<100 {
            calls = (try? await web.callAsyncJavaScript("return window.calls", arguments: [:], in: nil, contentWorld: .page) as? [[String: Any]]) ?? []
            if !calls.isEmpty { break }
            try await Task.sleep(for: .milliseconds(50))
        }
        #expect(calls.count == 1)
        #expect(calls.first?["kind"] as? String == "screen")
        #expect(calls.first?["screen"] as? String == "opaque")
        #expect(calls.first?["session"] as? String == "s2")
        session.open(AskRef(handle: "r8", raw: ["kind": "screen", "screen": "opaque"]))
        try await Task.sleep(for: .milliseconds(150))
        calls = try #require(try await web.callAsyncJavaScript("return window.calls", arguments: [:], in: nil, contentWorld: .page) as? [[String: Any]])
        #expect(calls.count == 1)
        bridge.screensLensAvailable = false
        session.open(ref)
        try await Task.sleep(for: .milliseconds(150))
        calls = try #require(try await web.callAsyncJavaScript("return window.calls", arguments: [:], in: nil, contentWorld: .page) as? [[String: Any]])
        #expect(calls.count == 1)
    }

    @Test func talkShareComparesOnlyWithinEachSession() {
        let first: [String: Any] = ["session_number": 1, "available": true, "speakers": [
            ["code": "p1", "ref": "r1", "available": true, "percent_of_session": 40.0],
            ["code": "p2", "ref": "r2", "available": true, "percent_of_session": 60.0],
            ["code": "p3", "available": false, "percent_of_session": 0.0],
        ]]
        let second: [String: Any] = ["session_number": 2, "available": true, "speakers": [
            ["code": "p4", "ref": "r4", "available": true, "percent_of_session": 80.0],
        ]]
        let answer = AskSession.talkShareAnswer([second, first])
        #expect(answer.contains("[[r2]] (session 1) 60.0%, [[r1]] (session 1) 40.0%, [[r4]] (session 2) 80.0%"))
        #expect(answer.contains("Some speaking-time statistics are unavailable."))
        #expect(answer.contains("do not establish who spoke longest across sessions"))
        #expect(!AskSession.talkShareAnswer([first]).contains("across sessions"))
        let missing: [String: Any] = ["session_number": 3, "available": false, "speakers": [] as [[String: Any]]]
        #expect(AskSession.talkShareAnswer([missing]) == "Speaking-time statistics aren't available for these sessions.")
        #expect(AskSession.talkShareAnswer([second, missing]).contains("Some speaking-time statistics are unavailable."))
    }

    @Test func cancelledRevealNeverFallsBackToTranscript() {
        #expect(AskRevealOutcome(id: nil, cancelled: false).shouldOpenTranscriptFallback)
        #expect(!AskRevealOutcome(id: nil, cancelled: true).shouldOpenTranscriptFallback)
        #expect(!AskRevealOutcome(id: "q-p1-10", cancelled: false).shouldOpenTranscriptFallback)
    }

    @Test func openViewAcceptsTheReportLenses() {
        for tab in Tab.allCases {
            #expect(AskSession.askView(tab.rawValue) == tab)
            #expect(Tab.from(path: tab.route) == tab)
        }
        #expect(AskSession.askView("missing") == nil)
        #expect(AskSession.askView("/report/screens/") == nil)
    }

    @Test func navigationProbeUsesTheRealToolAndFailsClosedWithoutAReport() async {
        let session = AskSession(bridge: nil)
        let discussion = await session.navigationForProbe("discussion")
        #expect(discussion["error"] as? String == "Discussion could not be opened")
        let screens = await session.navigationForProbe("screens")
        #expect(screens["error"] as? String == "Screens could not be opened")
        let invalid = await session.navigationForProbe("missing")
        #expect(invalid["error"] as? String == "no view missing")
        #expect(!session.busy)
    }

    @Test func navigationHonoursWithheldLensesEvenOnTheirCurrentPath() async {
        let bridge = BridgeHandler()
        let session = AskSession(bridge: bridge)
        bridge.currentPath = "/report/screens/"
        bridge.screensLensAvailable = false
        let withheld = await session.navigationForProbe("screens")
        #expect(withheld["error"] as? String == "Screens could not be opened")
        bridge.screensLensAvailable = true
        let available = await session.navigationForProbe("screens")
        #expect(available["opened"] as? String == "screens")
        bridge.handleMessage(["type": "lens-availability", "lenses": ["screens": false]])
        let withheldDuringRun = await session.navigationForProbe("screens")
        #expect(withheldDuringRun["error"] as? String == "Screens could not be opened")
    }

    @Test func navigationRechecksAvailabilityAndPathAfterArrival() async {
        let bridge = BridgeHandler()
        bridge.currentPath = "/report/quotes/"
        bridge.screensLensAvailable = true
        let session = AskSession(bridge: bridge)
        let changes = Task { @MainActor in
            try? await Task.sleep(for: .milliseconds(10))
            bridge.currentPath = "/report/screens/"
            try? await Task.sleep(for: .milliseconds(150))
            bridge.screensLensAvailable = false
        }
        let unavailable = await session.navigationForProbe("screens")
        await changes.value
        #expect(unavailable["error"] as? String == "Screens could not be opened")

        bridge.screensLensAvailable = true
        bridge.currentPath = "/report/quotes/"
        let redirect = Task { @MainActor in
            try? await Task.sleep(for: .milliseconds(10))
            bridge.currentPath = "/report/screens/"
            try? await Task.sleep(for: .milliseconds(150))
            bridge.currentPath = "/report/quotes/"
        }
        let redirected = await session.navigationForProbe("screens")
        await redirect.value
        #expect(redirected["error"] as? String == "Screens could not be opened")
    }

    @Test func stoppingDuringNavigationDoesNotReportAnOpenLens() async {
        let bridge = BridgeHandler()
        bridge.currentPath = "/report/quotes/"
        bridge.screensLensAvailable = true
        let session = AskSession(bridge: bridge)
        let stop = Task { @MainActor in
            try? await Task.sleep(for: .milliseconds(10))
            bridge.currentPath = "/report/screens/"
            try? await Task.sleep(for: .milliseconds(150))
            session.stop()
        }
        let result = await session.navigationForProbe("screens")
        await stop.value
        #expect(result["opened"] == nil)
        #expect(!session.busy)
    }

    @Test func stoppedProbeDoesNotEndANewerNavigation() async {
        let bridge = BridgeHandler()
        bridge.currentPath = "/report/quotes/"
        bridge.screensLensAvailable = true
        let session = AskSession(bridge: bridge)
        let first = Task { @MainActor in await session.navigationForProbe("screens") }
        try? await Task.sleep(for: .milliseconds(10))
        bridge.currentPath = "/report/screens/"
        try? await Task.sleep(for: .milliseconds(150))
        session.stop()
        bridge.currentPath = "/report/quotes/"
        let second = Task { @MainActor in await session.navigationForProbe("screens") }
        _ = await first.value
        bridge.currentPath = "/report/screens/"
        let result = await second.value
        #expect(result["opened"] as? String == "screens")
        #expect(!session.busy)
    }

    #if canImport(FoundationModels)
    @Test @available(macOS 26.0, *)
    func inaccessibleLensesAreNotReportedAsOpen() async throws {
        let session = AskSession(bridge: nil)
        for fact in ["guide", "screens"] {
            let answer = try await session.factAnswer(fact, prompt: "", plan: [:], facts: .init(), turn: 1)
            #expect(answer.contains("couldn't be opened"))
            #expect(!answer.contains("open now"))
        }
    }
    #endif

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

    @Test func completedClaudeTurnKeepsPairsAndOnlyDrawnAnswer() {
        let session = AskSession(bridge: nil)
        let quote = "the secret words are all written right here"
        let drawn = session.renderForProbe("The secret words are all written right here [[r3]]", seen: [quote])
        let safe = AskSession.historyText(drawn)
        let history: [[String: Any]] = [
            ["role": "user", "content": "Earlier"],
            ["role": "assistant", "content": [["type": "text", "text": "Earlier answer"]]],
            ["role": "user", "content": "New question"],
            ["role": "assistant", "content": [["type": "text", "text": quote],
                ["type": "tool_use", "id": "tool1", "name": "search_quotes", "input": [:]]]],
            ["role": "user", "content": [["type": "tool_result", "tool_use_id": "tool1", "content": "{}"]]],
            ["role": "assistant", "content": [["type": "text", "text": quote]]],
        ]
        let result = AskSession.completedClaudeHistory(history, from: 2, answer: safe)
        let calls = result[3]["content"] as? [[String: Any]] ?? []
        let toolResults = result[4]["content"] as? [[String: Any]] ?? []
        let final = result[5]["content"] as? [[String: Any]] ?? []
        #expect((result[1]["content"] as? [[String: Any]])?.first?["text"] as? String == "Earlier answer")
        #expect(calls.count == 1 && calls[0]["id"] as? String == "tool1")
        #expect(toolResults.count == 1 && toolResults[0]["tool_use_id"] as? String == "tool1")
        #expect(final.first?["text"] as? String == safe)
        #expect(!String(describing: result).lowercased().contains(quote))
        #expect(safe.contains("[[r3]]"))
    }

    @Test func completedClaudeTurnNeverStoresEmptyAssistantText() {
        let messages: [[String: Any]] = [
            ["role": "user", "content": "question"],
            ["role": "assistant", "content": [["type": "text", "text": "raw"]]],
        ]
        let result = AskSession.completedClaudeHistory(messages, from: 0, answer: "  ")
        let blocks = result[1]["content"] as? [[String: Any]] ?? []
        #expect(blocks.first?["text"] as? String == "No answer.")
    }

    @Test func hiddenQuoteIsPurgedWithoutOrphaningToolCalls() {
        let history: [[String: Any]] = [
            ["role": "user", "content": "Show me quotes"],
            ["role": "assistant", "content": [["type": "text", "text": "private quoted words"],
                ["type": "tool_use", "id": "tool1", "name": "search_quotes", "input": ["refs": ["r7"], "ref": "r7"]]]],
            ["role": "user", "content": [["type": "tool_result", "tool_use_id": "tool1",
                "content": #"{"quotes":[{"quote_id":"q-p1-10","ref":"r7","text":"private quoted words"},{"quote_id":"q-p1-20","ref":"r8","text":"visible"}]}"#]]],
            ["role": "assistant", "content": [["type": "text", "text": "Found [[r7]]."]]],
        ]
        let clean = AskSession.purgeClaudeHistory(history, hidden: ["q-p1-10"], hiddenRefs: ["r7"])
        let call = (clean[1]["content"] as? [[String: Any]])?.first
        let result = (clean[2]["content"] as? [[String: Any]])?.first
        let final = (clean[3]["content"] as? [[String: Any]])?.first
        #expect(call?["id"] as? String == "tool1")
        #expect(result?["tool_use_id"] as? String == "tool1")
        #expect((result?["content"] as? String)?.contains("hidden_by_researcher") == true)
        #expect((result?["content"] as? String)?.contains("q-p1-20") == true)
        #expect(!String(describing: clean).contains("q-p1-10"))
        #expect(!String(describing: clean).contains("private quoted words"))
        #expect(final?["text"] as? String == "Earlier answer removed after a quote was hidden.")
        let inputDescription = String(describing: call?["input"])
        #expect(!inputDescription.contains("r7"))
    }

    @Test func sharedTurnContainsNoQuoteTextAndOnlyVisibleIssuedMarks() {
        let visible = AskRef(handle: "r7", raw: ["kind": "quote", "id": "q-p1-10", "participant": "p1", "timecode": "0:10"])
        let hidden = AskRef(handle: "r8", raw: ["kind": "quote", "id": "q-p1-20", "participant": "p1", "timecode": "0:20"])
        let offscreen = AskRef(handle: "r9", raw: ["kind": "quote", "id": "q-p1-40", "participant": "p1", "timecode": "0:40"])
        let duplicate = AskRef(handle: "r10", raw: ["kind": "quote", "id": "q-p1-10", "participant": "p1", "timecode": "0:10"])
        let quote = "the secret words are all written right here"
        var drawn = AskSession.Drawn()
        drawn.segments = [.text("The secret words are all written right here "), .ref(visible), .ref(hidden), .ref(offscreen)]
        let snapshot: [String: Any] = ["path": "/report/quotes/", "visible": ["q-p1-10", "q-p1-20"],
            "hiddenIds": ["q-p1-20"], "marked": ["q-p1-10", "q-p1-20", "q-p1-30", "q-p1-40"],
            "tokens": [["kind": "person", "mode": "said", "value": "p1"]], "query": quote]
        let turn = AskSession.makeSharedTurn(prompt: quote, drawn: drawn, snapshot: snapshot,
                                             refs: ["r7": visible, "r8": hidden, "r9": offscreen, "r10": duplicate], seenQuotes: [quote])
        #expect(!String(describing: turn).lowercased().contains(quote))
        #expect(turn.answer.contains("[[r7]]"))
        #expect(!turn.answer.contains("[[r8]]"))
        #expect(turn.answer.contains("[[r9]]"))
        #expect(turn.markedRefs.count == 1)
        #expect(["r7", "r10"].contains(turn.markedRefs[0]))
        let missingSnapshot = AskSession.makeSharedTurn(prompt: "question", drawn: drawn, snapshot: [:],
                                                        refs: ["r7": visible], seenQuotes: [quote])
        #expect(!missingSnapshot.answer.contains("[[r7]]"))
        let purged = AskSession.purgeSharedHistory([turn], hidden: ["q-p1-10"], hiddenRefs: ["r7", "r10"])
        #expect(purged[0].answer == "Earlier answer removed after a quote was hidden.")
        #expect(purged[0].markedRefs.isEmpty)
    }

    @Test func markedFollowUpsOnlyRecogniseUnambiguousCommands() {
        #expect(AskSession.markedFollowUp("Hide those") == .hide(participant: nil))
        #expect(AskSession.markedFollowUp("Could you hide those quotes from p3?") == .hide(participant: "p3"))
        #expect(AskSession.markedFollowUp("only p3's of those") == .narrow(participant: "p3"))
        #expect(AskSession.markedFollowUp("don't hide those") == nil)
        #expect(AskSession.markedFollowUp("why did people hide those?") == nil)
        #expect(AskSession.markedFollowUp("hide those except p3") == nil)
        #expect(AskSession.markedFollowUp("only p3's of those about price") == nil)
        #expect(AskSession.ambiguousMarkedFollowUp("hide those except p3"))
        #expect(AskSession.ambiguousMarkedFollowUp("only p3's of those about price"))
        #expect(AskSession.ambiguousMarkedFollowUp("don't hide those"))
        #expect(!AskSession.ambiguousMarkedFollowUp("hide those"))
        #expect(!AskSession.ambiguousMarkedFollowUp("why did people hide those?"))
    }

    @Test func markedFollowUpFailsClosedAndIntersectsCurrentEvidence() {
        let good = AskRef(handle: "r7", raw: ["kind": "quote", "id": "q-p1-10", "participant": "p1"])
        let duplicate = AskRef(handle: "r10", raw: ["kind": "quote", "id": "q-p1-10", "participant": "p1"])
        let hidden = AskRef(handle: "r8", raw: ["kind": "quote", "id": "q-p2-20", "participant": "p2"])
        let offscreen = AskRef(handle: "r9", raw: ["kind": "quote", "id": "q-p3-30", "participant": "p3"])
        let refs = ["r7": good, "r10": duplicate, "r8": hidden, "r9": offscreen]
        let snap: [String: Any] = ["marked": ["q-p1-10", "q-p2-20", "q-p3-30", "q-p4-40"],
            "visible": ["q-p1-10", "q-p2-20", "q-p4-40"], "hiddenIds": ["q-p2-20"]]
        let eligible = AskSession.eligibleMarkedRefs(snapshot: snap, refs: refs) ?? []
        #expect(eligible.count == 1 && eligible.first?.fields["id"] == "q-p1-10")
        #expect(AskSession.eligibleMarkedRefs(snapshot: ["marked": [], "visible": []], refs: refs) == nil)
        #expect(AskSession.eligibleMarkedRefs(snapshot: ["marked": [], "visible": [], "hiddenIds": []], refs: refs)?.isEmpty == true)
    }
}
#endif
