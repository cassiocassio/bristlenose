import AppKit
import SwiftUI

/// A refused startup, as the boot pane and the run cover draw it: the stock
/// unavailable layout, the refusal's own words, and only the actions its case has.
///
/// Retry is for a run another Mac may finish; a study a newer Bristlenose updated
/// is not fixed by trying again, so it has none. A development build's refusal
/// reveals the copy it left (docs/mockups/newer-study-refusal.html, approved
/// 12 Dec 2026).
struct StartupRefusalPane: View {
    let refusal: StudyStartupRefusal
    let projectFolder: URL?
    let retry: () -> Void

    @EnvironmentObject var i18n: I18n

    var body: some View {
        ContentUnavailableView {
            Label(refusal.headline(using: i18n), systemImage: "exclamationmark.triangle")
        } description: {
            StartupRefusalText(refusal: refusal)
        } actions: {
            if refusal.reason != .newerStudy {
                Button(i18n.t("desktop.boot.retry"), action: retry)
                    .keyboardShortcut(.defaultAction)
            } else if let copy = projectFolder.flatMap(refusal.copyURL(projectFolder:)) {
                Button(i18n.t("desktop.menu.project.showInFinder")) {
                    NSWorkspace.shared.activateFileViewerSelecting([copy])
                }
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
    }
}

/// The refusal's sentences: what happened, then what to do or what is left, if any.
struct StartupRefusalText: View {
    let refusal: StudyStartupRefusal

    @EnvironmentObject var i18n: I18n

    var body: some View {
        VStack(spacing: 12) {
            Text(refusal.detail(using: i18n))
            if let consequence = refusal.consequence(using: i18n) {
                Text(consequence)
            }
        }
    }
}
