import Foundation

/// The name an analysed study carries in its own folder, for a new sidebar row.
///
/// A study entering the sidebar (cloned from another Mac, analysed with the
/// CLI, removed and dropped again) arrives with the name it was given, not its
/// folder's: the name is Bristlenose's own and travels with the study
/// (docs/design-project-name.md §4). The serve writes it to
/// `bristlenose-output/.bristlenose/intermediate/metadata.json`, and every run
/// from the app writes the sidebar name there; the app only reads it.
///
/// A copy is the exception: it is a new study named after its folder
/// ("Talismanic copy", docs/design-project-identity.md §9), recognised by the
/// `copied_from` its marker gets when it arrives beside its original.
enum StudyName {
    static func metadataURL(forFolder folder: URL) -> URL {
        folder
            .appendingPathComponent("bristlenose-output", isDirectory: true)
            .appendingPathComponent(".bristlenose", isDirectory: true)
            .appendingPathComponent("intermediate", isDirectory: true)
            .appendingPathComponent("metadata.json", isDirectory: false)
    }

    /// The study's stored name, or nil for a copy, an unanalysed folder, or a
    /// file this release cannot read.
    static func stored(inFolder folder: URL) -> String? {
        guard StudyMarker.copiedFrom(folder: folder) == nil,
              let data = try? Data(contentsOf: metadataURL(forFolder: folder)),
              let object = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              let raw = object["project_name"] as? String else { return nil }
        let name = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        return name.isEmpty ? nil : name
    }

    /// The name a new row for `folder` takes: the study's own, else the folder's.
    static func forNewRow(folder: URL) -> String {
        stored(inFolder: folder) ?? ofFolder(folder)
    }

    /// The folder's name as Finder shows it. A path cannot hold a slash, so
    /// Finder stores the "/" a researcher types as ":" on disk, and
    /// `lastPathComponent` hands back the colon: "Q1/Q2 interviews" would
    /// become a row called "Q1:Q2 interviews". Not `displayName(atPath:)`,
    /// which can hide an extension and localises system folders.
    static func ofFolder(_ folder: URL) -> String {
        folder.lastPathComponent.replacingOccurrences(of: ":", with: "/")
    }
}
