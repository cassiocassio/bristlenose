import Foundation
import Testing
@testable import Bristlenose

/// A ChatGPT key at its own spend limit is told apart from an empty account on every
/// Mac surface (owner-approved wording, 5 Dec 2026). The run treats both as out of
/// credit; the words and the button differ, because adding credit to the account does
/// not lift a key's "Monthly spend limit". Python's side: `tests/test_key_spend_limit.py`.
@MainActor
@Suite("Key spend limit")
struct KeySpendLimitTests {

    /// The shipped English, so the assertions are on words, not on keys.
    private func english() -> I18n {
        let locales = URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent().deletingLastPathComponent()
            .deletingLastPathComponent().deletingLastPathComponent()
            .appendingPathComponent("bristlenose/locales")
        let i18n = I18n()
        i18n.configure(localesDirectory: locales)
        i18n.setLocale("en")
        return i18n
    }

    // MARK: - The run's failure (events log, relaunch path)

    private func failedState(cause: String) -> PipelineState? {
        let dir = URL(fileURLWithPath: NSTemporaryDirectory())
            .appendingPathComponent("ksl-\(UUID().uuidString)")
        try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: dir) }
        let lines = [
            #"{"schema_version":1,"ts":"2026-12-05T09:00:00Z","event":"run_started","run_id":"01H","kind":"run","started_at":"2026-12-05T09:00:00Z","process":{"pid":1,"start_time":"2026-12-05T09:00:00Z","hostname":"h","user":"u","bristlenose_version":"0","python_version":"3","os":"x"}}"#,
            #"{"schema_version":1,"ts":"2026-12-05T09:05:00Z","event":"run_failed","run_id":"01H","kind":"run","started_at":"2026-12-05T09:00:00Z","ended_at":"2026-12-05T09:05:00Z","outcome":"failed","cause":"# + cause + "}",
        ]
        let url = dir.appendingPathComponent(EventLogReader.filename)
        try? (lines.joined(separator: "\n") + "\n").data(using: .utf8)?.write(to: url)
        return EventLogReader.deriveState(
            eventsURL: url, pidURL: dir.appendingPathComponent(EventLogReader.pidFilename),
            stagesComplete: [])
    }

    @Test func aRecordedKeyLimitReadsAsTheKeysSentence() {
        let state = failedState(cause:
            #"{"category":"out_of_credit","message":"quote_extraction failed: RateLimitError on openai","provider":"openai","key_spend_limit":true}"#)
        guard case .failed(let summary, let category) = state else {
            Issue.record("expected .failed, got \(String(describing: state))"); return
        }
        #expect(category == .outOfCredit, "out of credit as far as the run is concerned")
        #expect(summary.isKeySpendLimit)
        #expect(summary.vars["provider"] == "ChatGPT")
        #expect(summary.english == "Your ChatGPT key reached its spend limit.")
    }

    @Test func anEmptyAccountKeepsItsOwnWords() {
        let state = failedState(cause:
            #"{"category":"out_of_credit","message":"quote_extraction failed: RateLimitError on openai","provider":"openai"}"#)
        guard case .failed(let summary, _) = state else {
            Issue.record("expected .failed"); return
        }
        #expect(!summary.isKeySpendLimit)
    }

    @Test func theLiveSummaryAgreesWithTheRelaunchedOne() {
        let live = PipelineRunner.failureSummary(
            category: .outOfCredit, message: "x", provider: .chatGPT, keySpendLimit: true)
        #expect(live.isKeySpendLimit)
        #expect(!PipelineRunner.failureSummary(
            category: .outOfCredit, message: "x", provider: .chatGPT).isKeySpendLimit)
        // Only out of credit can be a key's limit.
        #expect(!PipelineRunner.failureSummary(
            category: .quota, message: "x", provider: .chatGPT, keySpendLimit: true).isKeySpendLimit)
    }

    // MARK: - The key check's sentence (stderr: it exits before the run opens)

    @Test func theKeyChecksSentenceIsOutOfCreditAndSaysSo() {
        let lines = ["Your ChatGPT key has reached its spend limit.",
                     "Raise the limit at https://platform.openai.com/api-keys, or use another key, and re-run."]
        #expect(PipelineRunner.categoriseFailure(lines: lines, exitStatus: 2, provider: .chatGPT)
                == .outOfCredit, "its \"limit\" must not reach the rate-limit arm")
        #expect(PipelineRunner.tailSaysKeySpendLimit(lines))
        #expect(!PipelineRunner.tailSaysKeySpendLimit(
            ["Your ChatGPT account has no API credit available."]))
    }

    // MARK: - The sidebar row and the popover's label

    @Test func theRowNamesTheKey() {
        let i18n = english()
        let msg = FailureMessage.keySpendLimit(providerName: "ChatGPT")!
        #expect(SidebarSubtitleText.failedText(
            category: .outOfCredit, provider: "ChatGPT", messageKey: msg.key, i18n: i18n)
            == "ChatGPT key at its spend limit")
        #expect(SidebarSubtitleText.failedText(
            category: .outOfCredit, provider: nil, messageKey: msg.key, i18n: i18n)
            == "Spend limit reached")
        #expect(SidebarSubtitleText.failedText(
            category: .outOfCredit, provider: "ChatGPT", messageKey: nil, i18n: i18n)
            == "ChatGPT out of credit", "an empty account keeps its row")
    }

    @Test func withoutAProviderThereIsNoKeySentence() {
        #expect(FailureMessage.keySpendLimit(providerName: nil) == nil)
    }

    // MARK: - The pill

    @Test func theSidecarAndReportKindLightsItsOwnCondition() {
        #expect(ProviderProblemCondition.fromLLMFailureKind("key_spend_limit") == .keySpendLimit)
        #expect(ProviderProblemCondition.fromRun(
            category: .outOfCredit, structured: true, keySpendLimit: true) == .keySpendLimit)
        #expect(ProviderProblemCondition.fromRun(
            category: .outOfCredit, structured: false, keySpendLimit: false) == .outOfCredit)
    }

    @Test func itIsHeldToTheOutOfCreditVerdict() {
        #expect(ProviderProblemCondition.keySpendLimit.verdict == .outOfCredit)
        let r = ProviderProblemRecord(provider: "openai", condition: .keySpendLimit,
                                      firstSeen: Date(), lastRefusal: Date(), dismissed: false)
        // ChatGPT's free key check answers 200 for a key at its limit (5 Dec 2026):
        // a good check there is not a cure.
        #expect(ProviderProblemRules.holds(r, verdictForItsKey: .ok, settingsCheckSeesCredit: false))
        #expect(ProviderProblemRules.holds(r, verdictForItsKey: .outOfCredit))
        #expect(!ProviderProblemRules.holds(r, verdictForItsKey: nil))
    }

    @Test func itsWordsAndButtonSendTheResearcherToTheKey() {
        let p = ProviderProblemPresentation(condition: .keySpendLimit)
        #expect(p.kind == .warning)
        #expect(p.pillKey == "desktop.providerProblem.keySpendLimit.pill")
        #expect(p.titleKey == "desktop.providerProblem.keySpendLimit.title")
        #expect(p.bodyKey == "desktop.providerProblem.keySpendLimit.body")
        #expect(p.actions == [.switchProvider, .raiseLimit], "Raise limit is the default, not Add funds")
        #expect(!p.usesPrintfProviderFormat)
        let i18n = english()
        #expect(p.pillText(provider: "ChatGPT", i18n: i18n) == "ChatGPT · spend limit reached")
        #expect(p.title(provider: "ChatGPT", i18n: i18n) == "Your ChatGPT key reached its spend limit")
        #expect(LLMProvider.chatGPT.links.console?.absoluteString == "https://platform.openai.com/api-keys")
    }

    @Test func theAutoCodeRowAndSentence() {
        let line = AutoCodeEndedLine(
            outcome: .failed, failureKind: "key_spend_limit", frameworkID: "uxr",
            title: "Bristlenose UXR Codebook", processed: 48, total: 112,
            key: "uxr|2026-12-05T10:00:00|failed")
        #expect(line.failureSentenceKey == "common.codebook.autocodeFailure.keySpendLimit")
        #expect(line.pipelineCategory == .outOfCredit)
        #expect(line.glyphKind == .error, "waiting does not lift it")
        #expect(SidebarSubtitleText.autocodeEndedText(line, i18n: english()) == "Spend limit reached")
    }

    // MARK: - Settings

    @Test func theSettingsLabelSaysSpendLimitOnlyOverOutOfCredit() {
        let i18n = english()
        #expect(LLMProvider.chatGPT.statusLabel(for: .outOfCredit, keySpendLimit: true, i18n: i18n)
                == "Spend limit reached")
        #expect(LLMProvider.chatGPT.statusLabel(for: .outOfCredit, i18n: i18n) == "Out of credit")
        #expect(LLMProvider.chatGPT.statusLabel(for: .online, keySpendLimit: true, i18n: i18n)
                == i18n.t("desktop.llmSettings.status.online"),
                "a stale flag must not relabel a key that works")
        #expect(LLMValidator.keySpendLimitExplanation(provider: .chatGPT).key
                == "desktop.llmSettings.validation.keySpendLimit")
    }

    @Test func settingsReadsTheRecordForTheKeyHeldNow() {
        let defaults = UserDefaults(suiteName: "ksl-\(UUID().uuidString)")!
        let key = "sk-test-key"
        let record = ProviderProblemRecord(
            provider: "openai", condition: .keySpendLimit, firstSeen: Date(), lastRefusal: Date(),
            dismissed: false, keyFingerprint: LLMValidator.keyFingerprint(key))
        ProviderProblemModel.save(record, to: defaults)
        #expect(ProviderProblemModel.recordsKeySpendLimit(provider: .chatGPT, key: key, defaults: defaults))
        #expect(!ProviderProblemModel.recordsKeySpendLimit(
            provider: .chatGPT, key: "sk-another-key", defaults: defaults), "a replaced key is a different matter")
        #expect(!ProviderProblemModel.recordsKeySpendLimit(provider: .claude, key: key, defaults: defaults))
    }
}
