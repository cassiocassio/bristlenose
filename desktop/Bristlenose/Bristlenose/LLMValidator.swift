import CryptoKit
import Foundation
import os

/// Round-trip credential validation for LLM providers.
///
/// Hits each provider's cheapest documented auth-check endpoint via URLSession
/// and maps the HTTP response to a `ProviderStatus`. Native Swift (not via the
/// sidecar) because Settings can be opened before any project is loaded.
enum LLMValidator {

    private static let logger = Logger(subsystem: "app.bristlenose", category: "llm-validator")

    /// Key prefix for every sentence this type produces. Spelled once so a
    /// rename is one edit and the gate has something to grep for.
    private static let V = "desktop.llmSettings.validation."

    /// Per-provider extra config the validator may need (currently Azure only).
    struct AzureConfig {
        var endpoint: String
        var apiVersion: String
        /// The deployment the run will call. The check posts to it, as Python's doctor does
        /// (`_validate_azure_key`), because the data-plane "list deployments" call it replaces was
        /// retired in 2023 (N162).
        var deployment: String
    }

    /// Validate a credential and return the resulting status plus a short
    /// explanation (for tooltip / inline display) when the status is anything
    /// other than `.online`.
    ///
    /// The explanation is a `FailureMessage`, not a sentence. This type is not a
    /// view and has no `I18n`; resolving here would also pin the wording to the
    /// language in force when the check ran, which is wrong for a pane the user
    /// can change the language from. `LLMSettingsView` resolves it.
    ///
    /// The key prefix is `desktop.llmSettings.validation.*`, and two of the
    /// values carry a **backticked shell command** that must survive
    /// translation verbatim — `tests/test_pipeline_failure_keys.py` asserts it.
    static func validate(
        provider: LLMProvider,
        key: String,
        azureConfig: AzureConfig? = nil,
        ollamaURL: String? = nil,
        session: URLSession? = nil
    ) async -> (ProviderStatus, FailureMessage?) {
        // Ollama is keyless — URL presence + reachability is the contract.
        if provider == .ollama {
            return await probeOllama(urlString: ollamaURL ?? "")
        }
        let trimmed = key.trimmingCharacters(in: .whitespacesAndNewlines)
        if trimmed.isEmpty {
            return (.notSetUp, nil)
        }
        if provider == .azure {
            let endpoint = azureConfig?.endpoint
                .trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
            if endpoint.isEmpty {
                // Started-but-incomplete: user has entered a key, the
                // endpoint is missing. Orange .unavailable is more honest
                // than grey .notSetUp — they've done work, they're not done.
                return (.unavailable, .keyed(Self.V + "azureEndpointMissing"))
            }
            if (azureConfig?.deployment ?? "").trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
                // The check posts to the deployment, so with none named there is nothing to ask. The
                // configuration is incomplete, which is what `.notSetUp` already says, with no sentence
                // of its own to add (and so no new copy in 21 locales).
                return (.notSetUp, nil)
            }
            // Reject schemeless input early with a friendly message rather
            // than letting URLSession fail with "unsupported URL scheme."
            if let scheme = URLComponents(string: endpoint)?.scheme?.lowercased(),
               scheme == "https" || scheme == "http"
            {
                // ok
            } else {
                return (
                    .invalid,
                    .keyed(Self.V + "azureEndpointScheme",
                           vars: ["endpoint": String(endpoint.prefix(40))])
                )
            }
        }

        let request: URLRequest
        do {
            request = try buildRequest(
                provider: provider, key: trimmed, azureConfig: azureConfig)
        } catch {
            logger.warning(
                "validate(\(provider.rawValue, privacy: .public)) build error: \(error.localizedDescription, privacy: .public)")
            return (.unavailable, .keyed(Self.V + "buildFailed"))
        }

        do {
            let (data, response) = try await (session ?? urlSession).data(for: request)
            guard let http = response as? HTTPURLResponse else {
                return (.unavailable, .keyed(Self.V + "noResponse", vars: ["provider": provider.displayName]))
            }
            // Body is needed for credit detection (Anthropic 400 "credit balance
            // is too low" / OpenAI insufficient_quota). It's a provider error
            // string, not user content — safe to inspect, not persisted here.
            let body = String(data: data, encoding: .utf8)
            return classify(provider: provider, status: http.statusCode, body: body)
        } catch let urlErr as URLError {
            // URLError code is fine to log publicly (it's an integer code).
            // localizedDescription can in principle echo the failing URL —
            // and Gemini puts the API key in the URL query string — so it's
            // marked private and never bubbled up into user-visible text.
            logger.info(
                "validate(\(provider.rawValue, privacy: .public)) URLError \(urlErr.code.rawValue, privacy: .public)")
            switch urlErr.code {
            case .timedOut:
                return (.unavailable, .keyed(Self.V + "timedOut", vars: ["provider": provider.displayName]))
            case .notConnectedToInternet, .networkConnectionLost:
                // Past tense: offline, we can't re-check, so we can only vouch for
                // what we knew before. "is fine" overclaims (the key may have
                // changed since the last good check); "was fine" is honest. With
                // nothing known before, `explanation` swaps in `offlineUnchecked`.
                return (.unavailable, .keyed(Self.V + "offline"))
            case .cannotFindHost, .cannotConnectToHost, .dnsLookupFailed:
                return (.unavailable, .keyed(Self.V + "unreachable", vars: ["provider": provider.displayName]))
            default:
                return (.unavailable, .keyed(Self.V + "networkError", vars: ["provider": provider.displayName]))
            }
        } catch {
            logger.error(
                "validate(\(provider.rawValue, privacy: .public)) error: \(error.localizedDescription, privacy: .private)")
            return (.unavailable, .keyed(Self.V + "networkError",
                                          vars: ["provider": provider.displayName]))
        }
    }

    // MARK: - Internals

    private static let urlSession: URLSession = makeSession()

    /// Refuses every redirect, so the `api-key` header (and a POST body) can never follow one to
    /// another host. Completing with `nil` hands the 3xx itself back to the caller, which reads
    /// it as an HTTP status, not as a success (design-azure-connection §12, "Redirects").
    final class RefuseRedirects: NSObject, URLSessionTaskDelegate, @unchecked Sendable {
        func urlSession(
            _ session: URLSession, task: URLSessionTask,
            willPerformHTTPRedirection response: HTTPURLResponse,
            newRequest request: URLRequest,
            completionHandler: @escaping (URLRequest?) -> Void
        ) {
            completionHandler(nil)
        }
    }

    /// The session every check uses. `protocolClasses` is the seam a test uses to answer in
    /// place of the network; production passes nothing.
    static func makeSession(protocolClasses: [AnyClass]? = nil) -> URLSession {
        let config = URLSessionConfiguration.ephemeral
        config.timeoutIntervalForRequest = 5
        config.timeoutIntervalForResource = 5
        config.waitsForConnectivity = false
        if let protocolClasses { config.protocolClasses = protocolClasses }
        return URLSession(configuration: config, delegate: RefuseRedirects(), delegateQueue: nil)
    }

    static func buildRequest(
        provider: LLMProvider,
        key: String,
        azureConfig: AzureConfig?
    ) throws -> URLRequest {
        switch provider {
        case .claude:
            // Cheapest documented auth check: POST /v1/messages with max_tokens=1.
            // Bad key returns 401 before billing; good key consumes < $0.0001.
            guard let url = URL(string: "https://api.anthropic.com/v1/messages")
            else { throw URLError(.badURL) }
            var req = URLRequest(url: url)
            req.httpMethod = "POST"
            req.setValue(key, forHTTPHeaderField: "x-api-key")
            req.setValue("2023-06-01", forHTTPHeaderField: "anthropic-version")
            req.setValue("application/json", forHTTPHeaderField: "Content-Type")
            let body: [String: Any] = [
                "model": "claude-haiku-4-5-20251001",
                "max_tokens": 1,
                "messages": [["role": "user", "content": "."]],
            ]
            req.httpBody = try JSONSerialization.data(withJSONObject: body)
            return req

        case .chatGPT:
            // GET /v1/models is free and 401s on bad keys.
            guard let url = URL(string: "https://api.openai.com/v1/models")
            else { throw URLError(.badURL) }
            var req = URLRequest(url: url)
            req.httpMethod = "GET"
            req.setValue("Bearer \(key)", forHTTPHeaderField: "Authorization")
            return req

        case .azure:
            guard let cfg = azureConfig else { throw URLError(.badURL) }
            let trimmedEndpoint = cfg.endpoint
                .trimmingCharacters(in: .whitespacesAndNewlines)
                .trimmingCharacters(in: CharacterSet(charactersIn: "/"))
            let apiVersion = cfg.apiVersion.isEmpty ? "2024-10-21" : cfg.apiVersion
            let deployment = cfg.deployment.trimmingCharacters(in: .whitespacesAndNewlines)
            guard
                !deployment.isEmpty,
                let escaped = deployment.addingPercentEncoding(
                    withAllowedCharacters: CharacterSet.urlPathAllowed.subtracting(CharacterSet(charactersIn: "/"))),
                let url = URL(
                    string:
                        "\(trimmedEndpoint)/openai/deployments/\(escaped)/chat/completions?api-version=\(apiVersion)"
                )
            else { throw URLError(.badURL) }
            // One paid call, one token. A 401 is the key and a 404 is the deployment or endpoint.
            // A 400 (a reasoning deployment refusing `max_tokens`, or a wrong API version) falls to
            // `.unavailable`, orange and still choosable: not a verdict on the key, and not shown as
            // green over a request that may fail (N162; the 400 reading is unproven live).
            var req = URLRequest(url: url)
            req.httpMethod = "POST"
            req.setValue(key, forHTTPHeaderField: "api-key")
            req.setValue("application/json", forHTTPHeaderField: "Content-Type")
            let body: [String: Any] = [
                "max_tokens": 1,
                "messages": [["role": "user", "content": "."]],
            ]
            req.httpBody = try JSONSerialization.data(withJSONObject: body)
            return req

        case .gemini:
            guard
                let escaped = key.addingPercentEncoding(
                    withAllowedCharacters: .urlQueryAllowed),
                let url = URL(
                    string:
                        "https://generativelanguage.googleapis.com/v1beta/models?key=\(escaped)"
                )
            else { throw URLError(.badURL) }
            var req = URLRequest(url: url)
            req.httpMethod = "GET"
            return req

        case .ollama:
            // Out of scope for Beat 3 — LLMSettingsView treats Ollama as a
            // URL-presence check today. Beat 3b will surface the richer probe
            // from bristlenose/ollama.py.
            throw URLError(.badURL)
        }
    }

    /// The sentence beside a cached out-of-credit verdict that a run found to be the
    /// key's own spend limit (ChatGPT). Not from a check: ChatGPT's free model list
    /// answers 200 for such a key (5 Dec 2026), so only a run sees it, and the pill's
    /// record is the witness Settings reads (`ProviderProblemModel.recordsKeySpendLimit`).
    static func keySpendLimitExplanation(provider: LLMProvider) -> FailureMessage {
        .keyed(Self.V + "keySpendLimit", vars: ["provider": provider.displayName])
    }

    /// Map an HTTP status code to a `ProviderStatus` + user-visible
    /// error string. Pure function — exposed `internal` so unit tests
    /// can drive it without spinning up URLSession.
    static func classify(
        provider: LLMProvider,
        status: Int,
        body: String? = nil
    ) -> (ProviderStatus, FailureMessage?) {
        // Body-aware credit detection FIRST (precedence: provider error
        // code/message before HTTP status — mirrors the shared Python classifier
        // in bristlenose/llm/failure_classifier.py). This is load-bearing:
        // Anthropic serves out-of-credit as a **400** carrying "credit balance
        // is too low" (NOT the 402 the docs imply), and the `case 400..<500
        // where provider == .claude` arm below would otherwise swallow it as
        // `.online` — the bug that made an out-of-credit Claude key show green.
        // OpenAI's is a 429 with `insufficient_quota`. (Note: the OpenAI probe
        // is GET /v1/models, which is UNBILLED and returns 200 even for a
        // bankrupt key — so Settings can't detect OpenAI credit-out here; the
        // run-failure path does. Anthropic's probe is a billed POST /messages,
        // so it DOES surface the credit 400.)
        // Provider-scoped to Claude/ChatGPT — the only providers with a
        // top-up-able "credit" concept (mirrors `failure_classifier._RULES`'
        // `providers=` frozensets). Azure bills by subscription quota and Gemini
        // folds billing into RESOURCE_EXHAUSTED, so their bodies must NOT trip
        // an "out of credit — top up" that doesn't apply to them.
        if provider == .claude || provider == .chatGPT, let body {
            let lower = body.lowercased()
            if lower.contains("credit balance")
                || lower.contains("insufficient_quota")
                || lower.contains("billing_error")
                || lower.contains("exceeded your current quota")
            {
                // Same situation as the 402 arm below, learned from the body
                // instead of the status line — one key, because the user's
                // position is identical and "(402)" told them nothing.
                return (
                    .outOfCredit,
                    .keyed(Self.V + "outOfCredit", vars: ["provider": provider.displayName])
                )
            }
        }
        // Messages are deliberately phrased to make 401 vs 402 unmistakable
        // — a user staring at "key rejected" will delete and regenerate a
        // perfectly good key if the actual problem was unpaid credit, so the
        // 402 path explicitly says "your key is fine".
        switch status {
        case 200...299:
            return (.online, nil)
        case 401, 403:
            return (
                .invalid,
                .keyed(Self.V + "keyRejected",
                       vars: ["provider": provider.displayName, "status": String(status)])
            )
        case 400 where provider == .gemini
            && Self.geminiRejectsKey(body):
            // Google answers a bad key with 400 INVALID_ARGUMENT, reason
            // API_KEY_INVALID, never 401 (`doctor.py` records it and reads the
            // body for exactly this). Any other Gemini 400 says nothing about
            // the key and still falls to `.unavailable` below (N160).
            return (
                .invalid,
                .keyed(Self.V + "keyRejected",
                       vars: ["provider": provider.displayName, "status": String(status)])
            )
        case 402:
            // Observed negative, NOT a failed observation: the account is
            // authenticated but out of credit. `.outOfCredit` is sticky and is
            // never masked by a cached `.online` — a credit-exhausted provider
            // must not show green while every run fails on quota.
            return (
                .outOfCredit,
                .keyed(Self.V + "outOfCredit", vars: ["provider": provider.displayName])
            )
        case 429:
            // Transient: self-clears in a minute. Masking behind cache-green is
            // acceptable (see `.unavailable` doc) — don't make the user chase a
            // rate-limit that resolves itself.
            return (
                .unavailable,
                .keyed(Self.V + "rateLimited", vars: ["provider": provider.displayName])
            )
        case 404 where provider == .azure:
            // Azure 404 = wrong endpoint URL or wrong deployment name —
            // not a key problem. Routed to .invalid so the radio is blocked
            // until the user fixes the config; message points them at the
            // endpoint, not the key.
            return (
                .invalid,
                .keyed(Self.V + "azureNotFound")
            )
        case 400..<500 where provider == .claude:
            // Anthropic auth-checks before payload parsing, so any 4xx that
            // isn't 401/403/402/429 means the key passed auth but the request
            // was malformed (e.g. our hardcoded haiku model got deprecated).
            // Treat as `.online` so this validator survives Anthropic model
            // deprecations without breaking every user on a stale binary.
            // The "auth before payload" pattern is institutional across
            // well-designed APIs; the specific status code returned for a
            // good-key/bad-payload is fragile, but the order isn't.
            // WARNING, not info: this arm swallows every non-401/402/403/429
            // 4xx as green. The forward-compat rationale is sound (survive
            // model deprecation on a stale binary) but the blast radius is
            // wide — a real regression hides here. Keep it greppable in
            // Console.app so a recurring swallow is visible, not silent.
            logger.warning(
                "validate(\(provider.rawValue, privacy: .public)) treating HTTP \(status, privacy: .public) as auth-passed (Anthropic auth-before-payload) — non-401/402/403/429 4xx swallowed as .online"
            )
            return (.online, nil)
        default:
            // Everything else — notably 5xx provider outages — is treated as
            // transient `.unavailable` and therefore masked by a cached
            // `.online`. Deliberate: a provider outage self-resolves and is not
            // the user's fault (unlike 402); the next Run surfaces a clear
            // server error if it's still down. If a specific 5xx ever needs to
            // be *shown* (not masked), split it out here the way 402 is.
            return (.unavailable, .keyed(Self.V + "httpStatus",
                                          vars: ["provider": provider.displayName,
                                                 "status": String(status)]))
        }
    }

    /// Whether a Gemini 400 body is Google saying the key is not valid, in the
    /// two spellings `bristlenose/doctor.py` reads.
    static func geminiRejectsKey(_ body: String?) -> Bool {
        guard let body else { return false }
        return body.contains("API_KEY_INVALID") || body.contains("API key not valid")
    }

    /// Backtick-wrapped shell commands embedded in a status message, surfaced so
    /// the UI can render them as copyable monospace rows. Today only the Ollama
    /// messages embed commands (`ollama pull …`, `ollama serve`); cloud-provider
    /// messages carry no backticks → returns []. Pure; unit-tested.
    static func shellCommands(in message: String) -> [String] {
        var commands: [String] = []
        var rest = Substring(message)
        while let open = rest.firstIndex(of: "`") {
            let afterOpen = rest.index(after: open)
            guard let close = rest[afterOpen...].firstIndex(of: "`") else { break }
            let command = rest[afterOpen..<close]
                .trimmingCharacters(in: .whitespaces)
            if !command.isEmpty { commands.append(command) }
            rest = rest[rest.index(after: close)...]
        }
        return commands
    }

    // MARK: - Ollama probe

    /// HTTP-only Ollama detection. Mirrors `bristlenose/ollama.py`'s
    /// `validate_local_endpoint` but stays inside the Mac shell so this
    /// doesn't depend on the sidecar running. Beat 3b will deepen this
    /// (install method probe, model auto-pull, etc.); for now we want the
    /// dot to reflect "Ollama is reachable + has at least one model" so
    /// the user doesn't activate Ollama and then hit a confusing
    /// localhost:11434 connection error at pipeline-run time.
    private static func probeOllama(urlString: String) async -> (ProviderStatus, FailureMessage?) {
        let trimmed = urlString
            .trimmingCharacters(in: .whitespacesAndNewlines)
            .trimmingCharacters(in: CharacterSet(charactersIn: "/"))
        if trimmed.isEmpty {
            return (.notSetUp, .keyed(Self.V + "ollamaURLMissing"))
        }
        // Match bristlenose/ollama.py: strip trailing /v1 if present so we
        // can hit /api/tags directly.
        let base = trimmed.hasSuffix("/v1")
            ? String(trimmed.dropLast(3))
            : trimmed
        guard let url = URL(string: "\(base)/api/tags") else {
            return (.invalid, .keyed(Self.V + "ollamaURLInvalid"))
        }
        var req = URLRequest(url: url)
        req.httpMethod = "GET"
        do {
            let (data, response) = try await urlSession.data(for: req)
            guard let http = response as? HTTPURLResponse else {
                return (.unavailable, .keyed(Self.V + "ollamaNoResponse"))
            }
            guard (200...299).contains(http.statusCode) else {
                return (
                    .unavailable,
                    .keyed(Self.V + "ollamaHTTPError",
                           vars: ["status": String(http.statusCode)])
                )
            }
            // Parse models list — empty list means Ollama is up but has no
            // models pulled, which would also fail at run time.
            if let payload = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
               let models = payload["models"] as? [[String: Any]],
               !models.isEmpty
            {
                return (.online, nil)
            }
            return (
                .unavailable,
                .keyed(Self.V + "ollamaNoModels")
            )
        } catch let urlErr as URLError {
            logger.info(
                "probeOllama URLError \(urlErr.code.rawValue, privacy: .public)")
            return (
                .unavailable,
                .keyed(Self.V + "ollamaUnreachable", vars: ["url": base])
            )
        } catch {
            return (.unavailable, .keyed(Self.V + "ollamaProbeFailed"))
        }
    }

    // MARK: - Verdict cache
    //
    // Persists the last definitive validation result (`.online` / `.invalid` /
    // `.outOfCredit`) per provider, keyed by a hash of the credential. Lets the
    // Settings UI show last-known truth offline and survive an app relaunch
    // without a network round-trip. Failed observations (`.unavailable`,
    // `.checking`, `.notSetUp`) never write to the cache — they carry no
    // information about the credential's validity. `.outOfCredit` DOES write
    // (it's an observed negative, not a failed observation) and is sticky, so a
    // 402 followed by going offline falls back to amber, not a stale green. The
    // cache is the reason the user can activate a previously-valid Claude key at
    // a café with no Wi-Fi.
    //
    // **Why UserDefaults, not Keychain.** The cache stores a 64-bit SHA-256
    // prefix of the credential, plus a verdict ("ok" / "invalid"), plus a
    // timestamp. None of that is the credential itself — that lives in
    // Keychain via `KeychainHelper`. The 8-byte hash is a stable identity
    // ("is this the same key we last validated?"), preimage-resistant at
    // the relevant scale (4 providers × one user lifetime ≈ 4 hashes ever),
    // not a secret. Keychain would be over-engineering for this. The
    // exposure: a process running as the user can read the plist and
    // fingerprint which providers the user has configured + when keys
    // were last rotated. Documented as such in the security audit.

    /// UserDefaults instance backing the verdict cache. Production uses
    /// `.standard`; tests substitute an isolated suite via
    /// `LLMValidator.verdictStore = UserDefaults(suiteName: ...)!`.
    static var verdictStore: UserDefaults = .standard

    enum CachedVerdict: String {
        case ok
        case invalid
        /// Account out of credit (HTTP 402). Cached so it's sticky: after a 402
        /// a later network failure falls back to *this*, not a stale `.ok` —
        /// the credit-exhausted-then-offline path must not silently re-green.
        case outOfCredit

        /// Map a cached verdict back to a UI status.
        var status: ProviderStatus {
            switch self {
            case .ok: return .online
            case .invalid: return .invalid
            case .outOfCredit: return .outOfCredit
            }
        }
    }

    /// Bundle of "what does the cache know about this key right now."
    struct CacheEntry {
        let verdict: CachedVerdict
        let lastCheckedAt: Date
    }

    /// Last definitive verdict for `key` under `provider`, or `nil` if
    /// the cache is empty or the stored hash doesn't match this key
    /// (i.e. the user pasted a different key since the last check).
    static func cachedVerdict(
        provider: LLMProvider, key: String, azureConfig: AzureConfig? = nil
    ) -> CachedVerdict? {
        cachedEntry(provider: provider, key: key, azureConfig: azureConfig)?.verdict
    }

    /// Full cache entry including timestamp — used by the TTL gate in
    /// `revalidateAll` and the "Last verified" UI surfacing.
    static func cachedEntry(
        provider: LLMProvider, key: String, azureConfig: AzureConfig? = nil
    ) -> CacheEntry? {
        let trimmed = key.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return nil }
        let defaults = verdictStore
        guard let cachedHash = defaults.string(forKey: hashKey(provider)),
              cachedHash == identity(provider, trimmed, azureConfig),
              let raw = defaults.string(forKey: verdictKey(provider)),
              let verdict = CachedVerdict(rawValue: raw)
        else { return nil }
        let lastChecked: Date
        if let isoString = defaults.string(forKey: timestampKey(provider)),
           let parsed = ISO8601DateFormatter().date(from: isoString)
        {
            lastChecked = parsed
        } else {
            // Pre-existing cache entries written before the timestamp
            // field landed — treat as ancient so the TTL gate triggers
            // a fresh validation rather than trusting forever.
            lastChecked = .distantPast
        }
        return CacheEntry(verdict: verdict, lastCheckedAt: lastChecked)
    }

    /// True if the cache has a definitive verdict for this exact key
    /// AND that verdict is younger than `ttl` seconds. Used to skip
    /// background revalidation when the user is opening Settings rapidly
    /// (e.g. tweaking concurrency in another tab).
    static func cacheIsFresh(
        provider: LLMProvider, key: String, ttl: TimeInterval, azureConfig: AzureConfig? = nil
    ) -> Bool {
        guard let entry = cachedEntry(provider: provider, key: key, azureConfig: azureConfig)
        else { return false }
        return Date().timeIntervalSince(entry.lastCheckedAt) < ttl
    }

    /// Resolve the status to display from a fresh network observation plus
    /// whatever the cache already knows — the actual 402-masking decision,
    /// extracted from the Settings view so it's unit-testable (a view making a
    /// decision belongs in a testable helper). Pure.
    ///
    /// Rule: a transient `.unavailable` (a *failed* observation — timeout, no
    /// network, 429, 5xx) defers to a cached verdict if one exists — "offline
    /// survival," so a previously-good key keeps showing online at a café. Every
    /// other observed status is a *definitive* observation and wins outright —
    /// including `.outOfCredit`, so a fresh 402 shows amber THROUGH a cached
    /// green rather than being masked back to it.
    static func resolveStatus(
        observed: ProviderStatus, cached: CachedVerdict?
    ) -> ProviderStatus {
        if observed == .unavailable, let cached {
            return cached.status
        }
        return observed
    }

    /// The sentence to show beside the status `resolveStatus` chose, for the
    /// same observation and cache. Pure, and the one home of this rule: the
    /// Settings pane and `AzureScenarioFixture` both call it.
    ///
    /// - The status fell back to the cache (a transient failure): a cached
    ///   rejection shows the "revalidating" hint, anything else the network's
    ///   own sentence, so the user knows we tried.
    /// - Otherwise the observation's own sentence, except one. The `offline`
    ///   sentence says "Your key was fine", true only when an earlier check
    ///   said so. With no cached verdict (a key pasted with the network off, a
    ///   first launch offline) nobody has checked the key, so it gets a
    ///   sentence that claims nothing about it (c-offline, the owner's option B,
    ///   27 Nov 2026).
    static func explanation(
        observed: ProviderStatus, error: FailureMessage?, cached: CachedVerdict?
    ) -> FailureMessage? {
        if resolveStatus(observed: observed, cached: cached) != observed {
            return cached == .invalid ? .keyed("desktop.llmSettings.revalidating") : error
        }
        // `cached == nil` is implied today (a transient observation over a cache
        // takes the branch above) and states the rule rather than adding one.
        if cached == nil, error?.key == V + "offline" {
            return .keyed(Self.V + "offlineUnchecked")
        }
        return error
    }

    /// Persist the verdict for `key` under `provider`. No-op for non-definitive
    /// statuses — `.unavailable` from a transient network failure must not
    /// overwrite a previous `.online` verdict. `.online`, `.invalid`, and
    /// `.outOfCredit` are the three *definitive observations* that persist;
    /// `.outOfCredit` is sticky so a later transient failure can't re-green it.
    static func recordVerdict(
        provider: LLMProvider, key: String, status: ProviderStatus, azureConfig: AzureConfig? = nil
    ) {
        let trimmed = key.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return }
        let verdict: CachedVerdict?
        switch status {
        case .online: verdict = .ok
        case .invalid: verdict = .invalid
        case .outOfCredit: verdict = .outOfCredit
        default: verdict = nil
        }
        guard let verdict else { return }
        let defaults = verdictStore
        defaults.set(identity(provider, trimmed, azureConfig), forKey: hashKey(provider))
        defaults.set(verdict.rawValue, forKey: verdictKey(provider))
        defaults.set(ISO8601DateFormatter().string(from: Date()), forKey: timestampKey(provider))
    }

    /// Drop the cache for a provider — called when the key is cleared.
    static func clearCache(provider: LLMProvider) {
        let defaults = verdictStore
        defaults.removeObject(forKey: hashKey(provider))
        defaults.removeObject(forKey: verdictKey(provider))
        defaults.removeObject(forKey: timestampKey(provider))
    }

    /// What a cached verdict is about. For every provider but Azure that is the key. For Azure it
    /// is the key and the endpoint, deployment and API version the check was made against, so a
    /// mistyped host after one good check is a cache miss, not a masked green (design R9). With no
    /// config passed, the saved one is read, because callers outside Settings (the run's refusal
    /// record, the consent sheet) know only the provider and the key.
    private static func identity(
        _ provider: LLMProvider, _ trimmedKey: String, _ config: AzureConfig?
    ) -> String {
        guard provider == .azure else { return hash(trimmedKey) }
        let cfg = config ?? savedAzureConfig()
        let endpoint = cfg.endpoint.trimmingCharacters(in: .whitespacesAndNewlines)
            .trimmingCharacters(in: CharacterSet(charactersIn: "/"))
        let version = cfg.apiVersion.isEmpty ? "2024-10-21" : cfg.apiVersion
        let deployment = cfg.deployment.trimmingCharacters(in: .whitespacesAndNewlines)
        return hash([trimmedKey, endpoint, deployment, version].joined(separator: "\u{1F}"))
    }

    /// The saved Azure endpoint, deployment and API version as one opaque value, key
    /// left out: what a run is started against, compared again when it ends.
    static func savedAzureIdentity() -> String {
        identity(.azure, "", nil)
    }

    /// The Azure settings Settings has saved (the same `@AppStorage` keys).
    private static func savedAzureConfig() -> AzureConfig {
        let d = UserDefaults.standard
        return AzureConfig(
            endpoint: d.string(forKey: "azureEndpoint") ?? "",
            apiVersion: d.string(forKey: "azureAPIVersion") ?? "",
            deployment: d.string(forKey: "azureDeployment") ?? "")
    }

    private static func hashKey(_ provider: LLMProvider) -> String {
        "llmValidation_\(provider.rawValue)_keyHash"
    }

    private static func verdictKey(_ provider: LLMProvider) -> String {
        "llmValidation_\(provider.rawValue)_status"
    }

    private static func timestampKey(_ provider: LLMProvider) -> String {
        "llmValidation_\(provider.rawValue)_lastCheckedAt"
    }

    /// Truncated SHA-256 — we only need a stable identity for "is this the
    /// same key we last validated?" Storing 16 hex chars (8 bytes) is plenty
    /// for that (single-entry-per-provider cache, not a hash table) and
    /// avoids putting the full digest in UserDefaults.
    /// A fingerprint of a credential, not the credential: lets a caller ask "is
    /// this still the key it was?" (a refusal recorded against the key a run
    /// used, not whichever key Settings holds when the run exits).
    static func keyFingerprint(_ key: String) -> String {
        hash(key.trimmingCharacters(in: .whitespacesAndNewlines))
    }

    private static func hash(_ key: String) -> String {
        let digest = SHA256.hash(data: Data(key.utf8))
        return digest.prefix(8).map { String(format: "%02x", $0) }.joined()
    }

    // MARK: - Model download

    /// Aggregate progress across pull layers. Ollama's `/api/pull` emits
    /// per-layer totals; the caller sees a single 0…1 ratio so the
    /// progress bar doesn't reset between layers.
    struct PullProgress {
        let completedBytes: Int64
        let totalBytes: Int64
        let statusLine: String

        var ratio: Double {
            guard totalBytes > 0 else { return 0 }
            return min(1, Double(completedBytes) / Double(totalBytes))
        }
    }

    /// Stream `POST /api/pull` and report aggregated progress.
    /// Layers download serially in Ollama; we sum their totals and
    /// emit (sumCompleted, sumOfSeenTotals, currentStatusLine) per
    /// JSON line received. Cancellation propagates via task cancel.
    /// Throws on HTTP error or stream failure.
    static func pullModel(
        tag: String,
        baseURL: URL,
        session injected: URLSession? = nil,
        onProgress: @escaping @MainActor (PullProgress) -> Void
    ) async throws {
        // Strip trailing /v1 if user pasted the OpenAI-compat URL.
        let trimmed = baseURL.absoluteString
            .trimmingCharacters(in: .whitespacesAndNewlines)
            .trimmingCharacters(in: CharacterSet(charactersIn: "/"))
        let base = trimmed.hasSuffix("/v1") ? String(trimmed.dropLast(3)) : trimmed
        guard let pullURL = URL(string: "\(base)/api/pull") else {
            throw URLError(.badURL)
        }
        var req = URLRequest(url: pullURL)
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        let body: [String: Any] = ["model": tag, "stream": true]
        req.httpBody = try JSONSerialization.data(withJSONObject: body)
        // No timeout for the resource — model pulls take minutes. A session the
        // caller passed in is the caller's to invalidate.
        let session = injected ?? URLSession(configuration: .ephemeral)
        defer { if injected == nil { session.finishTasksAndInvalidate() } }

        let (bytes, response) = try await session.bytes(for: req)
        guard let http = response as? HTTPURLResponse,
              (200..<300).contains(http.statusCode)
        else {
            throw URLError(.badServerResponse)
        }

        // Per-digest layer accumulation: layers come in serially with
        // their own `total`/`completed` fields. Track the maximum
        // `completed` we've seen for each digest, then sum across.
        var seen: [String: (completed: Int64, total: Int64)] = [:]
        var lastStatus = "Starting download…"
        var lineBuffer: [UInt8] = []
        var finished = false

        /// One complete line of the stream. Once the 200 has gone out Ollama
        /// reports a failure (a full disk, an older daemon that does not know
        /// the model) as a `{"error": …}` line and ends the stream, so the
        /// loop used to finish normally and the pill read it as success (N163).
        func handle(_ line: [UInt8]) async throws {
            guard let event = try? JSONDecoder().decode(PullEvent.self, from: Data(line))
            else { return }
            if let failure = event.error, !failure.isEmpty {
                throw OllamaPullError(message: failure)
            }
            if let status = event.status {
                lastStatus = status
                if status == "success" { finished = true }
            }
            if let digest = event.digest, let total = event.total {
                let completed = event.completed ?? 0
                seen[digest] = (completed, total)
            }
            let sumCompleted = seen.values.reduce(0) { $0 + $1.completed }
            let sumTotal = seen.values.reduce(0) { $0 + $1.total }
            let snapshot = PullProgress(
                completedBytes: sumCompleted,
                totalBytes: sumTotal,
                statusLine: lastStatus)
            await MainActor.run { onProgress(snapshot) }
        }

        for try await byte in bytes {
            try Task.checkCancellation()
            if byte == 0x0A {  // newline
                if !lineBuffer.isEmpty {
                    try await handle(lineBuffer)
                    lineBuffer.removeAll(keepingCapacity: true)
                }
            } else {
                lineBuffer.append(byte)
            }
            // Defensive cap — abort on absurdly long lines.
            if lineBuffer.count > 65_536 {
                throw URLError(.cannotParseResponse)
            }
        }
        // A last line with no newline after it is still a line: the error that
        // ends a pull can be it.
        if !lineBuffer.isEmpty {
            try await handle(lineBuffer)
        }
        // Ollama ends a pull that worked with {"status":"success"}. A stream that
        // just stops (a daemon that exited, a proxy that cut it) is not a model
        // on disk, and would otherwise read as one.
        guard finished else { throw URLError(.badServerResponse) }
    }

    /// The daemon's own account of why a pull stopped, carried to the pill's
    /// generic failure (`OllamaDownloadModel.classify`). Its words are Ollama's,
    /// as every `Cause` message from the engine is. Not a `LocalizedError`: the
    /// sentence is the daemon's, passed through, never one of ours.
    struct OllamaPullError: Error, Equatable {
        let message: String
    }

    /// Subset of fields we read from each /api/pull stream line.
    private struct PullEvent: Decodable {
        let error: String?
        let status: String?
        let digest: String?
        let total: Int64?
        let completed: Int64?
    }
}
