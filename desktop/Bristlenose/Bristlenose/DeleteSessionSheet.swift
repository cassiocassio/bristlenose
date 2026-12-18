import AppKit
import Foundation
import SwiftUI
import os

// MARK: PII — UI-only, never log
// The project name, the file names and the counts shown here may identify a client or a
// participant. Don't write them to os_log or any persisted channel.

/// Delete Session in the Mac app (docs/design-delete-session.md,
/// docs/mockups/missing-recordings-keep-sessions.html §3).
///
/// The row's trash and the row's context menu both ask for it (the page posts
/// `project-action` `delete-session`; the menu calls `BridgeHandler.askDeleteSession`), and the
/// web page never draws a confirmation of its own inside the app. The counts, the file list and
/// the digest come from the serve's `GET …/sessions/{id}/deletion`, the one source the web
/// dialog and the CLI read too; the delete is `POST …/delete` with that digest back, so a folder
/// that changed while the sheet was open refuses rather than deleting files it didn't list.
///
/// Every window's report refreshes itself: the POST bumps the serve's data version, which each
/// page's condition poll reads.

// MARK: - Wire

struct DeletionPreview: Decodable, Equatable {
    struct Loss: Decodable, Equatable {
        let edited_quotes: Int
        let tags: Int
        let starred_quotes: Int
        let renamed_speakers: Int
        let hidden_quotes: Int
        let transcript_edits: Int
        let speaker_picks: Int
        let removed_badges: Int
    }
    struct File: Decodable, Equatable, Hashable {
        let path: String
        let added_later: Bool
    }
    let session_id: String
    let session_number: Int
    let project_name: String
    let quotes: Int
    /// Nil when the study's database could not be counted.
    let loss: Loss?
    let files: [File]
    let refusal: String?
    let digest: String
}

struct DeletionOutcome: Decodable, Equatable {
    let trashed: [String]
    let binned: [String]
    let bin_folder: String
}

/// The serve's two Delete Session requests. Identity rules as `SessionsAPI` (its type doc): the
/// (port, token) pair is read through a provider when the request is built and again after the
/// await, and an answer from a port that is no longer this window's is discarded.
enum SessionDeletionAPI {
    private static let log = Logger(subsystem: "app.bristlenose", category: "delete-session")

    typealias Identity = @MainActor @Sendable () -> (port: Int, token: String)?

    /// Every serve holds one study, as project 1 (`FigJamSheet.projectID` likewise); named
    /// here so multi-project work has one place to change, not a literal in a URL.
    static let projectID = 1

    /// Cookies off for the reason `SessionsAPI.session` gives.
    private static let session: URLSession = {
        let config = URLSessionConfiguration.ephemeral
        config.httpShouldSetCookies = false
        config.httpCookieAcceptPolicy = .never
        config.timeoutIntervalForRequest = 120
        return URLSession(configuration: config)
    }()

    /// A session id as the serve writes them; anything else is never put in a URL.
    static func isSessionID(_ id: String) -> Bool {
        id.range(of: #"^s[1-9][0-9]*$"#, options: .regularExpression) != nil
    }

    static func preview(_ sessionID: String, identity: Identity) async -> DeletionPreview? {
        guard let data = await request("deletion", sessionID, body: nil, identity: identity) else { return nil }
        return try? JSONDecoder().decode(DeletionPreview.self, from: data)
    }

    static func delete(_ sessionID: String, digest: String, identity: Identity) async -> DeletionOutcome? {
        let body = try? JSONSerialization.data(withJSONObject: ["digest": digest])
        guard let body, let data = await request("delete", sessionID, body: body, identity: identity) else { return nil }
        return try? JSONDecoder().decode(DeletionOutcome.self, from: data)
    }

    private static func request(_ leaf: String, _ sessionID: String, body: Data?, identity: Identity) async -> Data? {
        guard isSessionID(sessionID), let (port, token) = await identity(),
              let url = URL(string: "http://127.0.0.1:\(port)/api/projects/\(projectID)/sessions/\(sessionID)/\(leaf)")
        else { return nil }
        var req = URLRequest(url: url)
        req.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        if let body {
            req.httpMethod = "POST"
            req.httpBody = body
            req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        }
        do {
            let (data, response) = try await session.data(for: req)
            let status = (response as? HTTPURLResponse)?.statusCode ?? 0
            guard SessionsFetchIdentity.shouldPublish(responseFrom: port, currentPort: await identity()?.port) else {
                log.notice("delete-session \(leaf, privacy: .public): overtaken by a project switch")
                return nil
            }
            guard status == 200 else {
                log.error("delete-session \(leaf, privacy: .public) failed — HTTP \(status, privacy: .public)")
                return nil
            }
            return data
        } catch {
            log.error("delete-session \(leaf, privacy: .public) transport error")
            return nil
        }
    }
}

// MARK: - What the sheets say

/// Pure, so the lines are tested without a view.
enum DeleteSessionWording {
    /// One line per kind, zero counts left out, in the Re-analyse sheet's order.
    static func lossLines(_ loss: DeletionPreview.Loss, plural: (String, Int) -> String) -> [String] {
        let kinds: [(String, Int)] = [
            ("editedQuotes", loss.edited_quotes), ("tags", loss.tags),
            ("starred", loss.starred_quotes), ("renamedSpeakers", loss.renamed_speakers),
            ("hiddenQuotes", loss.hidden_quotes), ("transcriptEdits", loss.transcript_edits),
            ("speakerPicks", loss.speaker_picks), ("removedBadges", loss.removed_badges),
        ]
        return kinds.filter { $0.1 > 0 }.map { plural("common.sessions.deleteSessionLoss.\($0.0)", $0.1) }
    }

    /// With no files left to move, the sentence doesn't promise a move.
    static func bodyKey(_ preview: DeletionPreview) -> String {
        preview.files.isEmpty ? "common.sessions.deleteSessionBodyNoFiles" : "common.sessions.deleteSessionBody"
    }
}

// MARK: - The confirmation

struct PendingDeleteSession: Identifiable {
    let id = UUID()
    let preview: DeletionPreview
}

/// `ReAnalyseConfirmSheet`'s sibling: same layout and size. One rule differs on purpose (owner,
/// 17 Dec 2026): **no default button**. A delete of a participant's session sends files to the
/// Trash, so Return does nothing here and the researcher reads the list, then clicks Delete.
/// Cancel takes Escape. Delete is not destructive-styled: the researcher chose it (the HIG's
/// Empty Trash case, as the sibling's note explains).
struct DeleteSessionSheet: View {
    let preview: DeletionPreview
    let onCancel: () -> Void
    let onConfirm: () -> Void

    @EnvironmentObject var i18n: I18n
    @State private var working = false

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            Image(systemName: "trash")
                .font(.system(size: 26))
                .foregroundStyle(.secondary)

            Text(i18n.t("common.sessions.deleteSessionTitle", [
                "number": String(preview.session_number), "project": preview.project_name,
            ]))
            .font(.headline)
            .fixedSize(horizontal: false, vertical: true)

            Text(i18n.plural(DeleteSessionWording.bodyKey(preview), count: preview.quotes))
                .font(.callout)
                .foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)

            if let loss = preview.loss {
                let lines = DeleteSessionWording.lossLines(loss) { i18n.plural($0, count: $1) }
                if !lines.isEmpty {
                    list(header: i18n.t("common.sessions.deleteSessionLossHeader"), lines: lines)
                }
            } else {
                Text(i18n.t("common.sessions.deleteSessionLossUnknown"))
                    .font(.callout.weight(.medium))
                    .fixedSize(horizontal: false, vertical: true)
            }

            if !preview.files.isEmpty {
                let later = i18n.t("common.sessions.deleteSessionAddedLater")
                list(header: i18n.t("common.sessions.deleteSessionFilesHeader"),
                     lines: preview.files.map { $0.added_later ? "\($0.path) · \(later)" : $0.path })
            }

            HStack {
                Spacer()
                // A posted delete can't be called back: Cancel (and Escape) wait for it.
                Button(i18n.t("common.buttons.cancel"), action: onCancel)
                    .keyboardShortcut(.cancelAction)
                    .disabled(working)
                Button(i18n.t("common.buttons.delete")) {
                    working = true
                    onConfirm()
                }
                .disabled(working)
            }
            .padding(.top, 4)
        }
        .padding(22)
        .frame(width: 420)
        .interactiveDismissDisabled(working)
    }

    private func list(header: String, lines: [String]) -> some View {
        VStack(alignment: .leading, spacing: 3) {
            Text(header).font(.callout.weight(.medium))
            ForEach(lines, id: \.self) { line in
                Text(line)
                    .font(.callout)
                    .foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
                    .padding(.leading, 12)
            }
        }
        .padding(.vertical, 2)
    }
}

// MARK: - The bin notice

struct DeleteSessionBinNotice: Identifiable {
    let id = UUID()
    let count: Int
    let folder: URL
}

/// Some files couldn't go to the Trash (a volume with none, a refusal), so they went to the
/// project's "Deleted by Bristlenose" folder, which the next scan never reads.
struct DeleteSessionBinNoticeSheet: View {
    let notice: DeleteSessionBinNotice
    let onDone: () -> Void

    @EnvironmentObject var i18n: I18n

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            Image(systemName: "folder")
                .font(.system(size: 26))
                .foregroundStyle(.secondary)
            Text(i18n.plural("common.sessions.deleteSessionBinNotice", count: notice.count))
                .fixedSize(horizontal: false, vertical: true)
            HStack {
                Spacer()
                Button(i18n.t("desktop.menu.project.showInFinder")) {
                    NSWorkspace.shared.activateFileViewerSelecting([notice.folder])
                    onDone()
                }
                Button(i18n.t("common.buttons.ok"), action: onDone)
                    .keyboardShortcut(.defaultAction)
            }
            .padding(.top, 4)
        }
        .padding(22)
        .frame(width: 420)
    }
}

// MARK: - Presentation

/// The three outcomes of a Delete Session, hung on the window as one modifier so
/// `ContentView.body` grows by one line.
struct DeleteSessionPresentation: ViewModifier {
    @ObservedObject var bridgeHandler: BridgeHandler
    let identity: SessionDeletionAPI.Identity
    let i18n: I18n

    @State private var confirm: PendingDeleteSession?
    @State private var binNotice: DeleteSessionBinNotice?
    @State private var failedNumber: Int?

    func body(content: Content) -> some View {
        content
            .onChange(of: bridgeHandler.deleteSessionAsk) { _, ask in
                guard let ask else { return }
                Task { await begin(ask.sessionID) }
            }
            .sheet(item: $confirm) { pending in
                DeleteSessionSheet(
                    preview: pending.preview,
                    onCancel: { confirm = nil },
                    onConfirm: { Task { await finish(pending.preview) } }
                )
                .environmentObject(i18n)
            }
            .sheet(item: $binNotice) { notice in
                DeleteSessionBinNoticeSheet(notice: notice, onDone: { binNotice = nil })
                    .environmentObject(i18n)
            }
            .alert(
                failedNumber.map { i18n.t("common.sessions.deleteSessionFailed", ["number": String($0)]) } ?? "",
                isPresented: Binding(get: { failedNumber != nil }, set: { if !$0 { failedNumber = nil } })
            ) {
                Button(i18n.t("common.buttons.ok"), role: .cancel) {}
            }
    }

    @MainActor private func begin(_ sessionID: String) async {
        guard confirm == nil else { return }
        guard let preview = await SessionDeletionAPI.preview(sessionID, identity: identity) else {
            failedNumber = Int(sessionID.dropFirst()) ?? 0
            return
        }
        if preview.refusal != nil {
            // A run or a paid pass began after the row drew its trash.
            failedNumber = preview.session_number
            return
        }
        confirm = PendingDeleteSession(preview: preview)
    }

    @MainActor private func finish(_ preview: DeletionPreview) async {
        let outcome = await SessionDeletionAPI.delete(preview.session_id, digest: preview.digest, identity: identity)
        confirm = nil
        guard let outcome else {
            failedNumber = preview.session_number
            return
        }
        // This window re-reads at once; the others at their next condition poll.
        bridgeHandler.menuAction("sessionDeleted")
        if !outcome.binned.isEmpty {
            binNotice = DeleteSessionBinNotice(
                count: outcome.binned.count, folder: URL(fileURLWithPath: outcome.bin_folder))
        }
    }
}
