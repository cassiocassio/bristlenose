import SwiftUI

/// LLM provider definitions for the Settings accounts list.
///
/// Raw values match `BristlenoseSettings.llm_provider` in `bristlenose/config.py`
/// and `KeychainHelper.serviceNames` keys.
enum LLMProvider: String, CaseIterable, Identifiable {
    case claude = "anthropic"
    case chatGPT = "openai"
    case gemini = "google"
    case azure = "azure"
    case ollama = "local"

    var id: String { rawValue }

    /// User-facing product name (not company name — matches CLAUDE.md convention).
    var displayName: String {
        switch self {
        case .claude: "Claude"
        case .chatGPT: "ChatGPT"
        case .gemini: "Gemini"
        case .azure: "Azure OpenAI"
        case .ollama: "Ollama"
        }
    }

    /// Asset catalog image name for the monochrome provider logo.
    var iconAssetName: String {
        switch self {
        case .claude: "provider-anthropic"
        case .chatGPT: "provider-openai"
        case .gemini: "provider-google"
        case .azure: "provider-azure"
        case .ollama: "provider-ollama"
        }
    }

    /// Whether this provider requires an API key (stored in Keychain).
    var needsAPIKey: Bool {
        self != .ollama
    }

    /// Keychain provider key, or nil for Ollama.
    var keychainProvider: String? {
        needsAPIKey ? rawValue : nil
    }

    /// Interim model picker: fix, don't grow (docs/design-pluggable-llm-routing.md §Interim model pickers).
    ///
    /// Default model for this provider. Ollama default is RAM-aware via
    /// `OllamaCatalog.recommendedTag()` — see end of file.
    var defaultModel: String {
        switch self {
        case .claude: "claude-sonnet-4-6"
        case .chatGPT: "gpt-6.1-terra"
        case .gemini: "gemini-4-hydrogen"
        // Azure addresses a DEPLOYMENT, not a model — `client.py` resolves
        // `azure_deployment or ""` and never reads llm_model, and Python's
        // registry says "" for that reason. This stays non-empty anyway,
        // because two tests here require every provider to have a non-empty
        // default that appears in its own availableModels. Making it "" to
        // match Python breaks both. The real fix is that Azure should not
        // present a model picker at all, only the deployment field it already
        // has — until then this value is inert (Azure ignores it) and the
        // divergence is recorded in tests/test_llm_sampling_params.py.
        case .azure: "gpt-4o"
        case .ollama: OllamaCatalog.recommendedTag()
        }
    }

    /// Known models for the picker. "Custom…" is appended by the UI.
    /// Ollama's list comes from the curated catalog (RAM tiers + sizes).
    var availableModels: [String] {
        switch self {
        case .claude: ["claude-sonnet-4-6", "claude-haiku-4-5-20251001", "claude-opus-5"]
        case .chatGPT: ["gpt-6.1-terra", "gpt-5.6-luna"]
        case .gemini: ["gemini-4-hydrogen", "gemini-3.5-flash-lite"]
        case .azure: ["gpt-4o", "gpt-4o-mini"]
        case .ollama: OllamaCatalog.curated.map(\.tag)
        }
    }

    /// Helper text shown below the provider detail pane.
    /// Takes `i18n` because the Ollama description is user-facing copy.
    /// `@MainActor` because `I18n` is main-actor-isolated.
    @MainActor
    func helperText(_ i18n: I18n) -> String? {
        switch self {
        case .ollama: i18n.t("desktop.llmSettings.providers.ollama.description")
        default: nil
        }
    }

    /// User-facing label for a status, with provider-specific overrides.
    /// Ollama swaps "Online" for "Local" — both healthy, but "Local"
    /// names the actual privacy property the user picked Ollama for.
    ///
    /// `keySpendLimit`: the out-of-credit verdict is the key's own spend limit
    /// (ChatGPT), so the label says that instead of "Out of credit".
    @MainActor
    func statusLabel(for status: ProviderStatus, keySpendLimit: Bool = false,
                     i18n: I18n) -> String {
        if self == .ollama && status == .online {
            return i18n.t("desktop.llmSettings.status.local")
        }
        if keySpendLimit && status == .outOfCredit {
            return i18n.t("desktop.llmSettings.status.keySpendLimit")
        }
        return status.label(i18n)
    }

    /// Label for the "Use this provider" activation toggle.
    /// Cloud providers use the generic phrasing — they're already named
    /// in the sidebar row above. Ollama gets a custom label that names
    /// the local-only property, since "Use this provider" undersells the
    /// reason a user would pick it.
    @MainActor
    func activationToggleLabel(_ i18n: I18n) -> String {
        switch self {
        case .ollama: i18n.t("desktop.llmSettings.activate.ollama")
        default: i18n.t("desktop.llmSettings.activate.generic")
        }
    }

    // MARK: - External links

    /// External links for the provider — homepage (label = bare domain),
    /// pricing page, and the console where keys are issued. Surfaced as a
    /// row under the Status toggle so a `.notSetUp` user knows where to
    /// go to get a key. URLs drift over time; keep them centralised here
    /// so updates are one-file. `pricing` and `console` are optional —
    /// Ollama has neither (free, local).
    struct ProviderLinks {
        let homepage: URL
        let homepageLabel: String
        let pricing: URL?
        let console: URL?
        /// Deep-link to the provider's *add-funds / billing* page (distinct from
        /// `console`, which is the console home / keys page). Drives the
        /// out-of-credit pill's "Add funds…" action. Optional — where a provider
        /// has no single billing page (Gemini bills via Google Cloud, Azure via
        /// the org portal) it's `nil` and callers fall back to `console`.
        let billing: URL?
        /// i18n key for the console label — "Keys" for cloud APIs, "Portal" for
        /// Azure. Resolve via `i18n.t(links.consoleLabel)` at the call site.
        let consoleLabel: String
    }

    var links: ProviderLinks {
        switch self {
        case .claude:
            return ProviderLinks(
                homepage: URL(string: "https://www.anthropic.com")!,
                homepageLabel: "anthropic.com",
                pricing: URL(string: "https://platform.claude.com/docs/en/about-claude/pricing"),
                console: URL(string: "https://platform.claude.com/settings/keys"),
                billing: URL(string: "https://platform.claude.com/settings/billing"),
                consoleLabel: "desktop.llmSettings.console.keys"
            )
        case .chatGPT:
            return ProviderLinks(
                homepage: URL(string: "https://openai.com")!,
                homepageLabel: "openai.com",
                pricing: URL(string: "https://developers.openai.com/api/docs/pricing"),
                console: URL(string: "https://platform.openai.com/api-keys"),
                billing: URL(string: "https://platform.openai.com/settings/organization/billing/overview"),
                consoleLabel: "desktop.llmSettings.console.keys"
            )
        case .gemini:
            return ProviderLinks(
                homepage: URL(string: "https://aistudio.google.com")!,
                homepageLabel: "aistudio.google.com",
                pricing: URL(string: "https://aistudio.google.com/docs/pricing"),
                console: URL(string: "https://aistudio.google.com/apikey"),
                // New Gemini accounts prepay credits on AI Studio's billing page
                // (aistudio.google.com/docs/billing, checked 21 Nov 2026).
                billing: URL(string: "https://aistudio.google.com/billing"),
                consoleLabel: "desktop.llmSettings.console.keys"
            )
        case .azure:
            // Azure customers manage keys inside their org's portal under
            // their own deployment — there's no single "get a key" page.
            return ProviderLinks(
                homepage: URL(
                    string: "https://azure.microsoft.com/en-us/products/ai-foundry/models/openai/")!,
                homepageLabel: "azure.microsoft.com",
                pricing: URL(
                    string:
                        "https://azure.microsoft.com/en-us/pricing/details/azure-openai/"
                ),
                console: URL(string: "https://portal.azure.com"),
                // Azure billing lives inside the org's own portal/subscription.
                billing: nil,
                consoleLabel: "desktop.llmSettings.console.portal"
            )
        case .ollama:
            return ProviderLinks(
                homepage: URL(string: "https://ollama.com")!,
                homepageLabel: "ollama.com",
                pricing: nil,
                console: nil,
                billing: nil,
                consoleLabel: ""
            )
        }
    }
}

// MARK: - Account status

/// Normalised account status across all providers.
///
/// This is purely about whether the provider is set up and healthy —
/// orthogonal to which provider is "active" (user's choice, shown as
/// a radio/checkmark in the sidebar). A provider can be selected but
/// not set up, which prompts the user to enter a key.
///
/// Derived from API test calls (same validation as `bristlenose doctor`):
/// - 2xx → `.online`
/// - 401/403 → `.invalid`
/// - 402 (out of credit) → `.outOfCredit` (observed negative — sticky, shown)
/// - 429/5xx/network error → `.unavailable` (transient — masked by cache)
/// - No key in Keychain → `.notSetUp`
///
/// Providers don't expose balance, free-tier, or trial info via API,
/// so we can't distinguish "free demo" from "paid". We report what
/// we can actually detect.
enum ProviderStatus: Equatable {
    /// Key valid and API reachable (or Ollama running).
    case online
    /// No API key configured (or Ollama URL not set).
    case notSetUp
    /// Key rejected by the API (401 Unauthorized, 403 Forbidden).
    case invalid
    /// Transiently unusable: 429 rate-limited, 5xx, network error, or Ollama
    /// not running. A *failed observation* — we learned nothing about the
    /// credential, so a cached `.online` legitimately masks it (offline
    /// survival). Contrast `.outOfCredit`, which is an observed negative.
    case unavailable
    /// Key valid and authenticated, but the account is out of credit (HTTP
    /// 402). An *observed negative*, not a failed observation: it must NOT be
    /// masked by a cached `.online`, and it is sticky (persisted) so it
    /// survives going offline — topping up happens out-of-band at the
    /// provider's console, exactly like fixing an `.invalid` key. Amber, like
    /// `.unavailable`; the label + detail string disambiguate.
    case outOfCredit
    /// Validation in progress.
    case checking

    var dotColor: Color {
        switch self {
        case .online: .green
        case .notSetUp: .secondary
        case .invalid: .red
        case .unavailable: .orange
        case .outOfCredit: .orange
        case .checking: .secondary
        }
    }

    @MainActor
    func label(_ i18n: I18n) -> String {
        switch self {
        case .online: i18n.t("desktop.llmSettings.status.online")
        case .notSetUp: i18n.t("desktop.llmSettings.status.notSetUp")
        case .invalid: i18n.t("desktop.llmSettings.status.invalid")
        case .unavailable: i18n.t("desktop.llmSettings.status.unavailable")
        case .outOfCredit: i18n.t("desktop.llmSettings.status.outOfCredit")
        case .checking: i18n.t("desktop.llmSettings.status.checking")
        }
    }

    /// True when the provider is set up and confirmed healthy. `.online` only.
    /// Kept for "is this provider working right now" styling; activation uses
    /// the broader `canActivate`.
    var isConfigured: Bool {
        self == .online
    }

    /// True when this provider may be set active (the radio / "Use this
    /// provider" toggle). Broader than `isConfigured`: a provider whose
    /// account is out of credit, or merely unreachable right now, is still a
    /// legitimate choice — the user may top up or reconnect, and "never gate
    /// Run on a stale light" means activation must not require a live green.
    /// Only a definitively-bad key (`.invalid`), a missing one (`.notSetUp`),
    /// or an as-yet-unknown one (`.checking`) blocks activation.
    var canActivate: Bool {
        switch self {
        case .online, .outOfCredit, .unavailable: return true
        case .invalid, .notSetUp, .checking: return false
        }
    }
}

// MARK: - Notification

extension Notification.Name {
    /// Posted when any LLM or transcription preference changes.
    /// ServeManager listens to this to auto-restart the serve process.
    static let bristlenosePrefsChanged = Notification.Name("bristlenosePrefsChanged")
    /// Posted when the Colour-palette picker changes. ContentView forwards it to
    /// the web layer via `bridgeHandler.setColorPalette()` — a live runtime
    /// data-color-theme swap, so (unlike prefs) it does NOT restart the sidecar.
    static let bristlenosePaletteChanged = Notification.Name("bristlenosePaletteChanged")
    /// Posted when a provider refusal was recorded (a run or a report call was
    /// refused for a rejected key or no credit). `ProviderProblemModel` listens
    /// and re-reads. Distinct from `bristlenosePrefsChanged` so the pill can
    /// refresh WITHOUT triggering a serve restart.
    static let bristlenoseProviderProblemChanged = Notification.Name("bristlenoseProviderProblemChanged")
    /// A call to a provider worked (`object` is the provider's raw value). A network block
    /// on that provider was about a moment that has passed: it clears.
    static let bristlenoseProviderCallSucceeded = Notification.Name("bristlenoseProviderCallSucceeded")
    /// Posted when feedback is requested but the SPA isn't mounted (the status
    /// page): the status-page bridge (`project-action: open-feedback`) and Help ▸
    /// Send Feedback's bridge-probe fallback both post this. ContentView owns the
    /// `.sheet` that presents the native `FeedbackSheet`.
    static let showFeedbackSheet = Notification.Name("showFeedbackSheet")
}

// MARK: - Ollama catalog
//
// Interim model picker: fix, don't grow (docs/design-pluggable-llm-routing.md §Interim model pickers). The curated list and the
// RAM ladder below are the most elaborate local copy of what the per-stage
// resolver will own; a tag or floor that is wrong gets fixed here (and in
// `pipeline_view/catalogue.py`), but no new rungs or hardware rules.

/// Curated Ollama models with sizes + RAM tiers. The list is local
/// (we know what models exist + their costs without needing Ollama
/// installed or running). One model per memory tier, as the owner set them
/// on 28 Nov 2026 from nine models measured on Bristlenose's own task
/// (`docs/research/local-models-2026-11.md` § "Nine models measured"):
/// 16 GB `gemma4:e4b`, 32 and 64 GB `gemma4:26b`, and no local model on
/// 8 GB, where a cloud provider is the answer.
struct OllamaModel: Identifiable, Hashable {
    var id: String { tag }
    let tag: String
    let displayName: String
    /// Download size on a current Mac, in decimal GB (the registry's figure
    /// for the build Ollama 0.40+ pulls on Apple silicon). Drives the row's
    /// "N GB download" line and the low-disk advisory.
    let weightsGB: Double
    let minRAMGB: Double

    /// Quality tier shown as the picker's descriptor word (§9.1). Semantic
    /// only — the pill maps each case to localised copy.
    enum Tier { case balanced, best }

    var tier: Tier {
        switch tag {
        case "gemma4:e4b": .balanced
        default: .best
        }
    }
}

enum OllamaCatalog {
    static let curated: [OllamaModel] = [
        // Order: small → large. The greyed unfit rows still appear so
        // the user can see what's possible at higher tiers.
        //
        // Sizes are the registry's (research note, § "What a Mac pulls"):
        // E4B's MLX build is 9.46 GB (its GGUF 6.6), not the 3 GB this said;
        // 26B is 18.3 GB MLX / 18.7 GGUF, quoted as 19. Floors are the tier
        // floors: E4B held 10 GB at a 32k context (`ollama ps`, measured), too
        // much for an 8 GB Mac; 26B held 16–18 GB, too much for 24 GB.
        //
        // Llama 3.2 3B left on 28 Nov 2026 (owner): even at 32k its output was
        // not usable (repeated quotes, every timecode 0:00, three interviews
        // abandoned). Gemma 4 31B left too: it needs ~27 GB at 32k, over a
        // 32 GB Mac's 26.8 GB GPU limit; it has the family's worst record of
        // looping under a JSON schema (10 of 10 runs); it was not among the
        // nine measured; and 26B is the owner's pick at 64 GB, so listing it
        // under the "Best" word would claim what no run has shown. Either
        // tag can still be typed through Custom….
        OllamaModel(tag: "gemma4:e4b",   displayName: "Gemma 4 E4B",  weightsGB: 9.5, minRAMGB: 16),
        OllamaModel(tag: "gemma4:26b",   displayName: "Gemma 4 26B",  weightsGB: 19,  minRAMGB: 32),
    ]

    /// System RAM in GB. Reads `ProcessInfo.processInfo.physicalMemory`
    /// (sandbox-safe, no entitlement required).
    static var systemRAMGB: Double {
        Double(ProcessInfo.processInfo.physicalMemory) / 1_000_000_000
    }

    /// Best-fit recommendation for the user's hardware: the tier pick
    /// `tagForRAM` names, or the DEBUG override. Below the 16 GB floor the
    /// tag it returns is one `fits` dims, so the picker labels nothing
    /// "Recommended" on an 8 GB Mac.
    static func recommendedTag(forRAMGB ramGB: Double = systemRAMGB) -> String {
        #if DEBUG
        // QA convenience: override the RAM-aware pick with a tiny model so the
        // ambient download pill can be exercised without fetching multi-GB
        // weights. Opt-in via the scheme's environment — when unset, normal
        // RAM-aware behaviour applies, so DEBUG analysis-quality QA still runs
        // the real model. Point it at a tag you don't already have (e.g.
        // BRISTLENOSE_DEBUG_OLLAMA_TAG=qwen2.5:0.5b, ~400 MB) to guarantee a
        // genuine, visible download. Never compiled into Release.
        if let override = ProcessInfo.processInfo.environment["BRISTLENOSE_DEBUG_OLLAMA_TAG"],
           !override.isEmpty {
            return override
        }
        #endif
        return tagForRAM(ramGB)
    }

    /// Pure RAM → tag waterfall — the testable core of `recommendedTag`,
    /// with no environment reads or DEBUG override. The owner's tiers
    /// (28 Nov 2026): 32 GB and up → 26B (64 and 128 GB too), 16 GB → E4B.
    /// Under 16 GB it still names E4B, as the row the picker starts on, and
    /// `fits` dims that row: no local model is recommended on an 8 GB Mac.
    ///
    /// `ramGB` is `physicalMemory` in decimal GB, which reads a "16 GB" Mac
    /// as 17.18 and a "32 GB" one as 34.36 (the RAM is GiB). The threshold is
    /// 26B's own `minRAMGB`, so the recommendation can never be a dimmed row
    /// on a Mac where something fits; a 24 GB Mac (25.77) stays on E4B.
    /// Unit-pinned in `OllamaCatalogTests`.
    static func tagForRAM(_ ramGB: Double) -> String {
        if ramGB >= 32 { return "gemma4:26b" }
        return "gemma4:e4b"
    }

    /// True if this model fits in the given RAM tier. Drives grey-out
    /// in the Set up sheet's picker.
    ///
    /// `minRAMGB` is the floor — total system RAM, with OS + foreground
    /// apps + Bristlenose itself already factored in. Don't subtract
    /// additional headroom here — that double-counts. Since 28 Nov 2026 the
    /// floors are the owner's tier floors (16 for E4B, 32 for 26B), so an
    /// 8 GB Mac sees every row dimmed with what it needs.
    static func fits(_ model: OllamaModel, ramGB: Double = systemRAMGB) -> Bool {
        ramGB >= model.minRAMGB
    }

    /// Look up a model by tag. Returns nil for tags not in the curated
    /// list (e.g. user-typed Custom… values).
    static func model(for tag: String) -> OllamaModel? {
        curated.first { $0.tag == tag }
    }

    // MARK: - Disk space

    /// The largest model the user can actually run on this Mac — the
    /// biggest-weights model whose `minRAMGB` floor the hardware clears.
    /// Drives the low-disk advisory: we warn against the largest model the
    /// user could *select*, not the largest model merely *shown* (the
    /// greyed over-RAM rows can't be picked, so their size is irrelevant
    /// to the disk decision). Finding 19.
    static func largestSelectable(forRAMGB ramGB: Double = systemRAMGB) -> OllamaModel? {
        curated.filter { fits($0, ramGB: ramGB) }.max { $0.weightsGB < $1.weightsGB }
    }

    /// Free space on the volume backing the user's home directory, in
    /// bytes. Uses `volumeAvailableCapacityForImportantUsage` — the
    /// purgeable-aware figure macOS reports to apps for "will this
    /// download fit?" decisions. Returns nil if the query fails (unknown
    /// → caller treats as "don't warn").
    static func freeDiskBytes() -> Int64? {
        let home = URL(fileURLWithPath: NSHomeDirectory())
        let values = try? home.resourceValues(
            forKeys: [.volumeAvailableCapacityForImportantUsageKey])
        return values?.volumeAvailableCapacityForImportantUsage
    }

    /// Advisory: is free disk below the largest model the user could
    /// select? Advisory only — never blocks the picker's Use button; the
    /// pull either fits or Ollama reports the failure honestly. Returns
    /// false when free space is unknown (don't cry wolf) and when there's
    /// no selectable model at all. Finding 19.
    static func isLowDisk(
        freeBytes: Int64? = freeDiskBytes(),
        ramGB: Double = systemRAMGB
    ) -> Bool {
        guard let freeBytes,
              let largest = largestSelectable(forRAMGB: ramGB) else { return false }
        return freeBytes < Int64(largest.weightsGB * 1_000_000_000)
    }
}
