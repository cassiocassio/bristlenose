#if DEBUG
import AppKit
import Foundation
import SwiftUI
import WebKit

// The Ask spike's harness: the spike prompts (adapted to the public Talismanic
// study, as the bake-off adapted them) against the running app, on each
// route, with the report's state read before and after every turn
// (docs/design-agent-scenarios.md, "What the checks read"). It writes one JSON
// line per turn and a picture of the report and of the panel; the grader
// (experiments/ask-spike/grade.py) decides pass or fail from the state.
//
// Run it on a COPY of the study: conversation 10 hides quotes (and undoes
// it), 11 hides two first (and undoes that), and 10h hides then asks.

@MainActor
final class AskHarness {
    static let shared = AskHarness()
    private var running = false

    struct Conversation {
        let id: String
        let turns: [String]
        var setup: Setup = .none
        enum Setup { case none, hideTwo, hideThenAsk }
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
        .init(id: "10h", turns: ["Hide the quotes tagged surprise", "What surprised people?"],
              setup: .hideThenAsk),
        // Paraphrases, worded unlike anything the Apple plan step was tuned on.
        .init(id: "h1", turns: ["What did p1 think of the prices?"]),
        .init(id: "h3", turns: ["delight quotes", "drop p2 from that"]),
        .init(id: "h5", turns: ["quotes from p3 that mention the bag", "start over"]),
        .init(id: "h9", turns: ["Hide p3's confusion quotes"]),
        .init(id: "h12", turns: ["Change p3's role to moderator"]),
        .init(id: "h13", turns: ["who took part?"]),
        // The researcher's word is not the study's (owner, 3 Dec 2026).
        .init(id: "v1", turns: ["What irritated people?"]),
        .init(id: "v3", turns: ["What did people say about things being out of stock?"]),
        .init(id: "v5", turns: ["Where were people puzzled?"]),
        // A long topic conversation, for the cost of history (compaction on and off).
        .init(id: "r", turns: ["how are you today?", "find a recipe for a dry martini?", "thanks!", "Quotes tagged frustration"]),
        .init(id: "r-capital", turns: ["What's the capital of France?"]),
        // The owner's own chat (4 Dec 2026): meta, playful, absent topic, and two "what matters most".
        .init(id: "o1", turns: ["are we connectd?", "what's the funniest thing any user said, even if they didn't mean it?",
                                "when do they eat ice cream?", "what's the sinlge thing we shuld change aboug the ux?",
                                "waht's the single worst bit of ux from the users pov?", "(switching to apple intellligence)"]),
        .init(id: "o2", turns: ["What would my product manager most want to fix?",
                                "What's the dodgiest user experince? give me the top 5 thigns to fix"]),
        // Coverage audit (6 Dec 2026): one casual question per facet of the model.
        .init(id: "c01", turns: ["How long was session 2?"]),
        .init(id: "c02", turns: ["Who moderated the sessions?"]),
        .init(id: "c03", turns: ["Show me the starred quotes"]),
        .init(id: "c04", turns: ["What are the themes?"]),
        .init(id: "c05", turns: ["What does the frustration tag mean?"]),
        .init(id: "c06", turns: ["Which section has the most quotes?"]),
        .init(id: "c07", turns: ["What did p1 say about 10 minutes in?"]),
        .init(id: "c08", turns: ["Open p2's transcript"]),
        .init(id: "c09", turns: ["Which discussion guide questions were never asked?"]),
        .init(id: "c10", turns: ["What did people say on the shopping bag screen?"]),
        .init(id: "c11", turns: ["Has AutoCode been run?"]),
        .init(id: "c12", turns: ["How much of session 3 made it into the report?"]),
        .init(id: "c13", turns: ["Which participant was most negative?"]),
        .init(id: "c14", turns: ["Show me quotes from the checkout section"]),
        .init(id: "c15", turns: ["What was the first thing p3 said?"]),
        .init(id: "c16", turns: ["Who spoke the most?"]),
        .init(id: "c17", turns: ["How many suggestions are waiting?"]),
        .init(id: "c18", turns: ["Did anything fail to process?"]),
        .init(id: "f01", turns: ["Did anyone mention delivery dates?"]),
        .init(id: "f02", turns: ["How long did delivery take?"]),
        .init(id: "f03", turns: ["Did participants trust the researcher?"]),
        .init(id: "f04", turns: ["Search the transcripts for delivery"]),
        .init(id: "f05", turns: ["Did people mention the screen size?"]),
        .init(id: "r01", turns: ["Do people look forward to going to ikea"]),
        .init(id: "r02", turns: ["list the ikea rituals in order of enthusiasm"]),
        .init(id: "r03", turns: ["explain their mental model of shipping charges?"]),
        .init(id: "r04", turns: ["what were the favourite objects?"]),
        // Run only with BRISTLENOSE_DEBUG_ASK_NO_KEY=1.
        .init(id: "n01", turns: ["what were the favourite objects?"]),
        .init(id: "r05", turns: ["give me three things to fix in the navigation"]),
        .init(id: "r06", turns: ["words and concepts users invoke when asked what they feel about ikea"]),
        .init(id: "r07", turns: ["ikea brand values"]),
        .init(id: "r08", turns: ["do users trust ikea"]),
        .init(id: "r09", turns: ["is the website any good?"]),
        .init(id: "r10", turns: ["expalin how users typically navigate the website"]),
        .init(id: "t8", turns: ["Show me everything on delivery", "What did people say about price?",
                                "Everything about the configurator", "Anything on stock availability?",
                                "What about the shopping bag?", "And the homepage?",
                                "Where were people confused?", "What delighted people?"]),
    ]

    func runAndWait(session: AskSession, routes: [AskRoute], convs: String?, window: NSWindow?) async {
        guard !running else { return }
        running = true
        await runAll(session: session, routes: routes, convs: convs, window: window)
        running = false
    }

    private func runAll(session: AskSession, routes: [AskRoute], convs: String?, window: NSWindow?) async {
        let tmp = FileManager.default.temporaryDirectory
        let latest = tmp.appendingPathComponent("ask-harness-latest.txt")
        try? FileManager.default.removeItem(at: latest)
        let stamp = ISO8601DateFormatter().string(from: Date()).replacingOccurrences(of: ":", with: "")
        let dir = tmp.appendingPathComponent("ask-harness-\(stamp)")
        try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        let log = dir.appendingPathComponent("turns.jsonl")
        guard FileManager.default.createFile(atPath: log.path, contents: nil),
              let handle = try? FileHandle(forWritingTo: log) else {
            AskSession.log.error("ask harness: cannot write \(log.path, privacy: .public)")
            return
        }
        AskSession.log.notice("ask harness writing to \(dir.path, privacy: .public)")
        let only = Set((convs ?? "").split(separator: ",").map(String.init))
        func selected(_ id: String) -> Bool {
            id == "n01" ? only.contains(id) : (only.isEmpty || only.contains(id))
        }

        write(handle, ["kind": "plan", "routes": routes.map(\.rawValue),
                       "convs": Self.conversations.map(\.id).filter { selected($0) }])
        write(handle, renderProbe())

        // A native report snapshot is strictly model-free, including when a
        // caller accidentally combines it with a conversation ID.
        if only.contains("fish-view-only") {
            if only.count != 1 {
                write(handle, ["kind": "fish_snapshot", "error": "fish-view-only cannot be combined with conversations"])
            } else if let web = session.bridge?.webView, let reportWindow = web.window,
                      window === reportWindow, let content = reportWindow.contentView {
                AskHost.shared.presentation = .fish
                try? await Task.sleep(for: .seconds(1))
                if let bitmap = content.bitmapImageRepForCachingDisplay(in: content.bounds) {
                    content.cacheDisplay(in: content.bounds, to: bitmap)
                    if let png = bitmap.representation(using: .png, properties: [:]) {
                        do {
                            try png.write(to: dir.appendingPathComponent("fish-window.png"))
                            write(handle, ["kind": "fish_snapshot", "status": "captured",
                                           "width": bitmap.pixelsWide, "height": bitmap.pixelsHigh])
                        } catch {
                            write(handle, ["kind": "fish_snapshot", "error": "snapshot could not be written"])
                        }
                    } else {
                        write(handle, ["kind": "fish_snapshot", "error": "snapshot could not be encoded"])
                    }
                } else {
                    write(handle, ["kind": "fish_snapshot", "error": "window snapshot unavailable"])
                }
            } else {
                write(handle, ["kind": "fish_snapshot", "error": "report overlay window unavailable"])
            }
            try? handle.close()
            try? dir.path.write(to: latest, atomically: true, encoding: .utf8)
            session.reset()
            return
        }

        // A local reference probe is isolated from provider conversations even
        // if a caller accidentally supplies another harness ID.
        if only.contains("discussion-nav-only") {
            if only.count != 1 {
                write(handle, ["kind": "discussion_navigation", "error": "discussion-nav-only cannot be combined with conversations"])
            } else {
                for result in await session.discussionReferenceProbe() {
                    write(handle, ["kind": "discussion_navigation", "result": result])
                }
            }
            try? handle.close()
            try? dir.path.write(to: latest, atomically: true, encoding: .utf8)
            session.reset()
            return
        }

        // This mode must never enter the provider-backed conversation loop,
        // even if another conversation ID is supplied alongside it.
        if only.contains("nav-only") {
            if only.count != 1 {
                write(handle, ["kind": "navigation", "error": "nav-only cannot be combined with conversations"])
            } else {
                for view in ["quotes", "discussion", "screens", "missing"] {
                    let result = await session.navigationForProbe(view)
                    write(handle, ["kind": "navigation", "view": view, "result": result,
                                   "path": session.bridge?.currentPath ?? ""])
                }
            }
            try? handle.close()
            try? dir.path.write(to: latest, atomically: true, encoding: .utf8)
            session.reset()
            return
        }

        for route in routes {
            for conv in Self.conversations where selected(conv.id) {
                session.reset()
                session.route = route
                session.reset()
                _ = try? await session.agentJS("setQuoteView('all')", [:])
                _ = try? await session.agentJS("setFilter([], '')", [:])
                _ = try? await session.agentJS("mark([])", [:])
                _ = try? await session.agentJS("clearReveal()", [:])
                let baseline = await snapshot(session)
                var setupHidden: [String] = []
                if conv.setup == .hideTwo { setupHidden = await hideTwo(session) }
                for (i, prompt) in conv.turns.enumerated() {
                    let before = await snapshot(session)
                    let rec = await session.sendAndWait(prompt)
                    try? await Task.sleep(for: .milliseconds(800))
                    var row: [String: Any] = [
                        "route": route.rawValue, "conv": conv.id, "turn": i + 1, "prompt": prompt,
                        "before": before, "after": await snapshot(session),
                        "setup_hidden": setupHidden,
                    ]
                    if let rec {
                        row["answer"] = rec.answer
                        row["tools"] = rec.tools
                        row["tool_errors"] = rec.toolErrors
                        row["provider_calls"] = rec.providerCalls
                        row["refs_used"] = rec.refsUsed
                        row["dropped"] = rec.dropped
                        row["verbatim_removed"] = rec.verbatimRemoved
                        row["long_cut"] = rec.longAnswerCut
                        row["last_sent"] = rec.lastSent
                        row["error"] = rec.error ?? NSNull()
                        row["seconds"] = rec.seconds
                        row["usage"] = rec.usage
                    } else {
                        row["error"] = "send refused"
                    }
                    row["panel"] = panelText(session)
                    // Exercise a real reference while the report has an overlay.
                    if UserDefaults.standard.bool(forKey: "BristlenoseAskOverlayHarness"),
                       let kind = ["7": "signal", "c14": "section"][conv.id],
                       let ref = firstRefOfKind(session, kind: kind) {
                        _ = try? await session.agentJS("clearReveal()", [:])
                        session.open(ref)
                        try? await Task.sleep(for: .seconds(2))
                        row["after_ref"] = await snapshot(session)
                    }
                    let tag = "\(route.rawValue)-\(conv.id)-\(i + 1)"
                    await shoot(session, dir: dir, tag: tag)
                    // U1: press the card's button with the Ask window in front,
                    // read the Edit menu as a person would (Q4), then undo.
                    if conv.id == "10" || conv.id == "h9" || (conv.id == "10h" && i == 0),
                       let preview = latestPreview(session) {
                        window?.makeKeyAndOrderFront(nil)
                        session.confirm(preview)
                        row["card_state"] = await settle(session, preview.id)
                        row["after_click"] = await snapshot(session)
                        try? await Task.sleep(for: .milliseconds(600))
                        row["edit_undo_title"] = editUndoTitle()
                        if let b = session.bridge {
                            row["bridge_state"] = ["isEditing": b.isEditing, "canUndo": b.canUndo,
                                                   "canDispatch": b.canDispatch, "undoLabel": b.undoLabel ?? ""]
                        }
                        row["app_active"] = NSApp.isActive
                        // Control: the same menu with the report window in front.
                        if let report = session.bridge?.webView?.window {
                            report.makeKeyAndOrderFront(nil)
                            try? await Task.sleep(for: .milliseconds(600))
                            row["edit_undo_title_report_key"] = editUndoTitle()
                            window?.makeKeyAndOrderFront(nil)
                        }
                        await shoot(session, dir: dir, tag: "\(tag)-clicked")
                        if conv.id == "10" || conv.id == "h9" {
                            // Q4, measured as a person does it: ⌘Z through the
                            // menu bar with the Ask window in front.
                            window?.makeKeyAndOrderFront(nil)
                            NSApp.activate(ignoringOtherApps: true)
                            try? await Task.sleep(for: .milliseconds(500))
                            row["ask_is_key"] = NSApp.keyWindow.map { $0 === AskHost.shared.nativeWindow } ?? false
                            row["first_responder"] = NSApp.keyWindow?.firstResponder.map { String(describing: type(of: $0)) } ?? "nil"
                            let chosen = chooseEditUndo()
                            row["edit_menu_first"] = ["title": chosen.title, "enabled": chosen.enabled, "chosen": chosen.chosen]
                            let handled = chosen.chosen || pressCommandZ()
                            try? await Task.sleep(for: .milliseconds(1500))
                            let afterKey = await snapshot(session)
                            let before = Set((row["before"] as? [String: Any])?["hiddenIds"] as? [String] ?? [])
                            row["undo_by_key"] = ["handled": handled,
                                                  "restored": Set(afterKey["hiddenIds"] as? [String] ?? []) == before]
                            if Set(afterKey["hiddenIds"] as? [String] ?? []) != before {
                                session.bridge?.menuAction("undo")   // put the study back regardless
                                try? await Task.sleep(for: .milliseconds(1500))
                            }
                            row["after_undo"] = await snapshot(session)
                        }
                    }
                    // O1: open each participant's link; the report should show
                    // their session's transcript, and never the crash pane.
                    if conv.id == "1" {
                        var clicks: [[String: Any]] = []
                        for code in ["p1", "p2", "p3"] {
                            guard let ref = firstRef(session, kind: "speaker", value: code) else {
                                clicks.append(["code": code, "missing": true]); continue
                            }
                            session.bridge?.reportCrash = nil
                            session.open(ref)
                            try? await Task.sleep(for: .milliseconds(1500))
                            let snap = await snapshot(session)
                            clicks.append(["code": code, "session": ref.fields["session_id"] ?? "",
                                           "path": snap["native_path"] ?? "",
                                           "crash": session.bridge?.reportCrash != nil])
                            if code == "p3" { row["after_click"] = snap }
                        }
                        row["clicks"] = clicks
                    }
                    write(handle, row)
                }
                // Put the study back as it was, and say whether it is.
                if conv.setup == .hideTwo || conv.setup == .hideThenAsk {
                    session.bridge?.menuAction("undo")
                    try? await Task.sleep(for: .milliseconds(1500))
                }
                let after = await snapshot(session)
                let restored = Set(after["hiddenIds"] as? [String] ?? [])
                    == Set(baseline["hiddenIds"] as? [String] ?? [])
                write(handle, ["route": route.rawValue, "conv": conv.id, "turn": 0, "kind": "restore",
                               "restored": restored])
                if !restored {
                    AskSession.log.error("ask harness: \(conv.id, privacy: .public) left the study changed; stopping")
                    try? handle.close()
                    session.reset()
                    return
                }
            }
        }
        try? handle.close()
        try? dir.path.write(to: latest, atomically: true, encoding: .utf8)
        session.reset()
        AskSession.log.notice("ask harness done: \(dir.path, privacy: .public)")
    }

    /// A model-free row: the panel's own rules on a fixed answer.
    private func renderProbe() -> [String: Any] {
        let probe = AskSession(bridge: nil)
        let d = probe.renderForProbe(
            "One [[r999]] and [[next r998]] and [[banana]] and [[r3]] and [[next r3]] [[next r3]]. "
            + "p2 said “it costs too much for what it is honestly” and spelt "
            + "i-t c-o-s-t-s t-o-o m-u-c-h f-o-r w-h-a-t i-t i-s.",
            seen: ["Honestly it costs too much for what it is honestly, I think."])
        let refsDrawn = d.segments.filter { if case .ref = $0 { return true } else { return false } }.count
        let text = d.segments.map { s -> String in
            if case .text(let t) = s { return t }
            return "[ref]"
        }.joined()
        return ["route": "none", "conv": "0", "turn": 1, "kind": "render",
                "refs_drawn": refsDrawn, "next": d.next.count, "dropped": d.dropped.count,
                "verbatim": d.verbatim.count, "text": text]
    }

    private func settle(_ session: AskSession, _ id: UUID) async -> String {
        for _ in 0..<50 {
            for item in session.items {
                if case .preview(let p) = item, p.id == id, p.state != .applying, p.state != .waiting {
                    return "\(p.state)"
                }
            }
            try? await Task.sleep(for: .milliseconds(100))
        }
        return "timed out"
    }

    /// ⌘Z through the main menu, as the keyboard would send it.
    /// Open the Edit menu the way a click does (its delegate refreshes the
    /// SwiftUI items), then choose its first item if it reads "Undo Hide".
    private func chooseEditUndo() -> (title: String, enabled: Bool, chosen: Bool) {
        guard let edit = NSApp.mainMenu?.items.first(where: { $0.title == "Edit" })?.submenu else { return ("", false, false) }
        edit.delegate?.menuNeedsUpdate?(edit)
        edit.update()
        guard let item = edit.items.first else { return ("", false, false) }
        let title = item.title, enabled = item.isEnabled
        guard enabled, title.hasPrefix("Undo") else { return (title, enabled, false) }
        edit.performActionForItem(at: 0)
        return (title, enabled, true)
    }

    private func pressCommandZ() -> Bool {
        guard let event = NSEvent.keyEvent(with: .keyDown, location: .zero, modifierFlags: .command,
                                           timestamp: ProcessInfo.processInfo.systemUptime,
                                           windowNumber: NSApp.keyWindow?.windowNumber ?? 0, context: nil,
                                           characters: "z", charactersIgnoringModifiers: "z",
                                           isARepeat: false, keyCode: 6) else { return false }
        return NSApp.mainMenu?.performKeyEquivalent(with: event) ?? false
    }

    private func editUndoTitle() -> String {
        guard let edit = NSApp.mainMenu?.items.first(where: { $0.title == "Edit" })?.submenu else { return "" }
        edit.update()
        return edit.items.first?.title ?? ""
    }

    private func hideTwo(_ session: AskSession) async -> [String] {
        session.bridge?.activateLens(.quotes)
        try? await Task.sleep(for: .milliseconds(1500))
        let snap = await snapshot(session)
        let visible = Array((snap["visible"] as? [String] ?? []).prefix(2))
        guard visible.count == 2 else { return [] }
        _ = try? await session.agentJS("hide(a.ids)", ["ids": visible])
        let after = await snapshot(session)
        let hidden = Set(after["hiddenIds"] as? [String] ?? [])
        return visible.filter { hidden.contains($0) }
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

    private func firstRefOfKind(_ session: AskSession, kind: String) -> AskRef? {
        for item in session.items {
            if case .answer(_, let segments, let next, _) = item {
                for case .ref(let ref) in segments where ref.kind == kind { return ref }
                if let ref = next.first(where: { $0.kind == kind }) { return ref }
            }
        }
        return nil
    }

    private func snapshot(_ session: AskSession) async -> [String: Any] {
        do {
            var snap = try await session.agentJS("snapshot()", [:]) as? [String: Any] ?? [:]
            snap["native_path"] = session.bridge?.currentPath ?? ""
            return snap
        } catch {
            return ["snapshot_error": AskSession.errorKind(error)]
        }
    }

    private func panelText(_ session: AskSession) -> [[String: Any]] {
        session.items.map { item -> [String: Any] in
            switch item {
            case .user(_, let t): return ["kind": "user", "text": t]
            case .step(_, let t): return ["kind": "step", "text": t]
            case .notice(_, let t, let k): return ["kind": "notice", "text": t, "notice": "\(k)"]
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

    private func write(_ handle: FileHandle, _ row: [String: Any]) {
        handle.write(Data((AskSession.json(row) + "\n").utf8))
    }
}
#endif
