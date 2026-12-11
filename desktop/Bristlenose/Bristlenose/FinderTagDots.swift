import AppKit

// The sidebar's Finder-tag dots (`docs/design-finder-tags.md`, step 2b). Shown
// only with `BristlenoseFinderTags` on.

// MARK: - The colour Finder draws

/// Which colour Finder draws for a tag. Measured on macOS 27 (8 Dec 2026):
/// a **standard colour name wins** whatever number is stored with it ("Red"
/// stored as 4, 1, 0 or with no number draws red, matched without regard to
/// case, "Grey" and "Gray" alike); **any other name draws its stored number**
/// (a custom tag stored as 3 draws purple, as 6 red). It matters because
/// iCloud Drive rewrites every stored number to 1 about thirty seconds after
/// upload, so reading the number alone would grey every tag in iCloud.
enum FinderTagColour {
    /// Finder's own names, every spelling it was seen to accept in English.
    static let englishNames: [String: Int] = [
        "gray": 1, "grey": 1, "green": 2, "purple": 3,
        "blue": 4, "yellow": 5, "red": 6, "orange": 7,
    ]

    /// The standard names, lowercased: the system's labels in the user's
    /// language (`NSWorkspace.fileLabels`, index = colour number) and English.
    static func standardNames(fileLabels: [String]) -> [String: Int] {
        var names = englishNames
        for (number, label) in fileLabels.enumerated() where (1...7).contains(number) {
            names[label.lowercased()] = number
        }
        return names
    }

    static let current = standardNames(fileLabels: NSWorkspace.shared.fileLabels)

    /// The system's names for the seven colours, index = colour number: the
    /// palette's titles and a folder colour's name. English if the system
    /// gives fewer than eight.
    static let labelNames: [String] = {
        let labels = NSWorkspace.shared.fileLabels
        return labels.count >= 8 ? labels : FinderTagReader.legacyNames
    }()

    static func labelName(_ number: Int) -> String {
        labelNames.indices.contains(number) ? labelNames[number] : ""
    }

    /// The colours a palette shows as applied: those a tag carries by its
    /// **name**. A custom tag that is red doesn't tick red, because unticking
    /// red would not remove it (`FinderTagWriter`).
    static func applied(_ tags: [FinderTag], standard: [String: Int] = current) -> Set<Int> {
        Set(tags.compactMap { standard[$0.name.lowercased()] })
    }

    /// A sidebar folder's colours as tags, so its row draws and names them as
    /// a project's are.
    static func folderTags(_ colours: [Int]) -> [FinderTag] {
        colours.filter { (1...7).contains($0) }.map { FinderTag(name: labelName($0), colour: $0) }
    }

    /// 1–7 when Finder draws a dot for this tag, 0 when it draws none.
    static func number(for tag: FinderTag, standard: [String: Int] = current) -> Int {
        if let named = standard[tag.name.lowercased()] { return named }
        return tag.hasColour ? tag.colour : 0
    }

    /// Finder's dot colours. Not `NSWorkspace.fileLabelColors`, which returns
    /// legacy colours that no longer match what Finder draws.
    static func systemColour(_ number: Int) -> NSColor? {
        switch number {
        case 1: return .systemGray
        case 2: return .systemGreen
        case 3: return .systemPurple
        case 4: return .systemBlue
        case 5: return .systemYellow
        case 6: return .systemRed
        case 7: return .systemOrange
        default: return nil
        }
    }
}

// MARK: - The column, measured once per reload

/// The trailing columns every project and folder row reserves, from the whole
/// index, never from what is scrolled into view or inside an expanded folder,
/// so neither scrolling nor opening a folder moves a column.
struct FinderTagColumns: Equatable {
    /// At most three dots, as Finder shows (cap not yet confirmed).
    static let maxDots = 3
    static let diameter: CGFloat = 10
    static let step: CGFloat = 5

    /// The dots column's width; 0 when nothing in the index is tagged.
    var dotsWidth: CGFloat
    /// Variant B: an antenna slot on every row while any project has agent
    /// access, on none otherwise.
    var antennaSlot: Bool

    static func width(dots: Int) -> CGFloat {
        dots == 0 ? 0 : diameter + step * CGFloat(dots - 1)
    }

    static func compute(tags: [UUID: [FinderTag]], projects: [Project], folders: [Folder] = [],
                        standard: [String: Int] = FinderTagColour.current) -> FinderTagColumns {
        let projectMost = projects.map { project in
            min(maxDots, (tags[project.id] ?? []).filter {
                FinderTagColour.number(for: $0, standard: standard) != 0
            }.count)
        }.max() ?? 0
        let folderMost = folders.map { min(maxDots, FinderTagColour.folderTags($0.colours).count) }.max() ?? 0
        let most = max(projectMost, folderMost)
        return FinderTagColumns(dotsWidth: width(dots: most),
                                antennaSlot: projects.contains { $0.agentAccess })
    }
}

// MARK: - The cell

/// The cell for project and folder rows with the flag on: an ordinary
/// `NSTableCellView` that also hands the row's selection style to its dots,
/// which draw a white outline on a selected row.
final class FinderTagsCellView: NSTableCellView {
    override var backgroundStyle: NSView.BackgroundStyle {
        didSet {
            for case let dots as FinderTagDotsView in subviews { dots.backgroundStyle = backgroundStyle }
        }
    }
}

// MARK: - The dots

/// A row's dots, right-aligned in their column: 10 pt circles, each further
/// one 5 pt to the left, the last-stored tag leftmost and in front, a 1 pt
/// knockout between overlapping dots, and a white outline on a selected row.
/// Its own tooltip and accessibility element, both the tag names as a list.
final class FinderTagDotsView: NSView {
    private let numbers: [Int]

    /// Room on each side for the selected-row outline, which stands 1 pt
    /// outside the outer dots: the view is the column plus this on both sides,
    /// and the cell places it so the dots themselves sit in the column.
    static let ringPad: CGFloat = 1

    /// The row's selection style, handed down by `FinderTagsCellView`:
    /// `NSTableCellView` forwards it to its own controls only.
    var backgroundStyle: NSView.BackgroundStyle = .normal {
        didSet { if backgroundStyle != oldValue { needsDisplay = true } }
    }

    init(tags: [FinderTag], standard: [String: Int] = FinderTagColour.current) {
        numbers = Array(tags.map { FinderTagColour.number(for: $0, standard: standard) }
            .filter { $0 != 0 }
            .prefix(FinderTagColumns.maxDots))
        super.init(frame: .zero)
        wantsLayer = true
        translatesAutoresizingMaskIntoConstraints = false
        let label = Self.label(for: tags)
        toolTip = label
        setAccessibilityElement(true)
        setAccessibilityRole(.image)
        setAccessibilityLabel(label)
    }

    @available(*, unavailable)
    required init?(coder: NSCoder) { fatalError("init(coder:) has not been implemented") }

    /// The dots this view draws, in stored order. For tests.
    var drawnNumbers: [Int] { numbers }

    /// Every tag's name, coloured or not, as the user's language lists them.
    static func label(for tags: [FinderTag]) -> String {
        ListFormatter.localizedString(byJoining: tags.map(\.name))
    }

    override var isFlipped: Bool { true }

    override func draw(_ dirtyRect: NSRect) {
        guard let context = NSGraphicsContext.current?.cgContext else { return }
        let d = FinderTagColumns.diameter
        let y = (bounds.height - d) / 2
        let selected = backgroundStyle == .emphasized
        // Back to front: the first stored sits at the right edge, behind.
        for (i, number) in numbers.enumerated() {
            guard let colour = FinderTagColour.systemColour(number) else { continue }
            let x = bounds.maxX - Self.ringPad - d - FinderTagColumns.step * CGFloat(i)
            let dot = NSRect(x: x, y: y, width: d, height: d)
            if i > 0 {
                // The knockout: clear a ring round this dot through the dots
                // already drawn, so the row's own colour shows between them.
                context.saveGState()
                context.setBlendMode(.clear)
                context.fillEllipse(in: dot.insetBy(dx: -1, dy: -1))
                context.restoreGState()
            }
            let fill = colour.blended(withFraction: 0.2, of: .white) ?? colour
            fill.setFill()
            NSBezierPath(ovalIn: dot).fill()
            let edge = NSBezierPath(ovalIn: dot.insetBy(dx: 0.25, dy: 0.25))
            edge.lineWidth = 0.5
            colour.setStroke()
            edge.stroke()
            if selected {
                let ring = NSBezierPath(ovalIn: dot.insetBy(dx: -0.5, dy: -0.5))
                ring.lineWidth = 1
                NSColor.white.setStroke()
                ring.stroke()
            }
        }
    }
}

// MARK: - The palette menu

/// Finder's row of colour dots in a context menu: a menu item whose view is
/// our own row (`FinderTagPaletteRowView`). The system primitive is AppKit's
/// `NSMenu.palette`; we depart because on macOS 27 it draws its tick, "+" and
/// "×" off the swatch, white on the light menu, and Apple is unlikely to fix
/// it soon (owner, 11 Dec 2026; `docs/research/nsmenu-palette-macos27/`).
/// Several colours at once, each a toggle; a click toggles one and closes the
/// menu, as Finder's does.
@MainActor
enum FinderTagPalette {
    /// Finder's order in its own menus: red, orange, yellow, green, blue,
    /// purple, grey.
    static let order = [6, 7, 5, 2, 4, 3, 1]

    /// The row's swatches, in `order`, with Finder's colours and the system's
    /// names for them.
    static var swatches: [FinderTagPaletteRowView.Swatch] {
        // A colour missing would shift every name: grey stands in.
        order.map { .init(number: $0, colour: FinderTagColour.systemColour($0) ?? .systemGray,
                          name: FinderTagColour.labelName($0)) }
    }

    /// The caption's wordings in the app's language: Finder's own, lifted
    /// from its `LocalizableMerged.strings` (`TG5`, `TG6`) in every locale.
    static func captionFormats(_ i18n: I18n) -> FinderTagPaletteRowView.CaptionFormats {
        .init(add: i18n.t("desktop.menu.finderTags.add"),
              remove: i18n.t("desktop.menu.finderTags.remove"))
    }

    /// The menu item that draws the row. `onChange` is told each colour the
    /// researcher ticks or unticks.
    static func menuItem(applied: Set<Int>, i18n: I18n,
                         onChange: @escaping (_ colour: Int, _ on: Bool) -> Void) -> NSMenuItem {
        // No title until it is known whether VoiceOver speaks one (design
        // doc, open questions); the view draws in its place.
        let item = NSMenuItem(title: "", action: nil, keyEquivalent: "")
        item.view = FinderTagPaletteRowView(swatches: swatches, applied: applied,
                                            captionFormats: captionFormats(i18n), onChange: onChange)
        return item
    }

    /// The colours applied in a row built by `menuItem`.
    static func selection(in item: NSMenuItem) -> Set<Int> {
        (item.view as? FinderTagPaletteRowView)?.state.applied ?? []
    }
}
