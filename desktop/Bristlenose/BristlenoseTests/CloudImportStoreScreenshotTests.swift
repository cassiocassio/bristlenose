import Foundation
import Testing

@testable import Bristlenose

// The App Store screenshot of the Teams import sheet is taken from a real
// render of `FixtureCloudSource`'s `.storeScreenshot` scenario (Diagnostics ▸
// Cloud Import ▸ Microsoft Teams). What it must never show is a real person:
// every other fixture names the maintainer as the signed-in attendee, so the
// test reads every string the scenario can put on screen.

@MainActor
@Suite("Store screenshot fixture")
struct CloudImportStoreScreenshotTests {

    private func listing(now: Date = Date()) async -> MeetingListing {
        let source = FixtureCloudSource(scenario: .storeScreenshot, platform: .teams, now: now)
        return await source.list(window: DateInterval(start: now.addingTimeInterval(-60 * 86_400), end: now))
    }

    @Test("Eight interviews and three internal meetings")
    func shape() async {
        let rows = await listing().rows
        #expect(rows.count == 11)
        #expect(rows.filter { $0.title.hasPrefix("Opholdsstue interview — ") }.count == 8)
        let untickable = rows.filter { !$0.isSelectable }.map(\.title)
        #expect(untickable.isEmpty, "every row must be tickable, the internal ones too")
    }

    @Test("No real name or address anywhere it can render")
    func noRealPeople() async {
        let source = FixtureCloudSource(scenario: .storeScreenshot, platform: .teams)
        let rows = await listing().rows
        let strings = [source.accountEmail ?? ""] + rows.flatMap { row in
            [row.title] + row.attendees.flatMap { [$0.displayName ?? "", $0.email ?? ""] }
        }
        for s in strings {
            #expect(!s.localizedCaseInsensitiveContains("storey"), "\(s)")
            #expect(!s.localizedCaseInsensitiveContains("martin"), "\(s)")
            #expect(!s.localizedCaseInsensitiveContains("ikea"), "\(s)")
        }
        let emails = ([source.accountEmail] + rows.flatMap { $0.attendees.map(\.email) }).compactMap { $0 }
        #expect(!emails.isEmpty)
        let real = emails.filter { !$0.hasSuffix(".example") }
        #expect(real.isEmpty, "only the reserved .example domain")
    }

    @Test("Interviews never fall on a weekend, whatever day the capture is taken")
    func weekdaysOnly() async {
        let cal = Calendar.current
        // A Saturday, a Sunday and a Monday as "now": each walks back over a weekend.
        let start = cal.date(from: DateComponents(year: 2026, month: 11, day: 28, hour: 18))!
        for offset in 0..<3 {
            let now = cal.date(byAdding: .day, value: offset, to: start)!
            let rows = await listing(now: now).rows
            for row in rows {
                #expect(!cal.isDateInWeekend(row.scheduledAt ?? row.startsAt), "\(row.title) on a weekend")
            }
        }
    }

    @Test("Only this scenario hides the sample-data band")
    func banner() {
        for scenario in CloudImportScenario.allCases {
            #expect(scenario.showsSampleBanner == (scenario != .storeScreenshot))
        }
    }
}
