import Foundation
import SQLite3
import Testing
@testable import Bristlenose

/// Get Info's readers (`GetInfoReaders.swift`): the call log, the run history
/// and timeline, the database facts, and the formats the tabs draw. Fixtures
/// are synthetic, in the Python writers' shapes (`bristlenose/llm/telemetry.py`,
/// `bristlenose/events.py`, `bristlenose/server/models.py`).
struct GetInfoReadersTests {

    // MARK: - The call log

    private static func call(_ run: String, _ stage: String, _ ts: String = "2026-11-21T10:46:00.000Z",
                             model: String = "claude-sonnet-4-6", inTok: Int = 100, outTok: Int = 10,
                             cost: Double? = 0.01, outcome: String = "ok") -> String {
        var o: [String: Any] = ["run_id": run, "stage": stage, "ts": ts, "gen_ai.request.model": model,
                                "gen_ai.system": "anthropic", "outcome": outcome,
                                "gen_ai.usage.input_tokens": inTok, "gen_ai.usage.output_tokens": outTok]
        if let cost { o["cost_usd_actual_estimate"] = cost }
        return String(data: try! JSONSerialization.data(withJSONObject: o), encoding: .utf8)!
    }

    @Test func runRowsFollowThePipelineAndFoldStagesAsTheRunReportsThem() {
        let calls = LLMCallsReader.parse([
            Self.call("r1", "s11b_discussion"),
            Self.call("r1", "s05b_identify_speakers"),
            Self.call("r1", "s10_quote_clustering", cost: 0.02),
            Self.call("r1", "s11_thematic_grouping", cost: 0.03),
            Self.call("r1", "s11c_discussion_classify"),
            Self.call("r0", "s09_quote_extraction"),               // an older run
            Self.call("elaboration-x", "serve_signal_elaboration"), // the report's, not the run's
            "not json",
        ])
        let rows = LLMCallsReader.runRows(calls, runId: "r1")
        #expect(rows.map(\.kind) == [.stage("speakers"), .stage("cluster"), .stage("discussion")])
        let cluster = rows[1]
        #expect(cluster.calls == 2)
        #expect(cluster.tokens == 220)
        #expect(abs((cluster.costUSD ?? 0) - 0.05) < 1e-9)
    }

    /// A call cut off at the deadline logs no tokens; the Usage pane says how
    /// many the sums leave out, as the CLI's run summary does.
    @Test func cutOffCallsAreTheRunsOwnCancelledCalls() {
        let calls = LLMCallsReader.parse([
            Self.call("r1", "s09_quote_extraction", inTok: 0, outTok: 0, cost: nil, outcome: "cancelled"),
            Self.call("r1", "s09_quote_extraction", inTok: 0, outTok: 0, cost: nil, outcome: "cancelled"),
            Self.call("r1", "s09_quote_extraction"),
            Self.call("r1", "s09_quote_extraction", outcome: "error"),
            Self.call("r0", "s09_quote_extraction", outcome: "cancelled"),        // an older run
            Self.call("r1", "serve_chat_lens", outcome: "cancelled"),             // the report's, not the run's
        ])
        #expect(LLMCallsReader.cancelledCalls(calls, runId: "r1") == 2)
    }

    @Test func theNoteIsForACompletedRunOnly() {
        var d = GetInfoData()
        d.cancelledCalls = 2
        d.runs = [RunRecord(runId: "r1", outcome: "completed")]
        #expect(d.notCountedCalls == 2)
        // A stop or a failure cancels calls too: not "stopped for running too long".
        for outcome in ["cancelled", "failed", nil] as [String?] {
            d.runs = [RunRecord(runId: "r1", outcome: outcome)]
            #expect(d.notCountedCalls == 0)
        }
    }

    @Test func anUnknownStageStillCountsAsOther() {
        let calls = LLMCallsReader.parse([Self.call("r1", "s99_future_stage", inTok: 5, outTok: 5)])
        let rows = LLMCallsReader.runRows(calls, runId: "r1")
        #expect(rows.map(\.kind) == [.other("s99_future_stage")])
        #expect(rows[0].tokens == 10)
    }

    @Test func aRowWithNoPriceShowsNoCostRatherThanZero() {
        let calls = LLMCallsReader.parse([Self.call("r1", "s09_quote_extraction", cost: nil)])
        #expect(LLMCallsReader.runRows(calls, runId: "r1")[0].costUSD == nil)
    }

    @Test func afterTheRunIsTheReportsSpendingSinceTheRunStarted() throws {
        let since = try #require(GetInfoFiles.parseDate("2026-11-21T10:45:00Z"))
        let calls = LLMCallsReader.parse([
            Self.call("e1", "serve_signal_elaboration", "2026-11-21T11:00:00Z"),
            Self.call("a1", "serve_autocode", "2026-11-21T11:01:00Z"),
            Self.call("a2", "serve_autocode_reapply", "2026-11-21T11:02:00Z"),
            Self.call("c1", "serve_chat_lens", "2026-11-21T11:03:00Z"),
            Self.call("c1", "serve_chat_lens_support", "2026-11-21T11:03:01Z"),
            Self.call("b1", "serve_codebook_candidates", "2026-11-21T11:04:00Z"),
            Self.call("e0", "serve_signal_elaboration", "2026-11-20T09:00:00Z"), // before this run
        ])
        let rows = LLMCallsReader.afterRunRows(calls, since: since)
        #expect(rows.map(\.kind) == [.signals, .autocode, .ask, .codebookBuilder])
        #expect(rows.map(\.calls) == [1, 2, 2, 1])
    }

    @Test func theModelShownIsTheOneTheRunUsedMost() {
        let calls = LLMCallsReader.parse([
            Self.call("r1", "s09_quote_extraction", model: "claude-sonnet-4-6"),
            Self.call("r1", "s05b_identify_speakers", model: "claude-sonnet-4-6"),
            Self.call("r1", "s08_topic_segmentation", model: "claude-haiku-4-5"),
        ])
        #expect(LLMCallsReader.models(calls, runId: "r1").first == "claude-sonnet-4-6")
        #expect(calls.first?.system == "anthropic")
    }

    /// Every stage the Python writes to the call log is one Get Info names: a
    /// pipeline stage in `stageMap`, or a serve stage `afterRunRows` sorts.
    /// Read from the Python source, so a new stage fails here, not on screen.
    @Test func everyStageThePythonWritesIsHandled() throws {
        let repo = URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent().deletingLastPathComponent()
            .deletingLastPathComponent().deletingLastPathComponent()
        let pkg = repo.appendingPathComponent("bristlenose")
        let files = try #require(FileManager.default.enumerator(at: pkg, includingPropertiesForKeys: nil))
        // `telemetry.stage("…")`, its argument on the next line, or a module
        // constant `TELEMETRY_…  = "…"` that the stage call takes. (`stage=` on
        // a SessionFailure is a manifest stage, not a call-log one.)
        let pattern = try NSRegularExpression(
            pattern: #"(?:telemetry\.stage\(\s*|TELEMETRY_[A-Z_]+\s*=\s*)"((?:s\d+[a-z]?|serve)_[a-z_]+)""#)
        var found: Set<String> = []
        for case let url as URL in files where url.pathExtension == "py" && !url.path.contains("/tests/") {
            guard let text = try? String(contentsOf: url, encoding: .utf8) else { continue }
            for m in pattern.matches(in: text, range: NSRange(text.startIndex..., in: text)) {
                if let r = Range(m.range(at: 1), in: text) { found.insert(String(text[r])) }
            }
        }
        #expect(found.isSuperset(of: ["s05b_identify_speakers", "s11c_discussion_classify", "serve_signal_elaboration"]),
                "the source scan missed a known stage, so it would miss a new one")
        let serveHandled: Set<String> = ["serve_signal_elaboration", "serve_autocode", "serve_autocode_reapply",
                                         "serve_chat_lens", "serve_chat_lens_support",
                                         "serve_codebook_synthesize", "serve_codebook_candidates"]
        for stage in found.sorted() {
            if stage.hasPrefix("serve_") {
                #expect(serveHandled.contains(stage), "serve stage \(stage) has no Usage row")
            } else {
                #expect(LLMCallsReader.stageMap[stage] != nil, "pipeline stage \(stage) has no Usage row")
            }
        }
    }

    // MARK: - The run history and timeline

    private static let runLines = [
        #"{"event":"run_started","kind":"run","run_id":"old","started_at":"2026-11-20T09:00:00Z"}"#,
        #"{"event":"run_completed","kind":"run","run_id":"old","started_at":"2026-11-20T09:00:00Z","ended_at":"2026-11-20T09:05:00Z","outcome":"completed","input_tokens":1000,"output_tokens":100,"cost_usd_estimate":0.5}"#,
        #"{"event":"run_started","kind":"run","run_id":"new","started_at":"2026-11-21T10:45:00Z"}"#,
        #"{"event":"run_progress","kind":"run","run_id":"new","started_at":"2026-11-21T10:45:00Z","stage":null,"elapsed_seconds":1.2}"#,
        #"{"event":"run_progress","kind":"run","run_id":"new","started_at":"2026-11-21T10:45:00Z","stage":"transcribe","elapsed_seconds":64}"#,
        #"{"event":"run_progress","kind":"run","run_id":"new","started_at":"2026-11-21T10:45:00Z","stage":"transcribe","elapsed_seconds":120}"#,
        #"{"event":"run_progress","kind":"run","run_id":"new","started_at":"2026-11-21T10:45:00Z","stage":null,"sessions_readable":1,"elapsed_seconds":130}"#,
        #"{"event":"run_progress","kind":"run","run_id":"new","started_at":"2026-11-21T10:45:00Z","stage":"quotes","elapsed_seconds":266}"#,
        #"{"event":"run_failed","kind":"run","run_id":"new","started_at":"2026-11-21T10:45:00Z","ended_at":"2026-11-21T10:53:10Z","outcome":"failed","cause":{"category":"quota","message":"out of credit","provider":"anthropic"}}"#,
    ]

    @Test func runsAreReadOldestFirstWithTheirOutcomes() {
        let (runs, _) = RunHistoryReader.parse(Self.runLines)
        #expect(runs.map(\.runId) == ["old", "new"])
        #expect(runs[0].outcome == "completed")
        #expect(runs[0].duration == 300)
        #expect(runs[0].inputTokens == 1000)
        #expect(runs[1].outcome == "failed")
        #expect(runs[1].duration == 490)
    }

    @Test func theTimelineIsTheNewestRunsAndSkipsUnnamedProgressLines() {
        let (_, spans) = RunHistoryReader.parse(Self.runLines)
        #expect(spans.map(\.stage) == ["prepare", "transcribe", "quotes"])
        #expect(spans[0].end == 64)
        #expect(spans[1].start == 64 && spans[1].end == 266)
        #expect(spans[2].end == 490, "the last stage runs to the run's end")
        #expect(spans[2].usesAI && !spans[1].usesAI)
    }

    @Test func aRestoredReportIsOlderOnlyWhenTheFailedAttemptAnalysedNothing() {
        var d = GetInfoData()
        d.runs = RunHistoryReader.parse(Self.runLines).runs
        #expect(d.reportIsOlder)
        d.runs.removeFirst()
        #expect(!d.reportIsOlder, "with no complete run there is no older report")
    }

    @Test func theAnalysisFigureIsTheTerminusWhenThereIsOne() {
        var d = GetInfoData()
        d.runs = Array(RunHistoryReader.parse(Self.runLines).runs.prefix(1))
        d.runRows = [UsageRow(kind: .stage("quotes"), inputTokens: 1, outputTokens: 1, calls: 1, costUSD: 9)]
        #expect(d.analysisTokens == 1100)
        #expect(d.analysisCost == 0.5)
    }

    // MARK: - The database

    private static func exec(_ db: OpaquePointer?, _ sql: String) {
        var err: UnsafeMutablePointer<CChar>?
        if sqlite3_exec(db, sql, nil, nil, &err) != SQLITE_OK {
            Issue.record("sqlite: \(err.map { String(cString: $0) } ?? "?")")
            sqlite3_free(err)
        }
    }

    @Test func databaseFactsAreTheReportProjectsOnly() throws {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent("bn-getinfo-\(UUID().uuidString)")
        let dot = root.appendingPathComponent("bristlenose-output/.bristlenose")
        try FileManager.default.createDirectory(at: dot, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: root) }
        var db: OpaquePointer?
        try #require(sqlite3_open(dot.appendingPathComponent("bristlenose.db").path, &db) == SQLITE_OK)
        Self.exec(db, """
        CREATE TABLE sessions (id INTEGER PRIMARY KEY, project_id INTEGER, duration_seconds REAL, session_date TEXT);
        CREATE TABLE session_speakers (id INTEGER PRIMARY KEY, session_id INTEGER, person_id INTEGER, speaker_code TEXT, speaker_role TEXT);
        CREATE TABLE source_files (id INTEGER PRIMARY KEY, session_id INTEGER, file_type TEXT, path TEXT, duration_seconds REAL);
        CREATE TABLE quotes (id INTEGER PRIMARY KEY, project_id INTEGER);
        CREATE TABLE quote_edits (id INTEGER PRIMARY KEY, quote_id INTEGER, edited_at TEXT);
        CREATE TABLE heading_edits (id INTEGER PRIMARY KEY, project_id INTEGER, edited_at TEXT);
        CREATE TABLE quote_states (id INTEGER PRIMARY KEY, quote_id INTEGER, hidden_at TEXT, starred_at TEXT);
        CREATE TABLE quote_tags (id INTEGER PRIMARY KEY, quote_id INTEGER, created_at TEXT);
        CREATE TABLE deleted_badges (id INTEGER PRIMARY KEY, quote_id INTEGER, deleted_at TEXT);
        CREATE TABLE hidden_tag_groups (id INTEGER PRIMARY KEY, project_id INTEGER, hidden_at TEXT);
        INSERT INTO sessions VALUES (1, 1, 2273, '2026-09-27 10:35:00'), (2, 1, 1092, '2026-05-09 12:00:00'),
                                    (9, 2, 9999, '2020-01-01 00:00:00');
        INSERT INTO session_speakers VALUES (1, 1, 7, 'p1', 'participant'), (2, 2, 7, 'p1', 'participant'),
                                            (3, 2, NULL, 'p2', 'participant'), (4, 1, NULL, 'm1', 'researcher');
        INSERT INTO source_files VALUES (1, 1, 'video', '/x/b session.mp4', 2273), (2, 2, 'subtitle_vtt', '/x/a.vtt', NULL),
                                        (3, 9, 'video', '/other/z.mp4', 1), (4, 1, 'subtitle_vtt', '/x/b session.vtt', NULL);
        INSERT INTO quotes VALUES (1, 1), (2, 2);
        INSERT INTO quote_edits VALUES (1, 1, '2026-11-21 13:28:00');
        INSERT INTO quote_tags VALUES (1, 1, '2026-11-22 08:00:00'), (2, 2, '2026-12-01 00:00:00');
        """)
        sqlite3_close(db)

        let f = GetInfoDB.read(dbURL: dot.appendingPathComponent("bristlenose.db"), shmIsMaintained: { _ in false })
        #expect(f.sessionCount == 2)
        #expect(f.participantCount == 2, "one person in two sessions is one participant; the moderator is not one")
        #expect(f.totalDuration == 3365)
        #expect(f.firstInterview == GetInfoFiles.parseDate("2026-05-09 12:00:00"))
        #expect(f.lastEdited == GetInfoFiles.parseDate("2026-11-22 08:00:00"), "a tag is an edit; the other project's is not")
        #expect(f.editedKnown)
        #expect(f.recordings.map(\.name) == ["a.vtt", "b session.mp4"],
                "a subtitle beside its video is a sidecar; a session with only a transcript lists it")
        #expect(f.recordings[0].isTranscript && !f.recordings[1].isTranscript)
        #expect(f.recordings[0].duration == 1092, "a transcript takes its session's length")
    }

    @Test func recordingsThatShareAFileNameShowTheirFolders() {
        let r: [GetInfoDBFacts.Recording] = [
            .init(path: "/s/2026-10-22 09.51.39 Martin's Zoom Meeting/zoom_0.mp4", duration: nil, isTranscript: false),
            .init(path: "/s/2026-10-23 14.02.10 Martin's Zoom Meeting/zoom_0.mp4", duration: nil, isTranscript: false),
            .init(path: "/s/p3 kitchen.mp4", duration: nil, isTranscript: false),
        ]
        let n = GetInfoDBFacts.displayNames(r)
        #expect(n[r[0].id] == "2026-10-22 09.51.39 Martin's Zoom Meeting")
        #expect(n[r[1].id] == "2026-10-23 14.02.10 Martin's Zoom Meeting")
        #expect(n[r[2].id] == "p3 kitchen.mp4", "a name nobody shares stays the file's own")
    }

    @Test func aStageThatComesBackIsTwoSpans() {
        let spans = RunHistoryReader.timeline(marks: [("download", 0), ("transcribe", 10), ("download", 20), ("transcribe", 30)], end: 40)
        #expect(Set(spans.map(\.id)).count == spans.count)
    }

    @Test func noDatabaseIsNoFactsNotAnError() {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent("bn-getinfo-none-\(UUID().uuidString)")
        #expect(GetInfoDB.read(projectRoot: root) == .empty)
    }

    // MARK: - Formats

    @Test func claudeModelIdsReadAsTheirProductNames() {
        #expect(GetInfoFormat.model("claude-sonnet-4-6") == "Sonnet 4.6")
        #expect(GetInfoFormat.model("claude-opus-4-1-20250805") == "Opus 4.1")
        #expect(GetInfoFormat.model("gpt-5.6-terra") == "gpt-5.6-terra")
    }

    @Test func theTimeAxisStepsOnClockValues() {
        #expect(GetInfoPerformancePane.axis(for: 564).max == 600, "a finished 9 min 24 s sits on 10 min")
        #expect(GetInfoPerformancePane.axis(for: 564, live: true).max == 900, "live, past 90% of 10 min")
        #expect(GetInfoPerformancePane.axis(for: 700).max == 900, "10 then 15, never 20")
        #expect(GetInfoPerformancePane.axis(for: 1000).max == 1200)
        #expect(GetInfoPerformancePane.axis(for: 900).step == 300)
    }

    @Test func recordingLengthsReadAsAClock() {
        #expect(GetInfoFormat.clock(2273) == "37:53")
        #expect(GetInfoFormat.clock(3730) == "1:02:10")
    }
}
