import AppKit

/// The notebook's outputs, one list for every surface (docs/design-notebook.md
/// §12, §9.4): on the Mac, Save Notebook As…'s Format pop-up (`NotebookSaveAs`)
/// and the routes it fetches; in a browser, the web Export menu's rows and dialog;
/// and the pasteboard types a copy writes. The page's `notebookFormats.ts` is the
/// same list, and `tests/fixtures/notebook-formats-contract.json` holds the two
/// (and the server's routes) together: `NotebookFormatContractTests` here, vitest
/// and pytest there. The raw value is the `format` a route or message carries.
enum NotebookFormat: String, CaseIterable, Sendable {
    case html, md, docx

    enum Door: String, Sendable { case export, saveAs }

    /// Export Notebook… (the page) or Save Notebook As ▸ (a file): the web Export
    /// menu's doors. The Mac has one row, Save Notebook As…, and a Format pop-up.
    var door: Door { self == .html ? .export : .saveAs }

    /// GET /api/projects/{id}/notebook/<route>.
    var route: String {
        switch self {
        case .html: "export.html"
        case .md: "export.md"
        case .docx: "export.docx"
        }
    }

    var fileExtension: String {
        switch self {
        case .html: "html"
        case .md: "md"
        case .docx: "docx"
        }
    }

    var mime: String {
        switch self {
        case .html: "text/html"
        case .md: "text/markdown"
        case .docx: "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        }
    }

    /// Its UTType's identifier, for a save panel or the pasteboard.
    var typeIdentifier: String {
        switch self {
        case .html: "public.html"
        case .md: "net.daringfireball.markdown"
        case .docx: "org.openxmlformats.wordprocessingml.document"
        }
    }

    /// The menu row's words and the dialog's heading, as keys `I18n.t` reads.
    var labelKey: String {
        switch self {
        case .html: "notebook.exportNotebook"
        case .md: "notebook.saveAsMarkdown"
        case .docx: "notebook.saveAsWord"
        }
    }

    var headingKey: String {
        switch self {
        case .html: "notebook.dialog.exportHeading"
        case .md: "notebook.dialog.markdownHeading"
        case .docx: "notebook.dialog.wordHeading"
        }
    }

    /// The format's own noun, for the save panel's Format pop-up ("Web Page").
    var nameKey: String {
        switch self {
        case .html: "notebook.formats.html"
        case .md: "notebook.formats.md"
        case .docx: "notebook.formats.docx"
        }
    }

    /// The web Export menu's Save Notebook As ▸ rows, in order.
    static var saveAs: [NotebookFormat] { allCases.filter { $0.door == .saveAs } }

    /// What a copy from the notebook puts on the pasteboard, in order: the
    /// page's rich HTML, then its plain text (`notebookClipboard.ts`).
    static let clipboard: [NSPasteboard.PasteboardType] = [.html, .string]

    /// Copy as Markdown: the page's Markdown as plain text, so it pastes as
    /// typed anywhere, and under Markdown's own type for an app that asks for it.
    static func writeMarkdown(_ markdown: String, to board: NSPasteboard = .general) {
        board.clearContents()
        board.setString(markdown, forType: .string)
        board.setString(markdown, forType: NSPasteboard.PasteboardType(NotebookFormat.md.typeIdentifier))
    }

    /// The page's answer to `copyAsMarkdown`: its Markdown, or nil with nothing to copy.
    static func markdown(fromAnswer answer: Any?) -> String? {
        guard let text = (answer as? [String: Any])?["markdown"] as? String, !text.isEmpty else { return nil }
        return text
    }
}
