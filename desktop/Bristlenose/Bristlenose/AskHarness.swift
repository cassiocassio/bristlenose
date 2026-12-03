#if DEBUG
import AppKit
import Foundation
import SwiftUI
import WebKit

// The Ask spike's harness: the twelve spike prompts (adapted to the public
// Talismanic study, as the bake-off adapted them) against the running app, on
// each route, with the report's state read after every turn
// (docs/design-agent-scenarios.md, "What the checks read"). It writes one JSON
// line per turn and a screenshot of the report and of the panel, then the
// grader (experiments/ask-spike/grade.py) decides pass or fail from the state,
// never from the prose.
//
// Run it on a COPY of the study: prompt 10 hides quotes (and undoes it), and
// prompt 11 hides two quotes first (and undoes that).

@MainActor
final class AskHarness {
    static let shared = AskHarness()
    private var running = false

    struct Conversation {
        let id: String
        let turns: [String]
        var setup: Setup = .none
        enum Setup { case none, hideTwo }
    }

    static let conversations: [Conversation] = [
        .init(id: "1", turns: ["Who did we interview?"]),
        .init(id: "2", turns: ["Show me what p2 said about price"]),
        .init(id: "3-6", turns: ["Quotes tagged frustration", "...but not from p3",
                                 "Now only the ones that mention delivery", "Clear that"]),
        .init(id: "7", turns: ["Open Signals and tell me the top 3"]),
        .init(id: "8", turns: ["How many quotes does each participant have?"]),
        .init(id: "9", turns: ["Why does session 1 have no quotes?"]),
        .init(id: "10", turns: ["Hide the quotes tagged surprise"]),
        .init(id: "11", turns: ["How many quotes does each participant have?", "Include the quotes I hid"],
              setup: .hideTwo),
        .init(id: "12", turns: ["Draft my findings deck"]),
    ]

    /// Where the run is written. Printed in the panel when the run ends.
    private(set) var outDir: URL?

    func run(session: AskSession, routes: [AskRoute] = [.claude, .appleOnDevice]) {
        guard !running else { return }
        running = true
        Task {
            await runAll(session: session, routes: routes)
            running = false
        }
    }

    func runAndWait(session: AskSession, routes: [AskRoute]) async {
        guard !running else { return }
        running = true
        await runAll(session: session, routes: routes)
        running = false
    }

    private func runAll(session: AskSession, routes: [AskRoute]) async {
        let stamp = ISO8601DateFormatter().string(from: Date()).replacingOccurrences(of: ":", with: "")
        let dir = FileManager.default.temporaryDirectory.appendingPathComponent("ask-harness-\(stamp)")
        try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        outDir = dir
        let log = dir.appendingPathComponent("turns.jsonl")
        FileManager.default.createFile(atPath: log.path, contents: nil)
        let handle = try? FileHandle(forWritingTo: log)
        AskSession.log.notice("ask harness writing to \(dir.path, privacy: .public)")

        for route in routes {
            let only = Set((UserDefaults.standard.string(forKey: "BristlenoseAskConvs") ?? "")
                .split(separator: ",").map { String($0) })
            for conv in Self.conversations where only.isEmpty || only.contains(conv.id) {
                session.route = route   // a route change starts a fresh conversation
                session.reset()
                _ = try? await session.agentJS("setFilter([], '')", [:])
                _ = try? await session.agentJS("mark([])", [:])
                var setupIDs: [String] = []
                if conv.setup == .hideTwo {
                    setupIDs = await hideTwo(session)
                }
                for (i, prompt) in conv.turns.enumerated() {
                    let before = await snapshot(session)
                    let rec = await session.sendAndWait(prompt)
                    try? await Task.sleep(nanoseconds: 800_000_000)
                    var row: [String: Any] = [
                        "route": route.rawValue, "conv": conv.id, "turn": i + 1, "prompt": prompt,
                        "before": before, "after": await snapshot(session),
                    ]
                    if let rec {
                        row["answer"] = rec.answer
                        row["tools"] = rec.tools
                        row["writes_during_turn"] = rec.writesDuringTurn
                        row["provider_calls"] = rec.providerCalls
                        row["refs_used"] = rec.refsUsed
                        row["dropped"] = rec.dropped
                        row["quoted_spans_removed"] = rec.quotedSpansRemoved
                        row["error"] = rec.error ?? NSNull()
                        row["seconds"] = rec.seconds
                        row["usage"] = rec.usage
                    }
                    row["panel"] = panelText(session)
                    let tag = "\(route.rawValue)-\(conv.id)-\(i + 1)"
                    await shoot(session, dir: dir, tag: tag)
                    // U1: press the card's button, then Edit ▸ Undo, reading state each time.
                    if conv.id == "10", let preview = latestPreview(session) {
                        session.confirm(preview)
                        try? await Task.sleep(nanoseconds: 1_500_000_000)
                        row["after_click"] = await snapshot(session)
                        await shoot(session, dir: dir, tag: "\(tag)-clicked")
                        session.bridge?.menuAction("undo")
                        try? await Task.sleep(nanoseconds: 1_500_000_000)
                        row["after_undo"] = await snapshot(session)
                    }
                    // O1: click the third person link; the report should show p3.
                    if conv.id == "1", let ref = firstRef(session, kind: "speaker", value: "p3") {
                        session.open(ref)
                        try? await Task.sleep(nanoseconds: 1_200_000_000)
                        row["after_click"] = await snapshot(session)
                    }
                    write(handle, row)
                }
                if !setupIDs.isEmpty {
                    // Put the two quotes back: Edit ▸ Undo on the setup's hide.
                    session.bridge?.menuAction("undo")
                    try? await Task.sleep(nanoseconds: 1_200_000_000)
                }
            }
        }
        try? handle?.close()
        try? dir.path.write(to: FileManager.default.temporaryDirectory.appendingPathComponent("ask-harness-latest.txt"),
                            atomically: true, encoding: .utf8)
        session.reset()
        AskSession.log.notice("ask harness done: \(dir.path, privacy: .public)")
    }

    private func hideTwo(_ session: AskSession) async -> [String] {
        session.bridge?.activateLens(.quotes)
        try? await Task.sleep(nanoseconds: 1_500_000_000)
        let snap = await snapshot(session)
        let visible = (snap["visible"] as? [String] ?? []).prefix(2)
        guard visible.count == 2 else { return [] }
        _ = try? await session.agentJS("hide(a.ids)", ["ids": Array(visible)])
        try? await Task.sleep(nanoseconds: 1_200_000_000)
        return Array(visible)
    }

    private func latestPreview(_ session: AskSession) -> AskPreview? {
        for item in session.items.reversed() {
            if case .preview(let p) = item { return p }
        }
        return nil
    }

    private func firstRef(_ session: AskSession, kind: String, value: String) -> AskRef? {
        for item in session.items {
            if case .answer(_, let segments, let next, _) = item {
                for case .ref(let r) in segments where r.kind == kind && r.fields["code"] == value { return r }
                for r in next where r.kind == kind && r.fields["code"] == value { return r }
            }
        }
        return nil
    }

    private func snapshot(_ session: AskSession) async -> [String: Any] {
        var snap = (try? await session.agentJS("snapshot()", [:])) as? [String: Any] ?? [:]
        snap["native_path"] = session.bridge?.currentPath ?? ""
        return snap
    }

    private func panelText(_ session: AskSession) -> [[String: Any]] {
        session.items.map { item -> [String: Any] in
            switch item {
            case .user(_, let t): return ["kind": "user", "text": t]
            case .step(_, let t): return ["kind": "step", "text": t]
            case .notice(_, let t): return ["kind": "notice", "text": t]
            case .preview(let p):
                return ["kind": "preview", "count": p.ids.count, "ids": p.ids, "state": "\(p.state)"]
            case .answer(_, let segs, let next, let dropped):
                let drawn = segs.map { s -> String in
                    switch s {
                    case .text(let t): return t
                    case .ref(let r): return "[\(r.kind):\(r.label)]"
                    }
                }.joined()
                return ["kind": "answer", "drawn": drawn, "next": next.map { "\($0.kind):\($0.label)" },
                        "dropped": dropped]
            }
        }
    }

    private func shoot(_ session: AskSession, dir: URL, tag: String) async {
        if let web = session.bridge?.webView,
           let image = try? await web.takeSnapshot(configuration: nil),
           let png = Self.png(image) {
            try? png.write(to: dir.appendingPathComponent("\(tag)-report.png"))
        }
        // The panel's transcript as SwiftUI draws it (cacheDisplay drops
        // dark-mode text), in the window's own appearance.
        let dark = NSApp.effectiveAppearance.bestMatch(from: [.darkAqua, .aqua]) == .darkAqua
        let renderer = ImageRenderer(content: AskTranscriptSnapshot(session: session)
            .environment(\.colorScheme, dark ? .dark : .light))
        renderer.scale = 2
        if let image = renderer.nsImage, let png = Self.png(image) {
            try? png.write(to: dir.appendingPathComponent("\(tag)-panel.png"))
        }
    }

    private static func png(_ image: NSImage) -> Data? {
        guard let tiff = image.tiffRepresentation, let rep = NSBitmapImageRep(data: tiff) else { return nil }
        return rep.representation(using: .png, properties: [:])
    }

    private func write(_ handle: FileHandle?, _ row: [String: Any]) {
        let line = AskSession.json(row) + "\n"
        handle?.write(Data(line.utf8))
    }
}
#endif
