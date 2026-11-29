import Foundation

// The seam between the import window and where its rows come from.
//
// Two implementations from the outset, both real:
//   • `GoogleMeetSource`   — live Google Calendar + Drive/Meet APIs.
//   • `FixtureCloudSource`  — recorded/derived shapes, no network, no account.
//
// This is NOT the `CallSource` abstraction docs/design-cloud-import.md §7 warns
// against ("at n=1 that is Speculative Generality"). That warning is about
// abstracting over *platforms* before a second platform exists. This protocol
// abstracts over *transports* for one platform, and it has two implementations
// on the day it is written — one of which is the only way the window's nine
// states can be driven at all without a paid Workspace tenant and a recorded
// meeting.
//
// The discipline that keeps it honest: the fixture source must be reachable
// only from the Diagnostics menu, and the window must not know which one it
// holds. If a view ever needs to ask "am I on fixtures?", the seam has leaked.

// MARK: - What a listing is

/// One complete answer to "what could I import right now".
struct MeetingListing: Equatable {
    var rows: [CloudImportRow]
    var arithmetic: JoinArithmetic
    /// The window that was asked for, so the UI can say "last 30 days" without
    /// re-deriving it and drifting from what was actually queried.
    var window: DateInterval
    /// One sentence about the whole account, said once rather than per row.
    var notice: CloudAccountNotice? = nil
}

/// A fact about the signed-in account that applies to every row.
///
/// A case, not a sentence: the window resolves the key, so the reader gets
/// their own language and the adapter stays free of copy.
enum CloudAccountNotice: Equatable {
    /// The account cannot cloud-record, so nothing exists to list. Replaces
    /// the empty state, which would otherwise read "no recordings in the last
    /// 30 days": a true statement about the wrong question.
    case zoomCloudRecordingOff
    /// The recordings are fetchable and their transcripts will not come. A bar
    /// above the grid; the Transcript column is absent, since every row would
    /// say the same.
    case zoomTranscriptOff

    var key: String {
        switch self {
        case .zoomCloudRecordingOff: return "desktop.cloudImport.zoomCloudRecordingOff"
        case .zoomTranscriptOff:     return "desktop.cloudImport.zoomTranscriptOff"
        }
    }

    /// Whether the notice stands in for the list rather than sitting above it.
    var replacesListing: Bool { self == .zoomCloudRecordingOff }
}

/// Progress for one file in flight.
struct FetchProgress: Equatable {
    let rowID: String
    /// 0…1, or nil while the total size is unknown.
    let fraction: Double?
    let bytesWritten: Int64
    let bytesExpected: Int64?
}

/// The outcome of one row's fetch. Per-row, never per-batch: §6's "the unit of
/// recovery is the file, not the batch".
enum FetchOutcome: Equatable {
    /// `at` is the file that now exists — taken from the same
    /// `CloudDownloadRequest.destination` the downloader renamed its `.part`
    /// onto, so it cannot drift from where the bytes actually landed.
    ///
    /// It is carried rather than recomputed because the batch's *next* step
    /// needs the names: handing the landed files to the pipeline means seeding
    /// the folder watcher with them, and each adapter names files its own way
    /// (`CloudDownloadNaming`, per-platform extensions, sibling ordinals). A
    /// second derivation in the store would be a second chance to disagree,
    /// and the disagreement would surface as a surprise-files count pill on a
    /// row that had just imported them deliberately.
    ///
    /// `transcript` is the other half of the row (§5a): fetched inside the same
    /// call, after the media is published, and never on its own — a lone
    /// `.vtt` would become a text-only session. **No default**: an adapter that
    /// fetched none says so with `.notFetched(row.transcript)`, so the cell
    /// keeps the listing's own word — a default of *Not imported* would draw
    /// the "you chose to skip it" glyph on every Teams and Zoom row.
    case imported(bytes: Int64, at: URL, transcript: TranscriptOutcome)
    /// Carries a **case, not a sentence**. It used to carry the English
    /// sentence, and the row rendered it verbatim — so the cloud-import window
    /// was fully localised (38 `i18n.t` sites) while the failure rows inside it
    /// spoke English in all 21 locales. The translations existed the whole
    /// time: `49ec8a50` extracted "every string in the window" on 16 Aug 2026
    /// and these live one layer below the window, in the adapters, so the pass
    /// never reached them. Ten keys sat in 21 locales with **zero readers**
    /// until 21 Sep 2026.
    ///
    /// The adapters have no `I18n` and cannot get one — they are not views. So
    /// the discriminator travels and the row resolves it, which is the same
    /// shape as `Cause.reason` → `desktop.pipeline.diagnostic.reason.*` and the
    /// SPA's `failure_kind` → `autocodeFailure.ts`.
    case failed(reason: CloudFetchFailure, isRetryable: Bool)
    case cancelled
}

/// Why a fetch failed, in the researcher's language at the point it is drawn.
///
/// `rawValue` is the leaf of `desktop.cloudImport.error*`, so the key is derived
/// rather than restated — one place to be wrong instead of nine. Pinned by
/// `tests/test_cloud_fetch_failure_keys.py`, which fails if a case loses its key
/// or a key loses its case.
enum CloudFetchFailure: String, CaseIterable, Equatable, Sendable {
    case noRecordingFile, noAccessYet, unusableIdentifier, downloadFailed
    case noDownloadableFile, signedOut, noDownloadLink, accessNotGranted
    // The download-verification verdicts. `CloudDownloadVerification` decides
    // which; its own doc comment is the reason they are worth carrying at all —
    // "the Status column is read by someone deciding what to do next, and
    // 'HTTP 403' is not a decision".
    case notMedia, badStatus, shortRead, sizeMismatch, hashMismatch, wrongFormat
    case notEnoughSpace

    var localeKey: String {
        "desktop.cloudImport.error" + rawValue.prefix(1).uppercased() + rawValue.dropFirst()
    }
}

// MARK: - The protocol

protocol CloudImportSource: AnyObject {
    /// The signed-in account, or nil when signed out. Rendered read-only in the
    /// window's subtitle; sign-out lives in Settings ▸ Accounts, per §9's "one
    /// place to disconnect, not two".
    var accountEmail: String? { get }

    /// The account's tier, which decides whether recordings can exist at all.
    var accountTier: GoogleAccountTier { get }

    /// Present the provider's own consent UI. Throws on user cancellation.
    func signIn() async throws

    /// List everything in the window. Never throws: a listing that partly
    /// failed is still a listing, and the failure rides in
    /// `arithmetic.outcome` where the UI can render it. Throwing would discard
    /// the rows that *did* arrive — which is the shorter-list failure this
    /// design exists to make visible.
    func list(window: DateInterval) async -> MeetingListing

    /// Called once before a batch, with every row about to be fetched.
    ///
    /// Exists for one platform's sake and is a no-op for the others, which is
    /// the honest shape: Google's `drive.file` grant is **per file**, obtained
    /// through a Picker round trip, and the desktop Picker permits that scope
    /// and no other — so it cannot ride the sign-in. Doing it per row would put
    /// a system browser in front of the researcher once per recording; doing it
    /// once for the ticked set is a single confirmation over the whole batch.
    ///
    /// Throwing here fails the batch before any transfer starts, which is
    /// right: a declined grant means none of the rows are reachable.
    func prepareBatch(rowIDs: [String]) async throws

    /// Fetch one row's media into `destination`.
    ///
    /// One row at a time, by design: the caller owns concurrency (bounded at
    /// 3–4 per §9) and the ordering (soonest-expiring first, regardless of
    /// display sort).
    func fetch(
        row: CloudImportRow,
        destination: URL,
        progress: @escaping @Sendable (FetchProgress) -> Void
    ) async -> FetchOutcome

    /// Ask again about rows whose transcript was still being produced.
    ///
    /// Called by the store on an interval **while the import window is open**,
    /// and never otherwise — the wait is window-scoped by design (§0 item 2):
    /// no persisted pending state, no tokens spent while the window is closed.
    /// Returns only the rows whose state moved; an empty answer is "nothing
    /// yet", which is the ordinary one.
    func recheckTranscripts(rowIDs: [String]) async -> [String: TranscriptAvailability]
}

// MARK: - Fixtures

/// The nine states of docs/mockups/cloud-import-states.html, plus the ones
/// Google adds, drivable without an account.
///
/// This is not a toy. It is how the window's failure states get exercised at
/// all: every one of them — a capped paginator, a declined scope, a personal
/// account with a full calendar and no recordings, a partial batch — is
/// unreachable from a happy-path live account, and several are unreachable
/// without a paid Workspace tenant that does not exist yet.
enum CloudImportScenario: String, CaseIterable, Identifiable {
    case signedOut
    case signInIncomplete
    case loading
    case populated
    case personalAccountNoRecordings
    case emptyWindow
    case allAlreadyImported
    case someoneElsesMeetings
    case scopeDeclined
    case paginatorCapped
    case partialFailure
    /// The listing failed before a single page arrived: a 503, a dropped
    /// connection, a refresh that could not reach the server. Must not read as
    /// an empty month.
    case listingFailed
    /// One row for every string the Status column can show — each video
    /// availability, each local state, each fetch outcome including all
    /// `CloudFetchFailure` sentences, and the in-flight bar and Queued — so
    /// the column can be judged by eye in any language. Titles name the state.
    case everyStatus
    /// The App Store screenshot: a fictional researcher's two weeks on the
    /// fictional Danish furniture study (Opholdsstue), eight interviews and
    /// three internal meetings to leave unticked. Every name and address is
    /// invented and on `.example`; nothing here is the maintainer's account.
    case storeScreenshot

    var id: String { rawValue }

    /// The orange "Sample data" band is what stops a realistic fixture being
    /// mistaken for the user's data, so every scenario shows it except the one
    /// whose whole purpose is a clean capture for the store listing. That one
    /// is reachable only from the Diagnostics menu, which the App Store build
    /// does not have, and its menu title says what it is for.
    var showsSampleBanner: Bool { self != .storeScreenshot }

    /// Menu titles. English-only on purpose: this is a Diagnostics surface, and
    /// the project's rule is that debug harnesses do not consume translator
    /// budget.
    var menuTitle: String {
        switch self {
        case .signedOut:                   return "Signed Out"
        case .signInIncomplete:            return "Sign-In Didn't Finish (admin approval)"
        case .loading:                     return "Loading"
        case .populated:                   return "Populated List"
        case .personalAccountNoRecordings: return "Personal Account (no recordings)"
        case .emptyWindow:                 return "No Recordings in Window"
        case .allAlreadyImported:          return "All Already Imported"
        case .someoneElsesMeetings:        return "Organised by Someone Else"
        case .scopeDeclined:               return "Drive Scope Declined"
        case .paginatorCapped:             return "Paginator Capped (partial list)"
        case .partialFailure:              return "Partial Failure After Fetch"
        case .listingFailed:               return "Listing Failed (no pages)"
        case .everyStatus:                 return "Every Status (one row each)"
        case .storeScreenshot:             return "Danish Furniture Study (App Store screenshot)"
        }
    }
}

extension CloudImportSource {
    /// Most platforms need nothing before a batch.
    func prepareBatch(rowIDs: [String]) async throws {}

    /// A platform that cannot say whether a transcript is coming has nothing
    /// to re-check; its rows never read `.expected`, so this is never asked.
    func recheckTranscripts(rowIDs: [String]) async -> [String: TranscriptAvailability] { [:] }
}

/// Store state a Diagnostics fixture lays over its listing: the per-row fetch
/// results and in-flight bars that a real batch would otherwise have to
/// produce. Applied once, when the listing lands.
struct CloudImportDiagnosticSeed {
    var outcomes: [String: FetchOutcome] = [:]
    var progress: [String: FetchProgress] = [:]
    /// Rows drawn as "Queued": ticked, with the store marked as fetching.
    var queued: Set<String> = []
}

/// A `CloudImportSource` backed by generated shapes rather than a network.
///
/// Dates are computed relative to a fixed `now` passed in, so the same scenario
/// renders identically on any day — a fixture whose rows drift with the wall
/// clock stops being a fixture.
final class FixtureCloudSource: CloudImportSource {
    /// Settable so a test can change what the next listing returns, e.g. a
    /// background re-list that fails after a good one.
    var scenario: CloudImportScenario
    private let platform: CloudPlatform
    private let now: Date
    private var signedIn: Bool

    init(scenario: CloudImportScenario, platform: CloudPlatform = .meet, now: Date = Date()) {
        self.scenario = scenario
        self.platform = platform
        self.now = now
        self.signedIn = (scenario != .signedOut)
    }

    /// The address shape differs per platform, and it is not cosmetic: the
    /// tier that yields a full calendar and zero recordings is a consumer
    /// account on Google and a Basic-plan work address on Zoom, so a fixture
    /// that always showed a consumer address would exercise the wrong sentence.
    var accountEmail: String? {
        guard signedIn, scenario != .signInIncomplete else { return nil }
        if scenario == .storeScreenshot { return StoreScreenshot.researcher.email }
        guard scenario == .personalAccountNoRecordings else {
            return "martin@stmarystrust.example"
        }
        switch platform {
        case .meet:  return "m.storey@gmail.com"
        case .teams: return "m.storey@outlook.example"
        case .zoom:  return "martin@stmarystrust.example"
        }
    }

    var accountTier: GoogleAccountTier { GoogleAccountTier(email: accountEmail) }

    func signIn() async throws {
        // A beat, so the sign-in state is actually observable in the UI rather
        // than flashing past.
        try? await Task.sleep(for: .milliseconds(400))
        // The pre-approval wall's actual shape: the consent flow returns
        // without error and without an account, because the block was enforced
        // on the vendor's own screen before any redirect. Reproducing it here
        // is the only way to see that state without a multi-seat tenant whose
        // admin has not approved us.
        guard scenario != .signInIncomplete else { return }
        signedIn = true
    }

    func list(window: DateInterval) async -> MeetingListing {
        if scenario == .loading {
            // Long enough to see the loading state and read it. Cancellable.
            try? await Task.sleep(for: .seconds(600))
        } else {
            try? await Task.sleep(for: .milliseconds(350))
        }
        return MeetingListing(
            rows: rows(),
            arithmetic: arithmetic(),
            window: window
        )
    }

    func fetch(
        row: CloudImportRow,
        destination: URL,
        progress: @escaping @Sendable (FetchProgress) -> Void
    ) async -> FetchOutcome {
        let total = row.sizeBytes ?? 800_000_000
        var written: Int64 = 0
        let steps = 24
        for step in 1...steps {
            if Task.isCancelled { return .cancelled }
            try? await Task.sleep(for: .milliseconds(90))
            written = Int64(Double(total) * Double(step) / Double(steps))
            progress(FetchProgress(
                rowID: row.id,
                fraction: Double(step) / Double(steps),
                bytesWritten: written,
                bytesExpected: total
            ))
            // The partial-failure scenario fails two named rows mid-transfer,
            // so the retry path and the "2 imported · 2 failed" terminus are
            // reachable without unplugging a network cable.
            if scenario == .partialFailure, step == 17 {
                // The cases, not the old bespoke sentences: this block's own
                // job (above) is making the retry path and the terminus
                // reachable, and the two `isRetryable` values are what carry
                // that. Inventing fixture-only failure cases would put strings
                // in 21 locales that only the Diagnostics menu can ever show.
                if row.id == "evt-p06" {
                    return .failed(reason: .downloadFailed, isRetryable: true)
                }
                if row.id == "evt-p07" {
                    return .failed(reason: .noAccessYet, isRetryable: false)
                }
            }
        }
        // Where the bytes *would* have gone. The fixture writes no file, which
        // is why `CloudImportCoordinator` wires the pipeline handoff for live
        // sessions only — a Diagnostics scenario must never start a real run
        // against a project that gained nothing. Naming it honestly anyway
        // keeps the outcome the same shape on both paths, so the store's
        // accumulation is exercised by the fixture scenarios too.
        let name = CloudDownloadNaming.filename(
            title: row.title, startsAt: row.startsAt, fileExtension: "mp4",
            part: row.siblingOrdinal)
        // The transcript half follows the same rule: a row listed with one
        // "lands" it under the media's stem, a row included while waiting is
        // the one *Not imported*, and every other row keeps its listed word —
        // so the Transcript column's after-fetch states are reachable from
        // Diagnostics.
        let transcript: TranscriptOutcome
        switch row.transcript {
        case .available:
            let vtt = CloudDownloadNaming.filename(
                title: row.title, startsAt: row.startsAt, fileExtension: "vtt",
                part: row.siblingOrdinal)
            transcript = .imported(at: destination.appendingPathComponent(vtt))
        case .expected:
            transcript = .notImported
        default:
            transcript = .notFetched(row.transcript)
        }
        return .imported(bytes: total, at: destination.appendingPathComponent(name),
                         transcript: transcript)
    }

    // MARK: Shapes

    private func day(_ daysAgo: Int, hour: Int, minute: Int = 0) -> Date {
        let cal = Calendar.current
        let base = cal.date(byAdding: .day, value: -daysAgo, to: now) ?? now
        return cal.date(bySettingHour: hour, minute: minute, second: 0, of: base) ?? base
    }

    /// Attendee sets deliberately include the hard cases: a name too long for
    /// the column, an external participant with no display name at all (the
    /// shape Google returns for someone outside the directory), and a decliner
    /// who must be dropped from the line.
    private func participants(_ n: Int) -> [CloudImportRow.Attendee] {
        let pool: [(String?, String)] = [
            ("Sarah Chen", "s.chen@nhs.example"),
            ("Margarethe Okafor-Whitcombe", "m.okafor-whitcombe@nhs.example"),
            (nil, "j.whitfield@outlook.example"),
            ("A. Bianchi", "a.bianchi@nhs.example"),
            ("D. Achebe", "d.achebe@stmarystrust.example"),
            ("L. Fitzgerald", "l.fitzgerald@stmarystrust.example"),
            ("R. Nakamura", "r.nakamura@nhs.example"),
        ]
        let domain = accountTier.organisationDomain
        var out: [CloudImportRow.Attendee] = [
            CloudImportRow.Attendee(
                displayName: scenario == .storeScreenshot ? StoreScreenshot.researcher.name : "Martin Storey",
                email: accountEmail,
                isSelf: true,
                isOrganiser: true,
                isExternal: false
            )
        ]
        for (name, email) in pool.prefix(n) {
            let external = domain.map { !email.hasSuffix("@\($0)") } ?? true
            out.append(CloudImportRow.Attendee(
                displayName: name,
                email: email,
                isExternal: external
            ))
        }
        // One decliner, to prove the line drops them.
        out.append(CloudImportRow.Attendee(
            displayName: "K. Lindqvist",
            email: "k.lindqvist@stmarystrust.example",
            didDecline: true,
            isExternal: false
        ))
        return out
    }

    /// - Parameters:
    ///   - minutes: how long the **recording** ran. The booked length is
    ///     derived — rounded up to the next half hour — because the two
    ///     disagreeing is the whole reason the grid has two clocks, and a
    ///     fixture where they agree would never exercise it.
    ///   - lateBy: minutes between the booked start and the record button.
    ///     Everybody joins a couple of minutes late; a fixture that starts on
    ///     the second is a fixture that hides an off-by-one.
    ///   - meeting: shared between rows that are recordings of the same call.
    ///     Nil means the row is its own meeting.
    private func row(
        id: String,
        title: String,
        daysAgo: Int,
        hour: Int,
        minute: Int = 0,
        minutes: Int,
        gigabytes: Double,
        people: Int = 3,
        lateBy: Int = 4,
        meeting: String? = nil,
        local: ImportRowState = .notImported,
        video: ArtifactAvailability = .available,
        transcript: TranscriptAvailability = .available,
        organiser: CloudImportRow.Attendee? = nil,
        guests: [(name: String, email: String)]? = nil
    ) -> CloudImportRow {
        let scheduled = day(daysAgo, hour: hour, minute: minute)
        // No recording, no record-button moment. The dash in the Recorded
        // column is the fixture's job here: it is what a meeting nobody
        // recorded actually looks like.
        let recorded: Date? = (organiser == nil && video.isAvailable)
            ? scheduled.addingTimeInterval(TimeInterval(lateBy * 60))
            : nil
        let booked = TimeInterval(((minutes + 29) / 30) * 30 * 60)
        return CloudImportRow(
            id: id,
            title: title,
            startsAt: recorded ?? scheduled,
            duration: organiser == nil ? TimeInterval(minutes * 60) : nil,
            sizeBytes: organiser == nil ? Int64(gigabytes * 1_073_741_824) : nil,
            // Nil on Google, and that is a finding rather than an omission:
            // Drive has no per-file retention attribute, so there is nothing to
            // count down and the column is absent entirely. Platforms that DO
            // expose one get a real date, so the "earn the red" rule — only
            // rows inside the danger window are warning-coloured — is actually
            // exercised by the fixture rather than asserted in a comment.
            expiresAt: platform.hasPerFileExpiry
                ? Calendar.current.date(byAdding: .day, value: max(2, 60 - daysAgo), to: now)
                : nil,
            attendees: guests.map(attendees(with:)) ?? participants(people),
            localState: local,
            video: video,
            roster: .available,
            transcript: transcript,
            organiser: organiser,
            scheduledAt: scheduled,
            scheduledDuration: booked,
            recordedAt: recorded,
            meetingID: meeting
        )
    }

    /// What `.everyStatus` lays over its listing; nil for every other scenario.
    var diagnosticSeed: CloudImportDiagnosticSeed? {
        guard scenario == .everyStatus else { return nil }
        var seed = CloudImportDiagnosticSeed()
        let landed = URL(fileURLWithPath: "/dev/null")
        // A media-only import: the listing said *No transcript* and the cell
        // goes on saying so after the fetch — the fourth after-fetch state.
        seed.outcomes["st-imported"] = .imported(bytes: 1, at: landed,
                                                 transcript: .notFetched(.notProvided))
        seed.outcomes["st-stopped"] = .cancelled
        // The Transcript column's other three after-fetch states, on rows
        // whose media imported — the only rows that have a transcript outcome.
        seed.outcomes["st-t-imported"] = .imported(bytes: 1, at: landed,
                                                   transcript: .imported(at: landed))
        seed.outcomes["st-t-didnotarrive"] = .imported(bytes: 1, at: landed,
                                                       transcript: .didNotArrive)
        seed.outcomes["st-t-notimported"] = .imported(bytes: 1, at: landed,
                                                      transcript: .notImported)
        for failure in CloudFetchFailure.allCases {
            seed.outcomes["st-fail-\(failure.rawValue)"] =
                .failed(reason: failure, isRetryable: true)
        }
        seed.progress["st-bar"] = FetchProgress(
            rowID: "st-bar", fraction: 0.4,
            bytesWritten: 400_000_000, bytesExpected: 1_000_000_000)
        seed.progress["st-bar-unknown"] = FetchProgress(
            rowID: "st-bar-unknown", fraction: nil,
            bytesWritten: 120_000_000, bytesExpected: nil)
        seed.queued = ["st-queued"]
        return seed
    }

    /// `.everyStatus`'s rows, grouped by day: what the recording is, what is on
    /// disk, how a fetch ended, and what is in flight. Long names are the real
    /// shapes — an organiser with a double-barrelled name, a volume with a
    /// year in it — because the column is judged on its widest content.
    private func everyStatusRows() -> [CloudImportRow] {
        let longOrganiser = CloudImportRow.Attendee(
            displayName: "Margarethe Okafor-Whitcombe",
            email: "m.okafor-whitcombe@nhs.example",
            isOrganiser: true, isExternal: true)
        let anonymous = CloudImportRow.Attendee(
            displayName: nil, email: "j.whitfield@outlook.example",
            isOrganiser: true, isExternal: true)
        var out: [CloudImportRow] = []
        var minute = 0
        func add(_ id: String, _ title: String, daysAgo: Int,
                 local: ImportRowState = .notImported,
                 video: ArtifactAvailability = .available,
                 transcript: TranscriptAvailability = .available,
                 organiser: CloudImportRow.Attendee? = nil) {
            out.append(row(id: id, title: title, daysAgo: daysAgo,
                           hour: 8 + minute / 60, minute: minute % 60,
                           minutes: 45, gigabytes: 1.2,
                           local: local, video: video, transcript: transcript,
                           organiser: organiser))
            minute += 20
        }

        // The recording itself.
        add("st-v-organiser", "Video: organised by someone (long name)", daysAgo: 1,
            video: .notOrganiser(organiser: longOrganiser.displayName), organiser: longOrganiser)
        add("st-v-someone", "Video: organised by someone (no name)", daysAgo: 1,
            video: .notOrganiser(organiser: nil), organiser: anonymous)
        add("st-v-notrecorded", "Video: not recorded", daysAgo: 1, video: .notRecorded)
        add("st-v-notresolved", "Video: can't tell which recording", daysAgo: 1, video: .notResolved)
        add("st-v-plan", "Video: needs a paid plan", daysAgo: 1, video: .notOnThisPlan)
        add("st-v-scope", "Video: needs access", daysAgo: 1, video: .needsScope("drive.readonly"))
        add("st-v-unsupported", "Video: unavailable", daysAgo: 1, video: .unsupported)

        // What is on disk.
        minute = 0
        add("st-l-imported", "Local: in this project", daysAgo: 2, local: .imported)
        add("st-l-provider", "Local: evicted to a sync provider", daysAgo: 2,
            local: .notDownloaded(provider: "Google Drive"))
        add("st-l-volume", "Local: on an unplugged drive", daysAgo: 2,
            local: .driveNotConnected(volume: "Research Archive 2026"))
        add("st-l-damaged", "Local: damaged", daysAgo: 2, local: .damaged)
        add("st-l-viewonly", "Local: view only", daysAgo: 2, local: .viewOnly)
        add("st-l-gone", "Local: no longer available", daysAgo: 2, local: .noLongerAvailable)

        // How a fetch ended.
        minute = 0
        add("st-imported", "Fetch: imported", daysAgo: 3, transcript: .notProvided)
        add("st-stopped", "Fetch: stopped", daysAgo: 3)
        for failure in CloudFetchFailure.allCases {
            add("st-fail-\(failure.rawValue)", "Fetch failed: \(failure.rawValue)", daysAgo: 3)
        }

        // In flight.
        minute = 0
        add("st-bar", "In flight: 40%", daysAgo: 4)
        add("st-bar-unknown", "In flight: size unknown", daysAgo: 4)
        add("st-queued", "In flight: queued", daysAgo: 4)

        // The transcript half (§5e). Every state the Transcript column can
        // draw, so its width can be judged by eye in any language — plus the
        // one Status it brings: a waiting row's disabled box over *Waiting for
        // transcript*, which also puts the footer's checkbox on screen.
        minute = 0
        add("st-t-available", "Transcript: available", daysAgo: 5, transcript: .available)
        add("st-t-expected", "Transcript: expected (waiting)", daysAgo: 5, transcript: .expected)
        add("st-t-none", "Transcript: none", daysAgo: 5, transcript: .notProvided)
        add("st-t-nonames", "Transcript: no speaker names", daysAgo: 5, transcript: .noSpeakerNames)
        add("st-t-approval", "Transcript: needs approval", daysAgo: 5, transcript: .needsAdminApproval)
        add("st-t-scope", "Transcript: needs access", daysAgo: 5,
            transcript: .needsScope("meetings.space.readonly"))
        add("st-t-unavailable", "Transcript: unavailable", daysAgo: 5, transcript: .unavailable)
        add("st-t-notresolved", "Transcript: can't be put on the clock", daysAgo: 5,
            transcript: .notResolved)
        add("st-t-gone", "Transcript: no longer available", daysAgo: 5, transcript: .noLongerAvailable)
        // After a fetch — the outcomes are in `diagnosticSeed`.
        add("st-t-imported", "Transcript fetch: imported", daysAgo: 5)
        add("st-t-didnotarrive", "Transcript fetch: didn't arrive", daysAgo: 5)
        add("st-t-notimported", "Transcript fetch: not imported (went ahead)", daysAgo: 5,
            transcript: .expected)
        return out
    }

    /// The researcher plus the named people on one call, instead of the
    /// generic pool: the store screenshot needs each interview to be with
    /// the person its title names.
    private func attendees(with guests: [(name: String, email: String)]) -> [CloudImportRow.Attendee] {
        let domain = accountTier.organisationDomain
        let me = CloudImportRow.Attendee(displayName: StoreScreenshot.researcher.name, email: accountEmail,
                                         isSelf: true, isOrganiser: true, isExternal: false)
        return [me] + guests.map { g in
            CloudImportRow.Attendee(displayName: g.name, email: g.email,
                                    isExternal: domain.map { !g.email.hasSuffix("@\($0)") } ?? true)
        }
    }

    /// Calendar days back to the `n`th weekday before `now` (1 = the last one),
    /// so the screenshot's interviews never land on a Saturday whatever day it
    /// is taken.
    private func weekdaysAgo(_ n: Int) -> Int {
        let cal = Calendar.current
        var back = 0, found = 0
        while found < n {
            back += 1
            let d = cal.date(byAdding: .day, value: -back, to: now) ?? now
            if !cal.isDateInWeekend(d) { found += 1 }
        }
        return back
    }

    /// Two weeks of the Opholdsstue study: eight interviews, each with the
    /// participant its title names, and three internal meetings (kick-off,
    /// debrief, weekly sync) that the researcher leaves unticked. Sizes are a
    /// Teams 1080p recording's, about 0.4 GB an hour.
    private func storeScreenshotRows() -> [CloudImportRow] {
        let p = StoreScreenshot.participants, team = StoreScreenshot.team
        func interview(_ i: Int, weekday: Int, hour: Int, minute: Int = 0, minutes: Int) -> CloudImportRow {
            let who = p[i]
            return row(id: "evt-int\(i + 1)", title: "Opholdsstue interview — \(who.name)",
                       daysAgo: weekdaysAgo(weekday), hour: hour, minute: minute, minutes: minutes,
                       gigabytes: Double(minutes) / 60 * 0.42, guests: [who])
        }
        func internalMeeting(_ id: String, _ title: String, weekday: Int, hour: Int, minute: Int = 0,
                             minutes: Int, with people: Int) -> CloudImportRow {
            row(id: id, title: title, daysAgo: weekdaysAgo(weekday), hour: hour, minute: minute,
                minutes: minutes, gigabytes: Double(minutes) / 60 * 0.42, lateBy: 1,
                guests: Array(team.prefix(people)))
        }
        return [
            interview(7, weekday: 1, hour: 14, minutes: 52),
            interview(6, weekday: 1, hour: 10, minutes: 47),
            interview(5, weekday: 2, hour: 13, minute: 30, minutes: 58),
            internalMeeting("evt-sync", "Weekly sync — Opholdsstue research", weekday: 3, hour: 10,
                            minutes: 28, with: 4),
            interview(4, weekday: 4, hour: 15, minutes: 44),
            internalMeeting("evt-debrief", "Interview debrief — first four", weekday: 6, hour: 14,
                            minutes: 41, with: 3),
            interview(3, weekday: 6, hour: 10, minute: 30, minutes: 55),
            interview(2, weekday: 7, hour: 11, minutes: 49),
            interview(1, weekday: 8, hour: 13, minutes: 61),
            interview(0, weekday: 9, hour: 10, minutes: 50),
            internalMeeting("evt-kickoff", "Research kick-off — Opholdsstue", weekday: 10, hour: 9,
                            minute: 30, minutes: 45, with: 5),
        ]
    }

    private func rows() -> [CloudImportRow] {
        switch scenario {
        case .signedOut, .signInIncomplete, .loading, .emptyWindow, .listingFailed:
            return []

        case .everyStatus:
            return everyStatusRows()

        case .storeScreenshot:
            return storeScreenshotRows()

        case .personalAccountNoRecordings:
            // The trap this scenario exists for: a full, convincing calendar
            // where every single row is unfetchable. Google's personal tier
            // cannot record a Meet call, so the list must say so once rather
            // than letting the researcher tick ten rows and fail ten times.
            return [
                row(id: "evt-p07", title: "P07 Interview — ward handover",
                    daysAgo: 3, hour: 16, minutes: 58, gigabytes: 1.3,
                    video: .notOnThisPlan),
                row(id: "evt-p06", title: "P06 Interview — ward handover",
                    daysAgo: 3, hour: 14, minute: 30, minutes: 64, gigabytes: 1.4,
                    video: .notOnThisPlan),
                row(id: "evt-sync", title: "Weekly sync — design",
                    daysAgo: 3, hour: 9, minute: 30, minutes: 27, gigabytes: 0.6,
                    people: 5, video: .notOnThisPlan),
            ]

        case .allAlreadyImported:
            return [
                row(id: "evt-p07", title: "P07 Interview — ward handover",
                    daysAgo: 3, hour: 16, minutes: 58, gigabytes: 1.3,
                    local: .imported),
                row(id: "evt-p06", title: "P06 Interview — ward handover",
                    daysAgo: 3, hour: 14, minute: 30, minutes: 64, gigabytes: 1.4,
                    local: .imported),
                // On an unplugged volume: still ticked and disabled, because
                // re-fetching from Meet is the wrong fix for a drive that needs
                // plugging in.
                row(id: "evt-p05", title: "P05 Interview — ward handover",
                    daysAgo: 4, hour: 11, minutes: 51, gigabytes: 1.1,
                    local: .driveNotConnected(volume: "T7")),
                // Wrong size: unticked and enabled, because this one genuinely
                // does need re-fetching. Same past fact, opposite remedy.
                row(id: "evt-p03", title: "P03 Interview — triage",
                    daysAgo: 11, hour: 10, minutes: 55, gigabytes: 1.2,
                    local: .damaged),
            ]

        case .someoneElsesMeetings:
            let bianchi = CloudImportRow.Attendee(
                displayName: "A. Bianchi", email: "a.bianchi@nhs.example",
                isOrganiser: true, isExternal: true
            )
            return [
                row(id: "evt-p07", title: "P07 Interview — ward handover",
                    daysAgo: 3, hour: 16, minutes: 58, gigabytes: 1.3),
                // Length and expiry are "—" here, deliberately: those come from
                // the recording, and we cannot see it. We know the meeting and
                // the organiser from the calendar; whether it was recorded at
                // all would need a scope this design refuses.
                row(id: "evt-dis2", title: "Discharge pathway — session 2",
                    daysAgo: 4, hour: 10, minutes: 0, gigabytes: 0,
                    video: .notOrganiser(organiser: "A. Bianchi"),
                    organiser: bianchi),
                row(id: "evt-p05b", title: "P05b Interview — ward handover",
                    daysAgo: 4, hour: 16, minute: 30, minutes: 69, gigabytes: 1.5,
                    video: .notOrganiser(organiser: "A. Bianchi"),
                    organiser: bianchi),
            ]

        case .scopeDeclined:
            // Granular consent: the researcher allowed Calendar and declined
            // Drive on the same screen. The meetings are all there and none of
            // the media is — which must read as one fixable sentence, not as
            // eleven broken rows.
            return (0..<4).map { i in
                row(id: "evt-s\(i)", title: "P0\(7 - i) Interview — ward handover",
                    daysAgo: 3 + i, hour: 16 - i, minutes: 58, gigabytes: 1.3,
                    video: .needsScope("drive.readonly"))
            }

        default:
            var list = [
                row(id: "evt-p07", title: "P07 Interview — ward handover",
                    daysAgo: 3, hour: 16, minutes: 58, gigabytes: 1.3),
                row(id: "evt-p06", title: "P06 Interview — ward handover",
                    daysAgo: 3, hour: 14, minute: 30, minutes: 64, gigabytes: 1.4),
                row(id: "evt-sync", title: "Weekly sync — design",
                    daysAgo: 3, hour: 9, minute: 30, minutes: 27, gigabytes: 0.6,
                    people: 5),
                // The 1:N case, and the reason the list is an outline at all:
                // one booked hour where somebody stopped and restarted, so the
                // interview arrives as two files. These nest under a single
                // meeting row and are ticked separately — on Meet they are two
                // genuine halves of one session, and losing the second is the
                // silent §6 failure the `.first` lookup used to produce.
                row(id: "evt-p05a", title: "P05 Interview — ward handover",
                    daysAgo: 4, hour: 11, minutes: 32, gigabytes: 0.6,
                    lateBy: 2, meeting: "mtg-p05"),
                row(id: "evt-p05b", title: "P05 Interview — ward handover",
                    daysAgo: 4, hour: 11, minutes: 38, gigabytes: 0.7,
                    lateBy: 41, meeting: "mtg-p05"),
                row(id: "evt-p04", title: "P04 Interview — triage",
                    daysAgo: 9, hour: 15, minute: 15, minutes: 71, gigabytes: 1.6,
                    local: .imported),
                row(id: "evt-p03", title: "P03 Interview — triage",
                    daysAgo: 11, hour: 10, minutes: 55, gigabytes: 1.2,
                    local: .damaged),
                row(id: "evt-p02", title: "P02 Interview — triage",
                    daysAgo: 19, hour: 13, minutes: 62, gigabytes: 1.3,
                    local: .notDownloaded(provider: "Dropbox")),
                row(id: "evt-p01", title: "P01 Interview — triage",
                    daysAgo: 26, hour: 9, minutes: 49, gigabytes: 1.0),
            ]
            if scenario == .paginatorCapped {
                list = Array(list.prefix(5))
            }
            return list
        }
    }

    private func arithmetic() -> JoinArithmetic {
        let rs = rows()
        let fetchable = rs.filter(\.isSelectable).count
        let others = rs.filter { $0.organiser != nil }.count
        switch scenario {
        case .emptyWindow:
            return JoinArithmetic(eventsInWindow: 11, fetchable: 0,
                                  organisedByOthers: 0, outcome: .exhausted)
        case .listingFailed:
            return JoinArithmetic(eventsInWindow: 0, fetchable: 0, organisedByOthers: 0,
                                  outcome: .failed(after: 0, outcome: .transient(status: 503)))
        case .paginatorCapped:
            return JoinArithmetic(eventsInWindow: 14, fetchable: fetchable,
                                  organisedByOthers: others,
                                  outcome: .pageCapHit(pagesFetched: 5))
        case .personalAccountNoRecordings:
            return JoinArithmetic(eventsInWindow: rs.count, fetchable: 0,
                                  organisedByOthers: 0, outcome: .exhausted)
        default:
            return JoinArithmetic(eventsInWindow: max(11, rs.count),
                                  fetchable: fetchable,
                                  organisedByOthers: others,
                                  outcome: .exhausted)
        }
    }
}

/// The invented people of the App Store screenshot's Teams listing. All on
/// `.example`, which is reserved and can never be anyone's real address. The
/// researcher works in-house at the fictional shop; participants use personal
/// addresses, so the listing marks them external, as Teams would.
enum StoreScreenshot {
    static let researcher = (name: "Signe Holm", email: "signe.holm@opholdsstue.example")
    static let participants: [(name: String, email: String)] = [
        ("Mads Kjær", "mads.kjaer@mail.example"),
        ("Ida Nørgaard", "ida.norgaard@mail.example"),
        ("Freja Lund", "freja.lund@mail.example"),
        ("Emil Bach", "emil.bach@mail.example"),
        ("Sofie Krogh", "sofie.krogh@mail.example"),
        ("Lars Vinther", "lars.vinther@mail.example"),
        ("Anne Dam", "anne.dam@mail.example"),
        ("Jonas Skov", "jonas.skov@mail.example"),
    ]
    static let team: [(name: String, email: String)] = [
        ("Kasper Thomsen", "kasper.thomsen@opholdsstue.example"),
        ("Maja Friis", "maja.friis@opholdsstue.example"),
        ("Nikolaj Brandt", "nikolaj.brandt@opholdsstue.example"),
        ("Karen Holt", "karen.holt@opholdsstue.example"),
        ("Theis Mortensen", "theis.mortensen@opholdsstue.example"),
    ]
}
