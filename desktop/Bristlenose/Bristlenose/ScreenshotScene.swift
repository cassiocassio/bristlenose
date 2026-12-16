import Foundation
import AppKit
import WebKit

#if DEBUG
/// A named, reproducible state of the app for screenshots (Debug builds only).
///
/// Trigger: `BRISTLENOSE_DEBUG_SCREENSHOT_SCENE=<path to scene.json>`.
/// This file is the pure half: parse and validate. Wiring it to the window
/// (isolated project index, appearance, size, hidden debug chrome, the
/// `scene-ready.json` handshake) is a separate step, see
/// `docs/design-screenshots.md`. A bad scene is a visible no-op, never a
/// half-applied one.
struct ScreenshotScene: Codable, Equatable {
    struct Size: Codable, Equatable {
        var width: Double
        var height: Double
    }

    enum Appearance: String, Codable { case light, dark }

    static let environmentKey = "BRISTLENOSE_DEBUG_SCREENSHOT_SCENE"

    var projectsIndex: String
    var project: String
    var lens: String
    var place: String?
    var window: Size
    var appearance: Appearance
    var hideDebugChrome: Bool = true
    /// An in-app state to open once the report is up: `settings:<pane>` or
    /// `import:<platform>:<scenario>`. Nil leaves the window as is.
    var open: String?
    /// Fixed provider statuses for the Settings board, keyed by provider id (`anthropic`,
    /// `openai`, `google`, `azure`, `local`), value `online` or `notSetUp`. Display only.
    var llmStatuses: [String: String]?
    /// Size, in points, to give the window `open` creates (the window's own size is otherwise
    /// whatever the app last remembered, so a shot would vary from run to run).
    var openSize: Size?

    init(projectsIndex: String, project: String, lens: String, place: String? = nil,
         window: Size, appearance: Appearance, hideDebugChrome: Bool = true, open: String? = nil) {
        self.projectsIndex = projectsIndex; self.project = project; self.lens = lens
        self.place = place; self.window = window; self.appearance = appearance
        self.hideDebugChrome = hideDebugChrome; self.open = open
    }

    // Synthesised Codable requires a defaulted `var` too; a scene may omit it.
    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        projectsIndex = try c.decode(String.self, forKey: .projectsIndex)
        project = try c.decode(String.self, forKey: .project)
        lens = try c.decode(String.self, forKey: .lens)
        place = try c.decodeIfPresent(String.self, forKey: .place)
        window = try c.decode(Size.self, forKey: .window)
        appearance = try c.decode(Appearance.self, forKey: .appearance)
        hideDebugChrome = try c.decodeIfPresent(Bool.self, forKey: .hideDebugChrome) ?? true
        open = try c.decodeIfPresent(String.self, forKey: .open)
        llmStatuses = try c.decodeIfPresent([String: String].self, forKey: .llmStatuses)
        openSize = try c.decodeIfPresent(Size.self, forKey: .openSize)
    }

    /// What `open` asks for, parsed. Nil means no in-app state.
    enum InAppState: Equatable {
        case settings(pane: String)
        case cloudImport(platform: CloudPlatform, scenario: CloudImportScenario)
        /// Clicks the first playable timecode on the page, which opens the popout player.
        case player
    }

    static let settingsPanes: Set<String> =
        ["general", "appearance", "llm", "transcription", "accounts", "mcpAgents"]

    func parseOpen() throws -> InAppState? {
        guard let open else { return nil }
        let parts = open.split(separator: ":", omittingEmptySubsequences: false).map(String.init)
        switch (parts.first, parts.count) {
        case ("settings", 2) where Self.settingsPanes.contains(parts[1]):
            return .settings(pane: parts[1])
        case ("player", 1):
            return .player
        case ("import", 3):
            guard let platform = CloudPlatform(rawValue: parts[1]),
                  let scenario = CloudImportScenario(rawValue: parts[2])
            else { throw SceneError.invalid("open \(open)") }
            return .cloudImport(platform: platform, scenario: scenario)
        default:
            throw SceneError.invalid("open \(open)")
        }
    }

    /// Lens spellings the scene may name (LensMemory's).
    static let knownLenses: Set<String> =
        ["project", "sessions", "quotes", "codebook", "signals", "discussion", "screens"]

    enum SceneError: Error, Equatable {
        case unreadable(String)
        case malformed(String)
        case invalid(String)
    }

    static func load(from url: URL) throws -> ScreenshotScene {
        guard let data = try? Data(contentsOf: url) else {
            throw SceneError.unreadable(url.path)
        }
        let scene: ScreenshotScene
        do { scene = try JSONDecoder().decode(ScreenshotScene.self, from: data) }
        catch { throw SceneError.malformed("\(error)") }
        try scene.validate()
        return scene
    }

    func validate() throws {
        guard Self.knownLenses.contains(lens) else { throw SceneError.invalid("lens \(lens)") }
        guard window.width >= 400, window.height >= 300 else {
            throw SceneError.invalid("window \(window.width)x\(window.height)")
        }
        guard !project.isEmpty, !projectsIndex.isEmpty else { throw SceneError.invalid("project") }
        _ = try parseOpen()
        for (k, v) in llmStatuses ?? [:] {
            guard LLMProvider(rawValue: k) != nil, v == "online" || v == "notSetUp" else {
                throw SceneError.invalid("llmStatuses \(k)=\(v)")
            }
        }
    }

    /// The scene for this launch, read once. Nil in every normal launch.
    static let active: ScreenshotScene? = {
        let scene = fromEnvironment()
        scene?.applyAppearance()
        NSLog("screenshot scene: \(scene == nil ? "none" : "active \(scene!.project)/\(scene!.lens)")")
        return scene
    }()

    var projectsIndexURL: URL { URL(fileURLWithPath: projectsIndex) }

    /// Overrides the app's own appearance key for this launch only, before the first window
    /// draws. The argument domain lives in memory and outranks the stored value, so the
    /// owner's persisted setting is never written (a Debug build shares `app.bristlenose`).
    func applyAppearance() {
        var args = UserDefaults.standard.volatileDomain(forName: UserDefaults.argumentDomain)
        args["appearance"] = appearance.rawValue
        UserDefaults.standard.setVolatileDomain(args, forName: UserDefaults.argumentDomain)
    }

    /// Tells a capture script the report is up: written beside the scene file when the SPA
    /// reports it is mounted (`DocumentState.spa`). The script still waits for its own
    /// settle, since lens restore and data loading follow the mount.
    /// Opens the scene's in-app state, if any. Settings is an AppKit window; the import sheet is
    /// driven by the same notification the Diagnostics menu posts.
    @MainActor
    func openInAppState(cloudImport: CloudImportCoordinator? = nil, webView: WKWebView? = nil) {
        guard let state = try? parseOpen() else { return }
        switch state {
        case .settings(let pane):
            SettingsWindow.shared.show(pane: .init(pane))
        case .player:
            // The popout opens from the page (`window.open` on a timecode click), so click one.
            DispatchQueue.main.asyncAfter(deadline: .now() + 2.5) {
                Task { @MainActor in
                    _ = try? await webView?.callAsyncJavaScript(
                        "document.querySelector('a.timecode[data-participant]')?.click()",
                        arguments: [:], in: nil, contentWorld: .page)
                }
            }
        case .cloudImport(let platform, let scenario):
            NotificationCenter.default.post(
                name: .openCloudImportFixture,
                object: FixtureRequest(platform: platform, scenario: scenario))
            // The store frame shows the interviews ticked (not the internal meetings). The rows
            // load asynchronously, so tick once they are there.
            DispatchQueue.main.asyncAfter(deadline: .now() + 2.5) {
                cloudImport?.store?.tickInterviewsForScene()
            }
        }
    }

    /// Renders every other visible app window (Settings, a sheet host, the import window) to
    /// `scene-shot-<n>.png` beside the scene file, with the title in `scene-windows.json`.
    @MainActor
    func writeOpenedWindows(excluding main: NSWindow?) {
        guard let path = ProcessInfo.processInfo.environment[Self.environmentKey] else { return }
        let dir = URL(fileURLWithPath: path).deletingLastPathComponent()
        let others = NSApp.windows.filter { $0 !== main && $0.isVisible && $0.frame.width > 200 }
        if let size = openSize, let w = others.first {
            var f = w.frame
            f.size = NSSize(width: size.width, height: size.height)
            w.setFrame(f, display: true)
            w.center()
        }
        var titles: [String] = []
        for (n, w) in others.enumerated() {
            titles.append(w.title)
            writeShot(of: w, to: dir.appendingPathComponent("scene-shot-\(n).png"))
        }
        // The scene's subject is the window it opened, else the main one. Make it key so the real
        // capture draws it active (coloured traffic lights); an inactive window draws grey.
        let subject = others.first ?? main
        subject?.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
        let payload: [String: Any] = ["windows": titles, "key": subject?.title ?? ""]
        // Written after a beat so the key change has drawn before a script reads the file.
        DispatchQueue.main.asyncAfter(deadline: .now() + 1.0) {
            if let data = try? JSONSerialization.data(withJSONObject: payload) {
                try? data.write(to: dir.appendingPathComponent("scene-windows.json"), options: .atomic)
            }
        }
    }


    func writeReady(frame: CGRect?, environment: [String: String] = ProcessInfo.processInfo.environment) {
        guard let path = environment[Self.environmentKey] else { return }
        let url = URL(fileURLWithPath: path).deletingLastPathComponent()
            .appendingPathComponent("scene-ready.json")
        let payload: [String: Any] = [
            "project": project, "lens": lens, "appearance": appearance.rawValue,
            "locale": Locale.preferredLanguages.first ?? "",
            "frame": frame.map { [$0.origin.x, $0.origin.y, $0.size.width, $0.size.height] } ?? [],
            "state": "spa-mounted",
        ]
        if let data = try? JSONSerialization.data(withJSONObject: payload, options: [.sortedKeys]) {
            try? data.write(to: url, options: .atomic)
        }
    }

    /// Captures the scene's own window to `scene-shot.png` beside the scene file. Rendered by
    /// the app from its own view, so it needs no screen-recording permission and no display.
    @MainActor
    func writeShot(of window: NSWindow, to target: URL? = nil, environment: [String: String] = ProcessInfo.processInfo.environment) {
        guard let path = environment[Self.environmentKey], let view = window.contentView?.superview ?? window.contentView else { return }
        let url = target ?? URL(fileURLWithPath: path).deletingLastPathComponent().appendingPathComponent("scene-shot.png")
        guard let rep = view.bitmapImageRepForCachingDisplay(in: view.bounds) else { return }
        view.cacheDisplay(in: view.bounds, to: rep)
        if let png = rep.representation(using: .png, properties: [:]) { try? png.write(to: url, options: .atomic) }
    }

    /// The scene named by the environment, or nil when none is set or it is bad.
    static func fromEnvironment(_ env: [String: String] = ProcessInfo.processInfo.environment,
                                log: (String) -> Void = { print($0) }) -> ScreenshotScene? {
        guard let path = env[environmentKey], !path.isEmpty else { return nil }
        do { return try load(from: URL(fileURLWithPath: path)) }
        catch { log("screenshot scene ignored: \(error)"); return nil }
    }
}

extension CloudImportStore {
    /// Scene-only: tick the interview rows, leave the internal meetings unticked.
    @MainActor
    func tickInterviewsForScene() {
        for row in visibleRows where row.title.localizedCaseInsensitiveContains("interview")
            && !row.title.localizedCaseInsensitiveContains("debrief") {
            _ = toggle(row.id)
        }
    }
}
#endif
