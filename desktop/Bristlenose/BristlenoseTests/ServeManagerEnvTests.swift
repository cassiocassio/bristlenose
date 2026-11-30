import Testing
import Foundation
@testable import Bristlenose

/// Tests for BristlenoseShared.overlayAPIKeys — C3 credential injection path,
/// shared by both spawn sites (ServeManager serve + PipelineRunner run).
/// Uses InMemoryKeychain; no real macOS Keychain access.
///
/// Contract (post sandbox-walk #7 fix): only the active provider's key is
/// injected. Other providers' keys stay in Keychain untouched. Ollama
/// (active = "local") injects nothing — Ollama is keyless.
///
/// The `childEnvironment` wiring test is the real regression guard for this
/// slice: it proves the shared env factory injects the key, so BOTH spawn
/// sites (which route through `childEnvironment`) get it. The run path
/// historically forgot the overlay; the factory makes that un-forgettable.
///
/// In addition to that contract test, the invariant is protected
/// structurally: both spawn sites call `childEnvironment`, which always
/// injects the key, so there is no per-site line to forget (the bug this
/// slice fixed).
@Suite("BristlenoseShared.overlayAPIKeys")
@MainActor
struct ServeManagerEnvTests {

    /// Set the active-provider UserDefault for the duration of a test, then
    /// restore. Avoids cross-test pollution since `overlayAPIKeys` reads
    /// `UserDefaults.standard` directly.
    private func withActiveProvider<R>(_ value: String, _ body: () throws -> R) rethrows -> R {
        let key = "activeProvider"
        let prior = UserDefaults.standard.string(forKey: key)
        UserDefaults.standard.set(value, forKey: key)
        defer {
            if let prior { UserDefaults.standard.set(prior, forKey: key) }
            else { UserDefaults.standard.removeObject(forKey: key) }
        }
        return try body()
    }

    @Test func only_active_provider_key_is_injected() {
        let store = InMemoryKeychain()
        store.set(provider: "anthropic", value: "sk-ant-test-anthropic")
        store.set(provider: "openai", value: "sk-test-openai")

        var env: [String: String] = [:]
        withActiveProvider("anthropic") {
            BristlenoseShared.overlayAPIKeys(into: &env, using: store)
        }

        #expect(env["BRISTLENOSE_ANTHROPIC_API_KEY"] == "sk-ant-test-anthropic")
        // Inactive providers' keys must NOT be injected even when present.
        #expect(env["BRISTLENOSE_OPENAI_API_KEY"] == nil)
        #expect(env["BRISTLENOSE_AZURE_API_KEY"] == nil)
        #expect(env["BRISTLENOSE_GOOGLE_API_KEY"] == nil)
    }

    /// No active provider → the key overlay scopes to `pythonDefaultProvider`
    /// (the `?? Self.pythonDefaultProvider` branch). overlayPreferences injects
    /// no BRISTLENOSE_LLM_PROVIDER in this case, so Python falls back to its own
    /// config.py default; the key overlay MUST inject THAT provider's key or a
    /// defaulted run 404s on a missing/mismatched key. This proves the Swift
    /// code PATH uses the constant; tests/test_swift_python_contract.py proves
    /// the constant's VALUE still equals Python's default. Different failure
    /// modes — defence-in-depth, not duplication.
    @Test func no_active_provider_falls_back_to_python_default_key() {
        withIsolatedDefaults { defaults in
            // activeProvider deliberately unset on this isolated suite.
            let fallback = BristlenoseShared.pythonDefaultProvider
            let store = InMemoryKeychain()
            store.set(provider: fallback, value: "sk-default-fallback")
            // A non-default provider's key is present but must NOT leak in.
            store.set(provider: "openai", value: "sk-openai-should-not-leak")

            var env: [String: String] = [:]
            BristlenoseShared.overlayAPIKeys(into: &env, using: store, defaults: defaults)

            #expect(env["BRISTLENOSE_\(fallback.uppercased())_API_KEY"] == "sk-default-fallback")
            #expect(env["BRISTLENOSE_OPENAI_API_KEY"] == nil)
        }
    }

    @Test func ollama_active_injects_no_key() {
        let store = InMemoryKeychain()
        store.set(provider: "anthropic", value: "sk-ant-test-anthropic")

        var env: [String: String] = [:]
        withActiveProvider("local") {
            BristlenoseShared.overlayAPIKeys(into: &env, using: store)
        }

        let bristlenoseKeys = env.keys.filter { $0.hasPrefix("BRISTLENOSE_") && $0.hasSuffix("_API_KEY") }
        #expect(bristlenoseKeys.isEmpty)
    }

    @Test func empty_store_injects_nothing() {
        let store = InMemoryKeychain()
        var env: [String: String] = [:]

        withActiveProvider("anthropic") {
            BristlenoseShared.overlayAPIKeys(into: &env, using: store)
        }

        let bristlenoseKeys = env.keys.filter { $0.hasPrefix("BRISTLENOSE_") && $0.hasSuffix("_API_KEY") }
        #expect(bristlenoseKeys.isEmpty)
    }

    @Test func empty_string_value_is_skipped() {
        // InMemoryKeychain's get() rejects empty strings, but test the guard
        // explicitly — if the store implementation ever changes, the env var
        // must still not be set to an empty string.
        let store = InMemoryKeychain()
        store.set(provider: "anthropic", value: "")  // InMemoryKeychain returns nil for this

        var env: [String: String] = [:]
        withActiveProvider("anthropic") {
            BristlenoseShared.overlayAPIKeys(into: &env, using: store)
        }

        #expect(env["BRISTLENOSE_ANTHROPIC_API_KEY"] == nil)
    }

    @Test func round_trip_preserves_exact_value() {
        let weirdValue = "sk-ant-api03-" + String(repeating: "A", count: 95)
        let store = InMemoryKeychain()
        store.set(provider: "anthropic", value: weirdValue)

        var env: [String: String] = [:]
        withActiveProvider("anthropic") {
            BristlenoseShared.overlayAPIKeys(into: &env, using: store)
        }

        #expect(env["BRISTLENOSE_ANTHROPIC_API_KEY"] == weirdValue)
    }

    @Test func existing_env_preserved() {
        let store = InMemoryKeychain()
        store.set(provider: "anthropic", value: "sk-ant-from-keychain")

        var env: [String: String] = ["PATH": "/usr/bin", "HOME": "/tmp/fake"]
        withActiveProvider("anthropic") {
            BristlenoseShared.overlayAPIKeys(into: &env, using: store)
        }

        #expect(env["PATH"] == "/usr/bin")
        #expect(env["HOME"] == "/tmp/fake")
        #expect(env["BRISTLENOSE_ANTHROPIC_API_KEY"] == "sk-ant-from-keychain")
    }

    /// Wiring guard: the shared env factory injects the active provider's key.
    /// This is what makes BOTH spawn sites correct — they route through
    /// `childEnvironment`, so neither can forget the overlay. The run path
    /// previously omitted it, breaking `bristlenose run` under App Sandbox.
    /// Uses `.devSidecar` mode: sslEnvironment/bundledBinaryEnvironment return
    /// empty for non-bundled modes, so no real bundle resources are needed.
    @Test func childEnvironment_injects_active_provider_key() {
        let store = InMemoryKeychain()
        store.set(provider: "anthropic", value: "sk-ant-from-keychain")
        let mode = SidecarMode.devSidecar(path: URL(fileURLWithPath: "/tmp/fake-bristlenose"))

        let env = withActiveProvider("anthropic") {
            BristlenoseShared.childEnvironment(for: mode, store: store)
        }

        // The key the run path used to miss.
        #expect(env["BRISTLENOSE_ANTHROPIC_API_KEY"] == "sk-ant-from-keychain")
        // And the parent-death handshake every desktop-spawned child needs.
        #expect(env["_BRISTLENOSE_HOSTED_BY_DESKTOP"] == "1")
    }

    /// The pipeline is told what language the app is displaying.
    ///
    /// Without it, section and theme names come back in whatever the model
    /// picks — measured as English over Spanish quotes on every pass of every
    /// provider (`experiments/generated-language/FINDINGS.md`). The CLI has read
    /// `BRISTLENOSE_LANG` since it grew a `--lang` flag; the app simply never
    /// set it, so a run started from the Mac generated in nobody's language.
    ///
    /// Asserted through `childEnvironment` rather than at the two spawn sites,
    /// for the same reason as the provider key above: both route through the
    /// factory, so neither can forget it.
    @Test func childEnvironment_passes_the_ui_language_to_the_pipeline() {
        let mode = SidecarMode.devSidecar(path: URL(fileURLWithPath: "/tmp/fake-bristlenose"))
        let defaults = UserDefaults.standard
        let before = defaults.string(forKey: "language")
        defer {
            if let before { defaults.set(before, forKey: "language") }
            else { defaults.removeObject(forKey: "language") }
        }

        defaults.set("es", forKey: "language")
        var env = BristlenoseShared.childEnvironment(for: mode, store: InMemoryKeychain())
        #expect(env["BRISTLENOSE_LANG"] == "es")

        // A picker value that is not a supported locale must not reach the
        // pipeline, or it asks the model to write in a language we cannot name.
        defaults.set("kl", forKey: "language")
        env = BristlenoseShared.childEnvironment(for: mode, store: InMemoryKeychain())
        #expect(env["BRISTLENOSE_LANG"] == "en")

        // Never absent: an unset variable and an English one must be
        // distinguishable, because the pipeline treats English as "send no
        // instruction" and absence as the same thing only by accident.
        defaults.removeObject(forKey: "language")
        env = BristlenoseShared.childEnvironment(for: mode, store: InMemoryKeychain())
        #expect(env["BRISTLENOSE_LANG"] != nil)
        #expect(I18n.supportedLocales.contains(env["BRISTLENOSE_LANG"] ?? ""))
    }

    /// Keyless provider through the factory injects no key (local-only users
    /// trigger no Keychain access — the "loudest possible local-only failure"
    /// the single-provider scoping was designed to avoid).
    @Test func childEnvironment_keyless_provider_injects_no_key() {
        let store = InMemoryKeychain()
        store.set(provider: "anthropic", value: "sk-ant-from-keychain")
        let mode = SidecarMode.devSidecar(path: URL(fileURLWithPath: "/tmp/fake-bristlenose"))

        let env = withActiveProvider("local") {
            BristlenoseShared.childEnvironment(for: mode, store: store)
        }

        let bristlenoseKeys = env.keys.filter { $0.hasPrefix("BRISTLENOSE_") && $0.hasSuffix("_API_KEY") }
        #expect(bristlenoseKeys.isEmpty)
    }

    /// The desktop presentation themes are activated through the shared factory:
    /// `data-platform="desktop"` (rendered from BRISTLENOSE_PLATFORM by app.py)
    /// gates the SF Pro type scale, and the colour palette is injected as
    /// BRISTLENOSE_PALETTE (canonical; was BRISTLENOSE_COLOR_THEME before
    /// 5b997d26), defaulting to "default" so Edo stays opt-in.
    /// Without the platform var the native type system ships dark.
    @Test func childEnvironment_activates_desktop_presentation_themes() {
        // childEnvironment reads UserDefaults.standard directly, so isolate the
        // palette pref to exercise the default path (the test host is the app,
        // where a pulldown-set palette would otherwise leak in). Restored after.
        let defaults = UserDefaults.standard
        let savedPalette = defaults.string(forKey: "palette")
        defaults.removeObject(forKey: "palette")
        defer { if let savedPalette { defaults.set(savedPalette, forKey: "palette") } }

        let mode = SidecarMode.devSidecar(path: URL(fileURLWithPath: "/tmp/fake-bristlenose"))
        let env = BristlenoseShared.childEnvironment(for: mode, store: InMemoryKeychain())
        #expect(env["BRISTLENOSE_PLATFORM"] == "desktop")
        #expect(env["BRISTLENOSE_PALETTE"] == "default")
    }

    /// The sandboxed bundled sidecar is told its Foundation home is the
    /// container. Without it, an inherited child resolves `NSHomeDirectory()` to
    /// the real home and a framework caching there (Apple Vision's model cache)
    /// is refused, failing with no error (`foundationHomeEnvironment`'s doc).
    @Test func foundationHome_is_the_container_for_the_bundled_sidecar_only() {
        let container = "/Users/someone/Library/Containers/app.bristlenose/Data"
        let bundled = SidecarMode.bundled(path: URL(fileURLWithPath: "/Applications/B.app/Contents/Resources/bristlenose-sidecar/bristlenose-sidecar"))

        #expect(BristlenoseShared.foundationHomeEnvironment(for: bundled, hostHome: container)
                == ["CFFIXED_USER_HOME": container])
        // An unsandboxed host already hands the child the real home: nothing to fix.
        #expect(BristlenoseShared.foundationHomeEnvironment(for: bundled, hostHome: "/Users/someone").isEmpty)
        // A dev sidecar is the developer's own interpreter, not our inherited child.
        let dev = SidecarMode.devSidecar(path: URL(fileURLWithPath: "/tmp/fake-bristlenose"))
        #expect(BristlenoseShared.foundationHomeEnvironment(for: dev, hostHome: container).isEmpty)
        #expect(BristlenoseShared.foundationHomeEnvironment(for: .external(port: 8150), hostHome: container).isEmpty)
    }

    /// Wired through `childEnvironment`, so both spawn sites (serve and run) get
    /// it. The host home is injected, so this bites on CI too, whose unsigned
    /// test host is not sandboxed.
    @Test func childEnvironment_points_foundation_home_at_the_container() {
        let bundled = SidecarMode.bundled(path: URL(fileURLWithPath: "/Applications/B.app/Contents/Resources/bristlenose-sidecar/bristlenose-sidecar"))
        let container = "/Users/someone/Library/Containers/app.bristlenose/Data"
        let env = BristlenoseShared.childEnvironment(for: bundled, store: InMemoryKeychain(), hostHome: container)
        #expect(env["CFFIXED_USER_HOME"] == container)
        let unsandboxed = BristlenoseShared.childEnvironment(for: bundled, store: InMemoryKeychain(), hostHome: "/Users/someone")
        #expect(unsandboxed["CFFIXED_USER_HOME"] == nil)
    }

    /// Typography opt-out rides overlayPreferences: default "sf" injects nothing
    /// (the server's implicit default is SF Pro), "inter" injects the var so
    /// app.py emits data-typography="inter" and the desktop app shows Inter.
    @Test func overlayPreferences_injects_typography_only_when_inter() {
        withIsolatedDefaults { defaults in
            var env: [String: String] = [:]
            defaults.set("sf", forKey: "typography")
            BristlenoseShared.overlayPreferences(into: &env, defaults: defaults)
            #expect(env["BRISTLENOSE_TYPOGRAPHY"] == nil)

            defaults.set("inter", forKey: "typography")
            BristlenoseShared.overlayPreferences(into: &env, defaults: defaults)
            #expect(env["BRISTLENOSE_TYPOGRAPHY"] == "inter")
        }
    }

    /// The Mac sidecar carries MLX only, so only `mlx` is exported: a stored
    /// `faster-whisper` (an older build, or the macOS 15-25 pane) would make every
    /// run fail with no control left to undo it.
    @Test func overlayPreferences_exports_only_mlx_as_the_whisper_backend() {
        withIsolatedDefaults { defaults in
            for (stored, exported) in [("auto", nil), ("faster-whisper", nil), ("mlx", "mlx")] as [(String, String?)] {
                var env: [String: String] = [:]
                defaults.set(stored, forKey: "whisperBackend")
                BristlenoseShared.overlayPreferences(into: &env, defaults: defaults)
                #expect(env["BRISTLENOSE_WHISPER_BACKEND"] == exported, "stored \(stored)")
            }
        }
    }

    /// Screen text (the Screens lens) follows Read shared screens, which is on by
    /// default — and is ALWAYS stated: off is an explicit "0", because that is
    /// what tells the server to delete what it read (unset means the CLI default
    /// and deletes nothing). Diagnostics has nothing to do with it any more.
    @Test func overlayPreferences_states_screen_text_from_its_own_preference() {
        withIsolatedDefaults { defaults in
            var env: [String: String] = [:]
            BristlenoseShared.overlayPreferences(into: &env, defaults: defaults)
            #expect(env["BRISTLENOSE_SCREEN_TEXT"] == "1", "on by default")
            // What a spawn records is read off the env it was given — the same
            // answer, so the restart fan-out keys on what the serve really got.
            #expect(ServeManager.readsScreens(env))

            defaults.set(false, forKey: ScreenTextPreference.key)
            BristlenoseShared.overlayPreferences(into: &env, defaults: defaults)
            #expect(env["BRISTLENOSE_SCREEN_TEXT"] == "0", "off must be said, not left unset")
            #expect(ServeManager.readsScreens(env) == false)

            // Diagnostics no longer reaches the sidecar this way, in either direction.
            defaults.set(true, forKey: DiagnosticsPreference.key)
            BristlenoseShared.overlayPreferences(into: &env, defaults: defaults)
            #expect(env["BRISTLENOSE_SCREEN_TEXT"] == "0")
            defaults.set(true, forKey: ScreenTextPreference.key)
            defaults.set(false, forKey: DiagnosticsPreference.key)
            BristlenoseShared.overlayPreferences(into: &env, defaults: defaults)
            #expect(env["BRISTLENOSE_SCREEN_TEXT"] == "1")
        }
    }

    /// The TRANSCRIPTION language rides overlayPreferences, and only when the
    /// picker is set: unset means "let Whisper detect", which is a real third
    /// state rather than a default.
    ///
    /// This test used to assert the same only-when-set rule for
    /// `BRISTLENOSE_LANG` as well, and that contract was deliberately broken
    /// rather than deleted. It was right while the UI locale's only consumer
    /// was the server-rendered status page, where absence and "en" mean the
    /// same thing. The pipeline is a second consumer that cannot read absence
    /// that way — it generates section and theme names in that language — and
    /// on a fresh install the picker key is unset while the app may well be
    /// rendering German. `BRISTLENOSE_LANG` therefore moved to
    /// `childEnvironment`, unconditional, and is asserted by
    /// `childEnvironment_passes_the_ui_language_to_the_pipeline`.
    /// **The transcription language is never derived from the UI preference.**
    ///
    /// This test asserted the opposite until 22 Sep 2026 — a `pt-BR` interface
    /// injected `BRISTLENOSE_WHISPER_LANGUAGE=pt-BR` — and the assertion was
    /// correct about the code and wrong about the product. The UI language is a
    /// property of the reader; the spoken language is a property of the
    /// recording. Coupling them meant an English interface PINNED Whisper to
    /// English, so a UK study with Polish or Nepali participants was decoded
    /// under an English assumption, and a researcher whose Mac is set to a
    /// language we do not render got the English fallback applied twice: once
    /// correctly, to the chrome, and once wrongly, to the audio.
    ///
    /// `whisper_language` now defaults to `"auto"` in `config.py`, so injecting
    /// nothing means per-file detection — which is also the only setting that
    /// handles a mixed-language study. The escape hatch is `--whisper-language`.
    ///
    /// Mutation proof: restore the `if let lang = …, lang != "en"` block in
    /// `overlayPreferences` and the `pt-BR` case below goes red.
    @Test func overlayPreferences_never_derives_whisper_language_from_the_ui() {
        withIsolatedDefaults { defaults in
            var env: [String: String] = [:]
            BristlenoseShared.overlayPreferences(into: &env, defaults: defaults)
            #expect(env["BRISTLENOSE_WHISPER_LANGUAGE"] == nil)
            #expect(env["BRISTLENOSE_LANG"] == nil, "the UI locale is childEnvironment's now")

            for uiLanguage in ["en", "pt-BR", "ja"] {
                defaults.set(uiLanguage, forKey: "language")
                env = [:]
                BristlenoseShared.overlayPreferences(into: &env, defaults: defaults)
                #expect(
                    env["BRISTLENOSE_WHISPER_LANGUAGE"] == nil,
                    "a \(uiLanguage) interface must not tell Whisper the audio is \(uiLanguage)"
                )
            }
        }
    }

    // MARK: - overlayPreferences provider+model coherence (Defect M invariant)

    /// Isolated UserDefaults suite for overlayPreferences tests — avoids
    /// polluting `.standard` and gives each test a clean slate.
    private func withIsolatedDefaults(_ body: (UserDefaults) -> Void) {
        let name = "ServeManagerEnvTests-\(UUID().uuidString)"
        let suite = UserDefaults(suiteName: name)!
        defer { suite.removePersistentDomain(forName: name) }
        body(suite)
    }

    /// The active provider and a matching model are injected TOGETHER, from the
    /// per-provider `llmModel_<provider>` key. This is the activation-persistence
    /// invariant: a chosen provider reaches the env overlay with a coherent
    /// model, so `bristlenose run` analyses with the provider+model the user
    /// actually selected.
    @Test func overlayPreferences_injects_provider_and_matching_model_together() {
        withIsolatedDefaults { defaults in
            defaults.set("openai", forKey: "activeProvider")
            defaults.set("gpt-4o-mini", forKey: "llmModel_openai")
            var env: [String: String] = [:]
            BristlenoseShared.overlayPreferences(into: &env, defaults: defaults)
            #expect(env["BRISTLENOSE_LLM_PROVIDER"] == "openai")
            #expect(env["BRISTLENOSE_LLM_MODEL"] == "gpt-4o-mini")
        }
    }

    /// Defect M invariant: NEVER a model without a provider. With no active
    /// provider, inject NEITHER and let Python default both coherently — not a
    /// bare global model that would mismatch Python's default provider (the
    /// gpt-4o-rejected-by-Anthropic 404 this branch was opened to fix).
    @Test func overlayPreferences_no_active_provider_injects_neither() {
        withIsolatedDefaults { defaults in
            defaults.set("gpt-4o", forKey: "llmModel")  // stale global model, no provider
            var env: [String: String] = [:]
            BristlenoseShared.overlayPreferences(into: &env, defaults: defaults)
            #expect(env["BRISTLENOSE_LLM_PROVIDER"] == nil)
            #expect(env["BRISTLENOSE_LLM_MODEL"] == nil)
        }
    }

    /// Provider set, no per-provider model → model falls back to the provider's
    /// built-in default. Still a coherent provider+model pair (never one without
    /// the other).
    @Test func overlayPreferences_provider_without_per_provider_model_uses_default() {
        withIsolatedDefaults { defaults in
            defaults.set("anthropic", forKey: "activeProvider")
            var env: [String: String] = [:]
            BristlenoseShared.overlayPreferences(into: &env, defaults: defaults)
            #expect(env["BRISTLENOSE_LLM_PROVIDER"] == "anthropic")
            #expect(env["BRISTLENOSE_LLM_MODEL"] == LLMProvider.claude.defaultModel)
        }
    }

    /// Ollama (`local`) execution reads `local_model` (BRISTLENOSE_LOCAL_MODEL),
    /// NOT cloud `llm_model` (BRISTLENOSE_LLM_MODEL) — see bristlenose/config.py.
    /// The resolved model must land on the local axis, or the user's picked
    /// Ollama model is silently dropped and the pipeline falls back to the
    /// `local_model` default (llama3.2:3b in Jun 2026, which was too small for
    /// structured output and 100%-failed topic segmentation).
    @Test func overlayPreferences_local_provider_routes_model_to_local_axis() {
        withIsolatedDefaults { defaults in
            defaults.set("local", forKey: "activeProvider")
            defaults.set("gemma4:31b", forKey: "llmModel_local")
            var env: [String: String] = [:]
            BristlenoseShared.overlayPreferences(into: &env, defaults: defaults)
            #expect(env["BRISTLENOSE_LLM_PROVIDER"] == "local")
            #expect(env["BRISTLENOSE_LOCAL_MODEL"] == "gemma4:31b")
            // The cloud axis must NOT carry the Ollama model.
            #expect(env["BRISTLENOSE_LLM_MODEL"] == nil)
        }
    }

    // MARK: - resolvedProviderModel (shared source of truth)

    /// `resolvedProviderModel` is the single source overlayPreferences and
    /// hostResolutionTrace both read, so the env vars and the ledger line can't
    /// disagree about what was injected — a disagreement there would be the
    /// trace LYING about the 8 Jun 404, the one thing it exists to expose.
    @Test func resolvedProviderModel_matches_what_overlayPreferences_injects() {
        withIsolatedDefaults { defaults in
            defaults.set("openai", forKey: "activeProvider")
            defaults.set("gpt-4o-mini", forKey: "llmModel_openai")
            let resolved = BristlenoseShared.resolvedProviderModel(defaults: defaults)
            var env: [String: String] = [:]
            BristlenoseShared.overlayPreferences(into: &env, defaults: defaults)
            #expect(resolved.provider == env["BRISTLENOSE_LLM_PROVIDER"])
            #expect(resolved.model == env["BRISTLENOSE_LLM_MODEL"])
        }
    }

    @Test func resolvedProviderModel_no_provider_resolves_neither() {
        withIsolatedDefaults { defaults in
            defaults.set("gpt-4o", forKey: "llmModel")  // stale global, no provider
            let resolved = BristlenoseShared.resolvedProviderModel(defaults: defaults)
            #expect(resolved.provider == nil)
            #expect(resolved.model == nil)
        }
    }

    // MARK: - hostResolutionTrace (cross-seam ledger)

    /// The host emits a `step=host-defaults` ledger line naming the provider and
    /// model it resolved, plus `key=present` when the active provider's key is in
    /// Keychain. Provider/model NAMES are not secret; only the key value is
    /// withheld (reported as present/absent).
    @Test func hostResolutionTrace_reports_provider_model_and_key_present() {
        withIsolatedDefaults { defaults in
            defaults.set("openai", forKey: "activeProvider")
            defaults.set("gpt-4o-mini", forKey: "llmModel_openai")
            let store = InMemoryKeychain()
            store.set(provider: "openai", value: "sk-test-openai")
            let lines = BristlenoseShared.hostResolutionTrace(
                defaults: defaults, store: store
            )
            #expect(lines.count == 1)
            let line = lines[0]
            #expect(line.contains("step=host-defaults"))
            #expect(line.contains("activeProvider='openai'"))
            #expect(line.contains("model='gpt-4o-mini'"))
            #expect(line.contains("key=present"))
            // SECURITY: the key VALUE must never appear (env var is ps -E-visible).
            #expect(!line.contains("sk-test-openai"))
        }
    }

    /// No key in Keychain for the active cloud provider → `key=absent` (still no
    /// secret leaked, and the absence is exactly what a 401/"add a key" failure
    /// would want to confirm in the log).
    @Test func hostResolutionTrace_reports_key_absent_when_missing() {
        withIsolatedDefaults { defaults in
            defaults.set("anthropic", forKey: "activeProvider")
            let store = InMemoryKeychain()  // empty
            let lines = BristlenoseShared.hostResolutionTrace(
                defaults: defaults, store: store
            )
            #expect(lines[0].contains("key=absent"))
        }
    }

    /// Keyless provider (local/Ollama) → `key=keyless`, never a Keychain miss
    /// dressed up as `absent`.
    @Test func hostResolutionTrace_reports_keyless_for_local() {
        withIsolatedDefaults { defaults in
            defaults.set("local", forKey: "activeProvider")
            let store = InMemoryKeychain()
            let lines = BristlenoseShared.hostResolutionTrace(
                defaults: defaults, store: store
            )
            #expect(lines[0].contains("activeProvider='local'"))
            #expect(lines[0].contains("key=keyless"))
        }
    }

    /// No active provider → activeProvider=nil but effectiveProvider names
    /// Python's default, and key presence is judged against THAT (the
    /// defaulted-run path the 404 came through).
    @Test func hostResolutionTrace_no_provider_uses_python_default() {
        withIsolatedDefaults { defaults in
            let store = InMemoryKeychain()
            store.set(
                provider: BristlenoseShared.pythonDefaultProvider,
                value: "sk-default"
            )
            let lines = BristlenoseShared.hostResolutionTrace(
                defaults: defaults, store: store
            )
            #expect(lines[0].contains("activeProvider=nil"))
            #expect(lines[0].contains(
                "effectiveProvider='\(BristlenoseShared.pythonDefaultProvider)'"
            ))
            #expect(lines[0].contains("key=present"))
        }
    }

    /// The shared env factory injects the cross-seam trace env var, so BOTH
    /// spawn sites carry it (structural guarantee, same as the API-key overlay).
    @Test func childEnvironment_injects_host_resolution_trace() {
        let store = InMemoryKeychain()
        store.set(provider: "anthropic", value: "sk-ant-from-keychain")
        let mode = SidecarMode.devSidecar(path: URL(fileURLWithPath: "/tmp/fake-bristlenose"))
        let env = withActiveProvider("anthropic") {
            BristlenoseShared.childEnvironment(for: mode, store: store)
        }
        let trace = env["_BRISTLENOSE_HOST_RESOLUTION_TRACE"]
        #expect(trace != nil)
        #expect(trace?.contains("step=host-defaults") == true)
        #expect(trace?.contains("activeProvider='anthropic'") == true)
        #expect(trace?.contains("sk-ant-from-keychain") == false)
    }
}
