import AppKit
import Foundation
import WebKit
import os

/// Holds state derived from WKScriptMessageHandler bridge messages.
///
/// The web layer (React SPA in WKWebView) posts messages via
/// `window.webkit.messageHandlers.navigation.postMessage(...)`.
/// WebView's Coordinator validates the origin and delegates to this handler.
///
/// Published properties let ContentView react to bridge state changes
/// (e.g. show/hide loading overlay based on `isReady`).
///
/// Also provides outbound actions (goBack, goForward, switchToTab) that
/// call into the WKWebView via `callAsyncJavaScript`.
@MainActor
final class BridgeHandler: ObservableObject {

    /// True once the web layer posts `{ type: "ready" }` — first meaningful
    /// paint complete. Used to dismiss the loading overlay.
    ///
    /// **Not the same question as `documentState`, and deliberately not
    /// derived from it.** This one asks *"may I stop covering the pane?"*, so
    /// it is force-set true 2s after any load finishes (`WebView.didFinish`)
    /// — a served bundle predating the bridge code must not leave the user
    /// staring at a boot screen for ever. `documentState` asks *"what IS this
    /// document?"* and is never fabricated: an unidentified document stays
    /// `.loading` and the lens affordances stay pessimistic (D2). So `isReady`
    /// goes true on the status page and on a legacy bundle, where
    /// `documentState` does not — which is exactly why availability moved off
    /// it. Gate *chrome* on `isReady`; gate *capability* on `documentState`.
    @Published var isReady = false

    /// Which document the detail WKWebView is hosting — see `DocumentState`.
    /// Written by the two identity messages (`ready` / `status-page`) and
    /// reset to `.loading` on project switch (`reset()`) and on every
    /// main-frame navigation start (`WebView.Coordinator.
    /// didStartProvisionalNavigation`), so it always describes the document
    /// actually in the view, not the one before it. Unlike `isReady`, this is
    /// never fabricated on a timeout — an unidentified document stays
    /// `.loading`, deliberately (D2). See `isReady` for why the two readiness
    /// notions coexist rather than one deriving from the other.
    ///
    /// Every transition logs at `.notice` (persisted, visible in a default
    /// `log stream`): this enum is the hinge of lens availability, and a
    /// wedge here is otherwise invisible — the whole failure mode is that
    /// nothing happens.
    @Published var documentState: DocumentState = .loading {
        didSet {
            guard oldValue != documentState else { return }
            Self.log.notice("documentState: \(String(describing: oldValue), privacy: .public) → \(String(describing: self.documentState), privacy: .public)")
        }
    }

    /// Whether the lens affordances can act — `ContentView` mirrors its
    /// `LensAvailability` here, because the derivation reads objects the menu
    /// bar can't see (project index, pipeline runner, serve fleet). Read by
    /// the View menu's ⌘1–⌘5 rows, which dim on it — the same selection-mirror
    /// pattern as `hasSelectedProject` below. `.unattached` leaves it false,
    /// so the menu dims when no window is frontmost.
    @Published var lensesAvailable = false
    /// Whether this window can use the Screens lens — Read shared screens on,
    /// and the window's project has shared screens to show
    /// (`ScreenReadingStore.available`). Mirrored here by `ContentView` for the
    /// same reason as `lensesAvailable`: the View menu's ⌘7 row dims on it and
    /// cannot see the store. Whether the row is there at all follows the
    /// preference alone. `.unattached` leaves it false.
    @Published var screensLensAvailable = false
    /// Which lenses the document withholds while a run is in progress
    /// (`lens-availability`); `.all` otherwise. See `LensReadiness`.
    @Published var lensReadiness: LensReadiness = .all
    /// How many `lens-availability` messages this window has had, an unchanged
    /// one included (the equality guard on `lensReadiness` swallows those). Only
    /// ever rises, so "the bridge has spoken since" is a comparison. Not
    /// published: `isPreparingSignals` carries what a view needs.
    private(set) var lensAvailabilityPosts = 0

    /// Where the reader is within the current lens — an element id, or a place
    /// for Sessions (`s1#t-66`), or nil for the top. Posted by
    /// `useAnchorReporter` on scroll-settle; persisted per project by
    /// `ContentView` so reopening lands there. Interpretation is per-lens — see
    /// `LensAnchor`.
    @Published var currentAnchor: String?

    /// Which lens `currentAnchor` is for. Matched against `activeTab` before the
    /// anchor is persisted, exactly as `lensSubtitleTab` guards `lensSubtitle`:
    /// `anchor-change` and `route-change` are independent messages, so without
    /// this, "scrolled back to the top of Quotes" and "left Quotes" both arrive
    /// as a bare nil and a lens switch would wipe a good remembered position.
    @Published var currentAnchorLens: String?

    /// Current React Router pathname, updated on `route-change` messages.
    /// Used to keep the native toolbar tab highlight in sync.
    @Published var currentPath = ""

    /// True while the user is editing inline content (quote text, heading,
    /// name). Used to disable conflicting native menu items.
    @Published var isEditing = false

    /// Whether the WKWebView can navigate back in its history.
    /// Updated via KVO observation in WebView.Coordinator.
    @Published var canGoBack = false

    /// Whether the WKWebView can navigate forward in its history.
    /// Updated via KVO observation in WebView.Coordinator.
    @Published var canGoForward = false

    // Sidebar visibility deliberately does NOT live here. It is per-window
    // state, and this object is a single app-level `@StateObject` shared by
    // every window — so mirroring it here made the View-menu label describe
    // whichever window moved last. It now reaches the menu as a scene focused
    // value; see `SidebarVisibilityFocus.swift`.

    // MARK: - Menu state (driven by bridge messages)

    /// ID of the currently focused quote, or nil. Enables quote-specific
    /// menu items (Star, Hide, Add Tag, Reveal in Transcript).
    @Published var focusedQuoteId: String?

    // ── Codebook cursor ─────────────────────────────────────────────────
    //
    // Focus is a different axis from selection. `design-codebook-v2.md` pins
    // selection as single and living in the master list — which selects a
    // *codebook* — and that pin is what made the Codes menu's per-group and
    // per-tag commands look impossible. It is about selection; a cursor inside
    // the detail pane is another axis, and the SPA already ships two of those
    // (`FocusContext.focusedId`, `SignalStore.focusedKey`).
    // See `docs/design-codebook-focus.md`.
    @Published var codebookGroupFocused = false
    @Published var codebookTagFocused = false
    /// Whether the focused group's own structure may be renamed or deleted.
    @Published var codebookGroupEditable = false
    /// Whether it accepts new codes. **Not the same flag** — `Uncategorised`
    /// takes codes while refusing to be renamed, so one flag would dim New
    /// Code over a card that offers it.
    @Published var codebookGroupAcceptsTags = false
    /// A codebook detail page is showing (as opposed to the library grid).
    @Published var codebookPageOpen = false
    /// The page's own `canInstall` — not the floor, not Sentiment (D20).
    @Published var codebookInstallable = false
    /// Drives the Install ⇄ Uninstall verb swap, mirroring the page's button.
    @Published var codebookInstalled = false
    /// Whether this page grows groups — the floor, and not an exported report.
    /// Mirrors the condition `CodebookV2Page` renders its New Group placeholder
    /// under, rather than re-deriving "is this the floor" natively.
    @Published var codebookCanCreateGroups = false

    /// Number of currently selected quotes. Enables bulk actions
    /// (Clear Selection, Copy as CSV).
    @Published var selectedQuoteCount: Int = 0

    /// Total number of quotes currently in the report. Labels the export
    /// popover's "All N quotes" scope choice. Pushed via `export-counts`.
    @Published var totalQuoteCount: Int = 0

    /// Number of starred quotes. Labels the "N Starred quotes" scope choice.
    @Published var starredQuoteCount: Int = 0

    /// Whether the Star command would *unstar* — i.e. the target set (the
    /// selection, or the focused quote) is already all-starred. Mirrors the
    /// click/`s`-key intent so the Quotes menu can flip its label Star⇄Unstar.
    /// Owned by the SPA's `quote-action-state` message (Swift has no per-quote
    /// starred map to derive it locally).
    @Published var starActionIsUnstar = false

    /// Quotes ▸ Add to Notebook would take its targets out (they are all in the
    /// notebook), so it reads Remove from Notebook; and whether the focused quote
    /// is in the notebook, for Show in Notebook. Owned by the SPA's
    /// `notebook-action-state` (docs/design-notebook.md §13).
    @Published var notebookActionRemoves = false
    /// How many adds from another lens have reached the notebook in this
    /// window (`notebook-added`): the rail's Notebook row gulps on each change
    /// (`LensRail.swift`, `Gulp.swift`). A count, not a flag, so two adds in a
    /// row are two gulps. Deliberately not cleared by `reset()`: a change is
    /// the signal, and a reset to 0 would gulp for an add that never happened.
    @Published private(set) var notebookAddedCount = 0
    /// The notebook has writing not yet on the server, open or still retrying
    /// (`notebook-save-state`): closing the window waits for its save
    /// (`NotebookCloseGuard`).
    @Published var notebookUnsaved = false
    /// The notebook editor's own history (`notebook-undo-state`, §13): Edit ▸
    /// Undo and Redo stay while the researcher writes in the notebook.
    @Published var notebookCanUndo = false
    @Published var notebookCanRedo = false
    /// Whether Format ▸ Move Block Up and Down would move anything
    /// (`notebook-move-state`): greyed at the page's ends, while a card's field
    /// has the keyboard, and on a page only being read (accessibility review,
    /// 6 Dec 2026).
    @Published var notebookCanMoveUp = false
    @Published var notebookCanMoveDown = false
    /// Whether Edit ▸ Copy as Markdown has anything to copy (`notebook-copy-state`):
    /// greyed with nothing selected in the notebook, as Copy is.
    @Published var notebookCanCopy = false
    /// "Undo Typing", "Undo Move Block"…, already in the reader's language; nil
    /// reads the plain verb.
    @Published var notebookUndoLabel: String?
    @Published var notebookRedoLabel: String?
    @Published var focusedQuoteInNotebook = false

    /// Name of the last-applied tag this session, or nil if none. Drives the
    /// "Apply <name>" menu label and its disabled state. Pushed via
    /// `quote-action-state`.
    @Published var lastTagName: String?

    /// Whether a video/audio player is open. Enables the Video menu.
    @Published var hasPlayer = false

    /// Whether the player is currently playing. Swaps Play/Pause label.
    @Published var playerPlaying = false

    /// Bumped by Edit ▸ Find (⌘F) to ask the Quotes toolbar's search capsule to
    /// expand and take keyboard focus.
    ///
    /// A counter, not a `Bool`: ⌘F must work twice in a row, and a flag set true
    /// stays true, so the second press would publish nothing and change nothing.
    ///
    /// Native on both ends — it never crosses the bridge. ⌘F used to dispatch
    /// `menuAction("find")`, which reached `focusSearchInput()` in the SPA, which
    /// queried for `.search-input` — an element `Toolbar` never renders in
    /// embedded mode. It resolved cleanly and did nothing, in every project, on
    /// every lens, since it shipped. There was no log line, because the bridge
    /// was working perfectly; the element simply wasn't there.
    @Published private(set) var focusSearchRequests = 0

    /// Ask the Quotes search capsule to expand and focus. See `focusSearchRequests`.
    func requestSearchFocus() { focusSearchRequests += 1 }

    /// The Discussion lens asked to choose a guide. A counter the window
    /// observes, as `focusSearchRequests` is: this handler is per window, so the
    /// open panel belongs to the window whose lens asked.
    @Published private(set) var chooseGuideRequests = 0
    /// Bumped when the report has recoded a speaker into or out of participant
    /// (design-people.md §J7 R3). Serve wrote the role pins with the recode;
    /// the session is now owed a re-analysis, which the ordinary Analyse does.
    /// The sidebar learns of it from the database, which the folder watcher
    /// does not see change, so ContentView rescans the project.
    @Published private(set) var speakersRecodedRequests = 0
    /// This window's page asked for the native feedback sheet: the status
    /// page's "Send feedback", or Help ▸ Send Feedback with this report's popout
    /// player in front. A counter the window observes, as `chooseGuideRequests`
    /// is, so the sheet opens in the window that asked. It was an app-wide
    /// `.showFeedbackSheet` broadcast, and every open window answered it (R82).
    @Published private(set) var feedbackRequests = 0
    /// The journey the latest `feedbackRequests` asked for: a problem report
    /// from the whole-report crash pane, otherwise feedback. Written before the
    /// counter moves, so the window reads it as the sheet opens.
    @Published private(set) var requestedFeedbackMode: FeedbackSheetMode = .feedback

    /// Whether the web layer has an undo action available.
    @Published var canUndo = false

    /// Whether the web layer has a redo action available.
    @Published var canRedo = false

    /// Optional label for the undo action (e.g. "Undo Star").
    @Published var undoLabel: String?

    /// The full Redo label for the act the next redo would repeat (e.g.
    /// "Redo Rename Moderator"), or nil for the generic "Redo".
    @Published var redoLabel: String?

    /// The sidebar's pending removal, which a new act on the report settles —
    /// otherwise it would answer ⌘Z ahead of every report edit made since.
    /// App-wide; set by ContentView.
    weak var removalStore: UndoableRemovalStore?

    /// The report's count of new acts at its last `undo-state` (UndoStore's
    /// `pushes`). Rises only on a new act, never on undo or redo, and restarts
    /// with each page.
    private var reportUndoPushes = 0

    /// The active lens's subtitle, pushed by the SPA (e.g. "163 Quotes",
    /// "3 Codebooks · 47 Tags"). The SPA owns the live count + formatting — only
    /// it can compute Signals, and the visible-quote / tag counts shift as the
    /// researcher edits. The window subtitle just renders this; empty off the
    /// report-derived lenses (Sessions/Project come from the local DB read).
    @Published var lensSubtitle: String = ""

    /// Which lens `lensSubtitle` is for ("quotes"/"codebook"/"signals"),
    /// matched against `activeTab` so a tab switch never momentarily shows the
    /// previous lens's count.
    @Published var lensSubtitleTab: String?

    /// Live Quotes-lens search text, mirrored from the SPA via `quotes-filter`.
    /// The native search field reads this so it reflects store changes it didn't
    /// originate (All Quotes reset, Cmd+E selection). The native field is the
    /// sole search input in embedded mode; web has no SearchBox there.
    @Published var quotesSearchQuery: String = ""

    /// Live Quotes-lens view mode ("all" / "starred"), mirrored from the SPA via
    /// `quotes-filter`. Drives the toolbar starred toggle's active state and the
    /// View-menu All Quotes / Starred Quotes Only checkmarks.
    @Published var quotesViewMode: String = "all"

    /// The search menu the SPA computed for the native field's text
    /// (`search-suggestions`, docs/design-search.md §7). Labels arrive
    /// localised; empty rows mean "no menu". Sole writer: the inbound message.
    @Published var searchSuggestions: SearchSuggestions = .empty

    /// The person and tag tokens in the search, mirrored from `quotes-filter`.
    /// Sole writer: the inbound message, like `quotesSearchQuery`.
    @Published var quotesSearchTokens: [SearchTokenChip] = []

    /// How the badges in the search menu and chips are drawn, measured by the
    /// SPA (`search-badge-styles`, docs/design-search.md §7a). Sole writer:
    /// the inbound message, which replaces the whole set.
    @Published var searchBadgeStyles: SearchBadgeStyles = .empty

    /// The native person picker, opened over this window's report when the
    /// SPA sends `person-picker` (docs/design-people.md § UX iteration 3).
    private lazy var personPicker = PersonPickerPresenter()
    private lazy var timelineMenu = TimelineMenuPresenter()

    /// Whether the report is in Focus Mode. Mirrored from the SPA (`focus-mode`
    /// message) — the web side owns the state; this drives only the View-menu
    /// checkmark. Resets to false on `reset()` only until the new web view posts
    /// again on mount: Focus Mode persists (owner, 4 Nov 2026; `bn-focus-mode` in
    /// the report-pref mirror), and the SPA restores the saved choice and re-posts
    /// it, so this is a mirror, never a second source of truth.
    /// See docs/design-focus-mode.md.
    @Published var focusModeActive: Bool = false

    /// The report's Display preferences (layout, density, break long paragraphs),
    /// mirrored from the SPA (`display-prefs` message). The SPA owns and saves
    /// them; this drives only the Display popover, which reads it on every open.
    /// Resets on `reset()` because a new web view re-posts on mount.
    @Published var displayPrefs: DisplayPrefs = .standard

    /// The Notebook's Font and Text Size, mirrored from the SPA
    /// (`notebook-type-prefs`), for the Format menu's ticks and the toolbar
    /// popover. The SPA owns and saves them, and posts them only once the
    /// Notebook loads (they are not first-paint code), so this starts, and
    /// restarts on `reset()`, from the saved preferences: the Format menu's
    /// dimmed ticks off the Notebook show the reader's choice, not a default.
    @Published var notebookTypePrefs: NotebookTypePrefs = BridgeHandler.savedNotebookTypePrefs()

    /// Whether the Screens board has a card placed by hand, so View ▸ Tidy
    /// enables only when there is something to tidy. Mirrored from the SPA
    /// (`screens-arrangement`), which owns the arrangement and re-posts on mount.
    @Published var screensArrangementCustom: Bool = false

    /// The two subtitle preferences, mirrored from the SPA (`subtitle-prefs`).
    /// The SPA owns their behaviour and reads them from localStorage — but the
    /// webview's storage is `.nonPersistent()` per serve session
    /// (`SharedConfigStore`), so on the Mac it would forget them on every
    /// relaunch and project switch. So each post is also written to
    /// UserDefaults, and `subtitlePrefsSeedScript()` puts the saved values back
    /// into every new webview's localStorage before the SPA reads them. These
    /// properties drive the checkmarks on Video ▸ Subtitles and Quotes ▸ Burn
    /// Subtitles into Clips, and start from the saved values so the menu is
    /// right before the report mounts.
    @Published var playerSubtitlesOn: Bool = UserDefaults.standard.bool(forKey: BridgeHandler.playerSubtitlesKey)
    @Published var burnSubtitlesInClips: Bool = UserDefaults.standard.bool(forKey: BridgeHandler.burnSubtitlesKey)

    static let playerSubtitlesKey = "subtitlesInPlayer"
    static let burnSubtitlesKey = "burnSubtitlesInClips"

    /// A document-start script that seeds the SPA's localStorage with the saved
    /// subtitle preferences. The keys match `frontend/src/utils/subtitlePrefs.ts`;
    /// the values are only ever the literals `true`/`false`.
    static func subtitlePrefsSeedScript(defaults: UserDefaults = .standard) -> String {
        let player = defaults.bool(forKey: playerSubtitlesKey) ? "true" : "false"
        let burn = defaults.bool(forKey: burnSubtitlesKey) ? "true" : "false"
        return "try { localStorage.setItem('bristlenose-player-subtitles', '\(player)');"
            + " localStorage.setItem('bristlenose-burn-subtitles', '\(burn)'); } catch (e) {}"
    }

    // MARK: Report preferences (R89)

    /// The report's per-viewer preferences that must outlive the web view:
    /// zoom, quote grouping, and each panel's open state and width. The
    /// subtitle-prefs mirror made generic: the SPA posts every change of a
    /// listed key as `report-pref` (`frontend/src/utils/nativePrefs.ts`), each
    /// post is saved here, and `reportPrefsSeedScript()` puts the saved values
    /// into every new web view's `.nonPersistent()` storage before the SPA
    /// reads them. App-wide, not per project or per window, and not live: an
    /// open window picks up another's change at its next load, and the last
    /// write wins. Both sides assert `tests/fixtures/report-prefs-contract.json`.
    static let reportPrefKeys: Set<String> = [
        "bristlenose-zoom",
        "bn-toc-open", "bn-tags-open", "bn-toc-width", "bn-tags-width",
        "bn-inspector-open", "bn-inspector-height", "bn-inspector-dimension",
        "bn-screens-nav-open", "bn-screens-nav-width",
        "bn-discussion-guide-open", "bn-discussion-nav-width",
        "bn-display-layout", "bn-display-density", "bn-display-breaks",
        "bn-focus-mode",
        // Reading modes (decision #182, 9 Nov 2026): the transcript timeline,
        // and the Signals working panel, one answer for every card.
        "bn-transcript-timeline", "bn-signal-working-open",
        // The Notebook's type (docs/design-notebook-type-menu.md).
        "bn-notebook-font", "bn-notebook-size",
    ]
    /// Keys taken by prefix. Serve always names the project "1", so the quote
    /// grouping is in practice one key.
    static let reportPrefKeyPrefixes: [String] = ["bristlenose-quote-grouping-"]
    static let reportPrefsDefaultsKey = "reportPrefs"
    /// The longest legitimate value is a number or "sections"; anything longer
    /// is not one of ours and is refused.
    static let reportPrefMaxLength = 32
    static let reportPrefMaxKeyLength = 64

    static func isReportPrefKey(_ key: String) -> Bool {
        guard key.count <= reportPrefMaxKeyLength else { return false }
        return reportPrefKeys.contains(key) || reportPrefKeyPrefixes.contains { key.hasPrefix($0) }
    }

    /// Save one post. A string saves; `NSNull` (the SPA's `null`) or no value
    /// removes; an unlisted key, an overlong value or any other type is
    /// refused, logged, and leaves the saved copy as it was.
    static func storeReportPref(key: String, value: Any?, defaults: UserDefaults = .standard) {
        guard isReportPrefKey(key) else {
            log.error("report-pref refused: key \(key, privacy: .public) is not listed")
            return
        }
        var saved = savedReportPrefs(defaults: defaults)
        switch value {
        case let s as String:
            guard s.count <= reportPrefMaxLength else {
                log.error("report-pref refused: \(key, privacy: .public) value of \(s.count) characters")
                return
            }
            saved[key] = s
        case nil, is NSNull:
            saved.removeValue(forKey: key)
        default:
            log.error("report-pref refused: \(key, privacy: .public) value is not a string")
            return
        }
        defaults.set(saved, forKey: reportPrefsDefaultsKey)
    }

    /// The Notebook's saved Font and Text Size, from the `report-pref` mirror.
    nonisolated static func savedNotebookTypePrefs(defaults: UserDefaults = .standard) -> NotebookTypePrefs {
        NotebookTypePrefs(saved: defaults.dictionary(forKey: reportPrefsDefaultsKey) as? [String: String] ?? [:])
    }

    /// The saved preferences, listed keys only (an older build may have saved
    /// a key that has since left the list).
    static func savedReportPrefs(defaults: UserDefaults = .standard) -> [String: String] {
        let raw = defaults.dictionary(forKey: reportPrefsDefaultsKey) as? [String: String] ?? [:]
        return raw.filter { isReportPrefKey($0.key) }
    }

    /// A document-start script that seeds the saved preferences into a new
    /// web view's storage. Only a key the storage doesn't already hold is
    /// set: a fresh partition holds none, and a second window on a partition
    /// already in use keeps what is live there. The values reach the script
    /// as JSON data, never as code (security rule 3), inside a function so the
    /// page gets no globals from it.
    static func reportPrefsSeedScript(defaults: UserDefaults = .standard) -> String {
        let saved = savedReportPrefs(defaults: defaults)
        if saved.isEmpty { return "" }
        guard let data = try? JSONSerialization.data(withJSONObject: saved, options: [.sortedKeys]),
              let json = String(data: data, encoding: .utf8) else {
            log.error("report-pref seed: the saved preferences would not encode; this view starts from defaults")
            return ""
        }
        return "(function () { try { var p = \(json); for (var k in p) {"
            + " if (localStorage.getItem(k) === null) localStorage.setItem(k, p[k]); } } catch (e) {} })();"
    }

    /// Whether the report's left panel — whichever list the active lens puts
    /// there (Contents / Sessions / Codes / Signals; they share one `tocMode`)
    /// — is open. Mirrored from the SPA via `panel-state`, which is the only
    /// writer: these panels are web state end to end, so Swift can't derive
    /// them, and the View menu's Hide/Show verb is wrong half the time without
    /// the mirror. See `PanelToggle` in `SidebarVisibilityFocus.swift`.
    @Published var leftPanelOpen = false

    /// Whether the Quotes lens's tag sidebar is open. Same channel, same reason.
    @Published var rightPanelOpen = false

    /// Whether the Analysis lens's heatmap inspector is open. Owned web-side by
    /// `InspectorStore` rather than `SidebarStore`, but it rides `panel-state`
    /// with the other two — one message, one arm, three facts, so the three
    /// menu rows can't drift apart in how honest they are.
    @Published var inspectorOpen = false

    /// The transcript's sticky slot (docs/mockups/transcript-timeline-toggle.html):
    /// whether a transcript with a session timeline is on screen, whether the
    /// timeline is showing in place of the journey chain, and how much of it
    /// (2, 3 or 5 lanes: Compact, Standard, Full). Owned web-side by
    /// `TranscriptTimelineStore`, mirrored via `timeline-state`, read by View ▸
    /// Show / Hide Session Timeline and Timeline Detail ▸.
    @Published var timelineAvailable = false
    @Published var timelineOn = false
    @Published var timelineLanes = 3
    /// The most detail the session on screen can draw (2, 3 or 5): Timeline Detail ▸ greys the rest.
    @Published var timelineMost = 5

    /// View ▸ Show / Hide Quote Edits (docs/design-quote-edits-view.md): whether a
    /// transcript is on screen, and whether the transcript is showing how each
    /// quote was made. Owned web-side by `QuoteEditsStore`, mirrored via
    /// `quote-edits-state`. Off at every launch; the web side clears it on leaving
    /// the transcript, so the two never disagree for long.
    @Published var quoteEditsAvailable = false
    @Published var quoteEditsOn = false

    /// The width the report's centre column needs to stay readable with the
    /// panels the researcher has open: content floor + open panel widths (the
    /// minimap goes before the column), computed web-side because only `SidebarStore` knows the
    /// dragged widths. Rides `panel-state` so it can't drift from the booleans.
    /// Declared on the detail column so the split view collapses the projects
    /// sidebar on window shrink the way Mail does. 0 = not yet reported.
    @Published var detailMinWidth: CGFloat = 0

    /// The filesystem path of the currently selected project.
    /// Set by ContentView on project selection. Used by Project menu actions
    /// (Show in Finder) and disable guards.
    @Published var selectedProjectPath: String = ""

    /// Non-empty when a folder is selected in the sidebar.
    /// Used by the Project menu to show folder-specific items.
    @Published var selectedFolderName: String = ""

    /// Whether the currently selected project's directory is accessible on disk.
    /// Set by ContentView on selection change. Used by the Project menu to
    /// enable/disable "Locate…" and "Show in Finder".
    @Published var selectedProjectAvailable: Bool = true

    /// The selected project's folder exists but can't be read — a lost folder
    /// permission (`PipelineState.needsFolderAccess`). Enables "Locate…"
    /// alongside `!selectedProjectAvailable`: it is the only way to grant
    /// access again, and availability alone reads this project as fine.
    @Published var selectedProjectNeedsFolderAccess: Bool = false

    /// Best-effort path to hand to Finder for the currently selected project.
    /// Equal to `selectedProjectPath` for available projects; falls back to
    /// `lastSeenPath` when the project is `cantFind` so Finder can show its
    /// dead-alias UX (HANDOFF §7). Empty string means there's nothing usable
    /// to reveal — menu items should dim.
    @Published var selectedProjectRevealablePath: String = ""

    /// Whether the currently selected project has a run in flight (running or
    /// queued). Mirrored from `PipelineRunner.state` by ContentView on both
    /// selection change and state change. Drives the enable/disable of
    /// Project ▸ Stop Analysis (⌘.) — the menu-bar accelerator for the
    /// hover-× / context-menu Stop. Dimmed (not hidden) when false, per HIG.
    @Published var selectedProjectIsRunning: Bool = false
    /// Whether Project ▸ Stop (⌘.) has something to stop: a run Stop can reach (not one another
    /// process owns, `PipelineRunner.canStop`, decision #39), or a running AutoCode pass (Phase 5a
    /// review). Which of the two is `selectedProjectStopTarget`.
    @Published var selectedProjectCanStop: Bool = false
    /// What Project ▸ Stop stops, and so what it is called: "Stop Analysis" for the run (which
    /// wins when both run), "Stop AutoCode" for AutoCode (`StopTarget`).
    @Published var selectedProjectStopTarget: StopTarget = .none
    /// Whether the selected project has an analysis that Re-analyse could
    /// replace. Read by the Project menu, which dims rather than hides —
    /// the sidebar's context menu asks the same question of
    /// `SidebarOutlineController.reAnalyseIsOffered` and hides instead.
    @Published var selectedProjectIsAnalysed: Bool = false
    /// Whether a project — not a folder, not nothing — is selected in this
    /// window. Read by File ▸ Add Files…, which is selection-targeted and was
    /// gated only on having a window: it stayed enabled with nothing selected,
    /// let the researcher pick files, and then told them off. Dimming is the
    /// menu-bar answer to "not right now".
    @Published var hasSelectedProject: Bool = false
    /// Whether the selected study can take files now: its folder is there,
    /// and it has not failed and is reachable (a running or queued study takes
    /// files, decision #100). Read by File ▸ Add Files… beside
    /// `hasSelectedProject`; the same rule the sidebars ask of a Finder drop
    /// (`StudyFinderDrop.accepts`), which springs back on a busy study. The
    /// panel used to open, take the pick, and do nothing (R47 follow-up).
    @Published var selectedProjectTakesFiles: Bool = false

    /// This window's report crashed: the `/report` error boundary's
    /// `report-error` post (decision #2, 21 Oct 2026). Read by `ContentView`
    /// into the sidebar row of the study this window shows, and by the row's
    /// popover. Nil whenever the document is rendering: cleared by
    /// `route-change` (the layout rendered — the fresh layout posts it on
    /// mount after Retry's reload), by a status page replacing the SPA, and
    /// by `reset()` (a project switch), so it never outlives the window that
    /// crashed. **Not by `ready`**: a crash and a `ready` can belong to one
    /// document, and `ready` is also fabricated by `WebView.didFinish`, so it
    /// proves nothing about the layout.
    @Published var reportCrash: ReportCrash?

    // MARK: - Export Report pending (R76, RE#20 #24)

    /// An Export Report is between the press and its save panel. The server
    /// builds the whole file before WebKit asks where to save it, which takes
    /// seconds, and nothing on screen said so: `ContentView` reads this into
    /// the sidebar row of the study this window shows, which says
    /// "Exporting…" (decision #24, 22 Oct 2026).
    ///
    /// Set by the press (`menuAction`) and by the download the page started
    /// (`WebView.Coordinator.adoptDownload`); cleared when the save panel is
    /// about to show, when the export fails or is refused, by a project
    /// switch (`reset`), and, when no download begins at all — the page
    /// refused a partial report, or its script never ran — by
    /// `reportExportStartPatience` running out.
    @Published private(set) var isExportingReport = false

    /// How long a press waits for its download to begin before the row lets
    /// go. The page starts the download in the same turn as the press, so a
    /// press that has not started one by then never will. A seam for tests.
    var reportExportStartPatience: Duration = .seconds(5)

    private var reportExportFallback: Task<Void, Never>?

    /// Export Report was pressed. Returns whether this press began the
    /// pending state — a press while one is pending changes nothing, as the
    /// coordinator drops its download (R76).
    @discardableResult
    func reportExportPressed() -> Bool {
        guard !isExportingReport else { return false }
        isExportingReport = true
        let patience = reportExportStartPatience
        reportExportFallback?.cancel()
        reportExportFallback = Task { @MainActor [weak self] in
            try? await Task.sleep(for: patience)
            guard !Task.isCancelled, let self, self.isExportingReport else { return }
            Self.log.notice("export: no download began after the press — Exporting… cleared")
            self.reportExportSettled()
        }
        return true
    }

    /// The page's Export Report download has begun: its own ends — the save
    /// panel, a failure, a refusal — clear the line from here, so the
    /// fallback stands down.
    func reportExportDownloadBegan() {
        reportExportFallback?.cancel()
        reportExportFallback = nil
        if !isExportingReport { isExportingReport = true }
    }

    /// The save panel is about to show, or the export ended without one.
    func reportExportSettled() {
        reportExportFallback?.cancel()
        reportExportFallback = nil
        if isExportingReport { isExportingReport = false }
    }

    // MARK: - Picking up Signals

    /// Whether the sidebar row of the study this window shows says "Picking up
    /// Signals…" (`docs/design-signals-lens-readiness.md` §3.3): the Signals
    /// lens is withheld while its first report is built, or a first analysis
    /// has just ended and the bridge has not yet said so. Kept here, paired
    /// with the study by `ContentView` as `reportCrash` and `isExportingReport`
    /// are. The decision is `SignalsPreparing`.
    @Published private(set) var isPreparingSignals = false

    private var signalsPreparing = SignalsPreparing()
    private var signalsPreparingWake: Task<Void, Never>?

    /// A seam for tests: what time it is.
    var signalsClock: () -> Date = { Date() }

    /// A first analysis of the study this window shows has just ended.
    /// `postsAtRunStart` is the post count when the run began: any post since
    /// then that describes a finished run is the bridge speaking, even one that
    /// landed before the Mac finished reading the run's end (a study with no
    /// cloud model posts "all lit" at once).
    func armSignalsPreparing(postsAtRunStart: Int? = nil) {
        signalsPreparing.arm(now: signalsClock(), posts: postsAtRunStart ?? lensAvailabilityPosts)
        refreshSignalsPreparing()
    }

    private func refreshSignalsPreparing() {
        signalsPreparingWake?.cancel()
        signalsPreparingWake = nil
        let verdict = signalsPreparing.evaluate(
            readiness: lensReadiness, posts: lensAvailabilityPosts, now: signalsClock())
        if verdict.show != isPreparingSignals { isPreparingSignals = verdict.show }
        guard let wait = verdict.recheckAfter else { return }
        signalsPreparingWake = Task { @MainActor [weak self] in
            try? await Task.sleep(for: .seconds(wait))
            guard !Task.isCancelled else { return }
            self?.refreshSignalsPreparing()
        }
    }

    /// Mirror the sole-selected study's run gates — Stop, Re-analyse, Locate's
    /// folder-access half — from the facts that decide them.
    ///
    /// One writer for both of `ContentView`'s call sites, the selection change
    /// and the pipeline-state change. They used to write these fields
    /// separately, and the state-change path skipped `selectedProjectIsAnalysed`,
    /// so Project ▸ Re-analyse stayed dimmed after a first analysis until the
    /// study was reselected (R64).
    func mirrorSelectedProjectRun(project: Project, state: PipelineState?,
                                  data: UnanalysedState?, runIsOwnedElsewhere: Bool = false,
                                  autocode: AutoCodeProgress? = nil,
                                  autocodeStopping: Bool = false) {
        selectedProjectIsRunning = SidebarOutlineController.isRunningOrQueued(state)
        let target = StopTarget.resolve(
            pipelineCanStop: selectedProjectIsRunning && !runIsOwnedElsewhere,
            autocode: autocode, stopping: autocodeStopping)
        if selectedProjectStopTarget != target { selectedProjectStopTarget = target }
        selectedProjectCanStop = target != .none
        // An unreachable folder can keep `.ready` (an ejected drive), so the
        // folder's own availability is asked too: files would copy into nothing.
        selectedProjectTakesFiles = project.isAvailable
            && StudyFinderDrop.accepts(state: state, folder: project.path)
        selectedProjectNeedsFolderAccess = state?.needsFolderAccess == true
        selectedProjectIsAnalysed = SidebarOutlineController.reAnalyseIsOffered(
            hasPath: !project.path.isEmpty,
            isAvailable: project.isAvailable,
            state: state,
            data: data
        )
    }

    /// Reference to the WKWebView for outbound calls (goBack, switchToTab).
    /// Set by `WebView.makeNSView`; cleared by `WebView.dismantleNSView` under an
    /// identity guard — **not** by `reset()`, which stopped clearing it because two
    /// owners with no defined order wiped a live registration (see the note on
    /// `reset()`). Weak to avoid retain cycles.
    ///
    /// The `didSet` is what keeps `hasChannel` honest: every write to this
    /// reference, from either site, moves the published mirror with it. Nothing
    /// has to remember.
    ///
    /// The hole, so nobody has to rediscover it: `didSet` fires on *assignment*
    /// only. A weak reference zeroed by its referent deallocating runs no
    /// observer, so a web view released without `dismantleNSView` assigning nil
    /// would leave `hasChannel` reading true over a dead channel. That path is
    /// the defined teardown and it does assign, which is what makes the mirror
    /// safe today — not an invariant of `weak` itself.
    weak var webView: WKWebView? {
        didSet {
            lastToolbarInset = nil
            let live = webView != nil
            if hasChannel != live { hasChannel = live }
        }
    }

    /// Whether there is a live channel to dispatch over — a literal restatement of
    /// the `guard let webView` that opens `menuAction` and `switchToTab`, so a menu
    /// gate can never disagree with the guard it stands in for.
    ///
    /// Exists because `webView` is a plain `weak var` and cannot drive SwiftUI. Do
    /// not write it directly; it is driven by `webView`'s `didSet`.
    @Published private(set) var hasChannel = false

    /// Whether a bridge-routed **menu command** can actually do something.
    ///
    /// Not `isReady`: that goes true on the status page and on a legacy bundle
    /// (see its note), so gating capability on it leaves commands black and live
    /// over a document with no `window.__bristlenose` — the failure it looks like
    /// it prevents. Not `documentState` alone: that describes the *document*, and
    /// stays `.spa` across a channel teardown. Both halves, because they answer
    /// different questions and go false in different states.
    var canDispatch: Bool { hasChannel && documentState == .spa }

    /// The lens a bridge-routed command can act on: the active one while the
    /// channel is live, none otherwise.
    ///
    /// `activeTab` and the other report mirrors (focused quote, player,
    /// undo) keep their last value when the sidecar dies, because only the
    /// report writes them and it has gone. A menu gated on them alone stays lit
    /// over a dead channel and `menuAction` drops the press (R70). Gate on this,
    /// or on `canDispatch &&` the mirror, the way the Codes and Find menus do.
    var commandTab: Tab? { canDispatch ? activeTab : nil }

    /// Whether File ▸ Export Report… has a report to export: a live SPA, and
    /// every lens delivered.
    ///
    /// The SPA refuses a partial report (`isReportPartial` in
    /// `ConditionStore.ts`: some lens withheld), during a first analysis and
    /// after a stopped one, and its `exportReport` case breaks silently there
    /// (R61). `lensReadiness` is the native mirror of that same lens map.
    var canExportReport: Bool { canDispatch && lensReadiness == .all }

    /// The port of **this window's own** report server, or nil when it has
    /// none (no study, or its serve isn't up). Send to Miro and Send to FigJam
    /// gate on it, in the Quotes menu and the toolbar popover, through
    /// `MiroSheet.offered` / `FigJamSheet.offered` (R62).
    ///
    /// Mirrored by `ContentView`, because the window's serve lives in the fleet
    /// the menu bar can't see. The menu bar's own `serveFleet.frontedOrIdle` is
    /// the wrong source: `front` runs only for a window with a study, so a key
    /// window with none read another window's port and lit an item its
    /// `perform` then dropped. `.unattached` leaves it nil. Not cleared by
    /// `reset()`: like `lensesAvailable`, its one writer is the window's mirror.
    @Published private(set) var reportServerPort: Int?

    /// Mirror the window's serve: the same `serveManager?.runningPort` that
    /// `perform(.showMiro)` / `perform(.showFigJam)` guard on.
    func mirrorReportServer(_ manager: ServeManager?) {
        let port = manager?.runningPort
        if reportServerPort != port { reportServerPort = port }
    }

    /// What the menu bar reads when **no project window is frontmost** — the
    /// Settings window, the Import window, or no window at all.
    ///
    /// One instance, never attached to a web view, never written to. Its
    /// all-default state is exactly the right answer for every menu item that
    /// asks: `isReady` false dims Print, `canUndo` false dims Undo, `activeTab`
    /// nil hides the lens-specific rows, `selectedProjectPath` empty dims the
    /// project items. So the no-window case needs no separate branch in ten
    /// menu structs — it falls out of the state being genuinely absent.
    ///
    /// `menuAction` on it is a no-op (`webView` is nil), which is the honest
    /// behaviour if anything ever does reach it.
    static let unattached = BridgeHandler()

    private static let log = Logger(subsystem: "app.bristlenose", category: "bridge")

    /// Force the detail WebView to re-fetch its current URL from the serve — used
    /// after a run finishes so the now-served report replaces the stale status
    /// page. `reloadFromOrigin` bypasses the cache. Direct WKWebView reload, so it
    /// doesn't depend on SwiftUI recreating the view (the `.id` approach was
    /// defeated by updateNSView's same-URL guard). Returns false when there's no
    /// WebView to reload (e.g. momentarily nil mid project-switch) so the caller
    /// can retry.
    @discardableResult
    func reloadWebView() -> Bool {
        Self.log.info("reloadWebView webView=\(self.webView != nil)")
        guard let webView else { return false }
        // The document is about to be replaced, so anything the OLD document
        // told us about its codebook page is now a claim about a page that no
        // longer exists. This path deliberately does NOT call `reset()` (the
        // route, the lens and the channel all survive a reload), which is why
        // the codebook mirrors have to be cleared explicitly here: without it
        // the whole Codes menu stays enabled across a reload that fires
        // routinely whenever a run completes.
        clearCodebookMirrors()
        webView.reloadFromOrigin()
        return true
    }

    /// The currently active tab, derived from `currentPath`.
    var activeTab: Tab? {
        Tab.from(path: currentPath)
    }

    // MARK: - Outbound navigation

    /// Navigate the WKWebView back in its browser history.
    func goBack() {
        webView?.goBack()
    }

    /// Navigate the WKWebView forward in its browser history.
    func goForward() {
        webView?.goForward()
    }

    /// Switch the React SPA to the given tab by calling `window.switchToTab(tab)`.
    ///
    /// Uses `callAsyncJavaScript` with structured arguments (security rule 3 —
    /// no string interpolation into JavaScript). Content world is `.page`
    /// because `window.switchToTab` is installed by page-level JS.
    func switchToTab(_ tab: Tab) {
        guard let webView else {
            // Never silent: a missing outbound channel is the failure mode
            // that presents as "the control does nothing", and it hid a real
            // ownership bug for as long as it said nothing (1 Sep 2026).
            Self.log.fault("switchToTab(\(tab.rawValue, privacy: .public)) dropped — no webView registered [docState=\(String(describing: self.documentState), privacy: .public)]")
            return
        }
        Task {
            do {
                // The `contentWorld:` label is load-bearing: `in: nil, in:
                // .page` silently resolves to the completion-handler overload,
                // whose try/await are no-ops and whose catch is dead — the
                // documented BridgeHandler wrinkle, fixed here (P3) so a JS
                // failure (`switchToTab` missing on a shim-less document)
                // logs instead of vanishing.
                _ = try await webView.callAsyncJavaScript(
                    "window.switchToTab(tab)",
                    arguments: ["tab": tab.rawValue],
                    in: nil,
                    contentWorld: .page
                )
                // Names the document the dispatch actually reached — cheap
                // (no extra IPC), and the one fact that distinguishes "the
                // SPA ignored it" from "it went somewhere else".
                Self.log.notice("switchToTab(\(tab.rawValue, privacy: .public)) dispatched [wv=\(String(describing: ObjectIdentifier(webView)), privacy: .public) inWindow=\(webView.window != nil, privacy: .public)]")
                // Ensure WKWebView has focus so bare-key shortcuts (s, h, [, ], m)
                // work immediately after Cmd+1-5 tab switch.
                webView.window?.makeFirstResponder(webView)
            } catch {
                Self.log.error("switchToTab(\(tab.rawValue, privacy: .public)) failed: \(String(describing: error), privacy: .public)")
            }
        }
    }

    /// Sessions-lens route memory — fed by `route-change`, cleared on project
    /// switch (`reset()`) and on run completion (positional session ids
    /// renumber across a re-analysis; see `SessionsRouteMemory`'s type doc).
    var sessionsRouteMemory = SessionsRouteMemory()

    /// Named clear for the run-completion transition (`ContentView.
    /// scheduleReportReloadOnCompletion`) — see `SessionsRouteMemory` for why
    /// clearing beats validating.
    ///
    /// Since decision #182 (9 Nov 2026) it also forgets the position the SPA
    /// last reported, **for every lens**, not only Sessions: a run can renumber
    /// sessions, re-cluster quotes and rewrite cards, so the element a live
    /// report last stood on is yesterday's. The name is kept because the call
    /// site is in `ContentView`; the saved copy is cleared beside it, in
    /// `ProjectIndex.recordPipelineRun`. Known hole, pre-existing for Sessions:
    /// a CLI run that finishes while the app is closed never passes through
    /// `.running`, so nothing clears.
    func clearSessionsRouteMemory() {
        sessionsRouteMemory.clear()
        currentAnchor = nil
        currentAnchorLens = nil
    }

    /// One pending lens intent — a lens the user activated while the rail was
    /// lit on the prior but the document was still loading (D1-C + P3).
    /// Replayed once when the SPA posts `ready`; discarded when the document
    /// turns out to be the status page (honouring "go to Quotes" against a
    /// failure page would be meaningless); cleared on project switch. One
    /// slot, last click wins — internal `private(set)` so tests can observe
    /// the lifecycle.
    private(set) var pendingLensIntent: Tab?

    /// Whether the pending intent was replayed for the current document —
    /// read by `ContentView`'s lens-memory restore, which yields to it: a
    /// lens the user explicitly clicked during boot outranks the remembered
    /// one. Cleared with the rest of the per-project state in `reset()`.
    private(set) var lensIntentReplayed = false

    /// Activate a lens the way the lens-activation affordances do — the
    /// sidebar lens rows, `LensRail`, and View ▸ ⌘1–5 all route here.
    ///
    /// The policy lives in `LensActivation.decide` (table-tested): dispatch
    /// on a live SPA (Sessions through its route memory), queue while the
    /// document is loading and the rail is lit, return to the lens root when
    /// re-activating the current lens (D3, Finder model — deliberately
    /// bypassing the route memory, which is for returning, not re-clicking).
    /// `switchToTab` itself stays pure — "go to the tab root" — which is what
    /// lets the popover's All Sessions row reach the grid without the memory
    /// bouncing it back.
    /// The withheld lens the last redirect left, for the log and the tests:
    /// the outbound JS call itself is not observable without a page.
    private(set) var lastWithheldLensLeft: Tab?

    /// A reader on a lens the document withholds goes to Sessions — the status
    /// page hands over to `/report/`, the Project lens, which a first analysis
    /// withholds. To the Sessions root, not through its route memory: after a
    /// clean re-analyse a remembered transcript can name the old numbering.
    private func leaveWithheldLens() {
        guard let target = lensReadiness.redirect(from: activeTab) else { return }
        Self.log.notice("leaving withheld lens \(self.activeTab?.rawValue ?? "-", privacy: .public) for \(target.rawValue, privacy: .public)")
        lastWithheldLensLeft = activeTab
        switchToTab(target)
    }

    /// This window's key for the perf moments (`PerfSignpost`): a lens switch here is only ended
    /// by this window's route change.
    var perfScope: String { String(UInt(bitPattern: ObjectIdentifier(self).hashValue)) }

    /// A run replaces the report page, so the live lens is gone by the reload. Queue the lens the
    /// study was on when the run started, to be replayed on the new document's `ready`.
    func holdLensAcrossReload(remembered lens: Tab?) {
        if let lens, lens != .project { pendingLensIntent = lens }
    }

    /// The reload it was held for did not happen, so nothing should replay on a later `ready`.
    func cancelHeldLens() { pendingLensIntent = nil }

    func activateLens(_ tab: Tab) {
        // A lens the document withholds during a run has nothing to show; every
        // caller (rail, outline, ⌘-number, menu) already dims it, this is the floor.
        guard lensReadiness.allows(tab) else {
            Self.log.notice("activateLens(\(tab.rawValue, privacy: .public)) → withheld")
            return
        }
        let decision = LensActivation.decide(
            tab: tab,
            activeTab: activeTab,
            documentState: documentState,
            restoreSessionID: sessionsRouteMemory.restoreSessionID
        )
        Self.log.notice("activateLens(\(tab.rawValue, privacy: .public)) → \(String(describing: decision), privacy: .public) [doc: \(String(describing: self.documentState), privacy: .public)]")
        switch decision {
        case .root(let target):
            PerfSignpost.begin(.lensSwitch, scope: perfScope)
            switchToTab(target)
        case .restore(let sessionID):
            PerfSignpost.begin(.lensSwitch, scope: perfScope)
            openSession(sessionID)
        case .queue(let target):
            pendingLensIntent = target
        case .ignore:
            break
        }
    }

    /// Restore a remembered place on the Sessions lens — the `.session` arm of
    /// `LensAnchor.action`, reached from `ContentView.restoreAnchor` straight
    /// after `activateLens`. The place is a bare session (`s3`) or a session
    /// and a paragraph (`s1#t-66`, decision #182), and it is opaque here.
    ///
    /// Both forms go one way, through `goToPlace` to the transcript's own
    /// address (`sessionsRestorePlace`), so `TranscriptPage`'s hash arrival
    /// lands a paragraph (nearest when the exact one is gone, and the shipped
    /// arrival flash). One way matters for ordering, not only tidiness:
    /// `activateLens` sends `switchToTab` from a `Task`, and so does
    /// `goToPlace`, so the restore lands after it. The direct
    /// `callAsyncJavaScript` that `openSession` uses is sent at once, ahead of
    /// that `Task`, and the `switchToTab` that followed it took the reader to
    /// the grid.
    ///
    /// Callers that do not follow an `activateLens` (the Sessions popover,
    /// `activateLens`'s own `.restore`) use `openSession` instead. The name
    /// stays because `ContentView` calls it.
    func navigateToSession(_ place: String) {
        guard let webView else {
            Self.log.fault("navigateToSession dropped — no webView registered [docState=\(String(describing: self.documentState), privacy: .public)]")
            return
        }
        goToPlace(Self.sessionsRestorePlace(place))
        webView.window?.makeFirstResponder(webView)
    }

    /// Where `navigateToSession` sends a remembered Sessions place: the
    /// transcript's own address, for a bare session and a session with a
    /// paragraph alike. Pure, so the one-path decision is pinned by a test.
    static func sessionsRestorePlace(_ place: String) -> WindowPlace {
        WindowPlace(path: "/report/sessions/\(place)", anchor: nil, play: nil)
    }

    /// Open a session's transcript via the `window.navigateToSession` shim
    /// (`navigation.ts:62`) — the Sessions popover's commit and
    /// `activateLens`'s route-memory `.restore`, neither of which follows a
    /// `switchToTab`. (Until decision #182 this was `navigateToSession`, which
    /// is now the restore entry point.)
    ///
    /// Deliberately the **completion-handler overload** with an explicit nil —
    /// honest fire-and-forget. Do NOT write `try await … in: nil, in: .page`
    /// here: that spelling silently resolves to this same completion overload,
    /// whose Void result makes the `await`/`try` no-ops and the `catch` dead
    /// (the documented BridgeHandler wrinkle — six inert warnings elsewhere in
    /// this file; don't add a seventh).
    func openSession(_ sessionID: String) {
        guard let webView else {
            Self.log.fault("openSession dropped — no webView registered [docState=\(String(describing: self.documentState), privacy: .public)]")
            return
        }
        webView.callAsyncJavaScript(
            "window.navigateToSession(sid)",
            arguments: ["sid": sessionID],
            in: nil,
            in: .page,
            completionHandler: nil
        )
        webView.window?.makeFirstResponder(webView)
    }

    /// The Sessions lens's place to remember — read by `ContentView` when
    /// persisting its position, which is a route rather than a scroll offset
    /// (see `LensAnchor`). Despite the name it is a *place* since decision #182
    /// (9 Nov 2026): the paragraph the SPA reported (`s1#t-66`) when it is in
    /// the transcript the route memory is on, else the session alone (`s1`),
    /// else nil on the grid. The prefix check keeps a paragraph reported for
    /// one transcript from standing for the next in the beat before the SPA
    /// reports again. (The rename to a place-shaped name is a one-line
    /// `ContentView` edit, deferred.)
    var restoreSessionID: String? {
        let session = sessionsRouteMemory.restoreSessionID
        if let session, currentAnchorLens == Tab.sessions.rawValue,
           let place = currentAnchor, place.hasPrefix(session + "#") {
            return place
        }
        return session
    }

    /// Scroll the report to an element id, via the `window.scrollToAnchor` shim
    /// (`navigation.ts`). Used to put a reopened project back where it was
    /// within its lens.
    ///
    /// The shim retries for ~5s, which is what makes this safe to fire straight
    /// after a lens switch: the destination page has to mount and fetch before
    /// its anchors exist. If the id never appears — a theme dropped by a
    /// re-analysis (a rename keeps it: group anchors are keyed on the group's
    /// id, `section-<id>`) — it gives up and the reader is left at the top, which
    /// is the honest failure and the reason an id is stored rather than an
    /// offset.
    ///
    /// Same completion-handler-with-nil spelling as `openSession`, for
    /// the reason documented there.
    func scrollToAnchor(_ anchorID: String) {
        guard let webView else { return }
        webView.callAsyncJavaScript(
            "window.scrollToAnchor(id)",
            arguments: ["id": anchorID],
            in: nil,
            in: .page,
            completionHandler: nil
        )
    }

    /// Push the Quotes-lens search text from the native search field into the
    /// SPA store (`setSearchQuery` action → live filtering). Fire-and-forget;
    /// the SPA is the single source of truth for `quotesSearchQuery` — it's
    /// written ONLY by the inbound `quotes-filter` echo, never optimistically
    /// here, so native state can't claim a value the SPA never applied (a
    /// dropped JS dispatch then self-heals on the next keystroke rather than
    /// wedging). The control debounces before calling this.
    func setQuotesSearch(_ text: String) {
        menuAction("setSearchQuery", payload: ["text": text])
    }

    /// The researcher chose a row of the native search menu. The id names the
    /// row's person or tag, so a choice made after the menu changed still adds
    /// what was clicked. The SPA applies it and echoes the new state back.
    func applySearchSuggestion(id: String) {
        let (action, payload) = SearchBridgeAction.applySuggestion(id: id)
        menuAction(action, payload: payload)
    }

    /// Change what a token means (said by / mentions / not, …).
    func setSearchTokenMode(_ subject: SearchSubject, mode: String) {
        let (action, payload) = SearchBridgeAction.setTokenMode(subject, mode: mode)
        menuAction(action, payload: payload)
    }

    /// Remove a token from the search.
    func removeSearchToken(_ subject: SearchSubject) {
        let (action, payload) = SearchBridgeAction.removeToken(subject)
        menuAction(action, payload: payload)
    }

    /// Empty the search: the text and every token (the field's clear button
    /// and Esc, as Mail's field empties to nothing).
    func clearQuotesSearch() {
        let (action, payload) = SearchBridgeAction.clear()
        menuAction(action, payload: payload)
    }

    // MARK: - Window active state

    /// Toggle the `bn-window-inactive` CSS class on the document root.
    /// Called by ContentView on NSWindow key/resign notifications.
    func setWindowActive(_ active: Bool) {
        guard let webView else { return }
        let js = """
            if (active) {
                document.documentElement.classList.remove('bn-window-inactive');
            } else {
                document.documentElement.classList.add('bn-window-inactive');
            }
            """
        Task {
            try? await webView.callAsyncJavaScript(
                js, arguments: ["active": active], in: nil, in: .page
            )
        }
    }

    // Appearance is NOT pushed over the bridge. `syncAppearance()` (removed
    // 30 Jul 2026) sent `set-appearance` on every `ready` and **nothing ever
    // consumed it** — it routed via `menuAction`, so it needed a `case` in
    // AppLayout's switch and never had one. The feature works without it:
    // `ContentView` applies `.preferredColorScheme(…)` to the window, the
    // WKWebView inherits the effective appearance, and the report's CSS
    // `prefers-color-scheme` follows. Don't re-add a second channel for a fact
    // the platform already carries.

    /// Push the "Show animation while analysing" toggle to the web layer, so the
    /// web thinking-shimmer (activity chip label) obeys it — the twin of the
    /// native shimmer's `showAnalysisAnimation && !reduceMotion` gate. The web
    /// side keys off `data-analysis-animation` (atoms/shimmer.css); "off" freezes
    /// to static text, absent animates. Default `true` matches the AppStorage
    /// default. Fired on `ready`; re-push on toggle change is a follow-up (the
    /// value is also re-pushed on every reload via `ready`).
    func syncAnalysisAnimation() {
        let on = UserDefaults.standard.object(forKey: "showAnalysisAnimation") as? Bool ?? true
        guard let webView else { return }
        Task {
            try? await webView.callAsyncJavaScript(
                "window.__bristlenose?.setAnalysisAnimation?.(on)",
                arguments: ["on": on],
                in: nil,
                in: .page
            )
        }
    }

    /// Tell the report a live resize of THIS window started or ended, so the
    /// Screens board holds its cards still and lays them out once, when it
    /// stops (`frontend/src/utils/liveResize.ts`). AppKit's notifications cover
    /// what no pointer event can — tiling, full screen, the green button. They
    /// arrive for every window, so a notification for another window is
    /// ignored: a per-window channel on an app-wide one is this app's
    /// multi-window trap (desktop/CLAUDE.md).
    func noteLiveResize(of window: NSWindow?, live: Bool) {
        guard let webView, let window, webView.window === window else { return }
        Task {
            try? await webView.callAsyncJavaScript(
                "window.__bristlenose?.setLiveResize?.(on)",
                arguments: ["on": live],
                in: nil,
                in: .page
            )
        }
    }

    // MARK: - Projects column fold

    /// Whether the window fit has folded the projects column
    /// (`SidebarAutoCollapse`, set by ContentView). The report's fit cascade
    /// counts the fold as a step after the minimap: while it holds the minimap
    /// stays hidden, so the detail growing by the column's width does not bring
    /// it back (SidebarStore "Fit to width"). A column the researcher hid is not
    /// a fold and is not reported.
    private(set) var projectsColumnFolded = false

    func setProjectsColumnFolded(_ folded: Bool) {
        guard folded != projectsColumnFolded else { return }
        projectsColumnFolded = folded
        syncProjectsColumnFolded()
    }

    /// Push the fold to the page. Also on `ready`, since a new document starts unfolded.
    func syncProjectsColumnFolded() {
        guard let webView else { return }
        let folded = projectsColumnFolded
        Task {
            try? await webView.callAsyncJavaScript(
                "window.__bristlenose?.setProjectsColumnFolded?.(folded)",
                arguments: ["folded": folded],
                in: nil,
                in: .page
            )
        }
    }

    // MARK: - Locale sync

    /// Push the native locale to the web layer.
    /// Called on `ready` to confirm the URL query param injection,
    /// and on language change in native Settings.
    func syncLocale() {
        // `I18n.resolvedLocale`, not the raw key with its own `?? "en"`. Two
        // readers of one fact drift, and this one drifted: the key is unset on
        // a fresh install, so a French Mac rendered French chrome around an
        // ENGLISH report — the surface the researcher spends the day in. The
        // static is `nonisolated`, so no `I18n` instance is needed here.
        let locale = I18n.resolvedLocale
        guard let webView else { return }
        Task {
            try? await webView.callAsyncJavaScript(
                "window.__bristlenose?.setLocale?.(locale)",
                arguments: ["locale": locale],
                in: nil,
                in: .page
            )
        }
    }

    // MARK: - Toolbar inset sync (translucent chrome spike)

    /// Push the *residual* toolbar overlap (in CSS px) the SPA still needs to
    /// pad past — the chrome height NOT already absorbed by the WebView's native
    /// top content inset. The WebView extends behind the unified toolbar via
    /// `.ignoresSafeArea(.container, edges: .top)` (ContentView), but the OS
    /// already insets the *layout viewport* below the toolbar: the red-background
    /// test (23 Jul 2026) proved CSS content, scroll-0 origin, and every
    /// getBoundingClientRect() start at the toolbar's bottom, not the window top.
    /// The paint region extends under the toolbar (scroll-underlap works) while
    /// layout does not — that combination IS the Notes/Mail idiom, provided by
    /// the platform. So the old "push the full titlebar+toolbar height" double-
    /// counted the native inset, leaving ~52px of dead space at the top of every
    /// lens. See docs/design-lens-template.md § "Native geometry — ground truth".
    ///
    /// Residual = (toolbar region height) − (native inset the WebView already
    /// applied to its layout viewport). In today's geometry the OS insets the
    /// full toolbar, so the residual is 0 and report.css's
    /// `calc(var(--bn-toolbar-inset,0px) + var(--bn-space-xl))` body pad
    /// collapses to just --bn-space-xl. Keep the plumbing, not the value: a
    /// future window configuration that makes the WebView underlap at rest
    /// (safe-area top 0) revives a non-zero residual and the pad returns.
    ///
    /// Fired on `ready` and re-posted on full-screen enter/exit + resize
    /// (ContentView). The toolbar-region height is the same combined
    /// titlebar+toolbar delta an AppKit view sees as its top safe-area inset;
    /// in full-screen the frame-minus-contentLayoutRect delta collapses (no
    /// titlebar chrome to subtract), so fall back to the contentView's top
    /// safeAreaInset (what AppKit hands SwiftUI's `.ignoresSafeArea` machinery)
    /// and take the larger — but subtract the WebView's own applied inset either
    /// way, so the residual stays correct across the transition.
    /// The residual last pushed to the page, so an unchanged one is not pushed again.
    private var lastToolbarInset: CGFloat?

    func syncToolbarInset() {
        guard let webView, let window = webView.window else { return }
        let frameDelta = window.frame.height - window.contentLayoutRect.height
        let contentSafeAreaTop = window.contentView?.safeAreaInsets.top ?? 0
        let toolbarRegion = max(frameDelta, contentSafeAreaTop)
        // The WebView's own top safe-area inset is the portion of the toolbar
        // overlap macOS has already told the web content to avoid (the layout
        // viewport starts below it). Only the un-absorbed remainder needs a CSS
        // pad. Today toolbarRegion == this inset → residual 0.
        let nativeInset = webView.safeAreaInsets.top
        let residual = max(0, toolbarRegion - nativeInset)
        // Every frame of a window drag lands here (`didResizeNotification`), and the
        // residual is almost always unchanged: don't cross to the web process for
        // the same number. A new document starts with no inset, so `ready` and a new
        // web view forget what was sent.
        guard residual != lastToolbarInset else { return }
        lastToolbarInset = residual
        Task {
            try? await webView.callAsyncJavaScript(
                "window.__bristlenose?.setToolbarInset?.(inset)",
                arguments: ["inset": residual],
                in: nil,
                in: .page
            )
        }
    }

    // MARK: - Colour palette sync

    /// Push the native colour-palette choice to the web layer — live, no reload.
    /// The report is a runtime `data-color-theme` CSS swap, so (unlike the
    /// prefs/typography path, which restarts the serve sidecar) the picker applies
    /// the palette in place. Called on `.bristlenosePaletteChanged` from Settings.
    func setColorPalette() {
        let palette = UserDefaults.standard.string(forKey: "palette") ?? "default"
        guard let webView else { return }
        Task {
            try? await webView.callAsyncJavaScript(
                "window.__bristlenose?.setColorPalette?.(palette)",
                arguments: ["palette": palette],
                in: nil,
                in: .page
            )
        }
    }

    // MARK: - Places and new windows (the report's right-click)

    /// Opens a new window on this window's study, at a place. Set by
    /// `ContentView`, which owns `openWindow` and knows the study, so nothing
    /// routed through here can open another study.
    var openInNewWindow: ((WindowPlace) -> Void)?

    /// Go to a place in this window's report, as the link's own click would,
    /// and play there when the place asks (docs/design-webview-context-menu.md §9).
    func goToPlace(_ place: WindowPlace) {
        menuAction("goToPlace", payload: place.payload)
    }

    /// `openInNewWindow`, saying so when no window has set it.
    func openPlaceInNewWindow(_ place: WindowPlace) {
        guard let openInNewWindow else {
            Self.log.notice("open in new window dropped: no window has registered to open one")
            return
        }
        openInNewWindow(place)
    }

    // MARK: - Menu action dispatch

    /// Send a menu action to the web layer via `window.__bristlenose.menuAction()`.
    ///
    /// Uses `callAsyncJavaScript` with structured arguments (security rule 3).
    /// `answered` gets what the page's handler answered (nil when it answered
    /// nothing), once it has run, never if the call failed: the block menu's
    /// Paste sends `paste:` only on `true`, and its Cut and Copy put the words
    /// the page answers on the pasteboard.
    func menuAction(_ action: String, payload: [String: Any]? = nil, answered: ((Any?) -> Void)? = nil) {
        guard let webView else {
            Self.log.fault("menuAction(\(action, privacy: .public)) dropped — no webView registered [docState=\(String(describing: self.documentState), privacy: .public)]")
            return
        }
        // From the press, not the download: the page's click reaches WebKit a
        // turn later, and the row should answer the press (decision #24).
        let beganExport = action == "exportReport" && reportExportPressed()
        let js: String
        var args: [String: Any] = ["action": action]
        if let payload {
            js = "return window.__bristlenose.menuAction(action, payload)"
            args["payload"] = payload
        } else {
            js = "return window.__bristlenose.menuAction(action)"
        }
        Task {
            do {
                // `contentWorld:` — the real async overload, live catch; see
                // the wrinkle note in `switchToTab`.
                let answer = try await webView.callAsyncJavaScript(
                    js, arguments: args, in: nil, contentWorld: .page
                )
                answered?(answer)
            } catch {
                Self.log.error("menuAction(\(action, privacy: .public)) failed: \(String(describing: error), privacy: .public)")
                // The page never ran the export, so no download will end it.
                if beganExport { reportExportSettled() }
            }
        }
    }

    // MARK: - Inbound messages

    /// Dispatch a parsed bridge message. Called by WebView.Coordinator after
    /// origin validation.
    ///
    /// - Parameter body: The message dictionary from `WKScriptMessage.body`.
    /// `defaults` is where a `report-pref` post is saved: a test passes a
    /// throwaway suite, because the test host is the real app's container.
    func handleMessage(_ body: [String: Any], defaults: UserDefaults = .standard) {
        guard let type = body["type"] as? String else { return }

        switch type {
        case "ready":
            PerfSignpost.step("bridge-ready")
            isReady = true
            documentState = .spa
            PerfSignpost.end(.launchToReady)                       // the first report of the launch, any window
            PerfSignpost.end(.projectSelect, scope: perfScope, outcome: "ready")
            // Replay the lens the user clicked during boot, if any — the
            // queue is what makes a lit-on-the-prior rail a promise rather
            // than a lie (P3). Routed back through `activateLens` so the
            // sessions route memory applies exactly as a live click would.
            // Safe ordering: the SPA installs its navigation shims in the
            // same effect flush that posts `ready`, and that flush completes
            // before this message crosses the process boundary.
            if let pending = pendingLensIntent {
                pendingLensIntent = nil
                lensIntentReplayed = true
                activateLens(pending)
            }
            syncAnalysisAnimation()
            syncLocale()
            lastToolbarInset = nil
            syncToolbarInset()
            syncProjectsColumnFolded()
            webView?.window?.makeFirstResponder(webView)

        case "status-page":
            // The server-rendered status page announcing itself (the SPA's
            // `ready` twin — `_IDENTITY_SCRIPT` in status_page.py). Lens
            // availability follows this: there is no SPA behind the page, so
            // nothing an activation could reach — including a queued one.
            documentState = .statusPage(
                StatusPageOutcome(bridgeValue: body["outcome"] as? String)
            )
            pendingLensIntent = nil
            // The crashed SPA is gone; this page is not it.
            reportCrash = nil
            // A status page withholds nothing of its own; the SPA's last
            // `lens-availability` post no longer describes this document.
            lensReadiness = .all
            // Nothing is going to confirm a prior on a page with no SPA.
            signalsPreparing.clear()
            refreshSignalsPreparing()

        case "route-change":
            if let url = body["url"] as? String {
                currentPath = url
                PerfSignpost.end(.lensSwitch, scope: perfScope, outcome: "route")
                if url.hasPrefix("/report/sessions/"), url.count > "/report/sessions/".count {
                    PerfSignpost.begin(.openTranscript, scope: perfScope)   // the page's `perf-mark` closes it
                } else {
                    PerfSignpost.end(.openTranscript, scope: perfScope, outcome: "left")
                }
                // The first quote card exists only on the Quotes lens: begin there, not at `ready`, so a
                // window that lands on the dashboard or Sessions never holds the interval open.
                if url.hasPrefix("/report/quotes") {
                    PerfSignpost.begin(.firstCardPainted, scope: perfScope)   // the page's `perf-mark` closes it
                } else {
                    PerfSignpost.end(.firstCardPainted, scope: perfScope, outcome: "left")
                }
                sessionsRouteMemory.observe(path: url)
                leaveWithheldLens()
                // AppLayout posts this from an effect, which runs only after
                // the layout committed: the report rendered again.
                reportCrash = nil
            }

        case "perf-mark":
            // The page says a moment finished (`performance.mark` on its side, the same name):
            // only the moments the page owns the end of can be closed this way.
            if let name = body["name"] as? String, let moment = PerfMoment(rawValue: name),
               moment == .openTranscript || moment == .firstCardPainted {
                PerfSignpost.end(moment, scope: perfScope, outcome: "painted")
            }

        case "anchor-change":
            // JS null arrives as NSNull, not a missing key — `as? String` maps
            // both to nil, which is what "the top of the page" means here.
            currentAnchor = body["anchor"] as? String
            currentAnchorLens = body["lens"] as? String

        case "editing-started":
            isEditing = true

        case "editing-ended":
            isEditing = false

        case "focus-change":
            // Sole writer of `focusedQuoteId`, posted by the SPA whenever the
            // report's keyboard focus moves. Carries the focused quote id only
            // (JS null → nil): `selectedQuoteCount` stays owned by
            // `export-counts` so the focus and selection signals can't drift.
            focusedQuoteId = body["quoteId"] as? String

        case "undo-state":
            canUndo = body["canUndo"] as? Bool ?? false
            canRedo = body["canRedo"] as? Bool ?? false
            undoLabel = body["undoLabel"] as? String
            redoLabel = body["redoLabel"] as? String
            let pushes = body["pushes"] as? Int ?? 0
            if pushes > reportUndoPushes {
                removalStore?.commitIfPending()
            }
            reportUndoPushes = pushes

        case "export-counts":
            if let n = body["total"] as? Int { totalQuoteCount = n }
            if let n = body["selected"] as? Int { selectedQuoteCount = n }
            if let n = body["starred"] as? Int { starredQuoteCount = n }

        case "notebook-save-state":
            notebookUnsaved = body["unsaved"] as? Bool ?? false

        case "notebook-undo-state":
            notebookCanUndo = body["canUndo"] as? Bool ?? false
            notebookCanRedo = body["canRedo"] as? Bool ?? false
            notebookUndoLabel = body["undoLabel"] as? String  // JS null → nil
            notebookRedoLabel = body["redoLabel"] as? String

        case "notebook-move-state":
            notebookCanMoveUp = body["canMoveUp"] as? Bool ?? false
            notebookCanMoveDown = body["canMoveDown"] as? Bool ?? false

        case "notebook-copy-state":
            notebookCanCopy = body["canCopy"] as? Bool ?? false

        case "notebook-added":
            notebookAddedCount &+= 1

        case "notebook-action-state":
            notebookActionRemoves = body["removes"] as? Bool ?? false
            focusedQuoteInNotebook = body["focusedIn"] as? Bool ?? false

        case "quote-action-state":
            // Derived Star⇄Unstar intent + last-tag name for the Quotes menu.
            starActionIsUnstar = body["starIsUnstar"] as? Bool ?? false
            lastTagName = body["lastTagName"] as? String  // JS null → nil

        case "player-state":
            hasPlayer = body["hasPlayer"] as? Bool ?? false
            playerPlaying = body["playing"] as? Bool ?? false

        case "lens-subtitle":
            lensSubtitleTab = body["tab"] as? String
            lensSubtitle = body["subtitle"] as? String ?? ""

        case "quotes-filter":
            // Sole writer of these mirrored fields. Equality-guard the assigns so
            // an unchanged re-post (the SPA posts on every quotes-store change)
            // doesn't churn @Published and re-render the toolbar/menu needlessly.
            let q = body["searchQuery"] as? String ?? ""
            let vm = body["viewMode"] as? String ?? "all"
            if q != quotesSearchQuery { quotesSearchQuery = q }
            if vm != quotesViewMode { quotesViewMode = vm }
            let tokens = SearchTokenChip.decodeAll(body["tokens"])
            if tokens != quotesSearchTokens { quotesSearchTokens = tokens }

        case "search-suggestions":
            // Sole writer, equality-guarded: the SPA posts only when the menu
            // changes, but a remount re-posts the same rows.
            let menu = SearchSuggestions(message: body)
            if menu != searchSuggestions { searchSuggestions = menu }

        case "person-picker":
            // A speaker in the Sessions grid was clicked: open the native
            // picker at its badge. The pick goes back as a menu action; what it
            // means (a yes, a rename, nothing) is the SPA's to decide.
            guard let request = PersonPickerRequest(message: body), let webView else {
                Self.log.error("person-picker dropped — unreadable request or no webView")
                break
            }
            personPicker.present(request, over: webView) { [weak self] action, payload in
                self?.menuAction(action, payload: payload)
            }

        case "timeline-menu":
            // The transcript split control's caret: pop the native menu under the
            // control (TimelineMenu.swift). Picks go back as the View menu's own
            // actions; the close as `timelineMenuClosed`. Already off WebKit's
            // message callback: WebView's coordinator hands every message here in
            // its own main-actor Task. A pick's JS can land while the menu is
            // still on screen, so nothing may depend on `present` having returned.
            guard let webView else {
                Self.log.error("timeline-menu dropped — no webView")
                break
            }
            guard let request = TimelineMenuRequest(message: body) else {
                // The SPA has already marked the caret open: answer, or it stays
                // pressed and announced "expanded" until the page reloads.
                Self.log.error("timeline-menu dropped — unreadable request")
                menuAction("timelineMenuClosed")
                break
            }
            timelineMenu.present(request, over: webView, choose: { [weak self] action, payload in
                self?.menuAction(action, payload: payload)
            }, closed: { [weak self] in
                self?.menuAction("timelineMenuClosed")
            })

        case "search-badge-styles":
            // Sole writer, equality-guarded. The SPA posts when the badges it
            // shows, or the appearance they were measured in, change.
            let styles = SearchBadgeStyles(message: body)
            if styles != searchBadgeStyles { searchBadgeStyles = styles }

        case "focus-mode":
            // Sole writer. The SPA owns Focus Mode; the View-menu checkmark is a
            // mirror, never a second source of truth — a native @State flag would
            // keep claiming Focus was on after a project switch or the post-run
            // reload, both of which remount the web view and reset it to off.
            // The SPA re-posts on mount, which is what re-syncs us.
            let on = body["active"] as? Bool ?? false
            if on != focusModeActive { focusModeActive = on }

        case "display-prefs":
            // Sole writer, same shape as `focus-mode`: a mirror, never a second
            // source of truth. The SPA re-posts on mount and on every change; a
            // message with a value it could not have sent changes nothing.
            if let prefs = DisplayPrefs(message: body), prefs != displayPrefs { displayPrefs = prefs }

        case "notebook-type-prefs":
            // Sole writer, the Display shape: a mirror, never a second source of truth.
            if let prefs = NotebookTypePrefs(message: body), prefs != notebookTypePrefs { notebookTypePrefs = prefs }

        case "screens-arrangement":
            // Sole writer: a mirror of the Screens lens's arrangement, for the
            // View-menu Tidy row. The lens re-posts on mount.
            let custom = body["custom"] as? Bool ?? false
            if custom != screensArrangementCustom { screensArrangementCustom = custom }

        case "subtitle-prefs":
            // Sole writer, same shape as `focus-mode`: a mirror, never a second
            // source of truth. The SPA re-posts on mount and on every change.
            // Also the one writer of the saved copy that outlives the webview.
            let player = body["player"] as? Bool ?? false
            let burn = body["burn"] as? Bool ?? false
            if player != playerSubtitlesOn { playerSubtitlesOn = player }
            if burn != burnSubtitlesInClips { burnSubtitlesInClips = burn }
            UserDefaults.standard.set(player, forKey: Self.playerSubtitlesKey)
            UserDefaults.standard.set(burn, forKey: Self.burnSubtitlesKey)

        case "open-in-new-window":
            // A click that means "over there": threshold review's timecode, in
            // a dialog a same-window visit would close.
            guard let place = WindowPlace.from(message: body) else {
                Self.log.notice("open-in-new-window without a place this build can read")
                return
            }
            openPlaceInNewWindow(place)

        case "report-pref":
            // The saved copy of a report preference (R89). Nothing published:
            // no native surface shows these, and the next web view is seeded
            // from what is saved here.
            if let key = body["key"] as? String {
                Self.storeReportPref(key: key, value: body["value"], defaults: defaults)
            } else {
                Self.log.error("report-pref refused: no key")
            }

        case "lens-availability":
            // Equality-guarded: the SPA posts on each project's first poll and
            // on every change, and the rail and View menu rebuild on any assign.
            let readiness = LensReadiness(message: body["lenses"] as? [String: Any] ?? [:])
            if readiness != lensReadiness { lensReadiness = readiness }
            lensAvailabilityPosts += 1
            refreshSignalsPreparing()
            leaveWithheldLens()

        case "panel-state":
            // Sole writer of the three panel mirrors. Equality-guarded like
            // `quotes-filter`: the SPA re-posts on every sidebar/inspector store
            // change (widths, hidden tag groups, solo tag), most of which leave
            // these booleans alone, and an unchanged @Published assign would
            // rebuild the View menu's rows for nothing.
            let left = body["leftOpen"] as? Bool ?? false
            let right = body["rightOpen"] as? Bool ?? false
            let inspector = body["inspectorOpen"] as? Bool ?? false
            if left != leftPanelOpen { leftPanelOpen = left }
            if right != rightPanelOpen { rightPanelOpen = right }
            if inspector != inspectorOpen { inspectorOpen = inspector }
            let minWidth = CGFloat(body["minWidth"] as? Double ?? 0)
            if minWidth != detailMinWidth { detailMinWidth = minWidth }

        case "timeline-state":
            // Equality-guarded like `panel-state`: an unchanged assign would
            // rebuild the View menu's rows for nothing.
            let available = body["available"] as? Bool ?? false
            let on = body["on"] as? Bool ?? false
            let lanes = body["lanes"] as? Int ?? 3
            let most = body["most"] as? Int ?? 5
            if available != timelineAvailable { timelineAvailable = available }
            if on != timelineOn { timelineOn = on }
            if lanes != timelineLanes { timelineLanes = lanes }
            if most != timelineMost { timelineMost = most }

        case "quote-edits-state":
            // Sole writer, equality-guarded, same shape as `timeline-state`.
            let available = body["available"] as? Bool ?? false
            let on = body["on"] as? Bool ?? false
            if available != quoteEditsAvailable { quoteEditsAvailable = available }
            if on != quoteEditsOn { quoteEditsOn = on }

        case "codebook-focus":
            // Equality-guarded for the same reason as `panel-state`: clicking
            // around inside one group re-posts unchanged capabilities, and an
            // unchanged @Published assign rebuilds the Codes menu for nothing.
            let groupId = body["groupId"] as? Int
            let tagId = body["tagId"] as? Int
            let editable = body["groupEditable"] as? Bool ?? false
            let acceptsTags = body["groupAcceptsTags"] as? Bool ?? false
            if (groupId != nil) != codebookGroupFocused { codebookGroupFocused = groupId != nil }
            if (tagId != nil) != codebookTagFocused { codebookTagFocused = tagId != nil }
            if editable != codebookGroupEditable { codebookGroupEditable = editable }
            if acceptsTags != codebookGroupAcceptsTags { codebookGroupAcceptsTags = acceptsTags }

        case "codebook-page":
            let open = body["open"] as? Bool ?? false
            let installable = body["installable"] as? Bool ?? false
            let installed = body["installed"] as? Bool ?? false
            if open != codebookPageOpen { codebookPageOpen = open }
            if installable != codebookInstallable { codebookInstallable = installable }
            if installed != codebookInstalled { codebookInstalled = installed }
            let canCreate = body["canCreateGroups"] as? Bool ?? false
            if canCreate != codebookCanCreateGroups { codebookCanCreateGroups = canCreate }

        case "project-action":
            if let action = body["action"] as? String {
                handleProjectAction(action, data: body["data"] as? [String: Any])
            }

        case "find-pasteboard-write":
            if let text = body["text"] as? String, !text.isEmpty {
                let pb = NSPasteboard(name: .find)
                pb.clearContents()
                pb.setString(text, forType: .string)
            }

        case "screens-pasteboard-write":
            // Copy Screens: the exported stills as files, in export order — what Finder's ⌘C
            // writes, and what FigJam and Miro paste as one image each (measured 17 Oct 2026,
            // docs/design-screens-export.md §5).
            // The page says "copied" only when this answers, so a refusal is never silent.
            let dir = body["dir"] as? String ?? ""
            let files = body["files"] as? [String] ?? []
            switch ScreensPasteboard.fileURLs(dir: dir, files: files, projectPath: selectedProjectPath) {
            case .success(let urls):
                let pb = NSPasteboard.general
                pb.clearContents()
                if pb.writeObjects(urls as [NSURL]) {
                    menuAction("screensCopied", payload: ["count": urls.count])
                } else {
                    Self.log.error("Copy Screens: the pasteboard refused \(urls.count) files")
                    menuAction("screensCopyFailed")
                }
            case .failure(let why):
                Self.log.error("Copy Screens refused: \(why.rawValue, privacy: .public)")
                menuAction("screensCopyFailed")
            }

        case "store-miro-token":
            // The Send-to-Miro panel hands the validated paste-token to the host
            // so it persists in the Keychain — the sandboxed Python sidecar can't
            // write the Keychain itself. Carried to the next sidecar launch as
            // BRISTLENOSE_MIRO_ACCESS_TOKEN by BristlenoseShared.overlayMiroToken.
            if let token = body["token"] as? String, !token.isEmpty {
                KeychainHelper.set(provider: "miro", value: token)
            }

        case "llm-failure":
            // An LLM call inside the sidecar died. The pill was fed from the
            // pipeline path alone (`PipelineRunner.deriveFailureState`), so an
            // AutoCode job that emptied the account lit nothing: no pill, and
            // Settings still showing the provider green until it next
            // revalidated. The report chip said so and the app did not.
            //
            // Only a refusal that is the provider's answer is acted on: no
            // credit, or a rejected key. A rate limit is transient and clears
            // itself, and the verdict cache is sticky, so recording one would
            // leave a durable amber for a condition that resolved in seconds. A
            // call inside the report is not something the researcher asked for
            // as a run is, so it is not `explicit`: it will not bring back a
            // pill they hid.
            //
            // The kind strings are `LLMFailureKind` in
            // `bristlenose/llm/failure_classifier.py`, a *different* Python enum
            // from the `CauseCategoryEnum` `CauseCategory` mirrors; they agree
            // on these by convention, not by contract, so the literals are
            // compared (`ProviderProblemCondition.fromLLMFailureKind`).
            if let condition = ProviderProblemCondition.fromLLMFailureKind(body["kind"] as? String) {
                let raw = body["provider"] as? String
                guard let raw, let provider = LLMProvider(rawValue: raw) else {
                    Self.log.notice(
                        "llm-failure \(condition.rawValue, privacy: .public) with a provider this build cannot read (\(body["provider"] as? String ?? "none", privacy: .public)): not recorded"
                    )
                    return
                }
                let recorded = ProviderProblemModel.recordRefusal(
                    condition, provider: provider, explicit: false)
                Self.log.notice(
                    "llm-failure \(condition.rawValue, privacy: .public) provider=\(raw, privacy: .public) recorded=\(recorded, privacy: .public)"
                )
            } else {
                // Not acted on by design (a rate limit, an outage), or a `kind` the
                // page no longer sends: say which, so a renamed field is not silence.
                Self.log.info(
                    "llm-failure kind=\(body["kind"] as? String ?? "none", privacy: .public) not acted on"
                )
            }

        case "report-error":
            // The whole report failed to render (decision #2, 21 Oct 2026,
            // `docs/mockups/report-crash-fallback.html`): the `/report`
            // boundary posts the route, the error and the first stack frames
            // once per crash. `llm-failure`'s shape — logged here so it lands
            // in the unified log (the WKWebView console is invisible in a
            // release build), and kept on this window for the sidebar row's
            // warning glyph and the popover's Copy details. Deliberately not
            // written to the project's bristlenose.log: nothing in the SPA
            // writes to the serve's log today, and a route for it would be
            // new machinery. A payload with no route or message is dropped
            // and said so, never lit.
            guard let crash = ReportCrash.fromBridge(body) else {
                Self.log.error("report-error dropped: no route or message in the payload")
                return
            }
            // The message can quote a value from the page, so it is private in
            // the log; Copy details carries it, redacted of the project path.
            Self.log.error(
                "report-error route=\(crash.route, privacy: .public) error=\(crash.message, privacy: .private)"
            )
            reportCrash = crash
            // The fallback is on screen, so the boot veil comes down: the pane
            // and the sidebar then say the same thing. `documentState` stays
            // as it was: `.loading` for a crash on the first mount (the shims
            // were never installed), `.spa` for one after it (a modal's body,
            // a layout that throws on navigation), where `switchToTab` and
            // `__bristlenose` are still installed and navigating through them
            // resets the boundary — the recovery path, which is why the
            // command gates do not key on `reportCrash`. A `bn:menu-action`
            // dispatched then reaches no listener; the gates can't see that.
            isReady = true
            // A lens clicked during boot keeps its place: the `ready` it waits
            // for comes from the document a successful Retry mounts, and a
            // click after the crash queues the same way, so the two behave
            // alike. Said once, so the wait is on the record.
            if let pending = pendingLensIntent {
                Self.log.notice("queued lens \(pending.rawValue, privacy: .public) waits for the report to be retried")
            }

        default:
            break
        }
    }

    /// Reset bridge state when switching projects. The new WKWebView will
    /// post a fresh `ready` message once the React SPA mounts.
    /// Clear every mirror written by `codebook-focus` / `codebook-page`.
    ///
    /// Factored out rather than inlined because there are two callers and a
    /// third temptation: `reset()` (project switch) and `reloadWebView()` (a
    /// routine reload after a run completes, which does NOT call `reset()` —
    /// `documentState` stays `.spa` and `currentPath` stays on the codebook
    /// lens, so without this the whole Codes menu stays enabled over a
    /// document being torn down).
    ///
    /// A list of eight literals is exactly the thing that goes stale when a
    /// ninth mirror is added, so if this grows again it wants a test asserting
    /// "every codebook mirror is false after reset" rather than eight more
    /// lines here.
    private func clearCodebookMirrors() {
        codebookGroupFocused = false
        codebookTagFocused = false
        codebookGroupEditable = false
        codebookGroupAcceptsTags = false
        codebookPageOpen = false
        codebookInstallable = false
        codebookInstalled = false
        codebookCanCreateGroups = false
    }

    func reset() {
        Self.log.notice("bridge reset (selection change)")
        personPicker.close()
        isReady = false
        documentState = .loading
        // The crashed document goes with the selection it belonged to.
        reportCrash = nil
        // So does a pending export: its row is the old selection's.
        reportExportSettled()
        // The next document says what it withholds; until then nothing is.
        lensReadiness = .all
        // And "Picking up Signals…" was the old selection's.
        signalsPreparing.clear()
        refreshSignalsPreparing()
        pendingLensIntent = nil
        lensIntentReplayed = false
        currentPath = ""
        currentAnchor = nil
        currentAnchorLens = nil
        sessionsRouteMemory.clear()
        isEditing = false
        canGoBack = false
        canGoForward = false
        focusedQuoteId = nil
        selectedQuoteCount = 0
        totalQuoteCount = 0
        starredQuoteCount = 0
        starActionIsUnstar = false
        notebookActionRemoves = false
        focusedQuoteInNotebook = false
        notebookUnsaved = false
        notebookCanUndo = false
        notebookCanRedo = false
        notebookUndoLabel = nil
        notebookRedoLabel = nil
        notebookCanMoveUp = false
        notebookCanMoveDown = false
        notebookCanCopy = false
        lastTagName = nil
        hasPlayer = false
        playerPlaying = false
        canUndo = false
        canRedo = false
        undoLabel = nil
        redoLabel = nil
        reportUndoPushes = 0
        quotesSearchQuery = ""
        quotesViewMode = "all"
        searchSuggestions = .empty
        quotesSearchTokens = []
        searchBadgeStyles = .empty
        focusModeActive = false
        displayPrefs = .standard
        notebookTypePrefs = Self.savedNotebookTypePrefs()
        screensArrangementCustom = false
        // The saved values, which the next webview is seeded with.
        playerSubtitlesOn = UserDefaults.standard.bool(forKey: Self.playerSubtitlesKey)
        burnSubtitlesInClips = UserDefaults.standard.bool(forKey: Self.burnSubtitlesKey)
        // Closed is the honest default for a project whose SPA hasn't mounted:
        // the rows dim to "Show", and the incoming `panel-state` corrects them
        // as soon as the new report restores its panels from localStorage.
        leftPanelOpen = false
        rightPanelOpen = false
        inspectorOpen = false
        detailMinWidth = 0
        // No transcript is on screen until the incoming SPA says so.
        timelineAvailable = false
        timelineOn = false
        timelineLanes = 3
        timelineMost = 5
        quoteEditsAvailable = false
        quoteEditsOn = false
        // Same discipline, and it was missed when these shipped: all eight
        // codebook mirrors survived a project switch, so the Codes menu could
        // be enabled from the PREVIOUS project's cursor until the incoming
        // lens mounted and posted nulls. `codebookInstalled` was the worst of
        // them — it drives the Install ⇄ Uninstall verb, so the row could read
        // "Uninstall Codebook" over a project with nothing installed.
        //
        // Fails OPEN rather than closed, which is the direction that matters:
        // a dimmed row is recoverable by clicking, a lit row over stale state
        // is the "looks alive, is dead" shape this file already documents.
        clearCodebookMirrors()
        selectedProjectPath = ""
        selectedProjectRevealablePath = ""
        selectedFolderName = ""
        selectedProjectAvailable = true
        selectedProjectNeedsFolderAccess = false
        selectedProjectIsRunning = false
        selectedProjectCanStop = false
        selectedProjectStopTarget = .none
        selectedProjectIsAnalysed = false
        hasSelectedProject = false
        selectedProjectTakesFiles = false
        // `webView` is deliberately NOT cleared here. It is the outbound
        // channel, and its lifetime belongs to the VIEW (`makeNSView`
        // registers, `dismantleNSView` deregisters identity-guarded), not to
        // the selection. Clearing it here gave one field two owners with no
        // defined order between them, and the order genuinely varies: when
        // the incoming project's sidecar is already warm, SwiftUI builds the
        // detail WebView in the same update pass as the selection change, so
        // `makeNSView` registers the new view and this line then wiped it —
        // permanently, since nothing re-registers. Every native lens
        // affordance died on the guard in `switchToTab` while inbound
        // messages kept arriving (they reach the Coordinator directly), which
        // is precisely the "looks alive, is dead" shape (1 Sep 2026).
        //
        // Stale-dispatch, the risk the clear was standing in for, is now the
        // state machine's job: `reset()` puts `documentState` back to
        // `.loading`, and `LensActivation.decide` queues rather than
        // dispatches until the new document identifies itself.
    }

    // MARK: - Private

    /// Present the native feedback sheet. Bristlenose is a native Mac app, so
    /// feedback is native in EVERY state — the normal report lens (SPA mounted)
    /// AND the degraded status page after a cancelled/failed run. The React
    /// `FeedbackModal` is browser-only; it must never surface in-app. The sheet
    /// reads `/api/health` itself, so it doesn't depend on the SPA being mounted.
    ///
    /// This replaces the old probe-then-route (SPA-up → web modal), which was
    /// backwards: it made the browser-only modal the "normal path" and only fell
    /// through to native when the SPA was absent, so the report lens showed the
    /// web HTML modal. See `docs/design-feedback-native.md` (Phase 0).
    ///
    /// Two doors. `requestFeedback()` is the per-window one: this handler's own
    /// window opens the sheet. `openFeedback()` is the menu's fallback for when
    /// **no project window is frontmost** and there is no window to ask; it
    /// broadcasts, and the staged `FeedbackFallback` one-shot makes exactly one
    /// window take it. Returns whether a window did, so the menu can open one
    /// when none is open (R82).
    func requestFeedback(mode: FeedbackSheetMode = .feedback) {
        requestedFeedbackMode = mode
        feedbackRequests += 1
    }

    @discardableResult
    func openFeedback() -> Bool {
        FeedbackFallback.request()
        NotificationCenter.default.post(name: .showFeedbackSheet, object: nil)
        // Delivery is synchronous on the main thread, so a project window that
        // heard it has claimed it by now.
        return !FeedbackFallback.isPending
    }

    private func handleProjectAction(_ action: String, data: [String: Any]?) {
        switch action {
        case "open-settings":
            NSApp.sendAction(Selector(("showSettingsWindow:")), to: nil, from: nil)

        case "open-feedback":
            // Status page (SPA absent) or the report's crash pane asked for the
            // native feedback sheet — in this window, the one whose page asked,
            // not in every window. The crash pane asks for a problem report.
            let mode = FeedbackSheetMode.fromBridge(data)
            if data?["kind"] as? String == "problem", mode == .feedback {
                Self.log.notice("open-feedback: a problem report with no message; opening feedback")
            }
            requestFeedback(mode: mode)

        case "choose-discussion-guide":
            chooseGuideRequests += 1

        case "focus-search":
            // The report's `/` key. Same act as Edit ▸ Find (⌘F), with the same
            // gate: the toolbar capsule searches on Quotes only.
            if activeTab == .quotes { requestSearchFocus() }

        case "speakers-recoded":
            speakersRecodedRequests += 1

        case "reveal-in-finder":
            // Reveal a folder (highlighted in its parent) in Finder. Sandbox-safe:
            // Finder performs the reveal in its own process, so no read access or
            // security-scoped bookmark is required on our side. The URI comes from
            // the web layer (`source_folder_uri`, a `file:` URI) — validate the
            // scheme before handing it to NSWorkspace (defence-in-depth, mirrors
            // the `openExternal` scheme gate in WebView.swift).
            guard let uri = data?["uri"] as? String,
                  let url = URL(string: uri),
                  url.isFileURL else {
                // Said, not silent: the page has already dismissed its chip (R72).
                Self.log.error("reveal-in-finder refused: not a file URL")
                break
            }
            NSWorkspace.shared.activateFileViewerSelecting([url])

        default:
            break
        }
    }
}
