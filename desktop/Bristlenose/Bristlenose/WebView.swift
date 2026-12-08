import AppKit
import OSLog
import SwiftUI
import UniformTypeIdentifiers
import WebKit

private let log = Logger(subsystem: "app.bristlenose", category: "webview")

/// WKWebView subclass that declines the ⌘, key equivalent so it propagates to
/// the app's native Settings menu item. A plain WKWebView claims command-key
/// equivalents while it hosts the window's first responder, so ⌘, was swallowed
/// whenever the user was focused in the report content (the common case) — the
/// Settings menu item fired only when focus sat in native chrome. Returning
/// `false` here lets AppKit route ⌘, to the main menu from any focus, restoring
/// the standard macOS "⌘, opens Settings from anywhere" behaviour. Every other
/// key equivalent (the web layer's own shortcuts, copy/paste, …) is untouched.
final class BristlenoseWebView: WKWebView {
    /// Set in `WebView.makeNSView` so the ⌘A interception below can read the
    /// active tab / editing state and dispatch a menu action. Weak — the
    /// handler is owned at the App level and outlives the web view.
    weak var bridgeHandler: BridgeHandler?
    /// Set in `WebView.makeNSView`, for the right-click menu's Reload Report.
    weak var i18n: I18n?

    /// Its window's close waits for the notebook's save when it has unsaved
    /// writing (`NotebookCloseGuard`; it changes nothing otherwise).
    override func viewDidMoveToWindow() {
        super.viewDidMoveToWindow()
        guard let window, BristlenoseFlags.notebookLens() else { return }
        NotebookCloseGuard.install(on: window, page: self) { [weak self] in
            guard let handler = self?.bridgeHandler else { return false }
            // On the Notebook lens the page is asked whatever it last said: the
            // last keystroke can beat its message (found by review).
            return handler.notebookUnsaved || handler.activeTab == .notebook
        }
    }

    /// What the page said the latest right-click landed on. Written by the
    /// Coordinator as the message arrives, which is before WebKit asks for the
    /// menu (measured 30 of 30, 8–71 ms ahead); reset when a new document loads.
    var contextTargets = ContextTargetSlot()

    /// The report's right-click menu (`ReportContextMenu`, §9.4 of
    /// docs/design-webview-context-menu.md). Reload Report is the remedy the
    /// broken mark asks for (`PanelErrorBoundary` `part`); View ▸ Reload Report
    /// (⌘R) is its twin.
    override func willOpenMenu(_ menu: NSMenu, with event: NSEvent) {
        super.willOpenMenu(menu, with: event)
        let target = contextTargets.take(now: Date())
        if let rejection = contextTargets.lastRejection {
            log.notice("right-click target not used for this menu: \(String(describing: rejection), privacy: .public)")
        }
        guard let i18n, let handler = bridgeHandler else {
            // Mid-teardown: the hijack and the dead downloads still go.
            ReportContextMenu.removeNeverKept(from: menu)
            log.notice("context menu opened with no bridge; only WebKit's risky items removed")
            return
        }
        ReportContextMenu.apply(
            to: menu, target: target, isEditing: handler.isEditing,
            t: { i18n.t($0) }, plural: { i18n.plural($0, count: $1) },
            receiver: self, action: #selector(contextMenuItem(_:)))
    }

    @objc private func contextMenuItem(_ sender: Any?) {
        guard let handler = bridgeHandler, let command = ReportContextMenu.command(of: sender) else {
            log.notice("context menu item dropped: no bridge or no command")
            return
        }
        switch command {
        case .play(let media): handler.goToPlace(WindowPlace(path: "", anchor: nil, play: media))
        case .goTo(let place): handler.goToPlace(place)
        case .newWindow(let place): handler.openPlaceInNewWindow(place)
        case .star: handler.menuAction("star")
        case .hide: handler.menuAction("hide")
        case .addTag: handler.menuAction("addTag")
        case .toggleNotebook: handler.menuAction("toggleNotebook")
        case .showInNotebook: handler.menuAction("showInNotebook")
        case .copyQuote(let domId): handler.menuAction("copyQuote", payload: ["domId": domId])
        case .notebookBlock(let command): notebookBlock(command, handler: handler, sender: sender)
        case .reload: handler.reloadWebView()
        }
    }

    /// The notebook's block menu. Cut and Copy: the page writes out the picked
    /// blocks as its own copy would, and the app puts them on the pasteboard,
    /// so they never depend on where WebKit's focus is (a window only reading,
    /// a card's field; review, 8 Dec). A Cut's blocks go only after that, when
    /// the app tells the page `cutWritten`. Paste is the web view's own `paste:`,
    /// sent only when the page says it has a place for it (after the blocks,
    /// as in Notes; owner, 7 Dec 2026): with none it would replace them.
    /// Everything else is the page's.
    private func notebookBlock(_ command: String, handler: BridgeHandler, sender: Any?) {
        switch command {
        case "cut", "copy":
            handler.menuAction("notebookBlock", payload: ["command": command]) { [weak handler] answer in
                guard let words = ReportContextMenu.clipboardWords(answer) else { return }
                let board = NSPasteboard.general
                board.clearContents()
                for (type, value) in zip(NotebookFormat.clipboard, [words.html, words.text]) {
                    board.setString(value, forType: type)
                }
                // Only now, with the blocks on the pasteboard, does a Cut take them away.
                if command == "cut" { handler?.menuAction("notebookBlock", payload: ["command": "cutWritten"]) }
            }
        case "copyAsMarkdown":
            handler.menuAction("notebookBlock", payload: ["command": command]) { answer in
                guard let markdown = NotebookFormat.markdown(fromAnswer: answer) else { return }
                NotebookFormat.writeMarkdown(markdown)
            }
        case "paste":
            handler.menuAction("notebookBlock", payload: ["command": command]) { [weak self] answer in
                guard let self, (answer as? Bool) == true else { return }
                NSApp.sendAction(#selector(NSText.paste(_:)), to: self, from: nil)
            }
        default: handler.menuAction("notebookBlock", payload: ["command": command])
        }
    }

    override func performKeyEquivalent(with event: NSEvent) -> Bool {
        let flags = event.modifierFlags.intersection(.deviceIndependentFlagsMask)
        if flags == .command, event.charactersIgnoringModifiers == "," {
            return false  // not handled here → AppKit routes ⌘, to the main menu
        }

        // ⌘Z / ⇧⌘Z outside a text field → the Edit menu, for the same reason
        // as ⌘, above: the menu's Undo is the one that knows the report's
        // stack (it asks the web side, via `undo-state`, and fires
        // `menuAction("undo")`), and it must win from any focus in the report.
        // While editing text the Edit menu hides its Undo/Redo (`isEditing`),
        // so WebKit's own text undo keeps ⌘Z there.
        if (flags == .command || flags == [.command, .shift]),
           event.charactersIgnoringModifiers?.lowercased() == "z",
           bridgeHandler?.isEditing == false {
            return false
        }

        // ⌘A on the Quotes lens → select all quotes as objects (ready to
        // star/hide/tag), not "select all text" across the report DOM. A
        // WKWebView's performKeyEquivalent runs *before* the main menu (the
        // same ordering the ⌘, case above relies on), so claiming ⌘A here
        // preempts the standard Edit ▸ Select All. Only when the Quotes tab
        // is showing and the user isn't editing text inline — an inline
        // quote/heading edit still gets native text select-all, and other
        // tabs (transcripts, etc.) keep native select-all for copying.
        if flags == .command, event.charactersIgnoringModifiers == "a",
           let handler = bridgeHandler,
           CardLensKeys.claimsSelectAll(tab: handler.activeTab, isEditing: handler.isEditing) {
            handler.menuAction("selectAllQuotes")
            return true
        }

        // ⌘C on the Quotes lens with quotes selected → copy the selected
        // quotes' text (same as Copy Quotes ▸ Selected). Object selection isn't
        // a text selection, so the standard Edit ▸ Copy would grab nothing
        // after ⌘A. With no quotes selected we fall through to native copy so
        // ordinary text selection still copies; editing / other tabs likewise.
        if flags == .command, event.charactersIgnoringModifiers == "c",
           let handler = bridgeHandler,
           handler.activeTab == .quotes, !handler.isEditing,
           handler.selectedQuoteCount > 0 {
            handler.menuAction("copyQuotes", payload: ["scope": "selected"])
            return true
        }

        return super.performKeyEquivalent(with: event)
    }
}

/// Which lenses claim ⌘A from the main menu's Select All, to select quote
/// cards as objects. Every lens that shows the shared quote cards: Quotes,
/// Screens since 15 Oct 2026 and Discussion since 19 Oct (the web side's
/// `onQuoteLens`). Elsewhere, and
/// while editing text inline, ⌘A stays native text select-all. ⌘C stays
/// Quotes-only: copying "the selection" elsewhere could include quotes the lens
/// does not show.
enum CardLensKeys {
    static func claimsSelectAll(tab: Tab?, isEditing: Bool) -> Bool {
        !isEditing && (tab == .quotes || tab == .screens || tab == .discussion)
    }
}

/// WKWebView wrapper for displaying the Bristlenose React SPA in embedded mode.
///
/// Security hardening (design doc lines 1149–1161):
/// 1. Navigation restricted to 127.0.0.1 — external URLs open in system browser
/// 2. Bridge origin validation — messages only accepted from 127.0.0.1
/// 3. No string interpolation — use callAsyncJavaScript for native→web calls
/// 4. Ephemeral storage — WKWebsiteDataStore.nonPersistent() per project
/// 5. Settings interception — handled by BridgeHandler
struct WebView: NSViewRepresentable {

    let url: URL?
    let bridgeHandler: BridgeHandler
    /// Which running sidecar this view is showing. Selects the storage
    /// partition, so sibling windows on the same serve share one — see
    /// `SharedConfigStore`.
    let session: ServeSession
    /// Bearer token for localhost API access control.
    /// Injected via WKUserScript at document start.
    var authToken: String?

    @EnvironmentObject var i18n: I18n

    /// The scripts `makeNSView` injects at document start, in order: what the page is told
    /// about its host before it loads. Read when the view is built, so a change applies to the
    /// next report the app opens.
    @MainActor static func reportUserScripts(authToken: String?,
                                              in defaults: UserDefaults = .standard,
                                              capitalises: Bool = NSSpellChecker.isAutomaticCapitalizationEnabled) -> [String] {
        // The React SPA checks this to suppress NavBar/Footer/Header.
        var scripts = ["window.__BRISTLENOSE_EMBEDDED__ = true;"]

        // This app draws the person picker natively, so the Sessions grid asks
        // for it over the bridge instead of opening the web one. A flag rather
        // than an assumption: an app without the native picker keeps the web
        // one (docs/design-people.md § UX iteration 3).
        scripts.append("window.__BRISTLENOSE_NATIVE_PERSON_PICKER__ = true;")

        // The AppKit sidebar draws AutoCode's progress and endings, so the report draws no
        // AutoCode pop-up of its own (landing plan D38, D40, D51); `hostShowsAutoCode()` in
        // `frontend/src/utils/embedded.ts`. The SwiftUI sidebar does not, and keeps it. The
        // sidebar choice is read on every body evaluation, this only once per web view, so a
        // flag flipped while the app runs reaches the page with the next report it opens.
        if BristlenoseFlags.appKitSidebar(in: defaults) {
            scripts.append("window.__BRISTLENOSE_SIDEBAR_AUTOCODE__ = true;")
        }

        // The diagnostics preference reaches the report too: the Sessions grid
        // shows each recording's transcription numbers under its timeline only
        // when it is on (docs/design-transcription-quality.md), like `isInspectable` below.
        if DiagnosticsPreference.isEnabled(defaults) {
            scripts.append("window.__BRISTLENOSE_DIAGNOSTICS__ = true;")
        }

        // The notebook capitals a sentence's first letter as you type only when the Mac's own
        // "Capitalize words automatically" is on (System Settings ▸ Keyboard ▸ Text Input), as
        // AppKit's text views do; the web view does not do it itself. Always said, so the page
        // knows "off" from an app that never told it. Read once per web view, like the
        // diagnostics flag: a change reaches the page with the next report the app opens.
        // `autoCapitalOn()` in `frontend/src/islands/notebook/autoCapital.ts`.
        scripts.append("window.__BRISTLENOSE_AUTOCAPITALISE__ = \(capitalises);")

        // Seed the saved subtitle preferences into this partition's (ephemeral)
        // localStorage before the SPA reads them. See BridgeHandler.
        scripts.append(BridgeHandler.subtitlePrefsSeedScript(defaults: defaults))

        // The same for zoom and the report's panels (R89), carrying every change saved
        // before this load.
        scripts.append(BridgeHandler.reportPrefsSeedScript(defaults: defaults))

        // Auth token for localhost API access control. Validates format before
        // interpolation (security rule 3 compliance).
        if let token = authToken,
           token.range(of: "^[A-Za-z0-9_-]+$", options: .regularExpression) != nil {
            scripts.append("window.__BRISTLENOSE_AUTH_TOKEN__ = '\(token)';")
        }
        return scripts
    }

    func makeCoordinator() -> Coordinator {
        Coordinator(bridgeHandler: bridgeHandler, i18n: i18n)
    }

    func makeNSView(context: Context) -> WKWebView {
        PerfSignpost.step("webview-made")
        let config = WKWebViewConfiguration()

        // Ephemeral storage — no cross-project cookie/sessionStorage leakage.
        // Shared per serve session rather than minted per view, so sibling
        // windows on the same project can reach each other over BroadcastChannel
        // and WebKit is free to consolidate their content processes. Different
        // projects still never share a partition. See `SharedConfigStore`.
        config.websiteDataStore = SharedConfigStore.shared.dataStore(for: session)

        let userContentController = WKUserContentController()

        // Everything the page is told before it loads, from one tested builder.
        for source in Self.reportUserScripts(authToken: authToken) {
            userContentController.addUserScript(WKUserScript(
                source: source,
                injectionTime: .atDocumentStart,
                forMainFrameOnly: true
            ))
        }

        // Register message handler for bridge messages from the web layer.
        // The web side posts via: window.webkit.messageHandlers.navigation.postMessage(msg)
        userContentController.add(context.coordinator, name: "navigation")

        config.userContentController = userContentController

        // Allow media autoplay without user gesture — the popout player
        // calls video.play() programmatically. This must be set on the
        // parent config because child WKWebViews inherit media permissions.
        config.mediaTypesRequiringUserActionForPlayback = []

        let webView = BristlenoseWebView(frame: .zero, configuration: config)
        webView.navigationDelegate = context.coordinator
        webView.uiDelegate = context.coordinator
        webView.bridgeHandler = bridgeHandler  // ⌘A → select-all-quotes interception
        webView.i18n = i18n  // the right-click menu's Reload Report
        context.coordinator.webView = webView
        // Diagnostic (dead-lens hunt): name every webview at birth, so the
        // dispatch/message identity tags above resolve to creation events.
        log.notice("makeNSView: wv=\(String(describing: ObjectIdentifier(webView)), privacy: .public) url=\(url?.absoluteString ?? "nil", privacy: .public)")

        // Translucent chrome (spike): let the window's vibrancy show through the
        // WKWebView so the unified toolbar / titlebar frost samples real report
        // content behind it, matching the Notes/Mail idiom on macOS 26 Tahoe.
        // The SPA sets `body { background: transparent }` under
        // `__BRISTLENOSE_EMBEDDED__`; without this, the WebView's own opaque
        // paint would still cover the vibrancy. KVC because
        // `drawsBackground` isn't exposed on the WKWebView Swift API.
        webView.setValue(false, forKey: "drawsBackground")

        // Web Inspector (right-click → Inspect Element) rides the Diagnostics
        // preference — disclosed in the toggle's helper text, available on any
        // channel. Read at creation time: flipping the toggle applies to
        // webviews created afterwards (project switch or relaunch).
        webView.isInspectable = DiagnosticsPreference.isEnabled()

        // Give BridgeHandler a reference for outbound calls (goBack, switchToTab).
        bridgeHandler.webView = webView

        // KVO — observe canGoBack/canGoForward for toolbar button enable state.
        context.coordinator.canGoBackObservation = webView.observe(
            \.canGoBack, options: [.new]
        ) { [weak bridgeHandler] _, change in
            Task { @MainActor in
                bridgeHandler?.canGoBack = change.newValue ?? false
            }
        }
        context.coordinator.canGoForwardObservation = webView.observe(
            \.canGoForward, options: [.new]
        ) { [weak bridgeHandler] _, change in
            Task { @MainActor in
                bridgeHandler?.canGoForward = change.newValue ?? false
            }
        }

        // Load the initial URL if provided.
        if let url {
            PerfSignpost.step("webview-load-called")
            webView.load(URLRequest(url: url))
            context.coordinator.lastLoadedURL = url
        }

        return webView
    }

    func updateNSView(_ webView: WKWebView, context: Context) {
        // Guard against SwiftUI re-render reloads — only load if URL changed.
        guard let url, url != context.coordinator.lastLoadedURL else { return }
        context.coordinator.lastLoadedURL = url
        // The same page reloading at a new URL (the language changed; a new
        // study builds a new view, ContentView's report is keyed on it): the
        // notebook saves first when it may have unsaved text (§4.5); otherwise
        // the load is at once, as ever.
        let coordinator = context.coordinator
        let handler = coordinator.bridgeHandler
        if BristlenoseFlags.notebookLens(), handler.notebookUnsaved || handler.activeTab == .notebook {
            Task { @MainActor [weak webView, weak coordinator] in
                guard let webView else { return }
                if !(await NotebookQuitFlush.flush(webView, timeout: .seconds(2))) {
                    Logger(subsystem: "app.bristlenose", category: "notebook")
                        .error("notebook not saved before the page reloaded")
                }
                // A later switch may have come meanwhile: load only the newest.
                if coordinator?.lastLoadedURL == url { webView.load(URLRequest(url: url)) }
            }
            return
        }
        webView.load(URLRequest(url: url))
    }

    /// The view is going away — hand the outbound channel back, but ONLY if
    /// it is still ours.
    ///
    /// This is the other half of `makeNSView`'s registration, and together
    /// they are the channel's whole lifecycle: the view that mounts owns the
    /// reference, the view that unmounts releases it. The identity guard is
    /// the load-bearing part — SwiftUI may build a replacement before tearing
    /// down its predecessor, and an unguarded clear here would wipe the newer
    /// registration exactly as `BridgeHandler.reset()` used to (see the note
    /// there). A dismantle that isn't the current registrant has nothing to
    /// say.
    ///
    /// The script message handler goes unconditionally, before the guard. The
    /// content controller retains its handler and the Coordinator retains the
    /// view, so a registration left in place keeps both alive after SwiftUI
    /// drops them — every project switch leaked the previous report view,
    /// still able to post into the shared bridge.
    static func dismantleNSView(_ nsView: WKWebView, coordinator: Coordinator) {
        MainActor.assumeIsolated {
            // A page going (a study switch that builds a new view) with notebook
            // text maybe unsaved keeps itself alive until that is saved (§4.5).
            // Any other page is released at once, as ever.
            let handler = coordinator.bridgeHandler
            if BristlenoseFlags.notebookLens(), handler.notebookUnsaved || handler.activeTab == .notebook {
                NotebookQuitFlush.saveOnTheWayOut(nsView)
            }
            nsView.configuration.userContentController
                .removeScriptMessageHandler(forName: "navigation")
            guard coordinator.bridgeHandler.webView === nsView else { return }
            coordinator.bridgeHandler.webView = nil
        }
    }

    // MARK: - Coordinator

    /// Handles WKScriptMessageHandler, WKNavigationDelegate, WKUIDelegate, and WKDownloadDelegate.
    final class Coordinator: NSObject, WKScriptMessageHandler, WKNavigationDelegate, WKUIDelegate, WKDownloadDelegate {

        let bridgeHandler: BridgeHandler
        let i18n: I18n
        @MainActor var webView: WKWebView?
        @MainActor var lastLoadedURL: URL?

        /// Wall-clock ceiling on the boot surface, armed at navigation START.
        /// Cancelled and re-armed by each new main-frame navigation, so at most
        /// one is live and it always belongs to the document on screen.
        @MainActor private var uncoverCeiling: Task<Void, Never>?

        /// KVO observations for back/forward button enable state.
        /// Stored strongly — auto-invalidated on Coordinator dealloc when the
        /// WebView is recreated via `.id(project.id)` on project switch.
        var canGoBackObservation: NSKeyValueObservation?
        var canGoForwardObservation: NSKeyValueObservation?

        /// The popout player window. Retained to prevent deallocation.
        /// Not @MainActor — WKUIDelegate callbacks are already on main thread.
        var popoutWindow: NSWindow?
        /// KVO observation for syncing popout document.title → NSWindow title.
        var popoutTitleObservation: NSKeyValueObservation?
        /// Clears `popoutWindow` when the player closes by any route.
        var popoutCloseObserver: NSObjectProtocol?

        /// Per-download original request URL — used to detect HTML report
        /// downloads (path component) and to build the alternate
        /// `?anonymise=…` URL when the user toggles in the panel.
        @MainActor private var pendingRequestURL: [ObjectIdentifier: URL] = [:]

        /// Where the researcher already chose to save a download that was
        /// re-fired after they changed Anonymise in the save panel (R74). Its
        /// destination is decided; the panel is not shown again.
        @MainActor private var chosenDestination: [ObjectIdentifier: URL] = [:]

        /// The Export Report download in flight, from the click until it is
        /// saved, cancelled or fails. Another Export Report while it is pending
        /// is dropped: the server takes seconds to build one, and a second
        /// press in that time put up a second save panel (R76).
        @MainActor private var pendingReportExport: WKDownload?

        /// Downloads this coordinator cancelled itself (a dropped second
        /// press). Their failure is not news, whatever error it carries: a
        /// cancel while the connection was still being made comes back as
        /// NSURLErrorNetworkConnectionLost (-1005), not -999, and read as a
        /// failed save, "The export could not be saved" went up for a press
        /// that was meant to do nothing (macos-26 runner, 2 Nov 2026; seen
        /// locally under the full suite's main-actor load).
        @MainActor private var droppedDownloads: Set<ObjectIdentifier> = []

        /// The pending export has not reached its save panel yet, so the
        /// row's "Exporting…" is its own (#24). False for an anonymised
        /// refetch, whose panel has already been answered.
        @MainActor private var reportExportAwaitingPanel = false

        /// Run the save panel and return where to save, or nil for Cancel. A
        /// seam so a test can stand in for the researcher; the accessory's
        /// controller is passed so it can tick Anonymise.
        @MainActor var chooseSaveDestination: (NSSavePanel, ExportAccessoryController?) -> URL? = { panel, _ in
            panel.runModal() == .OK ? panel.url : nil
        }

        /// Show an alert. A seam so a test can see one without a modal loop.
        @MainActor var showAlert: (NSAlert) -> Void = { _ = $0.runModal() }

        init(bridgeHandler: BridgeHandler, i18n: I18n) {
            self.bridgeHandler = bridgeHandler
            self.i18n = i18n
        }

        // MARK: - WKScriptMessageHandler

        func userContentController(
            _ userContentController: WKUserContentController,
            didReceive message: WKScriptMessage
        ) {
            // Validate origin — only accept messages from localhost.
            guard let origin = message.frameInfo.request.url,
                  origin.host == "127.0.0.1" else {
                return
            }

            // Only the report's own web view speaks for this window. A popout
            // is built from the report's configuration, so it inherits this
            // handler; anything it posted would write the report's bridge state.
            let fromReport = MainActor.assumeIsolated {
                message.webView != nil && message.webView === webView
            }
            guard fromReport else {
                log.notice("dropping a bridge message from a web view that is not the report's")
                return
            }

            guard let body = message.body as? [String: Any] else {
                return
            }

            // Kept on the web view now, not after a hop: the menu it describes
            // is about to open.
            if body["type"] as? String == "context-target" {
                MainActor.assumeIsolated {
                    guard let view = webView as? BristlenoseWebView else { return }
                    if let target = ContextTarget.from(body) {
                        view.contextTargets.receive(target, at: Date())
                    } else {
                        view.contextTargets.receiveUnreadable()
                        log.notice("a context-target this build cannot read; the menu adds nothing")
                    }
                }
                return
            }

            // Tag the two identity messages with the webview that sent them:
            // "which document said this" is the question a silent-dispatch
            // incident always ends up asking, and it is what named the
            // dead-lens cause on 1 Sep 2026. Route changes are deliberately
            // NOT tagged — they fire on every in-page navigation, and carry
            // no identity these two haven't already established.
            if let type = body["type"] as? String, type == "ready" || type == "status-page" {
                let src = message.webView.map { String(describing: ObjectIdentifier($0)) } ?? "nil"
                let inWindow = message.webView?.window != nil
                log.notice("message \(type, privacy: .public) from wv=\(src, privacy: .public) inWindow=\(inWindow, privacy: .public)")
            }

            Task { @MainActor in
                bridgeHandler.handleMessage(body)
            }
        }

        // MARK: - WKNavigationDelegate

        /// Restrict navigation to the project's assigned serve port on
        /// 127.0.0.1. External URLs open in the system browser via NSWorkspace.
        ///
        /// SECURITY #8: previously allowed any 127.0.0.1 port and any `about:`
        /// scheme. An iframe, `window.open`, or bridge-driven navigation
        /// could target a different localhost port (a colleague's dev server,
        /// an open debugger, an exposed admin UI) and load its content into
        /// our WKWebView. Now restricted to the loaded URL's port; `about:`
        /// narrowed to `about:blank` only.
        func webView(
            _ webView: WKWebView,
            decidePolicyFor navigationAction: WKNavigationAction,
            decisionHandler: @escaping (WKNavigationActionPolicy) -> Void
        ) {
            guard let url = navigationAction.request.url else {
                decisionHandler(.cancel)
                return
            }

            // Anchor-with-`download` clicks (including blob: URLs from the
            // React export modal). Convert to a WKDownload so the
            // download-delegate path runs — under App Sandbox a same-frame
            // navigation to a blob: URL is otherwise dropped silently.
            if navigationAction.shouldPerformDownload {
                decisionHandler(dropsExportPress(url) ? .cancel : .download)
                return
            }

            if isAllowedServeURL(url) || url.absoluteString == "about:blank" {
                decisionHandler(.allow)
                return
            }

            openExternal(url)
            decisionHandler(.cancel)
        }

        /// True iff `url` is `http://127.0.0.1:<assignedPort>/...`. The
        /// assigned port is read from `lastLoadedURL` (set when WebView loads
        /// the initial serve URL — see makeNSView/updateNSView). Popout
        /// child WKWebViews share this Coordinator, so popout navigations
        /// also resolve against the parent's serve port — correct, because
        /// the popout player is served by the same `bristlenose serve`
        /// instance.
        ///
        /// If `lastLoadedURL` is nil (no initial load yet) or has no explicit
        /// port, return false. Fail closed.
        ///
        /// Logs a warning when a 127.0.0.1 URL is rejected on port mismatch
        /// (including port-less URLs, which return `URL.port == nil`). Without
        /// this, the failure mode "SPA emits a port-less localhost link, gets
        /// silently shunted to the user's default browser" is invisible.
        @MainActor
        private func isAllowedServeURL(_ url: URL) -> Bool {
            guard let allowedPort = lastLoadedURL?.port,
                  url.host == "127.0.0.1",
                  url.scheme == "http",
                  url.port == allowedPort else {
                if url.host == "127.0.0.1" {
                    log.warning("rejecting 127.0.0.1 URL with port=\(url.port ?? -1, privacy: .public) (allowed=\(self.lastLoadedURL?.port ?? -1, privacy: .public))")
                }
                return false
            }
            return true
        }

        /// Open a URL in the user's default app, but only for safe schemes.
        ///
        /// Pre-existing fallthrough in decidePolicyFor / createWebViewWith
        /// blindly called `NSWorkspace.shared.open(url)` for any URL the
        /// allow-list rejected. NSWorkspace happily opens `file://` (launches
        /// local apps), `data:` (browser-rendered attacker content), and
        /// `javascript:` URLs. Defence-in-depth: gate the external open on
        /// http(s) / mailto only.
        @MainActor
        private func openExternal(_ url: URL) {
            let scheme = url.scheme?.lowercased() ?? ""
            if scheme == "http" || scheme == "https" || scheme == "mailto" {
                NSWorkspace.shared.open(url)
            } else {
                log.warning("blocking external open for scheme=\(scheme, privacy: .public)")
            }
        }

        /// A new main-frame document is on its way — whatever identity the
        /// previous document posted no longer describes what the view is about
        /// to show, so `documentState` returns to `.loading` until the new
        /// document identifies itself (`ready` / `status-page`). The SPA's
        /// client-side route changes never pass through here (no full loads),
        /// so this fires only on real document turnover: initial load,
        /// reload-on-completion, renderer-crash recovery, serve restart.
        ///
        /// Identity-guarded to the report webView: popout child WKWebViews
        /// (the video player) share this Coordinator, and a popout load must
        /// not un-identify the report behind it.
        func webView(_ webView: WKWebView, didStartProvisionalNavigation navigation: WKNavigation!) {
            Task { @MainActor [weak self] in
                guard let self, webView === self.webView else { return }
                PerfSignpost.step("webview-load-started")
                // The new document numbers its right-clicks from 1 again.
                (webView as? BristlenoseWebView)?.contextTargets.newDocument()
                log.notice("main-frame navigation started (url: \(webView.url?.path ?? "nil", privacy: .public)) → documentState .loading")
                self.bridgeHandler.documentState = .loading
                self.armUncoverCeiling()
            }
        }

        /// How long the boot surface may cover the pane, measured from
        /// navigation start. A healthy report load posts `ready` in about a
        /// second; the `didFinish` net below adds 2s on top of a load that has
        /// already *completed*. Eight seconds is far beyond the first and far
        /// short of the point where a person concludes the app is broken.
        private static let uncoverCeilingSeconds: Double = 8

        /// Bound the boot surface by the clock, not by the load.
        ///
        /// `didFinish`'s 2-second net answers "the document loaded but never
        /// identified itself". It cannot answer "the document never finished
        /// loading", because it is downstream of the very thing that stalled —
        /// so a single slow subresource held the pane covered with no ceiling
        /// at all. Measured 14 Sep 2026: one render-blocking stylesheet took
        /// 71.7s, `didFinish` fired 30ms after it, and the app showed its boot
        /// surface for the whole 72 seconds. (That particular subresource is
        /// gone from the desktop head now — see `_wants_inter_webfont` in
        /// `server/app.py` — which is the fix; this is the backstop for the
        /// next one, whatever it turns out to be.)
        ///
        /// Fabricates `isReady` only, never `documentState` (D2): this answers
        /// "may I stop covering the pane?", and a document that never said what
        /// it is keeps the lens affordances pessimistic. Warns rather than
        /// prints — a wedge here is otherwise invisible, and `log stream` is
        /// where the last one was found.
        @MainActor private func armUncoverCeiling() {
            uncoverCeiling?.cancel()
            uncoverCeiling = Task { @MainActor [weak self] in
                try? await Task.sleep(for: .seconds(Coordinator.uncoverCeilingSeconds))
                guard !Task.isCancelled, let self, !self.bridgeHandler.isReady else { return }
                log.warning("boot surface hit its \(Coordinator.uncoverCeilingSeconds, privacy: .public)s ceiling — load never finished; uncovering anyway (documentState stays \(String(describing: self.bridgeHandler.documentState), privacy: .public))")
                self.bridgeHandler.isReady = true
            }
        }

        /// Page finished loading — if the bridge `ready` message hasn't arrived
        /// within 2 seconds, show the content anyway. This handles the case where
        /// the served build doesn't include the bridge code (e.g. main branch build
        /// loaded from a feature branch's app).
        ///
        /// `isReady` is fabricated here on purpose (legacy-bundle compat);
        /// `BridgeHandler.reportCrash` is deliberately untouched — a fabricated
        /// readiness says nothing about whether the layout rendered, and only
        /// a `route-change` from it may clear a crash (decision #2);
        /// `documentState` deliberately is NOT (design decision D2) — an
        /// unidentified document stays `.loading` and the lens affordances
        /// stay pessimistic, which is the loud dev-time tell for a page that
        /// forgot its identity script. Log it so the cause is one `log stream`
        /// away rather than a mystery.
        func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
            Task { @MainActor [weak self] in
                PerfSignpost.step("webview-did-finish")
                try? await Task.sleep(for: .seconds(2))
                guard let self else { return }
                if !self.bridgeHandler.isReady {
                    print("[WebView] ready message not received — showing content anyway")
                    self.bridgeHandler.isReady = true
                }
                if webView === self.webView, self.bridgeHandler.documentState == .loading {
                    log.warning("document never identified itself (no ready/status-page message) — lens controls stay pessimistic")
                }
            }
        }

        /// Handle web content process crashes — reload the page.
        ///
        /// The serve process is still running; only the renderer crashed. This
        /// used to be a bare `webView.reload()`, which was right while one
        /// window meant one web view. Sibling windows now share a storage
        /// partition, so WebKit may host several in one content process and a
        /// single crash calls this on all of them — see `RendererRecovery`,
        /// which collects them and reloads the batch staggered.
        func webViewWebContentProcessDidTerminate(_ webView: WKWebView) {
            MainActor.assumeIsolated {
                RendererRecovery.shared.webViewDidTerminate(webView)
            }
        }

        // MARK: - WKNavigationDelegate (downloads)

        /// Convert HTTP responses with `Content-Disposition: attachment` to
        /// downloads. Direct-URL navigation to `/api/.../export` would 401
        /// today (auth lives in a Bearer header injected by JS, not a cookie),
        /// so this branch is reserved for a future server-side cookie or
        /// query-token change. The current path runs the React `fetch()` →
        /// blob URL → `<a download>` click — handled by the navigationAction
        /// `shouldPerformDownload` branch.
        func webView(
            _ webView: WKWebView,
            decidePolicyFor navigationResponse: WKNavigationResponse,
            decisionHandler: @escaping (WKNavigationResponsePolicy) -> Void
        ) {
            if let httpResp = navigationResponse.response as? HTTPURLResponse,
               let disposition = httpResp.value(forHTTPHeaderField: "Content-Disposition")?.lowercased(),
               disposition.contains("attachment") {
                decisionHandler(.download)
                return
            }
            decisionHandler(.allow)
        }

        func webView(
            _ webView: WKWebView,
            navigationAction: WKNavigationAction,
            didBecome download: WKDownload
        ) {
            download.delegate = self
            let url = navigationAction.request.url
            Task { @MainActor in
                self.adoptDownload(download, requestURL: url)
            }
        }

        /// Whether a download link's press is a second Export Report while one
        /// is pending, and so changes nothing (R76). Answered in the navigation
        /// policy, before WebKit makes a request: a download started and then
        /// cancelled at once took the pending export's connection down with it
        /// on macOS 26, and the export failed with NSURLErrorDomain -1005 and
        /// "The export could not be saved" in about 3 runs of 10 (probe in a
        /// macOS 26.6.2 guest, 27 Nov 2026; plain WebKit does it too, less
        /// often). `adoptDownload` still drops one that arrives another way.
        @MainActor
        func dropsExportPress(_ url: URL?) -> Bool {
            guard Self.isHTMLReportURL(url), pendingReportExport != nil else { return false }
            log.notice("export: Export Report pressed again while one is pending — refused before its request")
            // As in `adoptDownload`: past its panel the pending export says
            // nothing on the row, so this press's "Exporting…" goes now.
            if !reportExportAwaitingPanel { bridgeHandler.reportExportSettled() }
            return true
        }

        /// Take on a download the page started. A second Export Report while
        /// one is pending is cancelled here, before it can reach a panel (R76).
        @MainActor
        func adoptDownload(_ download: WKDownload, requestURL: URL?) {
            download.delegate = self
            if Self.isHTMLReportURL(requestURL) {
                if pendingReportExport != nil {
                    log.notice("export: Export Report pressed again while one is pending — dropped")
                    droppedDownloads.insert(ObjectIdentifier(download))
                    download.cancel { _ in }
                    // Past its panel, the pending export says nothing on the
                    // row, so this press's "Exporting…" goes with its
                    // download. Before the panel it is the first export's
                    // line, and stays.
                    if !reportExportAwaitingPanel { bridgeHandler.reportExportSettled() }
                    return
                }
                pendingReportExport = download
                reportExportAwaitingPanel = true
                // The row's "Exporting…" now ends with this download (#24).
                bridgeHandler.reportExportDownloadBegan()
            }
            pendingRequestURL[ObjectIdentifier(download)] = requestURL
        }

        /// Whether an Export Report is in flight. For tests. False says the
        /// download ended — saved, cancelled, or failed with its alert — and
        /// not which: on the macos-26 runner it went false with `report.html`
        /// unreadable 300 ms later and nothing else to show for it (mac-build
        /// 3bfbe1f28, 2 Nov 2026), so a test waits on this AND on the outcome
        /// it asserts, never on either alone.
        @MainActor var hasPendingReportExport: Bool { pendingReportExport != nil }

        /// The download is over, one way or another: an export behind it may go.
        @MainActor
        private func reportExportEnded(_ download: WKDownload) {
            guard pendingReportExport === download else { return }
            pendingReportExport = nil
            reportExportAwaitingPanel = false
            bridgeHandler.reportExportSettled()
        }

        func webView(
            _ webView: WKWebView,
            navigationResponse: WKNavigationResponse,
            didBecome download: WKDownload
        ) {
            download.delegate = self
            Task { @MainActor in
                self.pendingRequestURL[ObjectIdentifier(download)] = navigationResponse.response.url
            }
        }

        // MARK: - WKDownloadDelegate

        nonisolated func download(
            _ download: WKDownload,
            decideDestinationUsing response: URLResponse,
            suggestedFilename: String,
            completionHandler: @escaping (URL?) -> Void
        ) {
            // NSSavePanel is main-thread only.
            Task { @MainActor in
                self.handleDecideDestination(
                    download: download,
                    response: response,
                    suggestedFilename: suggestedFilename,
                    completionHandler: completionHandler
                )
            }
        }

        @MainActor
        private func handleDecideDestination(
            download: WKDownload,
            response: URLResponse,
            suggestedFilename: String,
            completionHandler: @escaping (URL?) -> Void
        ) {
            let id = ObjectIdentifier(download)
            let requestURL = pendingRequestURL[id] ?? response.url
            defer { pendingRequestURL.removeValue(forKey: id) }
            let alreadyChosen = chosenDestination.removeValue(forKey: id)
            // The server has answered: the panel, or the failure, is what the
            // researcher sees next, so the row stops saying "Exporting…" (#24).
            if pendingReportExport === download {
                reportExportAwaitingPanel = false
                bridgeHandler.reportExportSettled()
            }

            // An error answer is not the export. WebKit hands a download its
            // response whatever the status (measured 20 Oct 2026: a 500 reached
            // here as `export.json`), so without this the panel offered the
            // server's error and saved it as the report (R75).
            if let status = Self.failedStatus(of: response) {
                log.error("export download refused: HTTP \(status, privacy: .public) path=\(requestURL?.path ?? "?", privacy: .public) refetch=\(alreadyChosen != nil, privacy: .public)")
                reportExportEnded(download)
                completionHandler(nil)
                showSaveFailed(detail: HTTPURLResponse.localizedString(forStatusCode: status))
                return
            }

            // The anonymised copy of an export whose place was chosen in the
            // panel that asked for it (R74): no second panel.
            if let alreadyChosen {
                completionHandler(alreadyChosen)
                return
            }

            let suggested = suggestedFilename.isEmpty
                ? (requestURL?.lastPathComponent ?? "export")
                : suggestedFilename
            let ext = (suggested as NSString).pathExtension.lowercased()

            let panel = NSSavePanel()
            panel.nameFieldStringValue = suggested
            panel.allowedContentTypes = Self.contentTypes(forExt: ext)
            panel.canCreateDirectories = true
            // The app forces its own appearance; a panel follows the system's
            // unless told otherwise. See `PanelHost`.
            panel.adoptHostAppearance()
            if let dir = Self.lastSaveDirectory(forExt: ext) {
                panel.directoryURL = dir
            }

            // HTML report from /api/.../export → attach anonymise toggle.
            // Detect by URL path so blob: fallbacks (browsers, dev paths
            // that haven't migrated) don't accidentally show the accessory.
            let isHTMLReport = Self.isHTMLReportURL(requestURL)
            var controller: ExportAccessoryController?
            var initialAnonymise = false
            if isHTMLReport {
                initialAnonymise = Self.anonymiseFlag(in: requestURL)
                let c = ExportAccessoryController(initial: initialAnonymise)
                controller = c
                panel.accessoryView = ExportAccessory.makeView(
                    controller: c,
                    label: i18n.t("common.export.anonymise"),
                    hint: i18n.t("common.export.anonymiseHint")
                )
                panel.message = i18n.t("common.export.savePanelMessage")
            }

            guard let chosen = chooseSaveDestination(panel, controller) else {
                reportExportEnded(download)
                completionHandler(nil)
                return
            }

            Self.persistLastSaveDirectory(
                chosen.deletingLastPathComponent(),
                forExt: chosen.pathExtension.lowercased()
            )

            // Mid-panel anonymise toggle: this download is the other copy, so
            // drop it and fetch the one asked for, as a download to the place
            // already chosen. It was a page load until 20 Oct 2026, which put
            // up a second save panel after the researcher had clicked Save, and
            // could replace the report with an error page (R74).
            if isHTMLReport, let c = controller, c.anonymise != initialAnonymise {
                completionHandler(nil)
                guard let original = requestURL,
                      let alternate = Self.urlWithAnonymise(c.anonymise, basedOn: original),
                      let webView = self.webView else {
                    // This download is the copy they turned down; never save
                    // it in place of the one they asked for.
                    log.error("export: the \(c.anonymise ? "anonymised" : "named", privacy: .public) copy could not be fetched")
                    reportExportEnded(download)
                    showSaveFailed(detail: nil)
                    return
                }
                webView.startDownload(using: URLRequest(url: alternate)) { [weak self] refetch in
                    guard let self else { return }
                    // The export is still pending: it is this copy now.
                    // (The first copy's end may have cleared it already.)
                    if self.pendingReportExport == nil || self.pendingReportExport === download {
                        self.pendingReportExport = refetch
                    }
                    let refetchID = ObjectIdentifier(refetch)
                    self.chosenDestination[refetchID] = chosen
                    self.pendingRequestURL[refetchID] = alternate
                    refetch.delegate = self
                }
                return
            }

            completionHandler(chosen)
        }

        nonisolated func downloadDidFinish(_ download: WKDownload) {
            // No toast: panel closing is the success signal. Best-effort
            // quarantine strip on a copy that may be running on a
            // background queue — the file is the user's own data, never
            // from an untrusted external source.
            Task { @MainActor in
                self.reportExportEnded(download)
                self.stripQuarantineIfPossible(download: download)
            }
        }

        @MainActor
        private func stripQuarantineIfPossible(download: WKDownload) {
            guard let url = download.progress.fileURL else { return }
            var values = URLResourceValues()
            values.quarantineProperties = nil
            do {
                var mutableURL = url
                try mutableURL.setResourceValues(values)
            } catch {
                log.info("quarantine strip failed: \(error.localizedDescription, privacy: .public)")
            }
        }

        nonisolated func download(_ download: WKDownload,
                                  didFailWithError error: Error,
                                  resumeData: Data?) {
            let nsError = error as NSError
            // A download that ends before its destination is decided leaves
            // its entries behind, and an ObjectIdentifier is only an address:
            // a later download could inherit a chosen place.
            Task { @MainActor in
                self.reportExportEnded(download)
                self.chosenDestination.removeValue(forKey: ObjectIdentifier(download))
                self.pendingRequestURL.removeValue(forKey: ObjectIdentifier(download))
                // A download we dropped ourselves ends quietly, whatever the
                // code: -999 after its connection was up, -1005 before.
                if self.droppedDownloads.remove(ObjectIdentifier(download)) != nil { return }
                if nsError.domain == NSURLErrorDomain && nsError.code == NSURLErrorCancelled {
                    return  // user-initiated cancel
                }
                let alert = NSAlert()
                alert.messageText = self.i18n.t("common.export.saveFailedAlert")
                alert.informativeText = error.localizedDescription
                alert.alertStyle = .warning
                // No `addButton` — `NSAlert` supplies its own OK, in AppKit's
                // own localised wording, and the app declares the locales that
                // make that resolve. Adding one here hardcoded English into an
                // otherwise translated alert. Native primitives first: the
                // stock control already does this job.
                self.showAlert(alert)
            }
        }

        /// The existing "The export could not be saved." alert.
        @MainActor
        private func showSaveFailed(detail: String?) {
            let alert = NSAlert()
            alert.messageText = i18n.t("common.export.saveFailedAlert")
            if let detail { alert.informativeText = detail }
            alert.alertStyle = .warning
            showAlert(alert)
        }

        // MARK: - Download helpers

        /// The status of an HTTP answer that is not a success, or nil. A
        /// download that isn't HTTP (a `blob:` the SPA built) has no status
        /// and is never refused here.
        nonisolated static func failedStatus(of response: URLResponse) -> Int? {
            guard let http = response as? HTTPURLResponse,
                  !(200..<300).contains(http.statusCode) else { return nil }
            return http.statusCode
        }

        private static func contentTypes(forExt ext: String) -> [UTType] {
            switch ext {
            case "html", "htm": return [.html]
            case "csv":         return [.commaSeparatedText]
            case "xlsx":
                if let t = UTType(filenameExtension: "xlsx") { return [t] }
                return [.data]
            case "zip":         return [.zip]
            default:            return [.data]
            }
        }

        private static func lastSaveDirectoryKey(forExt ext: String) -> String {
            "export.lastSaveDirectory.\(ext.isEmpty ? "default" : ext)"
        }

        private static func lastSaveDirectory(forExt ext: String) -> URL? {
            let key = lastSaveDirectoryKey(forExt: ext)
            guard let path = UserDefaults.standard.string(forKey: key) else { return nil }
            let url = URL(fileURLWithPath: path)
            var isDir: ObjCBool = false
            guard FileManager.default.fileExists(atPath: url.path, isDirectory: &isDir),
                  isDir.boolValue else { return nil }
            return url
        }

        private static func persistLastSaveDirectory(_ url: URL, forExt ext: String) {
            UserDefaults.standard.set(url.path, forKey: lastSaveDirectoryKey(forExt: ext))
        }

        /// True iff the URL is the HTML report endpoint.  Path component is
        /// `…/projects/{id}/export` (no trailing slash) — the CSV/XLSX
        /// endpoints have `…/export/quotes.csv` / `…/export/quotes.xlsx`.
        private static func isHTMLReportURL(_ url: URL?) -> Bool {
            guard let url else { return false }
            return url.path.hasSuffix("/export")
        }

        /// Read `?anonymise=true` from a URL's query string.
        private static func anonymiseFlag(in url: URL?) -> Bool {
            guard let url,
                  let comps = URLComponents(url: url, resolvingAgainstBaseURL: false) else {
                return false
            }
            return comps.queryItems?.first(where: { $0.name == "anonymise" })?.value == "true"
        }

        /// Build the alternate URL with the given anonymise flag set or removed.
        private static func urlWithAnonymise(_ on: Bool, basedOn url: URL) -> URL? {
            guard var comps = URLComponents(url: url, resolvingAgainstBaseURL: false) else {
                return nil
            }
            var items = (comps.queryItems ?? []).filter { $0.name != "anonymise" }
            if on {
                items.append(URLQueryItem(name: "anonymise", value: "true"))
            }
            comps.queryItems = items.isEmpty ? nil : items
            return comps.url
        }

        // MARK: - WKUIDelegate

        /// Handle window.open() from JavaScript — creates a native NSWindow
        /// with a WKWebView for the popout video player.
        func webView(
            _ webView: WKWebView,
            createWebViewWith configuration: WKWebViewConfiguration,
            for navigationAction: WKNavigationAction,
            windowFeatures: WKWindowFeatures
        ) -> WKWebView? {
            // SECURITY #8: only allow popouts to the project's assigned serve
            // port (not any 127.0.0.1 port). The port is the parent's
            // lastLoadedURL's.
            guard let url = navigationAction.request.url else { return nil }
            switch PopoutPolicy.decide(url: url, allowedPort: lastLoadedURL?.port) {
            case .player:
                break
            case .external:
                if url.host == "127.0.0.1" {
                    log.warning("rejecting 127.0.0.1 popout with port=\(url.port ?? -1, privacy: .public) (allowed=\(self.lastLoadedURL?.port ?? -1, privacy: .public))")
                }
                openExternal(url)
                return nil
            case .refuse:
                log.notice("refusing a new window for \(url.path, privacy: .public): only the player opens one")
                return nil
            }

            // Close previous popout if still open — one player at a time.
            if let existing = popoutWindow {
                existing.close()
                popoutWindow = nil
                popoutTitleObservation = nil
            }

            // Must use the provided configuration — WKWebView enforces this.
            // Allow media autoplay without user gesture (player.html calls
            // video.play() programmatically after loadAndSeek).
            configuration.mediaTypesRequiringUserActionForPlayback = []
            let popoutWebView = PlayerWebView(frame: .zero, configuration: configuration)
            popoutWebView.navigationDelegate = self

            // Same Diagnostics-preference gate as the report webview above.
            popoutWebView.isInspectable = DiagnosticsPreference.isEnabled()

            let width = windowFeatures.width?.doubleValue ?? 720
            let height = windowFeatures.height?.doubleValue ?? 480

            let window = NSWindow(
                contentRect: NSRect(x: 0, y: 0, width: width, height: height),
                styleMask: [.titled, .closable, .resizable, .miniaturizable],
                backing: .buffered,
                defer: false
            )
            // An NSWindow made in code releases itself on close, which under
            // ARC is one release too many: after the viewer closed the player
            // with its red button, `popoutWindow` pointed at freed memory, and
            // the next timecode click sent `close` to whatever lived there —
            // an NSButtonImageView, crashing the app (29 Sep 2026). We own the
            // window; closing only drops our references.
            window.isReleasedWhenClosed = false
            // Full screen of its own, like any document window (fn-F).
            window.collectionBehavior.insert(.fullScreenPrimary)
            window.contentView = popoutWebView
            window.title = i18n.t("desktop.player.windowTitle")
            window.setFrameAutosaveName("BristlenosePlayer")
            // The menus find their bridge through SwiftUI's focused value,
            // which a plain AppKit window doesn't provide — so with the player
            // in front the whole Video menu dimmed. Say which report owns it.
            PopoutOwners.register(window, owner: bridgeHandler)
            window.makeKeyAndOrderFront(nil)

            // Retain the window — clean up when it closes, however it closes
            // (red button, ⌘W, or the page's own window.close()).
            popoutWindow = window
            popoutCloseObserver.map(NotificationCenter.default.removeObserver)
            popoutCloseObserver = NotificationCenter.default.addObserver(
                forName: NSWindow.willCloseNotification, object: window, queue: .main
            ) { [weak self, weak window] _ in
                MainActor.assumeIsolated {
                    guard let self, let window, self.popoutWindow === window else { return }
                    self.popoutWindow = nil
                    self.popoutTitleObservation = nil
                }
            }

            // KVO: sync document.title from player.html → NSWindow title bar.
            popoutTitleObservation = popoutWebView.observe(
                \.title, options: [.new]
            ) { [weak window] _, change in
                Task { @MainActor in
                    if let title = change.newValue ?? nil, !title.isEmpty {
                        window?.title = title
                    }
                }
            }

            return popoutWebView
        }

        /// Handle window.close() from JavaScript — close the native window.
        func webViewDidClose(_ webView: WKWebView) {
            if webView.window === popoutWindow {
                popoutWindow?.close()
                popoutWindow = nil
                popoutTitleObservation = nil
            }
        }
    }
}

/// The player window's web view: WebKit's video menu, less the items that open,
/// download or copy the recording's loopback address (D8).
final class PlayerWebView: WKWebView {
    override func willOpenMenu(_ menu: NSMenu, with event: NSEvent) {
        super.willOpenMenu(menu, with: event)
        ReportContextMenu.applyToPlayer(menu)
    }
}

/// What a `window.open` (or WebKit's own "Open … in New Window") may open.
///
/// Only the player page gets the popout window. Before this, any page on the
/// serve did: a threshold-review timecode (`target=_blank`) or a right-click's
/// Open Link in New Window loaded a report page into the player's window, and
/// closed the player that was there. Pure, so it is tested without WebKit.
enum PopoutPolicy {
    /// The player page, as the serve names it in `/video-map`'s `player_url`
    /// (`bristlenose/server/routes/sessions.py`, pinned by
    /// `tests/test_swift_python_contract.py`).
    static let playerPath = "/report/assets/bristlenose-player.html"

    enum Decision: Equatable {
        /// The player page on this serve: the popout window.
        case player
        /// Anything else on this serve: no window. A report page belongs in a
        /// report window, never in the player's.
        case refuse
        /// Not this serve: the default browser decides (`openExternal`
        /// still refuses everything but http, https and mailto).
        case external
    }

    static func decide(url: URL, allowedPort: Int?) -> Decision {
        guard let allowedPort, url.scheme == "http", url.host == "127.0.0.1",
              url.port == allowedPort else { return .external }
        return url.path == playerPath ? .player : .refuse
    }
}

/// Which report's bridge owns each popout player window.
///
/// The menu bar reads the key window's bridge from `@FocusedValue(\.bridge)`,
/// which only SwiftUI scenes set. The player is an AppKit `NSWindow`, so when
/// it is key the menus fell back to `BridgeHandler.unattached` and every item
/// dimmed — Play, Skip, Subtitles — exactly when the viewer reached for them.
/// Weak on both sides: a closed player or a torn-down report drops out alone.
@MainActor
enum PopoutOwners {
    private static let table = NSMapTable<NSWindow, BridgeHandler>.weakToWeakObjects()

    static func register(_ window: NSWindow, owner: BridgeHandler) {
        table.setObject(owner, forKey: window)
    }

    /// The owning report's bridge when `window` is a popout player, else nil.
    static func owner(of window: NSWindow?) -> BridgeHandler? {
        guard let window else { return nil }
        return table.object(forKey: window)
    }

    /// The open player window a report owns, if any.
    static func window(ownedBy bridge: BridgeHandler) -> NSWindow? {
        table.keyEnumerator().allObjects
            .compactMap { $0 as? NSWindow }
            .first { table.object(forKey: $0) === bridge && $0.isVisible }
    }
}

/// Publishes whenever the key window changes, so the Video menu can redraw
/// with the player's key hints when the player comes to the front.
///
/// The menu bar is rebuilt on SwiftUI focus changes, and an AppKit player
/// window taking the key doesn't reliably cause one — so the menu went on
/// showing the report's state (no hints) with the player in front, while the
/// keys themselves worked through the page. Observed only by the Video
/// section, never by `MenuCommands` itself, which would rewrite the whole menu
/// bar on every publish (see its header).
@MainActor
final class KeyWindowWatcher: ObservableObject {
    static let shared = KeyWindowWatcher()

    /// The key window's number; its only job is to change.
    @Published private(set) var keyWindowNumber: Int?

    private var observers: [NSObjectProtocol] = []

    private init() {
        keyWindowNumber = NSApp?.keyWindow?.windowNumber
        for name in [NSWindow.didBecomeKeyNotification, NSWindow.didResignKeyNotification] {
            observers.append(NotificationCenter.default.addObserver(
                forName: name, object: nil, queue: .main
            ) { [weak self] _ in
                MainActor.assumeIsolated {
                    let number = NSApp.keyWindow?.windowNumber
                    if self?.keyWindowNumber != number { self?.keyWindowNumber = number }
                }
            })
        }
    }
}

