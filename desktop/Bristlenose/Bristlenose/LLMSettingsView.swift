import AppKit
import SwiftUI
import os

/// Settings tab for LLM provider management.
///
/// Uses the Apple Mail Accounts pattern: left sidebar list of providers
/// with status dots, right detail pane for the selected provider's settings.
///
/// Two orthogonal indicators per provider:
/// - **Radio** (user choice) — which provider is active for analysis
/// - **Status dot** (system state) — whether the provider is configured/healthy
///
/// A provider can be selected (radio) even if not set up (grey dot),
/// which prompts the user to enter a key.
struct LLMSettingsView: View {

    @EnvironmentObject var i18n: I18n
    /// Ollama's setup, the same instance the toolbar pill reads (Whisper's
    /// pattern: `TranscriptionSettingsView` and `WhisperDownloadModel.shared`).
    @ObservedObject private var ollamaDownload = OllamaDownloadModel.shared
    @State private var showingOllamaPicker = false

    private static let logger = Logger(
        subsystem: "app.bristlenose", category: "llm-settings")

    /// TTL for the verdict cache — within this window, opening Settings
    /// does NOT kick a fresh round-trip per provider. Keeps Settings snappy
    /// and avoids spamming four LLM APIs on every open.
    private static let cacheTTL: TimeInterval = 60

    private static let relativeFormatter: RelativeDateTimeFormatter = {
        let f = RelativeDateTimeFormatter()
        f.unitsStyle = .full
        return f
    }()

    // Unset until a provider is chosen or its first key validates. Every other
    // reader (`PipelineRunner`, `ProviderProblemModel`, `BristlenoseShared`)
    // treats a missing key as "no choice", so a default of "anthropic" here made
    // Settings show a tick the rest of the app did not hold (BR-05).
    @AppStorage("activeProvider") private var activeProvider: String = ActiveProviderChoice.unset
    @State private var selectedProvider: LLMProvider = .claude
    @State private var statuses: [LLMProvider: ProviderStatus] = [:]
    /// The validator's explanation per provider, unresolved. `FailureMessage`
    /// rather than `String` so the pane re-renders in the language the user is
    /// reading *now* — this is the pane the language is changed from, so a
    /// sentence frozen at check time would sit there in the outgoing language.
    @State private var statusErrors: [LLMProvider: FailureMessage] = [:]
    /// Providers whose out-of-credit verdict is the key's own spend limit, as the
    /// pill's record says for the key held now. Read with the cache; only shown
    /// while the status is still `.outOfCredit`.
    @State private var keySpendLimitProviders: Set<LLMProvider> = []
    @State private var validationTasks: [LLMProvider: Task<Void, Never>] = [:]
    @State private var lastVerifiedTick: Date = .now  // forces relative-time refresh
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    /// Shrink the window only when the saving is worth about two grouped-Form
    /// rows. Measured 3 Sep 2026 (`SettingsRefitTests`): the four non-Azure
    /// providers span 17pt — ChatGPT 484, Claude 499, Gemini 499, Ollama 501 —
    /// so browsing between them never moves the window, while Azure at 681
    /// always does. Growth is deadbanded only by layout noise — never by this;
    /// see `SettingsWindow.refitTarget`.
    static let shrinkThreshold: CGFloat = 60

    /// True only under `init(measuring:)`.
    private let measuring: Bool

    /// A Diagnostics ▸ Azure Settings (or, in Debug, Azure Scenarios) fixture,
    /// overlaid at read time. Never written by validation, so a check landing
    /// mid-visit cannot clobber it. Dropped on leaving Azure and when the
    /// package re-adds the pane.
    @State private var fixture: AzurePaneFixture?

    init() { measuring = false }

    /// Measurement seam — pins the pane to one provider so its natural height
    /// can be read.
    ///
    /// `selectedProvider` is otherwise reachable only through the sidebar
    /// `List`, and the on-appear pass reads the real Keychain and can fire a
    /// billed validation round-trip — neither belongs in a test. Production
    /// always uses `init()`.
    init(measuring provider: LLMProvider, fixture: AzureSettingsFixture? = nil,
         scenario: AzureScenarioVerdict? = nil) {
        _selectedProvider = State(initialValue: provider)
        _fixture = State(initialValue: scenario.map(AzurePaneFixture.shipped)
                         ?? fixture.map(AzurePaneFixture.proposed))
        measuring = true
    }

    var body: some View {
        // Mac Settings convention: fixed width per tab, height animates
        // between tabs to fit each tab's content. Not user-resizable
        // (matches Mail / System Settings). HStack rather than HSplitView
        // — there's no splitter to drag.
        //
        // The height follows the selected provider — see `heightSignature`.
        // Deliberately no minHeight: the 660pt floor this replaced was set to
        // keep Azure scrollbar-free and never did (Azure wants 681), while
        // charging the other four ~160pt of dead space each.
        HStack(spacing: 0) {
            providerList
                .frame(width: 260)
            Divider()
            providerDetail
        }
        .frame(width: 660)
        .onAppear {
            if measuring { return }
            // A Diagnostics fixture is per visit: the package keeps this pane (and
            // its @State) across tab switches and window closes, so a fixture from
            // an earlier visit is dropped here, and one asked for just now is
            // collected FIRST, before the Keychain sweep below can stall past its
            // three-second lifetime (an ad-hoc debug build waits on a prompt).
            fixture = nil
            var requestedFixture = AzureSettingsFixture.takePending().map(AzurePaneFixture.proposed)
            #if DEBUG
            if let scenario = AzureScenarioFixture.takePending() { requestedFixture = .shipped(scenario) }
            #endif
            // Quit has no exit of its own here, so it asks for the drafts (R38).
            // Never cleared: the pane outlives its tab and window, so a paste
            // whose save failed on close is still there for quit to try again,
            // and the latest pane to appear is the one asked.
            APIKeyQuitSave.shared.drafts = { keyDrafts }
            // What the running serve and the last validation already have, so
            // the first commit compares against it rather than posting blind.
            // Only the first appear counts: the Settings package re-adds the
            // pane on every tab switch, and re-settling then would swallow a
            // change no exit had committed yet.
            envGate.settle(envPrefs)
            azureCheckGate.settle(azureCheck)
            if let active = LLMProvider(rawValue: activeProvider) {
                selectedProvider = active
            }
            // Eager board: paint EVERY row from Keychain presence + cache
            // immediately (no spinner wall), then silently reconfirm each keyed
            // provider whose cache is stale. Replaces the old lazy-load, which
            // left non-selected rows grey-by-laziness and broke radio
            // activation (Defect L). The "3× Keychain prompt cascade" (sandbox
            // walk #7) that justified lazy-load was a *legacy file-based
            // keychain* artifact (Always-Allow grant bound to the binary hash);
            // we moved to the data-protection keychain (8b2ef51), which
            // validates by Team ID and doesn't prompt for own-access-group reads
            // on a team-signed build (Apple TN3137; cf. steipete/CodexBar #585).
            refreshAllStatuses()
            revalidateAllStale()
            // The package sizes the pane at tab activation, which can run
            // before this closure moves `selectedProvider` off its `.claude`
            // default — so opening Settings straight onto Azure would otherwise
            // measure Claude's shape. A no-op when it already agrees.
            if let requestedFixture { apply(requestedFixture) }
            refit()
        }
        // Lazy load: when the user clicks a different provider in the
        // sidebar, that's the moment we touch Keychain for it. This is the
        // entry point for the per-row "open the account" prompt — Mail
        // Accounts pattern.
        .onChange(of: selectedProvider) { previous, _ in
            if selectedProvider != .azure { fixture = nil }
            // Save the row being left before anything else. Here, not on the
            // key field: picking Ollama removes the field, and with it any
            // handler it carried (R38).
            swappingRevealedField = false
            commitAPIKeys([previous])
            commitAzure()
            applyPresenceAndCache(provider: selectedProvider)
            revalidateSelectedIfNeeded()
        }
        // Leaving the pane, or closing the window with ⌘W, saves a key that was
        // pasted and never committed with Return (R38). The window close is
        // matched by identity rather than trusted to `onDisappear`, whose
        // firing rule belongs to the Settings package (desktop/CLAUDE.md).
        .onDisappear { commitPending() }
        // Clicking back into the report leaves Settings open with the field
        // still focused, so no blur fires: resigning key is the exit there.
        .onReceive(NotificationCenter.default.publisher(for: NSWindow.willCloseNotification)) { note in
            guard !measuring, let closing = note.object as? NSWindow,
                  closing === SettingsWindow.shared.window else { return }
            commitPending()
        }
        .onReceive(NotificationCenter.default.publisher(for: NSWindow.didResignKeyNotification)) { note in
            guard !measuring, let resigning = note.object as? NSWindow,
                  resigning === SettingsWindow.shared.window else { return }
            commitPending()
        }
        // One hook rather than four, so it can say what it means: when the
        // content changes shape, the window follows. Covers the provider switch
        // AND a validation landing — an error paragraph with its `ollama pull`
        // copy-rows is a bigger shape change than most switches.
        .onChange(of: heightSignature) { _, _ in refit(exact: fixture != nil) }
        .onReceive(NotificationCenter.default.publisher(for: .azureSettingsFixture)) { note in
            if let requested = note.object as? AzureSettingsFixture { apply(.proposed(requested)) }
        }
        .onReceive(NotificationCenter.default.publisher(for: .azureScenarioFixture)) { note in
            if let verdict = note.object as? AzureScenarioVerdict { apply(.shipped(verdict)) }
        }
        // Refresh "Last verified" relative-time labels every 30s so they
        // don't go stale (e.g. "1 minute ago" forever).
        .task {
            if measuring { return }
            while !Task.isCancelled {
                try? await Task.sleep(for: .seconds(30))
                lastVerifiedTick = .now
            }
        }
    }

    // MARK: - Height

    /// Everything the pane's height depends on, as one watched value.
    private var heightSignature: String {
        [selectedProvider.rawValue,
         String(describing: statusFor(selectedProvider)),
         failure(for: selectedProvider)?.resolved(i18n) ?? "",
         fixture?.id ?? "",
         keyDrafts.failed.contains(selectedProvider) ? "keyNotSaved" : "",
         useCustomModel ? "custom" : "listed",
         Self.ollamaSetupSignature(selected: selectedProvider, phase: ollamaDownload.phase,
                                   hasByteTotal: ollamaDownload.totalBytes > 0)]
            .joined(separator: "|")
    }

    /// Ollama's setup stage, when Ollama is the provider on screen: the Model card
    /// grows by a stage and shrinks back when it ends, so the window refits once
    /// per stage. Never the bytes: a refit per progress tick would animate the
    /// window all through a download. The one change inside a stage that moves
    /// the card is the byte total arriving (a spinner becomes a line and a bar),
    /// so that is in too, once.
    nonisolated static func ollamaSetupSignature(selected: LLMProvider,
                                                 phase: OllamaDownloadModel.Phase,
                                                 hasByteTotal: Bool) -> String {
        guard selected == .ollama else { return "" }
        let stage = OllamaDownloadModel.stage(phase)
        return "ollama:" + stage + (phase == .downloading && hasByteTotal ? "+total" : "")
    }

    /// Ask the window to take the height this provider now needs.
    ///
    /// After the change, not during it: SwiftUI has not laid the new content out
    /// when `onChange` fires, so measuring here would measure the old height.
    /// One turn of the main queue — same shape as MCP Agents' `refit()`.
    ///
    /// `exact` fits both ways with no shrink deadband. A Diagnostics fixture wants
    /// it: its whole job is to show a height, and with the 60pt deadband the
    /// window would keep the taller fixture's height after a shorter one is picked.
    private func refit(exact: Bool = false) {
        DispatchQueue.main.async {
            SettingsWindow.shared.refitToContent(shrinkThreshold: exact ? 0 : Self.shrinkThreshold)
        }
    }

    // MARK: - Left sidebar

    /// Two groups, by where the model runs (owner, 27 Nov 2026): the cloud
    /// providers, then Ollama on this Mac.
    static let cloudProviders: [LLMProvider] = LLMProvider.allCases.filter(\.needsAPIKey)
    static let onDeviceProviders: [LLMProvider] = LLMProvider.allCases.filter { !$0.needsAPIKey }

    private var providerList: some View {
        VStack(spacing: 0) {
            List(selection: $selectedProvider) {
                Section(i18n.t("desktop.llmSettings.groupCloud")) {
                    ForEach(Self.cloudProviders) { providerRow($0) }
                }
                Section(i18n.t("desktop.llmSettings.groupOnDevice")) {
                    ForEach(Self.onDeviceProviders) { providerRow($0) }
                }
            }

        }
    }

    private func providerRow(_ provider: LLMProvider) -> some View {
                HStack(spacing: 10) {
                    // Radio indicator for active provider (user choice).
                    // Uses a Button for a reliable click target — onTapGesture
                    // on a small image inside a List row gets eaten by List selection.
                    Button {
                        activate(provider)
                    } label: {
                        Image(systemName: provider.rawValue == activeProvider
                              ? "checkmark.circle.fill" : "circle")
                            .foregroundStyle(provider.rawValue == activeProvider
                                             ? Color.accentColor : .secondary)
                            .font(.system(size: 14))
                    }
                    .buttonStyle(.plain)
                    .disabled(!statusFor(provider).canActivate
                              && provider.rawValue != activeProvider)

                    // Mail-density icon. Full saturation when the provider
                    // is set up (.online / .invalid / .unavailable / .checking
                    // — any state with a credential); dimmed for `.notSetUp`
                    // so the row reads as needs-attention rather than
                    // ready-to-use.
                    Image(provider.iconAssetName)
                        .resizable()
                        .aspectRatio(contentMode: .fit)
                        .frame(width: 28, height: 28)
                        .opacity(statusFor(provider) == .notSetUp ? 0.45 : 1.0)

                    VStack(alignment: .leading, spacing: 3) {
                        Text(provider.displayName)
                            .foregroundStyle(
                                statusFor(provider) == .notSetUp
                                    ? .secondary : .primary)
                        switch keyDrafts.caption(provider, status: statusFor(provider)) {
                        case .status(let status):
                            HStack(spacing: 6) {
                                statusIndicator(for: provider, dotSize: 10)
                                Text(provider.statusLabel(
                                    for: status, keySpendLimit: keySpendLimitProviders.contains(provider),
                                    i18n: i18n))
                                    .font(.caption)
                                    .foregroundStyle(.secondary)
                            }
                            .modifier(OptionalHelp(text: failure(for: provider)?.resolved(i18n)))
                        case .keyNotSaved:
                            // The field's own error, shown where the row is still
                            // on screen after the row it was typed in is left. The
                            // icon takes the dot's slot, so the row doesn't move.
                            HStack(spacing: 6) {
                                Image(systemName: "exclamationmark.circle.fill")
                                    .foregroundStyle(.red)
                                    .frame(width: 14, height: 14)
                                Text(i18n.t("desktop.llmSettings.status.keyNotSaved"))
                                    .foregroundStyle(.secondary)
                            }
                            .font(.caption)
                        }
                    }
                    .padding(.vertical, 2)
                    .animation(
                        reduceMotion ? nil : .easeInOut(duration: 0.2),
                        value: statusFor(provider))
                }
                .tag(provider)
    }

    // MARK: - Right detail pane

    private var providerDetail: some View {
        Form {
            Section(i18n.t("desktop.llmSettings.statusSection")) {
                Toggle(selectedProvider.activationToggleLabel(i18n), isOn: activeBinding)
                    .disabled(!statusFor(selectedProvider).canActivate
                              && activeProvider != selectedProvider.rawValue)

                providerLinks

                VStack(alignment: .leading, spacing: 4) {
                    HStack(spacing: 6) {
                        statusIndicator(for: selectedProvider, dotSize: 12)
                        Text(selectedProvider.statusLabel(
                            for: statusFor(selectedProvider),
                            keySpendLimit: keySpendLimitProviders.contains(selectedProvider),
                            i18n: i18n))
                            .foregroundStyle(.secondary)
                    }
                    .animation(
                        reduceMotion ? nil : .easeInOut(duration: 0.2),
                        value: statusFor(selectedProvider))
                    if let error = failure(for: selectedProvider)?.resolved(i18n),
                       statusFor(selectedProvider) != .online {
                        // Per Mac convention (Mail, Internet Accounts) the dot
                        // carries the colour signal; the error text is .secondary
                        // so we don't have two channels for one signal. Rendered
                        // as markdown so a backtick `command` shows inline
                        // monospace (not literal backticks); selectable so the
                        // whole explanation is copyable.
                        Text(LocalizedStringKey(error))
                            .font(.caption)
                            .foregroundStyle(.secondary)
                            .textSelection(.enabled)
                            .fixedSize(horizontal: false, vertical: true)
                        // Any shell command in the message (today only Ollama's
                        // `ollama pull …` / `ollama serve`) gets a monospace,
                        // one-click-copyable row — reusing the popover's silent
                        // copy idiom.
                        ForEach(LLMValidator.shellCommands(in: error), id: \.self) { command in
                            HStack(spacing: 6) {
                                Text(command)
                                    .font(.system(.caption, design: .monospaced))
                                    .textSelection(.enabled)
                                    .padding(.vertical, 2)
                                    .padding(.horizontal, 6)
                                    .background(
                                        Color(nsColor: .quaternarySystemFill),
                                        in: RoundedRectangle(cornerRadius: 5))
                                CopyButton(
                                    text: command,
                                    label: i18n.t("desktop.llmSettings.copyCommand"))
                                Spacer(minLength: 0)
                            }
                        }
                    }
                    // The proposed design shows this line only when Online.
                    if fixture == nil, let lastVerified = lastVerifiedText(for: selectedProvider) {
                        Text(lastVerified)
                            .font(.caption)
                            .foregroundStyle(.tertiary)
                            .id(lastVerifiedTick)  // refresh with the 30s ticker
                    }
                }
            }

            if selectedProvider.needsAPIKey {
                apiKeySection
            } else {
                ollamaSection
            }

            modelSection

            Section {
                concurrencySlider
            }

            if selectedProvider == .azure {
                azureSection
            }
            // Ollama helper text moved into ollamaSection above the field;
            // no trailing helper card.
        }
        .formStyle(.grouped)
    }

    // MARK: - Active toggle binding

    /// Toggle that activates the selected provider (radio semantics —
    /// checking one unchecks all others, like Mail's "Enable this account").
    private var activeBinding: Binding<Bool> {
        Binding(
            get: { activeProvider == selectedProvider.rawValue },
            set: { newValue in
                if newValue { activate(selectedProvider) }
                // Unchecking the active provider is a no-op — one must always be active.
            }
        )
    }

    // MARK: - API Key section

    @State private var keyDrafts = APIKeyDrafts()
    @State private var apiKeyRevealed: [LLMProvider: Bool] = [:]
    /// Set by the eye button while the key field is focused; consumed by the
    /// blur the field swap causes. Cleared on a row change, so a swap that
    /// produced no blur cannot swallow a later real one.
    @State private var swappingRevealedField = false
    @FocusState private var apiKeyFocused: Bool

    private var apiKeySection: some View {
        Section(i18n.t("desktop.llmSettings.apiKeySection")) {
            HStack {
                // `.labelsHidden()` stops SwiftUI's `.formStyle(.grouped)`
                // from injecting an inline "API Key" label that reflows the
                // row when the revealed plaintext is wide. Section header
                // already names the field; redundant inline label was the
                // source of the height jump on eye-toggle.
                let revealed = apiKeyRevealed[selectedProvider, default: false]
                if revealed {
                    TextField(i18n.t("desktop.llmSettings.apiKeyPlaceholder"),
                              text: apiKeyBinding(for: selectedProvider))
                        .textFieldStyle(.roundedBorder)
                        .focused($apiKeyFocused)
                        .labelsHidden()
                        .lineLimit(1)
                        .id(selectedProvider)
                } else {
                    SecureField(i18n.t("desktop.llmSettings.apiKeyPlaceholder"),
                                text: apiKeyBinding(for: selectedProvider))
                        .textFieldStyle(.roundedBorder)
                        .focused($apiKeyFocused)
                        .labelsHidden()
                        .id(selectedProvider)
                }

                Button {
                    // Revealing swaps SecureField for TextField, which removes
                    // the focused field; that blur is not the person leaving,
                    // so it must not commit a half-typed key. The flag is
                    // consumed by that one blur, which puts focus back.
                    if apiKeyFocused { swappingRevealedField = true }
                    apiKeyRevealed[selectedProvider, default: false].toggle()
                } label: {
                    Image(systemName: apiKeyRevealed[selectedProvider, default: false]
                          ? "eye.slash" : "eye")
                }
                .buttonStyle(.borderless)
                .help(apiKeyRevealed[selectedProvider, default: false]
                      ? i18n.t("desktop.llmSettings.hideApiKey")
                      : i18n.t("desktop.llmSettings.showApiKey"))

                if !apiKeyBinding(for: selectedProvider).wrappedValue.isEmpty {
                    // macOS inline-clear convention: xmark.circle.fill
                    // glyph, borderless. Matches Spotlight, Safari URL bar,
                    // every NSSearchField in System Settings.
                    Button {
                        clearAPIKey()
                    } label: {
                        Image(systemName: "xmark.circle.fill")
                            .foregroundStyle(.secondary)
                    }
                    .buttonStyle(.borderless)
                    .help(i18n.t("desktop.llmSettings.clearApiKey"))
                }
            }
            .onAppear { loadAPIKey() }
            .onChange(of: selectedProvider) { _, _ in loadAPIKey() }
            .onSubmit { commitAPIKeys([selectedProvider]) }
            .onChange(of: apiKeyFocused) { _, focused in
                guard !focused else { return }
                if swappingRevealedField {
                    swappingRevealedField = false
                    apiKeyFocused = true
                    return
                }
                commitAPIKeys([selectedProvider])
            }

            if keyDrafts.failed.contains(selectedProvider) {
                Label {
                    Text(i18n.t("desktop.llmSettings.keyNotSaved"))
                        .fixedSize(horizontal: false, vertical: true)
                } icon: {
                    Image(systemName: "exclamationmark.circle.fill")
                        .foregroundStyle(.red)
                }
                .font(.caption)
                .foregroundStyle(.secondary)
            }
        }
    }

    /// Bound to the row it was built for, and one field per row (`.id`): a
    /// write that lands after a row change goes to the row it was typed in, not
    /// to whichever row is selected by then.
    private func apiKeyBinding(for provider: LLMProvider) -> Binding<String> {
        if provider == .azure, let shown = fixture?.shownConfig {
            return .constant(shown.hasKey ? String(repeating: "x", count: 32) : "")
        }
        return Binding(
            get: { keyDrafts.text(provider) },
            set: { keyDrafts.edit(provider, $0) }
        )
    }

    /// The one read in this pane that may raise the keychain dialog. It is the
    /// row the person is looking at, so a key `bristlenose configure` wrote is
    /// adopted here — one dialog, for this provider — and never by the eager
    /// board, which paints every row quietly from the app's own copies (the
    /// per-row "open the account" moment: Mail Accounts pattern). A measuring
    /// render asks nothing. A field holding an unsaved edit keeps it.
    private func loadAPIKey() {
        guard let keychainKey = selectedProvider.keychainProvider else { return }
        let existing = KeychainHelper.get(provider: keychainKey,
                                          interaction: measuring ? .quiet : .allowed)
        keyDrafts.load(selectedProvider, stored: existing)
        // An adoption just changed what the app holds; repaint this row from it.
        applyPresenceAndCache(provider: selectedProvider)
    }

    /// Save whichever of `providers` hold an edit. Safe to call from every exit
    /// the field has, in any order: `APIKeyDrafts.commit` acts only on an edit.
    /// The serve restarts (reloading the report) only when the key a run reads
    /// actually changed — never for a failed save, never for a Tab.
    private func commitAPIKeys(_ providers: [LLMProvider]) {
        // A measurement must not write. The focus handler fires during a
        // headless render, and on 4 Sep 2026 that wrote a key back into the
        // developer's keychain from inside the test suite.
        guard commitsAllowed else { return }
        var runKeyChanged = false
        for provider in providers {
            let outcome = keyDrafts.commit(provider, store: KeychainHelper.liveStore)
            switch outcome {
            case .unchanged:
                continue
            case .deleted:
                LLMValidator.clearCache(provider: provider)
                validationTasks[provider]?.cancel()
                validationTasks[provider] = nil
                applyPresenceAndCache(provider: provider)
            case .saved(let readBack):
                // Validate what reached the Keychain, never the typed value.
                applyPresenceAndCache(provider: provider)
                kickOffValidation(provider: provider, key: readBack, announce: true)
            case .failed:
                // The status keeps describing the key the Keychain still holds;
                // the error under the field says the pasted one isn't it.
                Self.logger.error(
                    "API key for \(provider.rawValue, privacy: .public) did not reach the Keychain")
                applyPresenceAndCache(provider: provider)
                // The error appears under the field without moving focus, so
                // say it: VoiceOver otherwise hears nothing.
                NSAccessibility.post(
                    element: NSApp as Any, notification: .announcementRequested,
                    userInfo: [.announcement: i18n.t("desktop.llmSettings.keyNotSaved"),
                               .priority: NSAccessibilityPriorityLevel.high.rawValue])
            }
            runKeyChanged = runKeyChanged || outcome.changesWhatRunsUse
        }
        if runKeyChanged {
            NotificationCenter.default.post(name: .bristlenosePrefsChanged, object: nil)
        }
    }

    private func clearAPIKey() {
        guard selectedProvider.keychainProvider != nil else { return }
        LLMValidator.clearCache(provider: selectedProvider)
        validationTasks[selectedProvider]?.cancel()
        validationTasks[selectedProvider] = nil
        // Delete, then read back: a key the Keychain kept is shown again, and
        // the row repaints from what a run would get (R37 review).
        keyDrafts.clear(selectedProvider, store: KeychainHelper.liveStore)
        applyPresenceAndCache(provider: selectedProvider)
        NotificationCenter.default.post(name: .bristlenosePrefsChanged, object: nil)
    }

    // MARK: - Ollama section

    /// Ollama server URL is hardwired in the desktop GUI. This is the
    /// trust boundary: a user social-engineered into pasting an attacker
    /// URL here would silently exfiltrate transcripts over plain HTTP,
    /// contradicting the "transcripts stay on your Mac" claim. CLI users
    /// keep the override path via the `BRISTLENOSE_LOCAL_URL` env var; in
    /// the desktop app, only localhost is reachable.
    private static let hardwiredOllamaURL = "http://localhost:11434/v1"
    private var ollamaURL: String { Self.hardwiredOllamaURL }

    private var ollamaSection: some View {
        Section(i18n.t("desktop.llmSettings.serverSection")) {
            if let helper = selectedProvider.helperText(i18n) {
                Text(helper)
                    .font(.caption)
                    .foregroundStyle(.secondary)
            }
            HStack {
                Text(i18n.t("desktop.llmSettings.serverURL"))
                Spacer()
                Text("localhost:11434")
                    .monospaced()
                    .foregroundStyle(.secondary)
                    .textSelection(.enabled)
            }
        }
    }

    // MARK: - Model section

    @AppStorage("llmModel") private var globalModel: String = LLMProvider.claude.defaultModel
    @State private var useCustomModel: Bool = false
    @State private var customModelText: String = ""
    @FocusState private var customModelFocused: Bool

    private var modelSection: some View {
        let models = selectedProvider.availableModels
        let currentModel = modelForProvider(selectedProvider)
        let isKnown = models.contains(currentModel)

        return Section(i18n.t("desktop.llmSettings.modelSection")) {
            if selectedProvider == .ollama {
                ollamaModelRow(currentModel)
            } else {
                Picker(i18n.t("desktop.llmSettings.modelSection"), selection: modelBinding) {
                    ForEach(models, id: \.self) { model in
                        Text(model).tag(model)
                    }
                    Divider()
                    Text(i18n.t("desktop.llmSettings.customModelOption")).tag("__custom__")
                }
            }

            if !isKnown || useCustomModel {
                TextField(i18n.t("desktop.llmSettings.customModelPlaceholder"), text: $customModelText)
                    .textFieldStyle(.roundedBorder)
                    .focused($customModelFocused)
                    .onSubmit {
                        setModel(customModelText)
                    }
                    .onChange(of: customModelFocused) { _, focused in
                        if !focused, !customModelText.isEmpty {
                            setModel(customModelText)
                        }
                    }
            }

            // The setup's stage, under the Model row, in the same card: the
            // pill's own stage views (owner, 27 Nov 2026). Nothing when idle or
            // choosing; the card shrinks back when the stage ends.
            if selectedProvider == .ollama, OllamaSetupStageView.shows(ollamaDownload.phase) {
                OllamaSetupStageView(model: ollamaDownload)
                    .environmentObject(i18n)
                    .padding(.vertical, 4)
            }
        }
        .onAppear { syncModelState() }
        .onChange(of: selectedProvider) { _, _ in syncModelState() }
    }

    /// Ollama's Model row: its button opens the approved picker in a popover, in
    /// place of the plain menu; "Custom…" is inside the picker. Not while a setup
    /// is under way with its own Cancel (waiting, downloading, finishing): opening
    /// the picker restarts the setup, as Whisper's Model pop-up is dimmed while it
    /// downloads.
    private func ollamaModelRow(_ currentModel: String) -> some View {
        LabeledContent(i18n.t("desktop.llmSettings.modelSection")) {
            Button {
                // The picker starts on the current model when it is one of the
                // catalogue's, else on the one recommended for this Mac.
                let curated = OllamaCatalog.model(for: currentModel) != nil
                ollamaDownload.start(tag: curated ? currentModel : OllamaCatalog.recommendedTag())
                showingOllamaPicker = true
            } label: {
                HStack(spacing: 4) {
                    Text(currentModel)
                    Image(systemName: "chevron.up.chevron.down")
                        .imageScale(.small)
                        .foregroundStyle(.secondary)
                }
            }
            .disabled(Self.ollamaPickerLocked(ollamaDownload.phase))
            .popover(isPresented: $showingOllamaPicker, arrowEdge: .bottom) {
                OllamaModelPicker(
                    model: ollamaDownload,
                    onCustom: {
                        showingOllamaPicker = false
                        useCustomModel = true
                    },
                    onCommit: {
                        // The choice replaces any custom tag the field held.
                        useCustomModel = false
                        customModelText = ""
                        showingOllamaPicker = false
                    })
                .environmentObject(i18n)
            }
        }
        // Closed: without "Use …" the stage that was showing comes back; after it,
        // the route "Use …" started carries on (`OllamaDownloadModel.pickerDismissed`).
        .onChange(of: showingOllamaPicker) { _, open in
            if !open { ollamaDownload.pickerDismissed() }
        }
    }

    /// Whether the Model row's button is dimmed: a setup is running and has its
    /// own Cancel.
    nonisolated static func ollamaPickerLocked(_ phase: OllamaDownloadModel.Phase) -> Bool {
        switch phase {
        case .waitingForOllama, .downloading, .finishing: return true
        case .idle, .choosingModel, .needsOllama, .failed: return false
        }
    }

    private func modelForProvider(_ provider: LLMProvider) -> String {
        UserDefaults.standard.string(forKey: "llmModel_\(provider.rawValue)")
            ?? provider.defaultModel
    }

    private func setModel(_ model: String) {
        UserDefaults.standard.set(model, forKey: "llmModel_\(selectedProvider.rawValue)")
        if selectedProvider.rawValue == activeProvider {
            globalModel = model
        }
        NotificationCenter.default.post(name: .bristlenosePrefsChanged, object: nil)
    }

    /// Write the active provider's per-provider model to the global `llmModel` key
    /// so ServeManager picks it up.
    private func syncGlobalModel() {
        if let active = LLMProvider(rawValue: activeProvider) {
            globalModel = modelForProvider(active)
        }
    }

    private func syncModelState() {
        let current = modelForProvider(selectedProvider)
        let isKnown = selectedProvider.availableModels.contains(current)
        useCustomModel = !isKnown
        customModelText = isKnown ? "" : current
    }

    private var modelBinding: Binding<String> {
        Binding(
            get: {
                let current = modelForProvider(selectedProvider)
                if selectedProvider.availableModels.contains(current) {
                    return current
                }
                return "__custom__"
            },
            set: { newValue in
                if newValue == "__custom__" {
                    useCustomModel = true
                } else {
                    useCustomModel = false
                    customModelText = ""
                    setModel(newValue)
                }
            }
        )
    }

    // MARK: - Concurrency

    @AppStorage("llmConcurrency") private var concurrency: Double = 3

    private var concurrencySlider: some View {
        VStack(alignment: .leading, spacing: 4) {
            HStack {
                Text(i18n.t("desktop.llmSettings.concurrencyLabel"))
                Spacer()
                Text("\(Int(concurrency))")
                    .foregroundStyle(.secondary)
                    .monospacedDigit()
            }
            // Commits on release, not per step: each commit that changes the
            // value restarts the serve (R34). A keyboard change has no release
            // event, so it commits when the pane is left or the window closes.
            Slider(value: $concurrency, in: 1...10, step: 1) { editing in
                if !editing { commitEnvPrefs() }
            }
            Text(i18n.t("desktop.llmSettings.concurrencyHint"))
                .font(.caption)
                .foregroundStyle(.secondary)
        }
    }

    // MARK: - Azure section

    @AppStorage("azureEndpoint") private var azureEndpoint: String = ""
    @AppStorage("azureDeployment") private var azureDeployment: String = ""
    @AppStorage("azureAPIVersion") private var azureAPIVersion: String = "2024-10-21"
    @FocusState private var azureEndpointFocused: Bool
    @FocusState private var azureDeploymentFocused: Bool
    @FocusState private var azureAPIVersionFocused: Bool

    /// The saved value, or a shipped scenario's while one is shown (read-only,
    /// so a screenshot never carries the real configuration).
    private func azureField(
        _ saved: Binding<String>, _ path: KeyPath<AzureScenarioVerdict, String>
    ) -> Binding<String> {
        guard let shown = fixture?.shownConfig else { return saved }
        return .constant(shown[keyPath: path])
    }

    private var azureSection: some View {
        Section(i18n.t("desktop.llmSettings.azureSection")) {
            TextField(i18n.t("desktop.llmSettings.azureEndpoint"), text: azureField($azureEndpoint, \.endpoint))
                .textFieldStyle(.roundedBorder)
                .focused($azureEndpointFocused)
                .onSubmit { commitAzure() }
            TextField(i18n.t("desktop.llmSettings.azureDeployment"), text: azureField($azureDeployment, \.deployment))
                .textFieldStyle(.roundedBorder)
                .focused($azureDeploymentFocused)
                .onSubmit { commitAzure() }
            TextField(i18n.t("desktop.llmSettings.azureAPIVersion"), text: azureField($azureAPIVersion, \.apiVersion))
                .textFieldStyle(.roundedBorder)
                .focused($azureAPIVersionFocused)
                .onSubmit { commitAzure() }
        }
        // Each field commits on Return or focus loss, never per keystroke: a
        // commit that changes a value restarts the serve, and one that changes
        // the endpoint or API version runs a billed validation (R34).
        .onChange(of: azureEndpointFocused) { _, focused in
            if !focused { commitAzure() }
        }
        .onChange(of: azureDeploymentFocused) { _, focused in
            if !focused { commitAzure() }
        }
        .onChange(of: azureAPIVersionFocused) { _, focused in
            if !focused { commitAzure() }
        }
    }

    // MARK: - Committing env-var prefs

    /// The settings on this pane that reach the sidecar as env vars
    /// (`BristlenoseShared.overlayPreferences`), compared as one value.
    private struct EnvPrefs: Equatable {
        var concurrency: Int
        var azureEndpoint: String
        var azureDeployment: String
        var azureAPIVersion: String
    }

    /// What an Azure validation depends on besides the key.
    private struct AzureCheck: Equatable {
        var endpoint: String
        var deployment: String
        var apiVersion: String
    }

    @State private var envGate = CommitGate<EnvPrefs>()
    @State private var azureCheckGate = CommitGate<AzureCheck>()

    private var envPrefs: EnvPrefs {
        EnvPrefs(concurrency: Int(concurrency), azureEndpoint: azureEndpoint,
                 azureDeployment: azureDeployment, azureAPIVersion: azureAPIVersion)
    }

    private var azureCheck: AzureCheck {
        AzureCheck(endpoint: azureEndpoint, deployment: azureDeployment, apiVersion: azureAPIVersion)
    }

    /// Restart the serve only if an env-var pref actually changed.
    private func commitEnvPrefs() {
        guard commitsAllowed else { return }
        if envGate.commit(envPrefs) {
            NotificationCenter.default.post(name: .bristlenosePrefsChanged, object: nil)
        }
    }

    private func commitAzure() {
        guard commitsAllowed else { return }
        commitEnvPrefs()
        if azureCheckGate.commit(azureCheck) { revalidateAzure() }
    }

    /// A measurement never commits, and nor does the pane once the app is
    /// quitting: the quit saves the keys itself, and a Keychain dialog during it
    /// takes key from this window, whose resign-key commit would write again and
    /// restart the serve mid-quit. The env-var prefs are `@AppStorage`, already
    /// stored; the next launch reads them.
    private var commitsAllowed: Bool {
        !measuring && !APIKeyQuitSave.shared.isTerminating
    }

    /// Every exit from the pane: keys, then the env-var prefs.
    private func commitPending() {
        commitAPIKeys(LLMProvider.allCases)
        commitAzure()
    }

    /// Re-run validation for Azure (endpoint or API version changed).
    /// No-op if no key in Keychain.
    private func revalidateAzure() {
        guard let azureKey = LLMProvider.azure.keychainProvider,
              let stored = KeychainHelper.get(provider: azureKey),
              !stored.isEmpty
        else {
            statuses[.azure] = .notSetUp
            statusErrors[.azure] = nil
            return
        }
        statuses[.azure] = .checking
        statusErrors[.azure] = nil
        kickOffValidation(provider: .azure, key: stored, announce: true)
    }

    // MARK: - Status helpers

    private func statusFor(_ provider: LLMProvider) -> ProviderStatus {
        if provider == .azure, let fixture { return fixture.status }
        #if DEBUG
        // A screenshot scene may fix the board's statuses (never written anywhere).
        if let shown = ScreenshotScene.active?.llmStatuses?[provider.rawValue] {
            return shown == "online" ? .online : .notSetUp
        }
        #endif
        return statuses[provider, default: .notSetUp]
    }

    /// The failure sentence to show for a provider: a fixture's, or the real one.
    /// Every read of `statusErrors` that reaches the screen goes through here.
    private func failure(for provider: LLMProvider) -> FailureMessage? {
        if provider == .azure, let fixture { return fixture.failure }
        return statusErrors[provider]
    }

    private func apply(_ requested: AzurePaneFixture) {
        selectedProvider = .azure
        fixture = requested
    }

    /// Three small inline links under the "Use this provider" toggle:
    /// homepage (bare lowercase domain), Pricing, and Keys (or Portal for
    /// Azure). Opens in the system browser via SwiftUI `Link`. Generous
    /// 20pt spacing for visual separation. Pricing and Keys are hidden
    /// when the provider doesn't have them (Ollama).
    @ViewBuilder
    private var providerLinks: some View {
        let links = selectedProvider.links
        HStack(spacing: 20) {
            Link(links.homepageLabel, destination: links.homepage)
            if let pricing = links.pricing {
                Link(i18n.t("desktop.llmSettings.pricingLink"), destination: pricing)
            }
            if let console = links.console {
                Link(i18n.t(links.consoleLabel), destination: console)
            }
        }
        .font(.caption)
    }

    /// "Last verified 2 minutes ago" line for the detail pane, or nil
    /// if there's no cached verdict for this provider+key combo. Ollama
    /// is excluded — it has no cache; its own `.online` is "we just
    /// checked." The line refreshes via `lastVerifiedTick` (30s ticker).
    private func lastVerifiedText(for provider: LLMProvider) -> String? {
        if provider == .ollama { return nil }
        guard let kc = provider.keychainProvider,
              let stored = KeychainHelper.get(provider: kc),
              !stored.isEmpty,
              let entry = LLMValidator.cachedEntry(provider: provider, key: stored)
        else { return nil }
        let relative = Self.relativeFormatter.localizedString(
            for: entry.lastCheckedAt, relativeTo: Date())
        return String(format: i18n.t("desktop.llmSettings.lastVerified"), relative)
    }

    /// Status indicator that swaps a `ProgressView` in for the dot when
    /// `.checking` (Mail's "Status: Connecting…" pattern). For `.notSetUp`
    /// the dot stays solid but pale — enough to register as "a thing"
    /// without competing visually with the colored states. Hollow outline
    /// would collide with the inactive-radio glyph next to it.
    /// `dotSize` is the diameter for the resting Circle; the slot reserves
    /// a fixed width so the row doesn't jiggle on transition.
    @ViewBuilder
    private func statusIndicator(for provider: LLMProvider, dotSize: CGFloat) -> some View {
        let slot = max(dotSize, 14)  // big enough for `.controlSize(.small)` ProgressView
        let status = statusFor(provider)
        ZStack {
            if status == .checking {
                ProgressView()
                    .controlSize(.small)
            } else if status == .notSetUp {
                Circle()
                    .fill(Color.secondary.opacity(0.3))
                    .frame(width: dotSize, height: dotSize)
            } else {
                Circle()
                    .fill(status.dotColor)
                    .frame(width: dotSize, height: dotSize)
            }
        }
        .frame(width: slot, height: slot)
    }

    /// Refresh the UI status for the visible providers (selected + active)
    /// from Keychain + verdict cache. Pure presence-and-cache read — never
    /// makes a network call.
    ///
    /// Lazy-load contract (sandbox walk #7): we only touch Keychain for
    /// the provider the user is currently viewing (`selectedProvider`) and
    /// the one analysis will use (`activeProvider`). Other providers' rows
    /// in the sidebar keep whatever default they have — typically
    /// `.notSetUp` until the user clicks into them, at which point the
    /// `onChange(of: selectedProvider)` path runs presence-and-cache
    /// against the newly-selected row's key.
    private func refreshStatuses() {
        applyPresenceAndCache(provider: selectedProvider)
        if let active = LLMProvider(rawValue: activeProvider),
           active != selectedProvider {
            applyPresenceAndCache(provider: active)
        }
    }

    /// Set `provider` active (sidebar radio / detail-pane toggle), if it
    /// `canActivate`. Single home for the activation contract, shared by both
    /// controls. Gated on `canActivate` (key present + not known-bad), NOT a
    /// live `.online`: an out-of-credit or momentarily-unreachable provider is
    /// still a legitimate choice (Defect L / "never gate Run on a stale
    /// light"). A `.notSetUp` / `.invalid` / `.checking` provider can't be
    /// activated — its control is `.disabled`, so the click is visibly
    /// unavailable rather than silently swallowed (the old guard's failure
    /// mode). `syncGlobalModel` keeps provider+model coherent at activation.
    private func activate(_ provider: LLMProvider) {
        guard statusFor(provider).canActivate else { return }
        activeProvider = provider.rawValue
        ollamaDownload.activeProviderChanged(to: provider.rawValue)
        syncGlobalModel()
        refreshStatuses()
        NotificationCenter.default.post(name: .bristlenosePrefsChanged, object: nil)
    }

    /// Eager board: paint EVERY provider row from Keychain presence + verdict
    /// cache. Pure presence-and-cache read — no network. Replaces the lazy
    /// selected+active-only read on Settings open so no row is grey-by-laziness.
    /// Reading all keys is safe: the data-protection keychain grants
    /// own-access-group reads by Team ID without a prompt on a team-signed
    /// build (see `onAppear`).
    private func refreshAllStatuses() {
        for provider in LLMProvider.allCases {
            applyPresenceAndCache(provider: provider)
        }
    }

    /// Eager board: silently reconfirm every keyed provider whose cached
    /// verdict is stale (older than `cacheTTL`). "Silent" = keep showing the
    /// already-painted cached value instead of flashing `.checking`, so the
    /// lights settle into present-tense truth with no spinner wall (the
    /// "magically reconfirmed" behaviour). A provider with a key but NO cache
    /// gets a visible `.checking` — there's genuinely nothing to show yet.
    /// Ollama keeps selected/active scoping: probing localhost for an unused
    /// provider just generates `Socket SO_ERROR ::1.11434` console noise.
    private func revalidateAllStale() {
        for provider in LLMProvider.allCases {
            if provider == .ollama {
                let activeOllama = LLMProvider(rawValue: activeProvider) == .ollama
                guard provider == selectedProvider || activeOllama else { continue }
                let urlStr = ollamaURL.trimmingCharacters(in: .whitespacesAndNewlines)
                if !urlStr.isEmpty {
                    kickOffValidation(provider: .ollama, key: "")
                }
                continue
            }
            guard let kc = provider.keychainProvider,
                  let stored = KeychainHelper.get(provider: kc),
                  !stored.isEmpty
            else { continue }
            if LLMValidator.cacheIsFresh(
                provider: provider, key: stored, ttl: Self.cacheTTL)
            {
                continue
            }
            let hasCache = LLMValidator.cachedVerdict(
                provider: provider, key: stored) != nil
            kickOffValidation(provider: provider, key: stored, silent: hasCache)
        }
    }

    /// Read the cache for one provider and update its UI state. No network.
    ///
    /// State derivation:
    /// - No key in Keychain → `.notSetUp`.
    /// - Key present, cache hit (hash matches), verdict `.ok` → `.online`.
    /// - Key present, cache hit, verdict `.invalid` → `.invalid` (definitive
    ///   verdict from a real 401/403 — we don't lose this when offline).
    /// - Key present, cache miss / hash mismatch → `.checking`. Caller is
    ///   expected to follow up with `kickOffValidation`.
    private func applyPresenceAndCache(provider: LLMProvider) {
        // Contract: this function shows last-known state only. It NEVER
        // sets `.checking` — only `kickOffValidation` does, immediately
        // before doing the network round-trip. Otherwise refreshStatuses
        // (called from radio toggle, active toggle, etc.) would strand
        // providers in `.checking` forever because those callers don't
        // follow up with a kickoff. SwiftUI batches state writes within
        // a tick, so when caller is commitAPIKeys (applyPresenceAndCache
        // then kickOffValidation back-to-back), only `.checking` renders.
        if provider == .ollama {
            let urlStr = ollamaURL.trimmingCharacters(in: .whitespacesAndNewlines)
            if urlStr.isEmpty {
                statuses[provider] = .notSetUp
            }
            // URL set: leave the existing status (last validation result)
            // alone. revalidateAll on Settings open will kick a fresh check.
            statusErrors[provider] = nil
            return
        }
        guard let keychainKey = provider.keychainProvider,
              let stored = KeychainHelper.get(provider: keychainKey),
              !stored.isEmpty
        else {
            statuses[provider] = .notSetUp
            statusErrors[provider] = nil
            return
        }
        if let cached = LLMValidator.cachedVerdict(provider: provider, key: stored) {
            statuses[provider] = cached.status
            // A run found this key at its own spend limit (ChatGPT): the free
            // Settings check cannot see it, so the pill's record is the witness.
            let atLimit = cached == .outOfCredit
                && ProviderProblemModel.recordsKeySpendLimit(provider: provider, key: stored)
            if atLimit {
                keySpendLimitProviders.insert(provider)
            } else {
                keySpendLimitProviders.remove(provider)
            }
            statusErrors[provider] =
                (cached == .invalid)
                ? .keyed("desktop.llmSettings.revalidating")
                : atLimit
                ? LLMValidator.keySpendLimitExplanation(provider: provider)
                : nil
        } else {
            // Key present but no cached verdict yet. Leave the existing status
            // (typically `.notSetUp`) — a follow-up `kickOffValidation` paints
            // the real state. Two callers reach here: `commitAPIKeys` (kickoff in
            // the same tick → only `.checking` renders) and the eager board's
            // `revalidateAllStale` (a separate function, but it runs
            // synchronously in the same `.onAppear` pass and calls
            // `kickOffValidation(silent: false)` for a keyed-but-uncached
            // provider, so `.checking` still wins the batched render).
            statusErrors[provider] = nil
        }
    }

    /// Kick off background validation for the currently selected provider
    /// (and Ollama if it's the active provider, since the sidecar will
    /// route to it on the next pipeline run). Skips cloud providers whose
    /// verdict cache is fresher than `cacheTTL`.
    ///
    /// Per-provider scoping (sandbox walk #7 + #16): the previous
    /// `revalidateAll()` hit Keychain for every cloud provider on every
    /// Settings open, producing the 3× password prompt cascade. Ollama
    /// also fired its localhost probe regardless of active selection,
    /// generating "Socket SO_ERROR ::1.11434" console noise even when
    /// the user picked Claude.
    private func revalidateSelectedIfNeeded() {
        let provider = selectedProvider
        if provider == .ollama {
            // Probe localhost only when the user actually cares — looking
            // at the Ollama row, or it's the active provider.
            let active = LLMProvider(rawValue: activeProvider) == .ollama
            guard provider == selectedProvider || active else { return }
            let urlStr = ollamaURL.trimmingCharacters(in: .whitespacesAndNewlines)
            if !urlStr.isEmpty {
                kickOffValidation(provider: .ollama, key: "")
            }
            return
        }
        guard let keychainKey = provider.keychainProvider,
              let stored = KeychainHelper.get(provider: keychainKey),
              !stored.isEmpty
        else { return }
        if LLMValidator.cacheIsFresh(
            provider: provider, key: stored, ttl: Self.cacheTTL)
        {
            Self.logger.debug(
                "skip revalidate \(provider.rawValue, privacy: .public) — cache fresh")
            return
        }
        kickOffValidation(provider: provider, key: stored)
    }

    /// Validate `key` for `provider` in the background and write the
    /// resulting status + error string back on the main actor. Cancels any
    /// in-flight validation for the same provider so the latest paste wins.
    ///
    /// Offline survival: if the network round-trip returns `.unavailable`
    /// (timeout, no connectivity, 429, 402) AND we have a cached verdict
    /// for this exact key, the cache wins. The user's previously-validated
    /// key keeps showing `.online` at the café; a previously-rejected key
    /// keeps showing `.invalid`. Definitive verdicts (`.online`, `.invalid`)
    /// from the network always overwrite the cache.
    private func kickOffValidation(
        provider: LLMProvider, key: String, silent: Bool = false, announce: Bool = false
    ) {
        validationTasks[provider]?.cancel()
        // Non-silent (explicit user action — a paste, or no cache to show):
        // show the .checking spinner from the moment validation kicks off, even
        // if the cache pre-set us to .online a tick earlier. SwiftUI batches
        // these state writes within the same synchronous tick, so the rendered
        // transition is dot → spinner → settled, never the misleading
        // green-flash-red on a rotated key.
        // Silent (eager background reconfirm with a cached value already
        // painted): keep showing the cache and let the network result update it
        // when it lands — no spinner wall on Settings open. Companion to the
        // "applyPresenceAndCache never sets .checking" invariant.
        if !silent {
            statuses[provider] = .checking
        }
        statusErrors[provider] = nil
        let azureCfg: LLMValidator.AzureConfig? =
            (provider == .azure)
            ? LLMValidator.AzureConfig(
                endpoint: azureEndpoint, apiVersion: azureAPIVersion, deployment: azureDeployment)
            : nil
        let ollamaURLValue: String? = (provider == .ollama) ? ollamaURL : nil
        validationTasks[provider] = Task { @MainActor in
            // Defence-in-depth — bail before the await if we were already
            // cancelled (e.g. another paste arrived in the same tick).
            if Task.isCancelled { return }
            let (status, error) = await LLMValidator.validate(
                provider: provider, key: key,
                azureConfig: azureCfg, ollamaURL: ollamaURLValue)
            if Task.isCancelled { return }

            // The 402-masking decision lives in LLMValidator.resolveStatus
            // (pure + unit-tested): a transient .unavailable defers to the
            // cache (offline survival); a definitive observation — including a
            // fresh .outOfCredit — wins and is shown through any cached green.
            let cached = LLMValidator.cachedVerdict(
                provider: provider, key: key, azureConfig: azureCfg)
            let resolved = LLMValidator.resolveStatus(observed: status, cached: cached)
            statuses[provider] = resolved
            // Which sentence goes with it is LLMValidator.explanation's (pure +
            // unit-tested, shared with AzureScenarioFixture).
            statusErrors[provider] = LLMValidator.explanation(
                observed: status, error: error, cached: cached)
            // First provider to validate while nothing is chosen becomes the
            // choice, so a researcher who pastes one key is not left with a
            // blank radio and a working run.
            if let adopted = ActiveProviderChoice.adopt(
                current: activeProvider, validated: provider, status: resolved) {
                activate(adopted)
            }
            if resolved != status {
                // Fell back to a cached verdict (transient failure).
                Self.logger.info(
                    "validate \(provider.rawValue, privacy: .public) → \(String(describing: resolved), privacy: .public) (cache fallback, network said \(String(describing: status), privacy: .public))"
                )
            } else {
                // Definitive observation, or a transient one with nothing cached
                // to fall back on: record it (a transient one is not recorded).
                LLMValidator.recordVerdict(
                    provider: provider, key: key, status: status, azureConfig: azureCfg)
                Self.logger.info(
                    "validate \(provider.rawValue, privacy: .public) → \(String(describing: status), privacy: .public)"
                )
            }
            ValidationAnnouncement.make(
                provider: provider, status: resolved,
                error: statusErrors[provider]?.resolved(i18n),
                requested: announce, i18n: i18n
            )?.post()
        }
    }
}

/// Small silent copy-to-clipboard button matching the diagnostic popover's idiom
/// (`ProjectDiagnosticPopover`): a `.bordered .small` `doc.on.doc` icon that copies
/// WITHOUT a "Copied" flash — the native Mac pattern (Finder, Safari "Copy URL").
/// Used for copyable CLI commands in the LLM status area.
private struct CopyButton: View {
    let text: String
    let label: String
    var body: some View {
        Button {
            let pb = NSPasteboard.general
            pb.clearContents()
            pb.setString(text, forType: .string)
        } label: {
            Image(systemName: "doc.on.doc")
        }
        .buttonStyle(.bordered)
        .controlSize(.small)
        .help(label)
        .accessibilityLabel(label)
    }
}

/// `.help()` with empty/nil text still attaches an empty tooltip — produces
/// a hover-delay beat with nothing showing, which feels like a bug. This
/// modifier only attaches the help when there's actual text to show.
private struct OptionalHelp: ViewModifier {
    let text: String?
    func body(content: Content) -> some View {
        if let text, !text.isEmpty {
            content.help(text)
        } else {
            content
        }
    }
}

/// What "no provider chosen yet" means for the two views that show the choice.
enum ActiveProviderChoice {
    /// Stored value of `activeProvider` before any choice. Matches an absent
    /// UserDefaults key for every `LLMProvider(rawValue:)` reader.
    static let unset = ""

    /// The provider to adopt when `validated` settles, or nil. Only when no
    /// valid choice exists and the provider may be activated.
    static func adopt(current: String, validated: LLMProvider, status: ProviderStatus)
        -> LLMProvider? {
        guard LLMProvider(rawValue: current) == nil, status.canActivate else { return nil }
        return validated
    }
}
