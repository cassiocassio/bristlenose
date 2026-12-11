import AppKit

// The row of Finder's seven colours in the sidebar's context menus, drawn by
// us (`docs/design-finder-tags.md`, "Menus"). Shown only with
// `BristlenoseFinderTags` on.
//
// Why not AppKit's `NSMenu.palette`: on macOS 27 it draws its tick and its
// hover "+" and "×" about 4 pt up and right of the swatch, white on the light
// menu (`docs/research/nsmenu-palette-macos27/`). Finder draws its own row, so
// we do too, measured against Finder on macOS 27 (11 Dec 2026), and it looks
// the same on 15, 26 and 27.
//
// AppKit-only on purpose: the probe that renders it on the Tart guests
// compiles this file on its own.

// MARK: - What the row shows

/// The row's state: which colours are applied and which one the pointer is
/// over. Everything the row draws is read from here.
struct FinderTagPaletteState: Equatable {
    /// The mark on a swatch.
    enum Mark: Equatable {
        case none
        /// Applied, pointer elsewhere.
        case tick
        /// Not applied, pointer over it: a click adds it.
        case add
        /// Applied, pointer over it: a click removes it.
        case remove
    }

    /// Colour numbers, left to right.
    let order: [Int]
    private(set) var applied: Set<Int>
    /// The colour under the pointer; nil when it is on none.
    var hovered: Int?
    /// Whether a release in the row chooses a colour: only once the pointer
    /// has moved or been pressed in it. A menu that opens with the pointer
    /// already over the row is then not changed by the release of the very
    /// click that opened it, as AppKit's own items are not.
    private(set) var armed = false

    init(order: [Int], applied: Set<Int>) {
        self.order = order
        self.applied = applied.intersection(order)
    }

    func mark(for colour: Int) -> Mark {
        let on = applied.contains(colour)
        if hovered == colour { return on ? .remove : .add }
        return on ? .tick : .none
    }

    /// The pointer moved or was pressed in the row.
    mutating func arm() { armed = true }

    /// A mouse release over `colour` (nil: over no swatch): a press if the
    /// row is armed, nothing otherwise.
    mutating func release(over colour: Int?) -> (colour: Int, on: Bool)? {
        guard armed, let colour else { return nil }
        return press(colour)
    }

    /// What the caption under the row says: the colour under the pointer,
    /// and whether a click would remove it (else add it). Nil when the
    /// pointer is on no swatch, and the caption line is blank.
    var caption: (colour: Int, removes: Bool)? {
        hovered.map { ($0, applied.contains($0)) }
    }

    /// A press flips one colour; the change is what to tell the owner. Nil
    /// for a colour the row does not show.
    mutating func press(_ colour: Int) -> (colour: Int, on: Bool)? {
        guard order.contains(colour) else { return nil }
        let on = !applied.contains(colour)
        if on { applied.insert(colour) } else { applied.remove(colour) }
        return (colour, on)
    }
}

/// Where the swatches sit, in the row's flipped coordinates. Measured on
/// Finder's own row, macOS 27 (11 Dec 2026): 13 pt swatches on a 23 pt
/// pitch, 19 pt under the pointer, the first one's left edge on the menu's
/// title column.
struct FinderTagPaletteLayout {
    static let diameter: CGFloat = 13
    static let hoverDiameter: CGFloat = 19
    static let pitch: CGFloat = 23
    /// The swatches' line.
    static let height: CGFloat = 26
    /// The caption's line under it, a menu item's height: Finder shows
    /// "Add “Red”" there while the pointer is on a swatch.
    static let captionHeight: CGFloat = 22
    /// The first swatch's left edge from the menu's own left edge: where the
    /// titles of a menu without a state column begin.
    static let leading: CGFloat = 16
    /// Room after the last swatch, so a menu narrower than the row grows.
    static let trailing: CGFloat = 14

    let count: Int

    /// The swatches' natural width; a wider menu stretches the view, and the
    /// swatches stay left-aligned.
    var width: CGFloat {
        count == 0 ? 0 : Self.leading + Self.pitch * CGFloat(count - 1) + Self.diameter + Self.trailing
    }

    /// The row's width: the swatches' or the widest caption's, whichever is
    /// more. Measured over every caption the row can show, so the menu is as
    /// wide when it opens as it will ever be, and no caption is cut short.
    func width(widestCaption: CGFloat) -> CGFloat {
        max(width, (Self.leading + widestCaption + Self.trailing).rounded(.up))
    }

    /// Where the caption's text goes, for a row `width` wide.
    func captionRect(width: CGFloat) -> CGRect {
        CGRect(x: Self.leading, y: Self.height,
               width: max(0, width - Self.leading - Self.trailing), height: Self.captionHeight)
    }

    func centre(of index: Int) -> CGPoint {
        CGPoint(x: Self.leading + Self.diameter / 2 + Self.pitch * CGFloat(index), y: Self.height / 2)
    }

    func swatch(_ index: Int, grown: Bool) -> CGRect {
        let d = grown ? Self.hoverDiameter : Self.diameter
        let c = centre(of: index)
        return CGRect(x: c.x - d / 2, y: c.y - d / 2, width: d, height: d)
    }

    /// The swatch whose cell holds `point`: one pitch wide, the row's full
    /// height, so the pointer never falls between two swatches.
    func index(at point: CGPoint) -> Int? {
        guard point.y >= 0, point.y <= Self.height else { return nil }
        let first = Self.leading + Self.diameter / 2 - Self.pitch / 2
        let i = Int(((point.x - first) / Self.pitch).rounded(.down))
        return (0..<count).contains(i) ? i : nil
    }
}

// MARK: - The view

/// The row itself, set as a menu item's `view`. A click toggles one colour
/// and closes the menu, as Finder's does. Each swatch is its own
/// accessibility element (a checkbox named after its colour).
final class FinderTagPaletteRowView: NSView {
    struct Swatch {
        let number: Int
        let colour: NSColor
        let name: String
    }

    /// The caption's two wordings, each with `%@` for the colour's name
    /// (Finder's own, from `desktop.menu.finderTags.*`).
    struct CaptionFormats {
        let add: String
        let remove: String

        func text(removes: Bool, name: String) -> String {
            String(format: removes ? remove : add, name)
        }
    }

    /// The caption's font: a menu item's, as Finder's caption is.
    static let captionAttributes: [NSAttributedString.Key: Any] = [
        .font: NSFont.menuFont(ofSize: 0),
    ]

    /// The widest caption the row can show, over every colour and both
    /// wordings.
    static func widestCaption(_ swatches: [Swatch], _ formats: CaptionFormats) -> CGFloat {
        swatches.flatMap { s in [false, true].map { formats.text(removes: $0, name: s.name) } }
            .map { ($0 as NSString).size(withAttributes: captionAttributes).width }
            .max() ?? 0
    }

    let swatches: [Swatch]
    private(set) var state: FinderTagPaletteState
    private let layoutGeometry: FinderTagPaletteLayout
    let captionFormats: CaptionFormats
    private let onChange: (_ colour: Int, _ on: Bool) -> Void
    private var elements: [SwatchElement] = []

    /// The caption, a stock label in the grey of a disabled menu item, as
    /// Finder's caption is. A label rather than text drawn in `draw(_:)`:
    /// inside a menu AppKit draws a label's grey as it draws its own dimmed
    /// titles, while the same colour drawn by hand came out paler on 26 and
    /// 27 and all but vanished on 15 in Dark (65 on a 66 ground; measured in
    /// offscreen renders, 11 Dec 2026).
    let captionLabel: NSTextField = {
        let label = NSTextField(labelWithString: "")
        label.font = NSFont.menuFont(ofSize: 0)
        label.textColor = .disabledControlTextColor
        label.lineBreakMode = .byClipping
        label.isHidden = true
        label.setAccessibilityElement(false)
        return label
    }()

    init(swatches: [Swatch], applied: Set<Int>, captionFormats: CaptionFormats,
         onChange: @escaping (_ colour: Int, _ on: Bool) -> Void) {
        self.swatches = swatches
        self.captionFormats = captionFormats
        self.onChange = onChange
        state = FinderTagPaletteState(order: swatches.map(\.number), applied: applied)
        layoutGeometry = FinderTagPaletteLayout(count: swatches.count)
        let width = layoutGeometry.width(widestCaption: Self.widestCaption(swatches, captionFormats))
        super.init(frame: NSRect(x: 0, y: 0, width: width,
                                 height: FinderTagPaletteLayout.height + FinderTagPaletteLayout.captionHeight))
        autoresizingMask = [.width]
        setAccessibilityElement(true)
        setAccessibilityRole(.group)
        elements = swatches.indices.map { SwatchElement(row: self, index: $0) }
        setAccessibilityChildren(elements)
        addSubview(captionLabel)
    }

    @available(*, unavailable)
    required init?(coder: NSCoder) { fatalError("init(coder:) has not been implemented") }

    override var isFlipped: Bool { true }

    // MARK: Pointer

    override func updateTrackingAreas() {
        super.updateTrackingAreas()
        for area in trackingAreas { removeTrackingArea(area) }
        addTrackingArea(NSTrackingArea(
            rect: .zero,
            options: [.mouseEnteredAndExited, .mouseMoved, .activeAlways, .inVisibleRect,
                      .enabledDuringMouseDrag],
            owner: self))
    }

    override func mouseEntered(with event: NSEvent) { hover(event) }
    override func mouseMoved(with event: NSEvent) { state.arm(); hover(event) }
    override func mouseDragged(with event: NSEvent) { state.arm(); hover(event) }
    override func rightMouseDragged(with event: NSEvent) { state.arm(); hover(event) }
    override func mouseExited(with event: NSEvent) { setHovered(nil) }
    override func mouseDown(with event: NSEvent) {
        track(event, until: .leftMouseUp, dragging: .leftMouseDragged)
    }
    override func rightMouseDown(with event: NSEvent) {
        track(event, until: .rightMouseUp, dragging: .rightMouseDragged)
    }

    // A menu acts on the release, whichever button opened it (a right press
    // dragged onto a swatch and let go chooses it, as in any context menu).
    override func mouseUp(with event: NSEvent) { release(event) }
    override func rightMouseUp(with event: NSEvent) { release(event) }

    /// A press in the row is followed to its release here. Left to the menu,
    /// macOS 15 takes the release from a view that returned from `mouseDown`
    /// and closes the menu without a choice (measured in a 15.7 guest, 11 Dec
    /// 2026; 26 and 27 hand the release on).
    private func track(_ down: NSEvent, until up: NSEvent.EventType, dragging: NSEvent.EventType) {
        state.arm()
        hover(down)
        guard let window else { return }
        while let next = window.nextEvent(matching: [NSEvent.EventTypeMask(type: up),
                                                     NSEvent.EventTypeMask(type: dragging)]) {
            if next.type == up { release(next); return }
            hover(next)
        }
    }

    private func swatchIndex(_ event: NSEvent) -> Int? {
        layoutGeometry.index(at: convert(event.locationInWindow, from: nil))
    }

    private func hover(_ event: NSEvent) {
        setHovered(swatchIndex(event).map { swatches[$0].number })
    }

    private func release(_ event: NSEvent) {
        guard let change = state.release(over: swatchIndex(event).map { swatches[$0].number })
        else { return }
        committed(change)
    }

    /// Shows the pointer over a colour, or over none. For the hover and for
    /// the offscreen renders.
    func setHovered(_ colour: Int?) {
        guard state.hovered != colour else { return }
        state.hovered = colour
        needsDisplay = true
        showCaption()
    }

    /// Toggles a colour, closes the menu and tells the owner: the
    /// accessibility press and the tests; a click comes through `release`.
    func press(_ colour: Int) {
        guard let change = state.press(colour) else { return }
        committed(change)
    }

    private func committed(_ change: (colour: Int, on: Bool)) {
        let colour = change.colour
        needsDisplay = true
        showCaption()
        if let i = swatches.firstIndex(where: { $0.number == colour }) {
            NSAccessibility.post(element: elements[i], notification: .valueChanged)
        }
        closeMenu()
        onChange(change.colour, change.on)
    }

    private func closeMenu() {
        guard var menu = enclosingMenuItem?.menu else { return }
        while let parent = menu.supermenu { menu = parent }
        menu.cancelTracking()
    }

    // MARK: Drawing

    override func draw(_ dirtyRect: NSRect) {
        // The pointer's swatch last, so its grown edge lies over its neighbours.
        let indices = swatches.indices.sorted { a, b in
            (swatches[a].number == state.hovered ? 1 : 0) < (swatches[b].number == state.hovered ? 1 : 0)
        }
        for i in indices { drawSwatch(i) }
    }

    override func layout() {
        super.layout()
        // The label's cell pads its text by 2 pt a side: widen the frame by
        // that, so the text itself starts on the title column.
        let rect = layoutGeometry.captionRect(width: bounds.width)
        let height = captionLabel.intrinsicContentSize.height
        captionLabel.frame = CGRect(x: rect.minX - 2, y: (rect.midY - height / 2).rounded(),
                                    width: rect.width + 4, height: height)
    }

    /// Finder's "Add “Red”" or "Remove “Red”" for the colour under the
    /// pointer; nil when it is on none.
    private var currentCaption: String? {
        guard let caption = state.caption,
              let swatch = swatches.first(where: { $0.number == caption.colour }) else { return nil }
        return captionFormats.text(removes: caption.removes, name: swatch.name)
    }

    private func showCaption() {
        captionLabel.stringValue = currentCaption ?? ""
        captionLabel.isHidden = currentCaption == nil
    }

    /// The caption showing now, as the label shows it; nil when hidden.
    var captionText: String? { captionLabel.isHidden ? nil : captionLabel.stringValue }

    private func drawSwatch(_ i: Int) {
        let swatch = swatches[i]
        let mark = state.mark(for: swatch.number)
        let grown = swatch.number == state.hovered
        let rect = layoutGeometry.swatch(i, grown: grown)
        // The sidebar dots' recipe (`FinderTagDotsView`): a lightened fill and
        // a hairline of the colour itself.
        (swatch.colour.blended(withFraction: 0.2, of: .white) ?? swatch.colour).setFill()
        NSBezierPath(ovalIn: rect).fill()
        let edge = NSBezierPath(ovalIn: rect.insetBy(dx: 0.25, dy: 0.25))
        edge.lineWidth = 0.5
        swatch.colour.setStroke()
        edge.stroke()
        guard let symbol = Self.symbol(for: mark) else { return }
        symbol.draw(in: Self.markRect(symbol.size, on: rect))
    }

    /// Where a mark of `size` goes: centred on the swatch, whatever the
    /// swatch's size. The thing AppKit's palette gets wrong on macOS 27.
    static func markRect(_ size: CGSize, on swatch: CGRect) -> CGRect {
        CGRect(x: swatch.midX - size.width / 2, y: swatch.midY - size.height / 2,
               width: size.width, height: size.height)
    }

    /// White marks, as Finder's: a tick on an applied colour, "+" and "×"
    /// under the pointer.
    static func symbol(for mark: FinderTagPaletteState.Mark) -> NSImage? {
        let name: String
        let size: CGFloat
        switch mark {
        case .none: return nil
        case .tick: name = "checkmark"; size = 7
        case .add: name = "plus"; size = 9
        case .remove: name = "xmark"; size = 8
        }
        let config = NSImage.SymbolConfiguration(pointSize: size, weight: .bold)
            .applying(NSImage.SymbolConfiguration(paletteColors: [.white]))
        return NSImage(systemSymbolName: name, accessibilityDescription: nil)?
            .withSymbolConfiguration(config)
    }

    // MARK: Accessibility

    /// One swatch for VoiceOver: a checkbox named after its colour, checked
    /// when applied, pressed to toggle.
    final class SwatchElement: NSAccessibilityElement {
        private weak var row: FinderTagPaletteRowView?
        let index: Int

        init(row: FinderTagPaletteRowView, index: Int) {
            self.row = row
            self.index = index
            super.init()
            setAccessibilityParent(row)
            setAccessibilityRole(.checkBox)
            setAccessibilityLabel(row.swatches[index].name)
            setAccessibilityFrameInParentSpace(row.layoutGeometry.swatch(index, grown: true))
        }

        override func accessibilityValue() -> Any? {
            guard let row else { return nil }
            return NSNumber(value: row.state.applied.contains(row.swatches[index].number) ? 1 : 0)
        }

        override func accessibilityPerformPress() -> Bool {
            guard let row else { return false }
            row.press(row.swatches[index].number)
            return true
        }
    }
}
