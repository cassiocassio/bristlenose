import Foundation
import Testing
@testable import Bristlenose

/// The decisions the About window makes: where a click moves the version
/// line, what each channel is called, and that VoiceOver hears
/// every fact. A bare `I18n()` returns keys, so these assert on the decision.
@MainActor
@Suite struct AboutWindowTests {
    private func facts(_ channel: DistributionChannel) -> AboutFacts {
        AboutFacts(version: "0.49.0", build: "7349", channel: channel,
                   configuration: "Debug", commit: "22f586f",
                   buildDate: "2026-11-29T21:03:00Z", copyright: "© 2026 Martin Storey")
    }

    @Test func eachClickMovesOnRoundAndRound() {
        #expect(AboutVersionLine.version.next == .build)
        #expect(AboutVersionLine.build.next == .commit)
        #expect(AboutVersionLine.commit.next == .version)
        // Three clicks from anywhere come back to where they started.
        for start in AboutVersionLine.allCases {
            #expect(start.next.next.next == start)
        }
    }

    @Test func channelNames() {
        let i18n = I18n()
        #expect(facts(.appStoreOrTestFlight).channelLabel(i18n) == "App Store")
        #expect(facts(.developerID).channelLabel(i18n) == "desktop.about.directDownload")
        #expect(facts(.debug).channelLabel(i18n) == "Debug")
    }

    @Test func buildLineCarriesTheChannel() {
        let line = facts(.appStoreOrTestFlight).line(.build, i18n: I18n())
        #expect(line.hasSuffix(" · App Store"))
        #expect(line.hasPrefix("desktop.about.build"))
    }

    @Test func commitLineHasTheDateAndSurvivesABadOne() {
        let line = facts(.debug).line(.commit, i18n: I18n())
        #expect(line.hasPrefix("22f586f · "))
        #expect(line.contains("2026"))
        var bad = facts(.debug)
        bad.buildDate = "not a date"
        #expect(bad.line(.commit, i18n: I18n()) == "22f586f")
    }

    @Test func voiceOverHearsEveryFact() {
        let summary = facts(.appStoreOrTestFlight).accessibilitySummary(I18n())
        #expect(summary.contains("desktop.about.version"))
        #expect(summary.contains("App Store"))
        #expect(summary.contains("22f586f"))
    }
}
