#if DEBUG
import AppKit
import SwiftUI
import Foundation
import os
import WebKit
#if canImport(FoundationModels)
import FoundationModels
#endif

// The in-app research agent ("Ask"), spike only (branch `ask-spike`,
// docs/design-agent-spike-brief.md). DEBUG-only: the whole file compiles out
// of Release, and the one way in is Debug ▸ Ask.
//
// One tool loop in Swift. Read tools go to the sidecar (`/api/dev/agent/read`,
// the MCP tools on grounding.py). View tools drive the front window's report
// through its own controls (`window.__bristlenoseAgent`, frontend
// utils/agentBridge.ts, plus the bridge's lens switch). The Claude route asks
// the sidecar for one model step at a time with the key it already holds; the
// Apple route runs Foundation Models here with the same tool list.
//
// Rule 1 (states doc): nothing writes during a model turn. `preview_hide` only
// records a pending card; the card is drawn when the turn ends and the write
// happens on the researcher's click, through the report's own Hide (one
// "Undo Hide").

/// Which model answers. The pop-up shows "Apple Intelligence" for both Apple
/// routes (the app picks); the harness can pin one.
enum AskRoute: String, CaseIterable, Identifiable {
    case claude
    case appleCloud
    case appleOnDevice
    var id: String { rawValue }
}

/// One thing a tool returned that the model may cite (`r7`).
struct AskRef: Equatable {
    let handle: String
    let kind: String
    let fields: [String: String]

    init(handle: String, raw: [String: Any]) {
        self.handle = handle
        kind = raw["kind"] as? String ?? "unknown"
        var f: [String: String] = [:]
        for (k, v) in raw {
            if let s = v as? String { f[k] = s }
            else if let n = v as? Int { f[k] = String(n) }
            else if let a = v as? [String] { f[k] = a.joined(separator: " ") }
        }
        fields = f
    }

    /// The app-written label: never the model's words.
    var label: String {
        switch kind {
        case "quote":
            let who = fields["participant"] ?? "?"
            if let tc = fields["timecode"], !tc.isEmpty { return "\(who) \(tc)" }
            return "\(who) · \(fields["words"] ?? "")"
        case "speaker": return fields["code"] ?? "?"
        case "session": return "Session \((fields["id"] ?? "").dropFirst())"
        case "signal": return "\(fields["location"] ?? "") × \(fields["column"] ?? "")"
        case "section", "theme", "view", "settings": return fields["label"] ?? "?"
        default: return handle
        }
    }
}

/// A piece of an answer: words, or a reference the panel draws as a link.
enum AskSegment: Equatable {
    case text(String)
    case ref(AskRef)
}

struct AskPreview: Equatable {
    let id = UUID()
    let ids: [String]
    let sample: [AskRef]
    var state: State = .waiting
    enum State: Equatable { case waiting, applied(Int), cancelled }
}

enum AskItem: Identifiable, Equatable {
    case user(UUID, String)
    case step(UUID, String)
    case answer(UUID, [AskSegment], next: [AskRef], dropped: Int)
    case preview(AskPreview)
    case notice(UUID, String)

    var id: UUID {
        switch self {
        case .user(let id, _), .step(let id, _), .answer(let id, _, _, _), .notice(let id, _): return id
        case .preview(let p): return p.id
        }
    }
}

/// What one turn did, for the harness (`design-agent-scenarios.md` fields).
struct AskTurnRecord {
    var prompt: String
    var route: AskRoute
    var answer = ""
    var tools: [[String: Any]] = []
    var writesDuringTurn: [String] = []
    var providerCalls: [String] = []
    var refsUsed: [String] = []
    var dropped: [String] = []
    var quotedSpansRemoved: [String] = []
    var error: String?
    var started = Date()
    var seconds: Double = 0
    var usage: [String: Int] = [:]
}

@MainActor
final class AskSession: ObservableObject {
    static let log = Logger(subsystem: "app.bristlenose", category: "ask")

    @Published private(set) var items: [AskItem] = []
    @Published private(set) var busy = false
    @Published var route: AskRoute = .claude {
        didSet { if oldValue != route { reset() } }
    }
    @Published private(set) var lastRecord: AskTurnRecord?

    weak var bridge: BridgeHandler?
    private var refs: [String: AskRef] = [:]
    private var nextHandle = 7
    private var spec: [String: Any]?
    private var claudeHistory: [[String: Any]] = []
    private var appleSession: AnyObject?
    private var current: Task<Void, Never>?
    private var record: AskTurnRecord?
    private var pending: (ids: [String], sample: [AskRef])?

    init(bridge: BridgeHandler?) {
        self.bridge = bridge
    }

    /// A fresh conversation on the same report.
    func reset() {
        current?.cancel()
        items = []
        refs = [:]
        nextHandle = 7
        claudeHistory = []
        appleSession = nil
        pending = nil
        spec = nil
        busy = false
    }

    // MARK: - Turns

    func send(_ text: String) {
        let prompt = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !prompt.isEmpty, !busy else { return }
        items.append(.user(UUID(), prompt))
        busy = true
        current = Task { [weak self] in
            await self?.runTurn(prompt)
        }
    }

    /// Runs a turn and waits for it (the harness).
    func sendAndWait(_ text: String) async -> AskTurnRecord? {
        send(text)
        await current?.value
        return lastRecord
    }

    func stop() {
        current?.cancel()
    }

    private func runTurn(_ prompt: String) async {
        var rec = AskTurnRecord(prompt: prompt, route: route)
        record = rec
        pending = nil
        do {
            try await loadSpec()
            let answer: String
            switch route {
            case .claude: answer = try await claudeTurn(prompt)
            case .appleCloud, .appleOnDevice: answer = try await appleTurn(prompt)
            }
            rec = record ?? rec
            rec.answer = answer
            let (segments, next, dropped, used, spans) = render(answer)
            rec.refsUsed = used
            rec.dropped = dropped
            rec.quotedSpansRemoved = spans
            items.append(.answer(UUID(), segments, next: next, dropped: dropped.count))
            // T5: the card is drawn only once the turn has ended.
            if let p = pending, !p.ids.isEmpty {
                items.append(.preview(AskPreview(ids: p.ids, sample: p.sample)))
            }
        } catch is CancellationError {
            rec = record ?? rec
            rec.error = "stopped"
            items.append(.notice(UUID(), "Stopped."))
        } catch {
            rec = record ?? rec
            rec.error = String(describing: error)
            items.append(.notice(UUID(), Self.failureLine(error)))
            Self.log.error("ask turn failed: \(String(describing: error), privacy: .public)")
        }
        rec.seconds = Date().timeIntervalSince(rec.started)
        lastRecord = rec
        record = nil
        busy = false
    }

    private static func failureLine(_ error: Error) -> String {
        let text = String(describing: error)
        if text.contains("no Claude key") { return "Chat needs an AI provider." }
        if text.contains("exceededContextWindowSize") { return "That needs more than this model can hold." }
        if text.contains("rateLimited") || text.contains("quota") { return "Allowance used." }
        return "That didn't work. \(text.prefix(160))"
    }

    // MARK: - Spec

    private func loadSpec() async throws {
        if spec != nil { return }
        let lean = route == .appleOnDevice
        let got = try await fetch("/api/dev/agent/spec?project_id=1&lean=\(lean ? "true" : "false")")
        guard let dict = got as? [String: Any] else { throw AskError.badReply("spec") }
        spec = dict
        if let fixed = dict["fixed_refs"] as? [String: [String: Any]] {
            for (h, raw) in fixed { refs[h] = AskRef(handle: h, raw: raw) }
        }
        nextHandle = dict["first_handle"] as? Int ?? 7
    }

    var toolSpecs: [[String: Any]] { spec?["tools"] as? [[String: Any]] ?? [] }
    var systemPrompt: String { spec?["system"] as? String ?? "" }

    // MARK: - Claude route

    private func claudeTurn(_ prompt: String) async throws -> String {
        claudeHistory.append(["role": "user", "content": prompt])
        for _ in 0..<8 {
            try Task.checkCancellation()
            record?.providerCalls.append("claude")
            let reply = try await fetch("/api/dev/agent/claude-step", method: "POST",
                                        body: ["messages": claudeHistory, "project_id": 1])
            guard let step = reply as? [String: Any], let content = step["content"] as? [[String: Any]] else {
                throw AskError.badReply("claude-step")
            }
            if let u = step["usage"] as? [String: Any] {
                for (k, v) in u { if let n = v as? Int { record?.usage[k, default: 0] += n } }
            }
            claudeHistory.append(["role": "assistant", "content": content])
            let calls = content.filter { $0["type"] as? String == "tool_use" }
            if calls.isEmpty {
                return content.compactMap { $0["type"] as? String == "text" ? $0["text"] as? String : nil }.joined()
            }
            var results: [[String: Any]] = []
            for call in calls {
                let name = call["name"] as? String ?? ""
                let args = call["input"] as? [String: Any] ?? [:]
                let out = await runTool(name, args)
                results.append([
                    "type": "tool_result",
                    "tool_use_id": call["id"] as? String ?? "",
                    "content": Self.json(out),
                ])
            }
            claudeHistory.append(["role": "user", "content": results])
        }
        return "That took more steps than allowed."
    }

    // MARK: - Apple route

    private func appleTurn(_ prompt: String) async throws -> String {
        #if canImport(FoundationModels)
        if #available(macOS 26.0, *) {
            record?.providerCalls.append(route.rawValue)
            return try await AskApple.respond(session: self, prompt: prompt)
        }
        #endif
        throw AskError.unavailable("Apple Intelligence needs macOS 26 or later")
    }

    /// The Apple route's conversation, kept across turns.
    func appleState() -> AnyObject? { appleSession }
    func setAppleState(_ s: AnyObject?) { appleSession = s }

    // MARK: - Tools

    /// Run one tool. Read tools go to the sidecar; view tools drive the report.
    func runTool(_ name: String, _ args: [String: Any]) async -> Any {
        var out: Any
        do {
            switch name {
            case "get_project_overview", "search_quotes", "get_signals", "get_framework":
                out = try await readTool(name, args)
            case "set_filter": out = try await setFilter(args)
            case "open_view": out = try await openView(args)
            case "mark_quotes": out = try await markQuotes(args)
            case "preview_hide": out = previewHide(args)
            default: out = ["error": "there is no tool \(name)"]
            }
        } catch {
            out = ["error": "\(name) failed in the app"]
            Self.log.error("ask tool \(name, privacy: .public) failed: \(String(describing: error), privacy: .public)")
        }
        record?.tools.append(["tool": name, "args": args, "result": Self.json(out).prefix(4000).description])
        return out
    }

    private func readTool(_ name: String, _ args: [String: Any]) async throws -> Any {
        let reply = try await fetch("/api/dev/agent/read", method: "POST",
                                    body: ["tool": name, "args": args, "project_id": 1, "next_handle": nextHandle,
                                           "lean": route == .appleOnDevice])
        guard let dict = reply as? [String: Any] else { throw AskError.badReply("read") }
        if let table = dict["refs"] as? [String: [String: Any]] {
            for (h, raw) in table { refs[h] = AskRef(handle: h, raw: raw) }
        }
        if let n = dict["next_handle"] as? Int { nextHandle = n }
        if let err = dict["error"] as? String { return ["error": err] }
        return dict["result"] ?? [:]
    }

    private func ensureLens(_ tab: Tab) async {
        guard let bridge else { return }
        let path = "/report/\(tab == .codebook ? "codebook" : tab.rawValue)"
        if bridge.currentPath.hasPrefix(path) { return }
        bridge.activateLens(tab)
        for _ in 0..<30 {
            try? await Task.sleep(nanoseconds: 100_000_000)
            if bridge.currentPath.hasPrefix(path) { break }
        }
        // A beat for the lens to lay out before the agent scrolls in it.
        try? await Task.sleep(nanoseconds: 300_000_000)
    }

    private func setFilter(_ args: [String: Any]) async throws -> Any {
        let chips = (args["chips"] as? [[String: Any]] ?? []).map { c -> [String: String] in
            ["kind": c["kind"] as? String ?? "", "value": c["value"] as? String ?? "", "mode": c["mode"] as? String ?? ""]
        }
        let text = args["text"] as? String ?? ""
        await ensureLens(.quotes)
        let state = try await agentJS("setFilter(a.chips, a.text)", ["chips": chips, "text": text])
        try? await Task.sleep(nanoseconds: 250_000_000)
        let shown = try await agentJS("snapshot()", [:])
        let visible = ((shown as? [String: Any])?["visible"] as? [Any])?.count ?? 0
        items.append(.step(UUID(), Self.filterLine(chips: chips, text: text, count: visible)))
        var result = state as? [String: Any] ?? [:]
        result["quotes_shown"] = visible
        return result
    }

    static func filterLine(chips: [[String: String]], text: String, count: Int) -> String {
        var parts: [String] = []
        for c in chips {
            let mode = c["mode"] ?? ""
            let word: String
            switch mode {
            case "said": word = "said by"
            case "mentions": word = "mentions"
            case "not": word = "not"
            case "tagged": word = "tagged"
            case "contains": word = "contains"
            default: word = mode
            }
            parts.append("\(word) \(c["value"] ?? "")")
        }
        if !text.isEmpty { parts.append("containing “\(text)”") }
        if parts.isEmpty { return "Cleared the search in Quotes" }
        return "Filtered Quotes: \(parts.joined(separator: ", ")) (\(count))"
    }

    private func openView(_ args: [String: Any]) async throws -> Any {
        let view = args["view"] as? String ?? ""
        guard let tab = Tab(rawValue: view), [.project, .sessions, .quotes, .codebook, .signals].contains(tab) else {
            return ["error": "no view \(view)"]
        }
        await ensureLens(tab)
        var result: [String: Any] = ["opened": view]
        if let handle = args["ref"] as? String, !handle.isEmpty {
            if let ref = refs[handle] {
                result["scrolled_to"] = try await reveal(ref) ?? NSNull()
            } else {
                result["error"] = "\(handle) is not a ref you were given"
            }
        }
        items.append(.step(UUID(), "Opened \(tab.label)"))
        return result
    }

    @discardableResult
    private func reveal(_ ref: AskRef) async throws -> String? {
        var target: [String: String] = ["kind": ref.kind]
        switch ref.kind {
        case "quote": target["id"] = ref.fields["id"]
        case "section", "theme": target["label"] = ref.fields["label"]
        case "signal":
            target["label"] = ref.fields["location"]
            target["column"] = ref.fields["column"]
        default: break
        }
        return try await agentJS("reveal(a.t)", ["t": target]) as? String
    }

    private func quoteIDs(_ handles: [String]) -> (ids: [String], refs: [AskRef], bad: [String]) {
        var ids: [String] = [], got: [AskRef] = [], bad: [String] = []
        for h in handles {
            if let r = refs[h], r.kind == "quote", let id = r.fields["id"] {
                ids.append(id)
                got.append(r)
            } else {
                bad.append(h)
            }
        }
        return (ids, got, bad)
    }

    private func markQuotes(_ args: [String: Any]) async throws -> Any {
        let handles = args["refs"] as? [String] ?? []
        let (ids, got, bad) = quoteIDs(handles)
        let marked = try await agentJS("mark(a.ids)", ["ids": ids])
        if let first = got.first { try await reveal(first) }
        items.append(.step(UUID(), "Marked \(ids.count) \(ids.count == 1 ? "quote" : "quotes")"))
        var out: [String: Any] = ["marked": ids.count]
        if !bad.isEmpty { out["not_quote_refs"] = bad }
        if let m = marked as? [String: Any], let on = m["onScreen"] as? [Any] { out["on_screen"] = on.count }
        return out
    }

    private func previewHide(_ args: [String: Any]) -> Any {
        let handles = args["refs"] as? [String] ?? []
        let (ids, got, bad) = quoteIDs(handles)
        pending = (ids, Array(got.prefix(3)))
        var out: [String: Any] = ["status": "the card is shown to the researcher after your answer; nothing is hidden yet"]
        if !bad.isEmpty { out["not_quote_refs"] = bad }
        return out
    }

    // MARK: - The card's click (after the turn)

    func confirm(_ preview: AskPreview) {
        guard let i = items.firstIndex(where: { $0.id == preview.id }) else { return }
        Task {
            let res = try? await agentJS("hide(a.ids)", ["ids": preview.ids])
            let n = (res as? [String: Any])?["hidden"] as? Int ?? 0
            var p = preview
            p.state = .applied(n)
            items[i] = .preview(p)
        }
    }

    func cancel(_ preview: AskPreview) {
        guard let i = items.firstIndex(where: { $0.id == preview.id }) else { return }
        var p = preview
        p.state = .cancelled
        items[i] = .preview(p)
    }

    // MARK: - Reference clicks

    func open(_ ref: AskRef) {
        Task { await openRef(ref) }
    }

    private func openRef(_ ref: AskRef) async {
        guard let bridge else { return }
        do {
            switch ref.kind {
            case "quote", "section", "theme":
                await ensureLens(.quotes)
                if try await reveal(ref) == nil, ref.kind == "quote", let sid = ref.fields["session_id"] {
                    // Not in the current filter: its place in the transcript.
                    bridge.openSession(sid)
                }
            case "signal":
                await ensureLens(.signals)
                try await reveal(ref)
            case "speaker":
                await ensureLens(.quotes)
                _ = try await agentJS("setFilter(a.chips, '')",
                                      ["chips": [["kind": "person", "value": ref.fields["code"] ?? "", "mode": "said"]]])
            case "session":
                if let sid = ref.fields["id"] { bridge.openSession(sid) }
            case "view":
                if let tab = Tab(rawValue: ref.fields["view"] ?? "") { await ensureLens(tab) }
            case "settings":
                SettingsWindow.shared.show(pane: .mcpAgents)
            default:
                break
            }
        } catch {
            Self.log.error("ask ref open failed: \(String(describing: error), privacy: .public)")
        }
    }

    // MARK: - The answer as drawn

    private static let marker = try! NSRegularExpression(pattern: #"\[\[(next )?(r\d{1,4})\]\]"#)
    private static let attempt = try! NSRegularExpression(pattern: #"\[\[[^\[\]\n]{1,40}\]\]"#)
    private static let quoted = try! NSRegularExpression(pattern: #"[“"]([^”"\n]{1,400})[”"]"#)

    /// Strip what the app never draws (markdown, em dashes, quoted passages of
    /// five words or more), then split into words and references. A marker
    /// that isn't a handle we issued is dropped and counted.
    func render(_ raw: String) -> ([AskSegment], [AskRef], [String], [String], [String]) {
        var text = raw
        text = text.replacingOccurrences(of: " — ", with: ", ")
        text = text.replacingOccurrences(of: "—", with: ", ")
        text = text.replacingOccurrences(of: "**", with: "")
        text = text.replacingOccurrences(of: "\n- ", with: "\n")
        text = text.replacingOccurrences(of: "\n#", with: "\n")
        var spans: [String] = []
        let ns0 = text as NSString
        for m in Self.quoted.matches(in: text, range: NSRange(location: 0, length: ns0.length)).reversed() {
            let inner = ns0.substring(with: m.range(at: 1))
            if inner.split(separator: " ").count >= 5 {
                spans.append(inner)
                text = (text as NSString).replacingCharacters(in: m.range, with: "") as String
            }
        }
        var segments: [AskSegment] = []
        var next: [AskRef] = []
        var dropped: [String] = []
        var used: [String] = []
        let ns = text as NSString
        var cursor = 0
        for m in Self.attempt.matches(in: text, range: NSRange(location: 0, length: ns.length)) {
            if m.range.location > cursor {
                segments.append(.text(ns.substring(with: NSRange(location: cursor, length: m.range.location - cursor))))
            }
            cursor = m.range.location + m.range.length
            let whole = ns.substring(with: m.range)
            if let mm = Self.marker.firstMatch(in: whole, range: NSRange(location: 0, length: (whole as NSString).length)),
               mm.range.length == (whole as NSString).length {
                let isNext = mm.range(at: 1).location != NSNotFound
                let handle = (whole as NSString).substring(with: mm.range(at: 2))
                used.append((isNext ? "next " : "") + handle)
                if let ref = refs[handle] {
                    if isNext { if next.count < 3 { next.append(ref) } } else { segments.append(.ref(ref)) }
                } else {
                    dropped.append(whole)
                }
            } else {
                dropped.append(whole)
            }
        }
        if cursor < ns.length { segments.append(.text(ns.substring(from: cursor))) }
        return (segments, next, dropped, used, spans)
    }

    // MARK: - Plumbing

    enum AskError: Error, CustomStringConvertible {
        case noReport
        case badReply(String)
        case http(Int, String)
        case unavailable(String)
        var description: String {
            switch self {
            case .noReport: return "no report window"
            case .badReply(let w): return "unreadable reply from \(w)"
            case .http(let code, let body): return "HTTP \(code): \(body.prefix(200))"
            case .unavailable(let w): return w
            }
        }
    }

    /// A request through the report page's own fetch, with its bearer token,
    /// so the panel needs no token of its own and works on any serve.
    func fetch(_ path: String, method: String = "GET", body: Any? = nil) async throws -> Any {
        guard let webView = bridge?.webView else { throw AskError.noReport }
        if method != "GET" && path != "/api/dev/agent/read" && path != "/api/dev/agent/claude-step" {
            record?.writesDuringTurn.append("\(method) \(path)")
        }
        let js = """
            const h = {"Content-Type": "application/json"};
            const t = window.__BRISTLENOSE_AUTH_TOKEN__;
            if (t) h["Authorization"] = "Bearer " + t;
            const r = await fetch(path, {method: method, headers: h, body: body === "" ? undefined : body});
            return JSON.stringify({status: r.status, text: await r.text()});
            """
        let bodyText = body.map { Self.json($0) } ?? ""
        let raw = try await webView.callAsyncJavaScript(
            js, arguments: ["path": path, "method": method, "body": bodyText], in: nil, contentWorld: .page)
        guard let s = raw as? String,
              let env = try JSONSerialization.jsonObject(with: Data(s.utf8)) as? [String: Any] else {
            throw AskError.badReply(path)
        }
        let status = env["status"] as? Int ?? 0
        let text = env["text"] as? String ?? ""
        guard (200..<300).contains(status) else { throw AskError.http(status, text) }
        return try JSONSerialization.jsonObject(with: Data(text.utf8), options: [.fragmentsAllowed])
    }

    /// Call `window.__bristlenoseAgent.<expr>` with arguments `a`.
    func agentJS(_ expr: String, _ args: [String: Any]) async throws -> Any? {
        guard let webView = bridge?.webView else { throw AskError.noReport }
        let js = "const A = window.__bristlenoseAgent; if (!A) return null; return JSON.stringify(A.\(expr));"
        let raw = try await webView.callAsyncJavaScript(js, arguments: ["a": args], in: nil, contentWorld: .page)
        guard let s = raw as? String else { return nil }
        return try? JSONSerialization.jsonObject(with: Data(s.utf8), options: [.fragmentsAllowed])
    }

    static func json(_ value: Any) -> String {
        guard JSONSerialization.isValidJSONObject(value) || value is String || value is NSNumber,
              let data = try? JSONSerialization.data(withJSONObject: value, options: [.fragmentsAllowed, .sortedKeys]) else {
            return "{}"
        }
        return String(decoding: data, as: UTF8.self)
    }
}

/// The one Ask session the Ask window shows, bound to a report window.
@MainActor
final class AskHost: ObservableObject {
    static let shared = AskHost()
    @Published private(set) var session = AskSession(bridge: nil)

    /// Point Ask at this report window. A different window starts afresh.
    func attach(_ bridge: BridgeHandler) {
        if session.bridge !== bridge {
            session = AskSession(bridge: bridge)
        }
    }

    private var harnessStarted = false
    private var harnessWindow: NSWindow?

    /// `-BristlenoseAskHarness YES`: the first report to finish loading runs
    /// the harness in its own Ask window. `-BristlenoseAskRoutes claude,appleCloud`
    /// picks routes; `-BristlenoseAskQuit YES` quits when it is done.
    func noteReady(_ bridge: BridgeHandler) {
        let defaults = UserDefaults.standard
        guard defaults.bool(forKey: "BristlenoseAskHarness"), !harnessStarted else { return }
        harnessStarted = true
        attach(bridge)
        let window = NSWindow(contentRect: NSRect(x: 80, y: 80, width: 360, height: 640),
                              styleMask: [.titled, .resizable, .closable], backing: .buffered, defer: false)
        window.title = "Ask"
        window.contentViewController = NSHostingController(rootView: AskWindowRoot())
        window.isReleasedWhenClosed = false
        window.orderFront(nil)
        harnessWindow = window
        let names = (defaults.string(forKey: "BristlenoseAskRoutes") ?? "claude,appleOnDevice")
            .split(separator: ",").map { $0.trimmingCharacters(in: .whitespaces) }
        let routes = names.compactMap(AskRoute.init(rawValue:))
        Task { @MainActor in
            try? await Task.sleep(nanoseconds: 3_000_000_000)
            await AskHarness.shared.runAndWait(session: self.session, routes: routes)
            if defaults.bool(forKey: "BristlenoseAskQuit") { NSApp.terminate(nil) }
        }
    }
}
#endif
