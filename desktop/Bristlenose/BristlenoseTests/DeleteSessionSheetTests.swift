import Foundation
import Testing
@testable import Bristlenose

/// Delete Session's native sheet (docs/design-delete-session.md): what it says, from the serve's
/// preview. The view itself is the sibling of `ReAnalyseConfirmSheet`; the decisions are here.
@Suite("Delete Session sheet")
struct DeleteSessionSheetTests {
    private func preview(files: [DeletionPreview.File] = [.init(path: "s2.mov", added_later: false)],
                         loss: DeletionPreview.Loss? = nil) -> DeletionPreview {
        DeletionPreview(session_id: "s2", session_number: 2, project_name: "Study", quotes: 4,
                        loss: loss, files: files, refusal: nil, digest: "d")
    }

    @Test func lossLinesLeaveOutZeroesInTheReAnalyseOrder() {
        let loss = DeletionPreview.Loss(edited_quotes: 0, tags: 3, starred_quotes: 1, renamed_speakers: 0,
                                        hidden_quotes: 2, transcript_edits: 0, speaker_picks: 0,
                                        removed_badges: 0)
        let lines = DeleteSessionWording.lossLines(loss) { "\($0.split(separator: ".").last!):\($1)" }
        #expect(lines == ["tags:3", "starred:1", "hiddenQuotes:2"])
    }

    @Test func withNoFilesLeftTheBodyPromisesNoMove() {
        #expect(DeleteSessionWording.bodyKey(preview()) == "common.sessions.deleteSessionBody")
        #expect(DeleteSessionWording.bodyKey(preview(files: [])) == "common.sessions.deleteSessionBodyNoFiles")
    }

    /// Only a session id the serve writes ever reaches a URL.
    @Test func onlyASessionIDReachesTheRequest() {
        #expect(SessionDeletionAPI.isSessionID("s12"))
        for bad in ["", "s0", "s01", "p1", "s1/../x", "s1?x=1", "S1"] {
            #expect(!SessionDeletionAPI.isSessionID(bad), "\(bad)")
        }
    }

    /// The serve's preview decodes as the route writes it (bristlenose/server/routes/session_deletion.py),
    /// with a null loss when the database couldn't be counted.
    @Test func thePreviewDecodesTheRoutesShape() throws {
        let json = """
        {"session_id":"s2","session_number":2,"project_name":"Study","quotes":4,"loss":null,
         "files":[{"path":"a.mov","added_later":true}],"last_session":false,"refusal":null,"digest":"abc"}
        """
        let p = try JSONDecoder().decode(DeletionPreview.self, from: Data(json.utf8))
        #expect(p.loss == nil && p.files == [.init(path: "a.mov", added_later: true)] && p.digest == "abc")
    }

    /// A refusal's code picks its sentence; a code with none, or no code, says the one line.
    /// `t` stands in for `I18n.t`, which returns the key itself on a miss.
    @Test func aRefusalSaysWhyAndAnUnknownCodeFallsBack() {
        let table = [
            "common.sessions.deleteSessionNotDeleted": "Session {{number}} wasn’t deleted",
            "common.sessions.deleteSessionWhy.run_in_progress": "The study is being analysed.",
            "common.sessions.deleteSessionFailed": "Session {{number}} wasn’t deleted. Nothing was changed.",
        ]
        let t: (String, [String: String]) -> String = { key, vars in
            vars.reduce(table[key] ?? key) { $0.replacingOccurrences(of: "{{\($1.key)}}", with: $1.value) }
        }
        let run = DeleteSessionWording.failure(number: 6, code: "run_in_progress", t: t)
        #expect(run.title == "Session 6 wasn’t deleted" && run.message == "The study is being analysed.")
        for code in ["no_such_code", nil] as [String?] {
            let words = DeleteSessionWording.failure(number: 6, code: code, t: t)
            #expect(words.title == "Session 6 wasn’t deleted. Nothing was changed." && words.message == nil)
        }
    }

    /// A refused or failed POST carries its reason as FastAPI's `detail`.
    @Test func theFailureCodeIsTheAnswersDetail() {
        #expect(SessionDeletionAPI.failureCode(Data(#"{"detail":"files_changed"}"#.utf8)) == "files_changed")
        #expect(SessionDeletionAPI.failureCode(Data("not json".utf8)) == nil)
        #expect(SessionDeletionAPI.failureCode(Data(#"{"detail":[{"loc":"x"}]}"#.utf8)) == nil)
    }
}
