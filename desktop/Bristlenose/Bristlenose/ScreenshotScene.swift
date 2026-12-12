import Foundation
import AppKit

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

    init(projectsIndex: String, project: String, lens: String, place: String? = nil,
         window: Size, appearance: Appearance, hideDebugChrome: Bool = true) {
        self.projectsIndex = projectsIndex; self.project = project; self.lens = lens
        self.place = place; self.window = window; self.appearance = appearance
        self.hideDebugChrome = hideDebugChrome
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
    func writeShot(of window: NSWindow, environment: [String: String] = ProcessInfo.processInfo.environment) {
        guard let path = environment[Self.environmentKey], let view = window.contentView?.superview ?? window.contentView else { return }
        let url = URL(fileURLWithPath: path).deletingLastPathComponent().appendingPathComponent("scene-shot.png")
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
#endif
