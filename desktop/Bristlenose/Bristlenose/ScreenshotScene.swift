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
    /// For `open: "player"`: the second to park the popout player on, paused. Nil pauses it
    /// wherever the timecode click started it.
    var playerTimecode: Double?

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
        playerTimecode = try c.decodeIfPresent(Double.self, forKey: .playerTimecode)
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
        let state = try parseOpen()
        if let t = playerTimecode {
            guard state == .player, t.isFinite, t >= 0 else {
                throw SceneError.invalid("playerTimecode \(t)")
            }
        }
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
    /// Set once the scene's in-app state is final. Always true for scenes with no player; for
    /// `open: "player"` it turns true after the player is paused, seeked and has drawn.
    @MainActor static var settled = false

    /// Calls `body` once `settled`, polling at most `limit` seconds, then calls it anyway so a
    /// player that never loads still leaves a (wrong) frame to look at, not a hung capture.
    @MainActor
    func whenSettled(limit: TimeInterval = 40, _ body: @escaping @MainActor () -> Void) {
        let deadline = Date().addingTimeInterval(limit)
        func poll() {
            if Self.settled || Date() >= deadline { body(); return }
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.5) { Task { @MainActor in poll() } }
        }
        poll()
    }

    @MainActor
    func openInAppState(cloudImport: CloudImportCoordinator? = nil, webView: WKWebView? = nil,
                        completion: (@MainActor () -> Void)? = nil) {
        guard let state = try? parseOpen() else { Self.settled = true; completion?(); return }
        switch state {
        case .settings(let pane):
            SettingsWindow.shared.show(pane: .init(pane))
        case .player:
            // The popout opens from the page (`window.open` on a timecode click), so click one.
            // Then park it: pause, seek, and wait for the frame, so the shot is a still.
            DispatchQueue.main.asyncAfter(deadline: .now() + 2.5) {
                Task { @MainActor in
                    _ = try? await webView?.callAsyncJavaScript(
                        "document.querySelector('a.timecode[data-participant]')?.click()",
                        arguments: [:], in: nil, contentWorld: .page)
                    await Self.parkPlayer(at: playerTimecode, hideControls: playerTimecode != nil)
                    Self.settled = true
                    completion?()
                }
            }
            return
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
        Self.settled = true
        completion?()
    }

    /// The popout's own page: player.html owns one `<video id="bristlenose-video">` and starts
    /// it playing once loaded. Waits for the popout and its first frame, pauses, seeks (when
    /// asked) and waits for `seeked` and two animation frames, so the still has drawn. Runs in
    /// the player's page world, no UI is touched. Gives up after 30 s, leaving it as it is.
    static let parkPlayerScript = """
    const until = (ok, ms) => new Promise(res => {
        const t0 = Date.now();
        (function tick() { if (ok() || Date.now() - t0 > ms) res(ok()); else setTimeout(tick, 100); })();
    });
    const snap = (outcome, v) => ({
        outcome: outcome, paused: v ? v.paused : null, currentTime: v ? v.currentTime : null,
        readyState: v ? v.readyState : null, status: document.getElementById('status')?.textContent ?? null,
        url: location.href.split('#')[0]
    });
    // The window exists before its page does (about:blank first), so wait for the element too.
    await until(() => document.getElementById('bristlenose-video'), 30000);
    const v = document.getElementById('bristlenose-video');
    if (!v) return snap('no-video', null);
    // player.html loads the recording on the hash, then on loadeddata seeks to the clicked time
    // and calls play(). Pausing before that is undone by it, so wait until it is really playing.
    if (!(await until(() => v.readyState >= 2 && !v.paused && v.currentTime > 0, 30000))) {
        return snap('not-playing', v);
    }
    // Hold it paused against any late play() (a second click, a retry) while parked.
    v.addEventListener('play', () => v.pause());
    v.pause();
    if (seconds !== null) {
        const seeked = new Promise(res => v.addEventListener('seeked', res, { once: true }));
        v.currentTime = seconds;
        await Promise.race([seeked, new Promise(r => setTimeout(r, 5000))]);
        await until(() => v.readyState >= 2, 5000);
    }
    v.pause();
    // A store still shows the picture, not the transport bar and volume pill WebKit draws on
    // hover: drop the attribute and hide the pseudo-elements, so a pointer over the window
    // cannot bring them back.
    if (hideControls) {
        v.controls = false;
        v.removeAttribute('controls');
        const st = document.createElement('style');
        st.textContent = 'video::-webkit-media-controls, video::-webkit-media-controls-enclosure, ' +
            'video::-webkit-media-controls-panel { display: none !important; -webkit-appearance: none; }';
        document.head.appendChild(st);
    }
    // No caption on the still either: the viewer's subtitle setting can attach a track (the dark
    // run showed one, the light run none), and one may arrive late, so guard new tracks too.
    const mute = () => { for (const t of v.textTracks) t.mode = 'disabled'; };
    mute();
    v.textTracks.addEventListener('addtrack', mute);
    await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
    // Stable means two readings 600 ms apart agree: nothing is advancing the clip.
    const first = v.currentTime;
    await new Promise(r => setTimeout(r, 600));
    const out = snap(v.paused && v.currentTime === first ? 'paused' : 'moving', v);
    out.wanted = seconds;
    out.captionsHidden = Array.from(v.textTracks).every(t => t.mode === 'disabled');
    out.controlsHidden = !v.controls && !v.hasAttribute('controls');
    return out;
    """

    /// What the last park saw, written into `scene-ready.json` and `scene-windows.json` so a
    /// capture can be judged without a screen. Nil for a scene with no player.
    @MainActor static var playerReport: [String: Any]?

    /// The report as it stands now: whether the popout is key and the app active is read when a
    /// file is written, not remembered from earlier, so an inactive shot can be refused.
    @MainActor
    static func playerReportNow() -> [String: Any]? {
        guard var report = playerReport else { return nil }
        let window = NSApp.windows.compactMap { $0.contentView as? PlayerWebView }.first?.window
        report["isKey"] = (window?.isKeyWindow ?? false) && NSApp.isActive
        return report
    }

    /// Moves the pointer just below-left of `window`, on the same screen, so no hover state
    /// survives into the shot. Scene-only; the capture owns the machine while it runs.
    @MainActor
    static func parkPointer(outside window: NSWindow) {
        guard let screen = window.screen ?? NSScreen.main else { return }
        let primaryHeight = NSScreen.screens.first?.frame.height ?? screen.frame.height
        let x = max(screen.frame.minX + 4, window.frame.minX - 40)
        let y = max(screen.frame.minY + 4, window.frame.minY - 40)
        CGWarpMouseCursorPosition(CGPoint(x: x, y: primaryHeight - y))
    }

    /// Finds the popout (up to 15 s), parks the player, then lets the window draw. Logs the
    /// outcome; a failure leaves the player as it was rather than blocking the scene.
    @MainActor
    static func parkPlayer(at seconds: Double?, hideControls: Bool = false) async {
        var player: WKWebView?
        for _ in 0..<30 {
            player = NSApp.windows.compactMap { $0.contentView as? PlayerWebView }.first
            if player != nil { break }
            try? await Task.sleep(nanoseconds: 500_000_000)
        }
        guard let player else { NSLog("screenshot scene: player did not open"); return }
        // The window exists on about:blank before the player page loads, and a navigation kills
        // a running script (the first real capture found "no-video"): so wait until the player's
        // own element is there, then run the script on the loaded page.
        for _ in 0..<60 {
            let there = try? await player.callAsyncJavaScript(
                "return !!document.getElementById('bristlenose-video')",
                arguments: [:], in: nil, contentWorld: .page) as? Bool
            if there == true, !player.isLoading { break }
            try? await Task.sleep(nanoseconds: 500_000_000)
        }
        let result = try? await player.callAsyncJavaScript(
            parkPlayerScript, arguments: ["seconds": seconds.map { $0 as Any } ?? NSNull(), "hideControls": hideControls],
            in: nil, contentWorld: .page)
        let report = (result as? [String: Any]) ?? ["outcome": "script-failed"]
        playerReport = report
        NSLog("screenshot scene: player \(report["outcome"] as? String ?? "?") \(report)")
        if hideControls, let window = player.window { Self.parkPointer(outside: window) }
        // Let the compositor present the paused frame before any file says "ready".
        try? await Task.sleep(nanoseconds: 700_000_000)
        // Last of all: the pause and the pointer move can leave the popout inactive (grey
        // traffic lights), so make it key and the app active, once everything else is done.
        if let window = player.window {
            NSApp.activate(ignoringOtherApps: true)
            window.makeKeyAndOrderFront(nil)
            try? await Task.sleep(nanoseconds: 400_000_000)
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
        var payload: [String: Any] = ["windows": titles, "key": subject?.title ?? ""]
        if let report = Self.playerReportNow() { payload["player"] = report }
        // Written after a beat so the key change has drawn before a script reads the file.
        DispatchQueue.main.asyncAfter(deadline: .now() + 1.0) {
            if let data = try? JSONSerialization.data(withJSONObject: payload) {
                try? data.write(to: dir.appendingPathComponent("scene-windows.json"), options: .atomic)
            }
        }
    }


    @MainActor
    func writeReady(frame: CGRect?, environment: [String: String] = ProcessInfo.processInfo.environment) {
        guard let path = environment[Self.environmentKey] else { return }
        let url = URL(fileURLWithPath: path).deletingLastPathComponent()
            .appendingPathComponent("scene-ready.json")
        var payload: [String: Any] = [
            "project": project, "lens": lens, "appearance": appearance.rawValue,
            "locale": Locale.preferredLanguages.first ?? "",
            "frame": frame.map { [$0.origin.x, $0.origin.y, $0.size.width, $0.size.height] } ?? [],
            "state": "spa-mounted",
        ]
        if let report = Self.playerReportNow() { payload["player"] = report }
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
