import Foundation
import SQLite3
import os

private let log = Logger(subsystem: "app.bristlenose", category: "get-info")

// MARK: PII — file names read here may identify participants. They stay in the
// view; never log a basename, a path or a call record's content. The call log
// (`llm-calls.jsonl`) is read for sums only: stage, model, token counts, cost.

/// Get Info's readers: the project's own files and database, read directly, as
/// the sidebar reads them (`EventLogReader`, `SourceFilesReader`). No serve
/// endpoint: Get Info opens from any row, and a serve usually runs only for the
/// open study. Spec: `docs/mockups/project-get-info.html`; plan:
/// `docs/design-project-get-info.md`.
enum GetInfoFiles {
    static func bristlenoseDir(projectRoot: URL) -> URL {
        projectRoot
            .appendingPathComponent("bristlenose-output", isDirectory: true)
            .appendingPathComponent(".bristlenose", isDirectory: true)
    }

    /// The last `maxBytes` of a file, split into whole lines. A file longer than
    /// the cap loses its oldest lines (the first, partial one is dropped), which
    /// costs only runs older than the newest few: Get Info describes the newest.
    static func tailLines(url: URL, maxBytes: Int = 8 << 20) -> [Substring] {
        guard let handle = try? FileHandle(forReadingFrom: url) else { return [] }
        defer { try? handle.close() }
        let size = (try? handle.seekToEnd()) ?? 0
        let start = size > UInt64(maxBytes) ? size - UInt64(maxBytes) : 0
        guard (try? handle.seek(toOffset: start)) != nil,
              let data = try? handle.readToEnd(),
              let text = String(data: data, encoding: .utf8) else { return [] }
        var lines = text.split(separator: "\n", omittingEmptySubsequences: true)
        if start > 0, !lines.isEmpty { lines.removeFirst() }
        return lines
    }

    /// ISO 8601 with or without fractional seconds, with or without a zone
    /// (pipeline events), or SQLite's `YYYY-MM-DD HH:MM:SS[.ffffff]` (UTC).
    static func parseDate(_ raw: String?) -> Date? {
        guard var s = raw?.trimmingCharacters(in: .whitespaces), !s.isEmpty else { return nil }
        if let d = EventLogReader.parseISO8601(s) { return d }
        s = s.replacingOccurrences(of: " ", with: "T")
        if !s.hasSuffix("Z"), !s.contains("+"), s.count <= 26 { s += "Z" }
        return EventLogReader.parseISO8601(s)
    }
}

// MARK: - The call log

/// One line of `llm-calls.jsonl`, reduced to what Get Info sums.
struct LLMCallRecord: Equatable {
    let ts: Date?
    let runId: String
    let stage: String
    let model: String?
    /// The provider, as Python's config id ("anthropic", "openai" …).
    let system: String?
    let inputTokens: Int
    let outputTokens: Int
    /// nil when the model has no price on record (an Azure deployment, a local model).
    let costUSD: Double?
    /// The call was cut off before it answered (`outcome: "cancelled"`): in a
    /// completed run, a quote pass stopped at its deadline. It logged no
    /// tokens, so the sums leave it out though the provider may bill it.
    var cancelled = false
}

/// A Usage row: one shipped stage (or a post-run job) and its sums.
struct UsageRow: Equatable, Identifiable {
    enum Kind: Equatable { case stage(String), signals, autocode, ask, codebookBuilder, other(String) }
    let kind: Kind
    var model: String?
    var inputTokens = 0
    var outputTokens = 0
    var calls = 0
    /// nil when no call in the row had a price; a partial sum is still shown,
    /// because a row priced for some calls is better than a dash.
    var costUSD: Double?

    var id: String {
        switch kind {
        case .stage(let s): return "stage.\(s)"
        case .signals: return "signals"
        case .autocode: return "autocode"
        case .ask: return "ask"
        case .codebookBuilder: return "codebookBuilder"
        case .other(let s): return "other.\(s)"
        }
    }
    var tokens: Int { inputTokens + outputTokens }

    mutating func add(_ c: LLMCallRecord) {
        inputTokens += c.inputTokens
        outputTokens += c.outputTokens
        calls += 1
        if let cost = c.costUSD { costUSD = (costUSD ?? 0) + cost }
        if model == nil { model = c.model }
    }
}

enum LLMCallsReader {
    static let filename = "llm-calls.jsonl"

    /// Call-log `stage` → the progress stage id whose shipped verb names it
    /// (`desktop.chrome.pipeline.stage.<id>`). Several pipeline stages fold
    /// into one row where the run reports them as one (themes are clustering
    /// plus grouping; the discussion guide is matching plus classifying).
    /// Pinned against what the Python writes by `GetInfoReadersTests`.
    static let stageMap: [String: String] = [
        "s05b_identify_speakers": "speakers",
        "s08_topic_segmentation": "topics",
        "s09_quote_extraction": "quotes",
        "s10_quote_clustering": "cluster",
        "s11_thematic_grouping": "cluster",
        "s11b_discussion": "discussion",
        "s11c_discussion_classify": "discussion",
    ]
    /// The order rows appear in: the pipeline's.
    static let stageOrder = ["transcribe", "speakers", "pii", "topics", "quotes", "cluster", "discussion"]

    static func read(projectRoot: URL) -> [LLMCallRecord] {
        let url = GetInfoFiles.bristlenoseDir(projectRoot: projectRoot).appendingPathComponent(filename)
        return parse(GetInfoFiles.tailLines(url: url))
    }

    static func parse<S: StringProtocol>(_ lines: [S]) -> [LLMCallRecord] {
        lines.compactMap { line in
            guard let data = String(line).data(using: .utf8),
                  let o = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any],
                  let runId = o["run_id"] as? String,
                  let stage = o["stage"] as? String else { return nil }
            func int(_ k: String) -> Int { (o[k] as? NSNumber)?.intValue ?? 0 }
            return LLMCallRecord(
                ts: GetInfoFiles.parseDate(o["ts"] as? String),
                runId: runId,
                stage: stage,
                model: (o["gen_ai.request.model"] as? String) ?? (o["gen_ai.response.model"] as? String),
                system: o["gen_ai.system"] as? String,
                inputTokens: int("gen_ai.usage.input_tokens"),
                outputTokens: int("gen_ai.usage.output_tokens"),
                costUSD: (o["cost_usd_actual_estimate"] as? NSNumber)?.doubleValue,
                cancelled: (o["outcome"] as? String) == "cancelled")
        }
    }

    /// The run's own calls cut off before they answered, which its sums leave
    /// out. The serve's calls are not the run's, as in `runRows`.
    static func cancelledCalls(_ calls: [LLMCallRecord], runId: String) -> Int {
        calls.filter { $0.runId == runId && $0.cancelled && !$0.stage.hasPrefix("serve_") }.count
    }

    /// The run's own rows, in pipeline order. A stage the map does not know
    /// still counts: it becomes an `.other` row, so a cost is never dropped.
    static func runRows(_ calls: [LLMCallRecord], runId: String) -> [UsageRow] {
        var rows: [String: UsageRow] = [:]
        var others: [String: UsageRow] = [:]
        for c in calls where c.runId == runId && !c.stage.hasPrefix("serve_") {
            if let id = stageMap[c.stage] {
                rows[id, default: UsageRow(kind: .stage(id))].add(c)
            } else {
                others[c.stage, default: UsageRow(kind: .other(c.stage))].add(c)
            }
        }
        return stageOrder.compactMap { rows[$0] } + others.keys.sorted().compactMap { others[$0] }
    }

    /// The report's own spending since `since` (the newest run's start):
    /// Signals and AutoCode, and anything else the serve spent, which counts in
    /// the total as `.other`. These carry their own run ids, so time decides.
    static func afterRunRows(_ calls: [LLMCallRecord], since: Date) -> [UsageRow] {
        var signals = UsageRow(kind: .signals), autocode = UsageRow(kind: .autocode)
        var ask = UsageRow(kind: .ask), builder = UsageRow(kind: .codebookBuilder)
        var others: [String: UsageRow] = [:]
        for c in calls where c.stage.hasPrefix("serve_") {
            guard let ts = c.ts, ts >= since else { continue }
            switch c.stage {
            case "serve_signal_elaboration": signals.add(c)
            case "serve_autocode", "serve_autocode_reapply": autocode.add(c)
            case "serve_chat_lens", "serve_chat_lens_support": ask.add(c)
            case "serve_codebook_synthesize", "serve_codebook_candidates": builder.add(c)
            default: others[c.stage, default: UsageRow(kind: .other(c.stage))].add(c)
            }
        }
        return [signals, autocode, ask, builder].filter { $0.calls > 0 } + others.keys.sorted().compactMap { others[$0] }
    }

    /// The models the run used, most-used first. Get Info shows the first.
    static func models(_ calls: [LLMCallRecord], runId: String) -> [String] {
        var count: [String: Int] = [:]
        for c in calls where c.runId == runId { if let m = c.model { count[m, default: 0] += 1 } }
        return count.sorted { $0.value != $1.value ? $0.value > $1.value : $0.key < $1.key }.map(\.key)
    }
}

// MARK: - The run history and timeline

/// One attempt, from its `run_started` line and its terminus (if it has one).
struct RunRecord: Equatable {
    let runId: String
    /// "run", "analyze" or "transcribe-only" (`events.KindEnum`).
    var kind: String = "run"
    var started: Date?
    var ended: Date?
    /// "completed" / "failed" / "cancelled", nil while running or stranded.
    var outcome: String?
    var cause: EventLogReader.Cause?
    var summary: PipelineSummary?
    var inputTokens: Int?
    var outputTokens: Int?
    var costUSD: Double?

    var duration: TimeInterval? {
        guard let started, let ended else { return nil }
        return max(0, ended.timeIntervalSince(started))
    }
}

/// A stage on the timeline, in seconds from the run's start.
struct StageSpan: Equatable, Identifiable {
    /// A progress stage id (`desktop.chrome.pipeline.stage.<id>`), or
    /// `prepare` for the unnamed opening stretch.
    let stage: String
    let start: Double
    let end: Double
    var duration: Double { max(0, end - start) }
    /// A stage can come back after another (a download between transcriptions).
    var id: String { "\(stage)@\(start)" }
    /// Stages that call the AI provider; the rest run on this Mac.
    var usesAI: Bool { ["speakers", "topics", "quotes", "cluster", "discussion"].contains(stage) }
}

enum RunHistoryReader {
    private struct Progress: Decodable {
        let event: String
        let runId: String
        let stage: String?
        let elapsedSeconds: Double?
        enum CodingKeys: String, CodingKey {
            case event, stage
            case runId = "run_id"
            case elapsedSeconds = "elapsed_seconds"
        }
    }

    static func read(projectRoot: URL) -> (runs: [RunRecord], timeline: [StageSpan]) {
        let url = GetInfoFiles.bristlenoseDir(projectRoot: projectRoot).appendingPathComponent(EventLogReader.filename)
        return parse(GetInfoFiles.tailLines(url: url))
    }

    /// Runs oldest first, and the newest run's stage timeline.
    static func parse<S: StringProtocol>(_ lines: [S]) -> (runs: [RunRecord], timeline: [StageSpan]) {
        var runs: [RunRecord] = []
        var index: [String: Int] = [:]
        var marks: [String: [(String, Double)]] = [:]
        var lastElapsed: [String: Double] = [:]
        let decoder = JSONDecoder()
        for line in lines {
            guard let data = String(line).data(using: .utf8),
                  let p = try? decoder.decode(Progress.self, from: data) else { continue }
            if p.event == "run_progress" {
                if let el = p.elapsedSeconds {
                    lastElapsed[p.runId] = max(lastElapsed[p.runId] ?? 0, el)
                    if let st = p.stage { marks[p.runId, default: []].append((st, el)) }
                }
                continue
            }
            guard let e = try? decoder.decode(EventLogReader.Event.self, from: data) else { continue }
            if index[e.runId] == nil {
                index[e.runId] = runs.count
                runs.append(RunRecord(runId: e.runId, kind: e.kind, started: GetInfoFiles.parseDate(e.startedAt)))
            }
            let i = index[e.runId]!
            if ["run_completed", "run_failed", "run_cancelled"].contains(e.event) {
                runs[i].ended = GetInfoFiles.parseDate(e.endedAt)
                runs[i].outcome = e.outcome ?? String(e.event.dropFirst(4))
                runs[i].cause = e.cause
                runs[i].summary = e.summary
                runs[i].inputTokens = e.inputTokens
                runs[i].outputTokens = e.outputTokens
                runs[i].costUSD = e.costUsdEstimate
            }
        }
        guard let newest = runs.last else { return ([], []) }
        let end = newest.duration ?? lastElapsed[newest.runId] ?? 0
        return (runs, timeline(marks: marks[newest.runId] ?? [], end: end))
    }

    /// A port of `run_inspector.reconstruct_stages`: a stage runs from its
    /// first progress line until the next distinct stage's, the last until the
    /// run's end. The stretch before the first named stage (reading the files,
    /// extracting audio) is `prepare`.
    static func timeline(marks: [(String, Double)], end: Double) -> [StageSpan] {
        var bounds: [(String, Double)] = []
        for m in marks where bounds.last?.0 != m.0 { bounds.append(m) }
        guard !bounds.isEmpty else { return [] }
        let stop = max(end, bounds.last!.1)
        var spans: [StageSpan] = []
        if bounds[0].1 > 1 { spans.append(StageSpan(stage: "prepare", start: 0, end: bounds[0].1)) }
        for (i, b) in bounds.enumerated() {
            let next = i + 1 < bounds.count ? bounds[i + 1].1 : stop
            spans.append(StageSpan(stage: b.0, start: b.1, end: max(b.1, next)))
        }
        return spans
    }
}

// MARK: - The database

/// What Get Info reads from `bristlenose.db`, all for the report's project row.
struct GetInfoDBFacts: Equatable {
    struct Recording: Equatable, Identifiable {
        /// Keyed by path: two sessions' folders may each hold a `video.mp4`.
        let path: String
        let duration: Double?
        let isTranscript: Bool
        var name: String { (path as NSString).lastPathComponent }
        var id: String { path }
        /// The containing folder's name: what tells apart recordings that share
        /// a file name (Zoom saves every local recording as `zoom_0.mp4`, each
        /// in a folder named for its meeting).
        var folder: String { ((path as NSString).deletingLastPathComponent as NSString).lastPathComponent }
    }

    /// The name each recording shows in Get Info: its file name, or, where
    /// two or more recordings share that name, its folder's name.
    static func displayNames(_ recordings: [Recording]) -> [String: String] {
        let counts = Dictionary(recordings.map { ($0.name, 1) }, uniquingKeysWith: +)
        return Dictionary(recordings.map { r in
            (r.id, counts[r.name, default: 0] > 1 && !r.folder.isEmpty ? r.folder : r.name)
        }, uniquingKeysWith: { a, _ in a })
    }
    var sessionCount = 0
    var participantCount = 0
    var totalDuration: Double = 0
    var firstInterview: Date?
    var lastInterview: Date?
    var lastEdited: Date?
    /// false when the WAL could not be vouched: a newer edit may be unseen.
    var editedKnown = true
    var recordings: [Recording] = []

    static let empty = GetInfoDBFacts()
}

enum GetInfoDB {
    private static let pid = SourceFilesReader.reportProjectID

    static func read(projectRoot: URL) -> GetInfoDBFacts {
        let dbURL = GetInfoFiles.bristlenoseDir(projectRoot: projectRoot).appendingPathComponent("bristlenose.db")
        guard FileManager.default.fileExists(atPath: dbURL.path) else { return .empty }
        return read(dbURL: dbURL)
    }

    /// One open-prepare-step-finalise-close per call, read-only and immutable,
    /// as `SourceFilesReader.readSnapshot` (its comment says why `immutable=1`
    /// is load-bearing under the sandbox). A query that fails leaves its field
    /// at its empty value: Get Info then shows less, never something wrong.
    static func read(dbURL: URL) -> GetInfoDBFacts {
        read(dbURL: dbURL, shmIsMaintained: CurationCountsReader.dmsLockIsHeld)
    }

    /// `immutable=1` reads the main file only, so an edit the serve has not
    /// checkpointed yet is invisible: "Edited" would be wrong exactly while the
    /// researcher is editing. So the WAL is vouched before and after, as
    /// `CurationCountsReader.read` does, and an unvouched read leaves Edited
    /// unknown (its row hidden). The other facts change with a run, not with an edit.
    static func read(dbURL: URL, shmIsMaintained: (Int32) -> Bool) -> GetInfoDBFacts {
        let before = CurationCountsReader.walVouch(dbURL, shmIsMaintained: shmIsMaintained)
        var f = readUnvouched(dbURL: dbURL)
        if before == nil || CurationCountsReader.walVouch(dbURL, shmIsMaintained: shmIsMaintained) != before {
            f.lastEdited = nil
            f.editedKnown = false
        }
        return f
    }

    private static func readUnvouched(dbURL: URL) -> GetInfoDBFacts {
        var db: OpaquePointer?
        let flags = SQLITE_OPEN_READONLY | SQLITE_OPEN_NOMUTEX | SQLITE_OPEN_URI
        guard sqlite3_open_v2(CurationCountsReader.immutableURI(for: dbURL), &db, flags, nil) == SQLITE_OK else {
            log.notice("GetInfoDB: open failed")
            sqlite3_close(db)
            return .empty
        }
        defer { sqlite3_close(db) }
        var f = GetInfoDBFacts()
        query(db, """
            SELECT COUNT(*), COALESCE(SUM(duration_seconds), 0), MIN(session_date), MAX(session_date)
            FROM sessions WHERE project_id = \(pid)
            """) { s in
            f.sessionCount = Int(sqlite3_column_int64(s, 0))
            f.totalDuration = sqlite3_column_double(s, 1)
            f.firstInterview = GetInfoFiles.parseDate(text(s, 2))
            f.lastInterview = GetInfoFiles.parseDate(text(s, 3))
        }
        query(db, """
            SELECT COUNT(DISTINCT COALESCE(CAST(ss.person_id AS TEXT), ss.session_id || ':' || ss.speaker_code))
            FROM session_speakers ss JOIN sessions s ON s.id = ss.session_id
            WHERE s.project_id = \(pid) AND ss.speaker_role = 'participant'
            """) { s in f.participantCount = Int(sqlite3_column_int64(s, 0)) }
        query(db, """
            SELECT MAX(t) FROM (
              SELECT MAX(e.edited_at) AS t FROM quote_edits e JOIN quotes q ON q.id = e.quote_id WHERE q.project_id = \(pid)
              UNION ALL SELECT MAX(edited_at) FROM heading_edits WHERE project_id = \(pid)
              UNION ALL SELECT MAX(st.hidden_at) FROM quote_states st JOIN quotes q ON q.id = st.quote_id WHERE q.project_id = \(pid)
              UNION ALL SELECT MAX(st.starred_at) FROM quote_states st JOIN quotes q ON q.id = st.quote_id WHERE q.project_id = \(pid)
              UNION ALL SELECT MAX(t.created_at) FROM quote_tags t JOIN quotes q ON q.id = t.quote_id WHERE q.project_id = \(pid)
              UNION ALL SELECT MAX(b.deleted_at) FROM deleted_badges b JOIN quotes q ON q.id = b.quote_id WHERE q.project_id = \(pid)
              UNION ALL SELECT MAX(hidden_at) FROM hidden_tag_groups WHERE project_id = \(pid)
            )
            """) { s in f.lastEdited = GetInfoFiles.parseDate(text(s, 0)) }
        // One row per session's analysed source: its recording, or its
        // transcript when it has no recording. A subtitle beside a video is
        // the video's sidecar, not a second recording.
        var bySession: [Int64: [GetInfoDBFacts.Recording]] = [:]
        query(db, """
            SELECT sf.path, sf.duration_seconds, sf.file_type, s.duration_seconds, s.id
            FROM source_files sf JOIN sessions s ON s.id = sf.session_id
            WHERE s.project_id = \(pid) ORDER BY sf.path
            """, each: true) { s in
            guard let path = text(s, 0), !path.isEmpty else { return }
            let type = text(s, 2) ?? ""
            let own = sqlite3_column_type(s, 1) == SQLITE_NULL ? nil : sqlite3_column_double(s, 1)
            let session = sqlite3_column_double(s, 3)
            bySession[sqlite3_column_int64(s, 4), default: []].append(.init(
                path: path,
                duration: own ?? (session > 0 ? session : nil),
                isTranscript: !(type == "audio" || type == "video")))
        }
        f.recordings = bySession.values.flatMap { rows -> [GetInfoDBFacts.Recording] in
            let media = rows.filter { !$0.isTranscript }
            return media.isEmpty ? rows : media
        }.sorted { $0.name.localizedStandardCompare($1.name) == .orderedAscending }
        return f
    }

    private static func text(_ s: OpaquePointer?, _ i: Int32) -> String? {
        sqlite3_column_text(s, i).map { String(cString: $0) }
    }

    private static func query(_ db: OpaquePointer?, _ sql: String, each: Bool = false, _ row: (OpaquePointer?) -> Void) {
        var stmt: OpaquePointer?
        guard sqlite3_prepare_v2(db, sql, -1, &stmt, nil) == SQLITE_OK else {
            log.notice("GetInfoDB: a query did not prepare (schema older than expected?)")
            return
        }
        defer { sqlite3_finalize(stmt) }
        while sqlite3_step(stmt) == SQLITE_ROW {
            row(stmt)
            if !each { break }
        }
    }
}
