import Foundation

/// Which Whisper model a run uses, and whether this build lets anyone choose.
///
/// **The App Store build (and TestFlight, the same build) offers one model,
/// `large-v3-turbo`** (owner, 8 Dec 2026). It is the Background Assets pack's
/// one model by design, and the only one we offer there: no picker, and a value
/// stored by an earlier build that had one is ignored, so it can neither pick a
/// smaller model nor send the sidecar to Hugging Face for one. The
/// Developer-ID `.dmg` and local Debug builds keep the choice (Settings ▸
/// Transcription, the macOS 26+ rows behind Diagnostics).
///
/// Every reader that decides what a run uses goes through `effective`. The
/// only raw readers are the DMG/Debug picker's binding and `overlayPreferences`
/// asking whether anything is stored. `docs/design-whisper-delivery.md` §1 and
/// §11 D16.
///
/// Its own predicate, not `DiagnosticsPreference.isAvailable`: Diagnostics may
/// return to the store build, and the picker must not come back with it.
/// Interim model picker default: fix, don't grow
/// (docs/design-pluggable-llm-routing.md §Interim model pickers).
enum WhisperModelPreference {
    static let key = "whisperModel"
    /// The Background Assets pack's model, and the default everywhere.
    static let packModel = "large-v3-turbo"

    /// The channel test is `exposesDebugTools`: the store build is
    /// `.appStoreOrTestFlight`, so this is false there and nowhere else.
    nonisolated static func isOffered(_ channel: DistributionChannel = .current) -> Bool {
        channel.exposesDebugTools
    }

    /// The model a run uses: the pack's model on the store build, otherwise the
    /// stored choice, or the pack's model when none is stored.
    nonisolated static func effective(
        _ defaults: UserDefaults = .standard, channel: DistributionChannel = .current
    ) -> String {
        guard isOffered(channel) else { return packModel }
        return defaults.string(forKey: key) ?? packModel
    }
}
