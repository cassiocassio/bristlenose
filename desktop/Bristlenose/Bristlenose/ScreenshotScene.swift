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
    /// An in-app state to open once the report is up: `settings:<pane>`,
    /// `import:<platform>:<scenario>`, `player`, `popover:<control>` (presses a toolbar control and
    /// leaves its popover open) or `toolbar:<control>` (presses it, expects no popover). `<control>`
    /// is `export`, or the control's accessibility label or help text as the app shows it.
    /// Nil leaves the window as is.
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
    /// For `open: "web"`: steps run in the report page once it is up, in order, to reach a state of
    /// the web content (stars, a picker, an edit, an expanded card) inside the real Mac window.
    var webSteps: [WebStep]?

    /// One step of `webSteps`; exactly one action key is set. `selector` + `nth` pick the element.
    struct WebStep: Codable, Equatable {
        var click: String?       // CSS selector: mouse down, up and click on the nth match
        var hover: String?       // CSS selector: park the REAL pointer over the nth match (CSS :hover)
        var type: String?        // text typed into the focused field or editable element
        var wait: Double?        // milliseconds
        var scrollTop: Bool?     // scroll the page to the top
        var nth: Int?
        var text: String?        // with click/hover: only elements whose whole text is this
    }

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
        webSteps = try c.decodeIfPresent([WebStep].self, forKey: .webSteps)
    }

    /// What `open` asks for, parsed. Nil means no in-app state.
    enum InAppState: Equatable {
        case settings(pane: String)
        case cloudImport(platform: CloudPlatform, scenario: CloudImportScenario)
        /// Clicks the first playable timecode on the page, which opens the popout player.
        case player
        /// Presses a toolbar control through its accessibility element, as VoiceOver would, so the
        /// shot shows the shipped behaviour. `expectsPopover` makes the scene wait for the popover.
        case toolbar(target: String, expectsPopover: Bool)
        /// Runs `webSteps` in the report page.
        case web
        /// Presses the real Export toolbar button, then the real row that opens the named sheet
        /// (`sheet:miro`), and waits for the sheet to attach to the window.
        case sheet(String)
    }

    /// Sheets the scene can open, and the text the Export popover row that opens each one carries.
    static let sheetRows: [String: String] = ["miro": "Miro"]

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
        case ("web", 1):
            return .web
        case ("sheet", 2) where Self.sheetRows[parts[1]] != nil:
            return .sheet(parts[1])
        case ("popover", _), ("toolbar", _):
            let target = open.split(separator: ":", maxSplits: 1, omittingEmptySubsequences: false)
                .dropFirst().first.map(String.init)?.trimmingCharacters(in: .whitespaces) ?? ""
            guard !target.isEmpty else { throw SceneError.invalid("open \(open)") }
            return .toolbar(target: target, expectsPopover: parts[0] == "popover")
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
        if webSteps != nil, state != .web { throw SceneError.invalid("webSteps without open web") }
        for step in webSteps ?? [] {
            let actions = [step.click != nil, step.hover != nil, step.type != nil, step.wait != nil, step.scrollTop != nil]
            guard actions.filter({ $0 }).count == 1, (step.nth ?? 0) >= 0, (step.wait ?? 0) >= 0 else {
                throw SceneError.invalid("webSteps \(step)")
            }
        }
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
        case .web:
            DispatchQueue.main.asyncAfter(deadline: .now() + 3.0) {
                Task { @MainActor in
                    await Self.runWebSteps(webSteps ?? [], in: webView)
                    Self.settled = true
                    completion?()
                }
            }
            return
        case .toolbar(let target, let expectsPopover):
            // Give the lens and its toolbar items time to appear (the Export popover's rows
            // depend on the active tab), then press the real control and wait for the result.
            DispatchQueue.main.asyncAfter(deadline: .now() + 3.0) {
                Task { @MainActor in
                    await Self.pressToolbarControl(target: target, expectsPopover: expectsPopover)
                    Self.settled = true
                    completion?()
                }
            }
            return
        case .sheet(let name):
            DispatchQueue.main.asyncAfter(deadline: .now() + 3.0) {
                Task { @MainActor in
                    await Self.openSheet(named: name)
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


    // MARK: Native toolbar controls and their popovers

    /// What the last toolbar press found, for `scene-ready.json` and `scene-windows.json`.
    @MainActor static var toolbarReport: [String: Any]?

    /// Whether an accessibility description names the control `target` asks for. `export` is the
    /// Export button whatever the language (its help carries the shortcut); anything else matches
    /// a label, title or help text exactly, or a help text that opens with it ("Tags (⌥⌘T)").
    static func controlMatches(target: String, label: String?, title: String?, help: String?) -> Bool {
        let want = target.lowercased()
        let texts = [label, title, help].compactMap { $0?.lowercased() }
        if want == "export" {
            if let help, help.contains("\u{21E7}\u{2318}E") { return true }
            return texts.contains("export")
        }
        return texts.contains { $0 == want || $0.hasPrefix(want + " (") }
    }

    private static let pressableRoles: Set<NSAccessibility.Role> =
        [.button, .popUpButton, .menuButton, .checkBox, .radioButton, .disclosureTriangle]

    /// The first pressable accessibility element under `window` that `controlMatches`. Walks the
    /// window's whole frame view, so the toolbar (outside the content view) is included.
    @MainActor
    static func findControl(in window: NSWindow, target: String, seen: ((String) -> Void)? = nil) -> NSObject? {
        var visited = 0
        func visit(_ node: Any, depth: Int) -> NSObject? {
            guard depth < 40, visited < 50_000, let obj = node as? NSObject else { return nil }
            visited += 1
            if let acc = obj as? NSAccessibilityProtocol {
                if let role = acc.accessibilityRole(), pressableRoles.contains(role) {
                    seen?("\(role.rawValue)|\(acc.accessibilityLabel() ?? "")|\(acc.accessibilityTitle() ?? "")|\(acc.accessibilityHelp() ?? "")")
                }
                if let role = acc.accessibilityRole(), pressableRoles.contains(role),
                   controlMatches(target: target, label: acc.accessibilityLabel(),
                                  title: acc.accessibilityTitle(), help: acc.accessibilityHelp()) {
                    return obj
                }
                for child in acc.accessibilityChildren() ?? [] {
                    if let hit = visit(child, depth: depth + 1) { return hit }
                }
            }
            if let view = obj as? NSView {
                for sub in view.subviews { if let hit = visit(sub, depth: depth + 1) { return hit } }
            }
            return nil
        }
        // The toolbar first: the sidebar's rows are thousands of elements and would use the budget.
        let frame = window.contentView?.superview ?? window.contentView
        var toolbars: [NSView] = []
        func collect(_ v: NSView, _ d: Int) {
            if String(describing: type(of: v)).contains("ToolbarView") { toolbars.append(v); return }
            if d < 6 { for sub in v.subviews { collect(sub, d + 1) } }
        }
        if let frame { collect(frame, 0) }
        for t in toolbars { if let hit = visit(t, depth: 0) { return hit } }
        return visit(frame as Any, depth: 0)
    }

    /// A toolbar item (`NSToolbarItem`) whose label, tooltip or help names the target. SwiftUI keeps its
    /// accessibility tree unbuilt until an assistive client asks, so toolbar buttons are found here.
    @MainActor
    static func findToolbarItemView(in window: NSWindow, target: String) -> NSView? {
        for item in window.toolbar?.items ?? [] {
            guard let view = item.view else { continue }
            let tip = item.toolTip ?? view.toolTip
            if controlMatches(target: target, label: item.label, title: item.paletteLabel, help: tip) { return view }
        }
        return nil
    }

    /// Delivers a real left click to the window at the centre of `view`, through `NSWindow.sendEvent`:
    /// the same path a pointer takes, in-process, so it needs no accessibility permission.
    @MainActor
    static func click(_ view: NSView, in window: NSWindow) {
        let centre = view.convert(NSPoint(x: view.bounds.midX, y: view.bounds.midY), to: nil)
        for type in [NSEvent.EventType.leftMouseDown, .leftMouseUp] {
            if let e = NSEvent.mouseEvent(with: type, location: centre, modifierFlags: [],
                                          timestamp: ProcessInfo.processInfo.systemUptime,
                                          windowNumber: window.windowNumber, context: nil,
                                          eventNumber: 0, clickCount: 1, pressure: type == .leftMouseDown ? 1 : 0) {
                window.sendEvent(e)
            }
        }
    }

    /// What the steps did, for the ready files: one entry per step with its outcome.
    @MainActor static var webReport: [String]?

    /// Page script for one DOM step. Returns "ok" or why not; the page is never left half-driven.
    static let webStepScript = """
    let els = Array.from(document.querySelectorAll(selector));
    if (text) els = els.filter(e => e.textContent.trim() === text);
    const el = els[nth];
    if (!el) return 'no-match:' + els.length;
    if (kind === 'click') {
        for (const t of ['mousedown', 'mouseup', 'click']) {
            el.dispatchEvent(new MouseEvent(t, { bubbles: true, cancelable: true, view: window, button: 0 }));
        }
        if (el.focus) el.focus();
        return 'ok';
    }
    // hover: report the element's centre in page points; the host moves the real pointer there.
    el.scrollIntoView({ block: 'nearest' });
    const r = el.getBoundingClientRect();
    return [r.left + r.width / 2, r.top + r.height / 2];
    """

    static let webTypeScript = """
    const el = document.activeElement;
    if (!el) return 'no-focus';
    if (el.isContentEditable) { document.execCommand('insertText', false, text); return 'ok'; }
    const proto = el.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
    const set = Object.getOwnPropertyDescriptor(proto, 'value')?.set;
    if (!set) return 'not-a-field';
    set.call(el, (el.value || '') + text);
    el.dispatchEvent(new Event('input', { bubbles: true }));
    return 'ok';
    """

    @MainActor
    static func runWebSteps(_ steps: [WebStep], in webView: WKWebView?) async {
        var log: [String] = []
        defer { webReport = log; NSLog("screenshot scene: web steps \(log)") }
        guard let webView else { log.append("no-webview"); return }
        var lastWasHover = false
        for step in steps {
            let nth = step.nth ?? 0
            lastWasHover = false
            if let ms = step.wait { try? await Task.sleep(nanoseconds: UInt64(ms * 1_000_000)); log.append("wait"); continue }
            if step.scrollTop == true {
                _ = try? await webView.callAsyncJavaScript("window.scrollTo(0, 0)", arguments: [:], in: nil, contentWorld: .page)
                log.append("scrollTop"); continue
            }
            if let text = step.type {
                let r = try? await webView.callAsyncJavaScript(webTypeScript, arguments: ["text": text], in: nil, contentWorld: .page)
                log.append("type:\(r as? String ?? "?")"); continue
            }
            if let sel = step.click {
                let r = try? await webView.callAsyncJavaScript(webStepScript, arguments: ["selector": sel, "nth": nth, "kind": "click", "text": step.text ?? ""], in: nil, contentWorld: .page)
                log.append("click \(sel)[\(nth)]:\(r as? String ?? "?")")
                try? await Task.sleep(nanoseconds: 400_000_000); continue
            }
            if let sel = step.hover {
                let r = try? await webView.callAsyncJavaScript(webStepScript, arguments: ["selector": sel, "nth": nth, "kind": "hover", "text": step.text ?? ""], in: nil, contentWorld: .page)
                guard let xy = r as? [Double], xy.count == 2, let window = webView.window else {
                    log.append("hover \(sel)[\(nth)]:\(String(describing: r))"); continue
                }
                movePointer(toPagePoint: CGPoint(x: xy[0], y: xy[1]), in: webView, window: window)
                log.append("hover \(sel)[\(nth)]:ok")
                lastWasHover = true
                try? await Task.sleep(nanoseconds: 500_000_000)
            }
        }
        if !lastWasHover, let window = webView.window { parkPointer(outside: window) }
        try? await Task.sleep(nanoseconds: 600_000_000)
    }

    /// Puts the real pointer at a page point, and tells the window it moved, so CSS `:hover` applies.
    @MainActor
    static func movePointer(toPagePoint p: CGPoint, in view: NSView, window: NSWindow) {
        // Page coordinates start below the toolbar inset the web view lets its content run under.
        let top = view.safeAreaInsets.top
        let inView = NSPoint(x: p.x, y: view.isFlipped ? p.y + top : view.bounds.height - (p.y + top))
        let inWindow = view.convert(inView, to: nil)
        let screenPoint = window.convertPoint(toScreen: inWindow)
        let primaryHeight = NSScreen.screens.first?.frame.height ?? 0
        CGWarpMouseCursorPosition(CGPoint(x: screenPoint.x, y: primaryHeight - screenPoint.y))
        window.acceptsMouseMovedEvents = true
        if let e = NSEvent.mouseEvent(with: .mouseMoved, location: inWindow, modifierFlags: [],
                                      timestamp: ProcessInfo.processInfo.systemUptime,
                                      windowNumber: window.windowNumber, context: nil,
                                      eventNumber: 0, clickCount: 0, pressure: 0) {
            window.sendEvent(e)
        }
    }

    /// Visible popover windows (`_NSPopoverWindow`, SwiftUI's `.popover` included).
    @MainActor
    static func popoverWindows() -> [NSWindow] {
        NSApp.windows.filter { $0.isVisible && String(describing: type(of: $0)).contains("Popover") }
    }

    /// Every text an accessibility tree under `root` shows, deduplicated, in reading order.
    @MainActor
    static func visibleTexts(under root: Any?) -> [String] {
        var out: [String] = []
        var visited = 0
        func visit(_ node: Any, depth: Int) {
            guard depth < 40, visited < 5_000, let obj = node as? NSObject else { return }
            visited += 1
            if let acc = obj as? NSAccessibilityProtocol {
                for t in [acc.accessibilityLabel(), acc.accessibilityTitle(),
                          acc.accessibilityValue() as? String] {
                    if let t, !t.isEmpty, !out.contains(t) { out.append(t) }
                }
                for child in acc.accessibilityChildren() ?? [] { visit(child, depth: depth + 1) }
            }
            if let view = obj as? NSView { for sub in view.subviews { visit(sub, depth: depth + 1) } }
        }
        if let root { visit(root, depth: 0) }
        return out
    }

    /// Presses the control, then (for a popover) waits up to 5 s for it. Records what happened in
    /// `toolbarReport`; a missing control or popover is reported, never faked.
    @MainActor
    static func pressToolbarControl(target: String, expectsPopover: Bool) async {
        NSApp.activate(ignoringOtherApps: true)
        let main = NSApp.windows.first(where: { $0.isVisible && $0.canBecomeMain })
        main?.makeKeyAndOrderFront(nil)
        var report: [String: Any] = ["target": target, "expectsPopover": expectsPopover]
        var control: NSObject?
        for _ in 0..<10 {
            if let main, let hit = findControl(in: main, target: target) { control = hit; break }
            try? await Task.sleep(nanoseconds: 500_000_000)
        }
        var itemView: NSView?
        if control == nil, let main { itemView = findToolbarItemView(in: main, target: target) }
        report["found"] = control != nil || itemView != nil
        if control == nil, let main {
            report["toolbarItems"] = (main.toolbar?.items ?? []).map {
                "\($0.itemIdentifier.rawValue)|\($0.label)|\($0.toolTip ?? "")|\($0.view.map { String(describing: type(of: $0)) } ?? "-")" }
        }
        if control == nil, itemView == nil, let main {
            var all: [String] = []
            _ = findControl(in: main, target: "\u{0}", seen: { all.append($0) })
            report["candidates"] = Array(NSOrderedSet(array: all).array.compactMap { $0 as? String }.prefix(40))
            var tree: [String] = []
            func dump(_ v: NSView, _ d: Int) {
                guard d < 4, tree.count < 60 else { return }
                let acc = v as NSAccessibilityProtocol
                tree.append(String(repeating: " ", count: d) + String(String(describing: type(of: v)).prefix(60))
                    + " [\(acc.accessibilityRole()?.rawValue ?? "-")|\(acc.accessibilityLabel() ?? "")] \(Int(v.frame.minX)),\(Int(v.frame.width))")
                for sub in v.subviews { dump(sub, d + 1) }
            }
            if let f = main.contentView?.superview { for sub in f.subviews where !(sub === main.contentView) { dump(sub, 0) } }
            func axDump(_ node: Any, _ d: Int, _ out: inout [String]) {
                guard d < 10, out.count < 60, let o = node as? NSObject, let a = o as? NSAccessibilityProtocol else { return }
                out.append(String(repeating: " ", count: d) + "\(type(of: o))|\(a.accessibilityRole()?.rawValue ?? "-")|\(a.accessibilityLabel() ?? "")|\(a.accessibilityHelp() ?? "")")
                for c in a.accessibilityChildren() ?? [] { axDump(c, d + 1, &out) }
            }
            func platters(_ v: NSView) {
                if String(describing: type(of: v)).contains("ToolbarPlatterView") {
                    tree.append("PLATTER \(Int(v.frame.minX))")
                    func hosts(_ x: NSView) {
                        if String(describing: type(of: x)).contains("HostingView") {
                            var o: [String] = []; axDump(x, 0, &o); tree += o.map { "   AX " + $0 }
                        } else { for sub in x.subviews { hosts(sub) } }
                    }
                    hosts(v)
                } else { for sub in v.subviews { platters(sub) } }
            }
            if let f = main.contentView?.superview { platters(f) }
            report["viewTree"] = tree
            report["windowChildren"] = (main.accessibilityChildren() ?? []).map { String(describing: type(of: $0)) }
        }
        if let control {
            report["pressed"] = (control as? NSAccessibilityProtocol)?.accessibilityPerformPress() ?? false
            report["how"] = "accessibility"
        } else if let itemView, let main {
            click(itemView, in: main)
            report["pressed"] = true
            report["how"] = "click"
        }
        toolbarReport = report
        NSLog("screenshot scene: toolbar \(report)")
        if expectsPopover {
            for _ in 0..<10 {
                if !popoverWindows().isEmpty { break }
                try? await Task.sleep(nanoseconds: 500_000_000)
            }
            // Let the popover finish its presentation animation and lay out its rows.
            try? await Task.sleep(nanoseconds: 800_000_000)
        }
        NSLog("screenshot scene: toolbar popover \(String(describing: toolbarReportNow()?["popover"]))")
    }

    /// The report as it stands now: the popover is read live, so a capture can be refused if it
    /// closed (a transient popover dismisses itself when the app loses focus).
    @MainActor
    static func toolbarReportNow() -> [String: Any]? {
        guard var report = toolbarReport else { return nil }
        let main = NSApp.windows.first(where: { $0.isVisible && $0.canBecomeMain && !popoverWindows().contains($0) })
        report["isKey"] = (main?.isKeyWindow ?? false) && NSApp.isActive
        if let pop = popoverWindows().first, let main {
            let p = pop.frame, m = main.frame
            let primaryHeight = NSScreen.screens.first?.frame.height ?? 0
            let union = p.union(m)
            report["popover"] = [
                "showing": true,
                "class": String(describing: type(of: pop)),
                // Points, origin at the main window's top-left, y down.
                "frameInWindow": [p.minX - m.minX, m.maxY - p.maxY, p.width, p.height],
                // Points, global display space (origin top-left of the primary screen, y down),
                // the rectangle for `screencapture -R` that holds the window and its popover.
                "captureRectGlobal": [union.minX, primaryHeight - union.maxY, union.width, union.height],
                "mainFrameGlobal": [m.minX, primaryHeight - m.maxY, m.width, m.height],
                "popoverFrameGlobal": [p.minX, primaryHeight - p.maxY, p.width, p.height],
                "texts": visibleTexts(under: pop.contentView),
            ] as [String: Any]
        } else {
            report["popover"] = ["showing": false]
        }
        return report
    }

    // MARK: Sheets opened from the Export popover

    /// The scene's lens is Screens (Export has no FigJam row there). Set from `active`.
    static var sceneLensIsScreens: Bool? { active.map { $0.lens == "screens" } }

    /// What the last sheet open found, for the ready files.
    @MainActor static var sheetReport: [String: Any]?

    /// Whether an accessibility description names the popover row for `needle` (a substring of its
    /// title, case-insensitive). Pure, so it is unit-tested.
    static func rowMatches(needle: String, label: String?, title: String?) -> Bool {
        [label, title].compactMap { $0?.lowercased() }.contains { $0.contains(needle.lowercased()) }
    }

    /// The first pressable element under `root` whose label or title holds `needle`.
    @MainActor
    static func findRow(under root: Any?, needle: String) -> NSObject? {
        var visited = 0
        func visit(_ node: Any, depth: Int) -> NSObject? {
            guard depth < 40, visited < 5_000, let obj = node as? NSObject else { return nil }
            visited += 1
            if let acc = obj as? NSAccessibilityProtocol {
                if let role = acc.accessibilityRole(), pressableRoles.contains(role),
                   rowMatches(needle: needle, label: acc.accessibilityLabel(), title: acc.accessibilityTitle()) {
                    return obj
                }
                for child in acc.accessibilityChildren() ?? [] { if let h = visit(child, depth: depth + 1) { return h } }
            }
            if let view = obj as? NSView { for sub in view.subviews { if let h = visit(sub, depth: depth + 1) { return h } } }
            return nil
        }
        return root.flatMap { visit($0, depth: 0) }
    }

    /// Presses Export, then the row for `name`, then waits up to 8 s for a sheet on the main window.
    /// Records the outcome in `sheetReport`; a missing row or sheet is reported, never faked.
    @MainActor
    static func openSheet(named name: String) async {
        var report: [String: Any] = ["name": name]
        sheetReport = report
        await pressToolbarControl(target: "export", expectsPopover: true)
        let needle = sheetRows[name] ?? name
        var row: NSObject?
        for _ in 0..<6 {
            if let pop = popoverWindows().first {
                row = findRow(under: pop.contentView, needle: needle) ?? findRow(under: pop, needle: needle)
                    ?? findRow(under: pop.contentView?.superview, needle: needle)
            }
            if row != nil { break }
            try? await Task.sleep(nanoseconds: 500_000_000)
        }
        report["rowFound"] = row != nil
        // SwiftUI builds no accessibility tree for the popover until an assistive client asks, so
        // its rows are not found by text. Each focusable row still has a `KeyViewProxy` of the
        // row's own size in the hosting view, in reading order; Send to Miro is the last full-size
        // row, or the one before the last when FigJam's row follows it.
        if row == nil, let pop = popoverWindows().first {
            var proxies: [NSView] = []
            func collect(_ v: NSView) {
                if String(describing: type(of: v)).contains("KeyViewProxy"), v.frame.height >= 36 { proxies.append(v) }
                for sub in v.subviews { collect(sub) }
            }
            if let root = pop.contentView?.superview { collect(root) }
            // FigJam's row follows Miro's when that export is on (and the lens is not Screens).
            let fromEnd = BristlenoseFlags.figjamExport && Self.sceneLensIsScreens != true ? 2 : 1
            if proxies.count >= fromEnd, case let last = proxies[proxies.count - fromEnd] {
                report["rowFromEnd"] = fromEnd
                report["rowHow"] = "geometry"
                report["rowProxyFrame"] = [last.frame.minX, last.frame.minY, last.frame.width, last.frame.height]
                report["rowProxyCount"] = proxies.count
                click(last, in: pop)
                report["rowPressed"] = true
            }
        }
        if report["rowPressed"] == nil, row == nil, let pop = popoverWindows().first {
            // Diagnostics only: what the popover holds, so a miss can be understood.
            var tree: [String] = []
            func dump(_ v: NSView, _ d: Int) {
                guard d < 12, tree.count < 80 else { return }
                tree.append(String(repeating: " ", count: d) + String(describing: type(of: v)).prefix(60)
                    + " [\(v.accessibilityRole()?.rawValue ?? "-")|\(v.accessibilityLabel() ?? "")] \(Int(v.frame.width))x\(Int(v.frame.height))")
                for sub in v.subviews { dump(sub, d + 1) }
            }
            if let root = pop.contentView?.superview { dump(root, 0) }
            report["popoverTree"] = tree
            report["popoverAXChildren"] = (pop.accessibilityChildren() ?? []).map { String(describing: type(of: $0)) }
        }
        if let row { report["rowPressed"] = (row as? NSAccessibilityProtocol)?.accessibilityPerformPress() ?? false }
        sheetReport = report
        for _ in 0..<16 {
            if mainWindow()?.attachedSheet != nil { break }
            try? await Task.sleep(nanoseconds: 500_000_000)
        }
        // Let the sheet finish sliding in and the first load settle.
        try? await Task.sleep(nanoseconds: 1_500_000_000)
        NSLog("screenshot scene: sheet \(String(describing: sheetReportNow()))")
    }

    @MainActor
    static func mainWindow() -> NSWindow? {
        NSApp.windows.first(where: {
            $0.isVisible && $0.canBecomeMain && !popoverWindows().contains($0) && $0.sheetParent == nil
        })
    }

    /// The sheet as it stands now, read live: a capture is refused if it is not showing and key.
    @MainActor
    static func sheetReportNow() -> [String: Any]? {
        guard var report = sheetReport else { return nil }
        guard let main = mainWindow(), let sheet = main.attachedSheet else {
            report["showing"] = false
            return report
        }
        let f = sheet.frame, m = main.frame
        let h = NSScreen.screens.first?.frame.height ?? 0
        report["showing"] = true
        report["isKey"] = sheet.isKeyWindow && NSApp.isActive
        report["frameInWindow"] = [f.minX - m.minX, m.maxY - f.maxY, f.width, f.height]
        report["sheetFrameGlobal"] = [f.minX, h - f.maxY, f.width, f.height]
        report["mainFrameGlobal"] = [m.minX, h - m.maxY, m.width, m.height]
        report["insideMain"] = m.contains(f)
        report["texts"] = visibleTexts(under: sheet.contentView)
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
        let popovers = Self.popoverWindows()
        let others = NSApp.windows.filter { $0 !== main && $0.isVisible && $0.frame.width > 200 && !popovers.contains($0)
            && $0.sheetParent == nil }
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
        if let pop = popovers.first {
            writeShot(of: pop, to: dir.appendingPathComponent("scene-shot-popover.png"))
        }
        // The scene's subject is the window it opened, else the main one. Make it key so the real
        // capture draws it active (coloured traffic lights); an inactive window draws grey.
        let subject = others.first ?? main
        // An open popover is the subject's own: re-keying could dismiss it, and it is already key.
        if popovers.isEmpty {
            subject?.makeKeyAndOrderFront(nil)
            NSApp.activate(ignoringOtherApps: true)
        }
        var payload: [String: Any] = ["windows": titles, "key": subject?.title ?? ""]
        if let subject {
            // Points, global display space, origin top-left of the primary screen: for `screencapture -R`.
            let f = subject.frame, h = NSScreen.screens.first?.frame.height ?? 0
            payload["subjectFrameGlobal"] = [f.minX, h - f.maxY, f.width, f.height]
        }
        if let report = Self.playerReportNow() { payload["player"] = report }
        if let report = Self.toolbarReportNow() { payload["toolbar"] = report }
        if let report = Self.sheetReportNow() { payload["sheet"] = report }
        if let web = Self.webReport { payload["web"] = web }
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
        if let report = Self.toolbarReportNow() { payload["toolbar"] = report }
        if let report = Self.sheetReportNow() { payload["sheet"] = report }
        if let web = Self.webReport { payload["web"] = web }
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
