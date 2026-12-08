import SwiftUI

/// The Notebook's toolbar Aa and its popover: Font, Text Size and the shared
/// Break Long Quoted Paragraphs (docs/design-notebook-type-menu.md §3.2; the
/// mockup docs/mockups/notebook-type-menu.html, frame "Toolbar").
///
/// The Display popover's structure (owner, 8 Dec 2026: "the right structure for
/// the menu from the toolbar"), with the Notebook's choices: Font as two rows
/// whose disc shows "Aa" in the face, the chosen one an accent disc; Text Size as
/// a continuous slider, Density's, with its three stops named under it; the Break tick row. Same metrics
/// as `DisplayPopoverContent`. It is its own design, apart from the menu bar's
/// Format ▸ Font and Text Size, which set the same values.
///
/// Nothing here writes a preference: a choice goes to the SPA through
/// `menuAction`, which validates, saves and mirrors it back. The popover stays
/// open while the reader tries settings; Escape or a click outside closes it.
struct NotebookFormatButton: View {
    @ObservedObject var bridgeHandler: BridgeHandler
    @ObservedObject var i18n: I18n

    @State private var isPresented = false

    var body: some View {
        Button {
            isPresented.toggle()
        } label: {
            // `textformat`, the literal "Aa", as the web's mark and the popover's discs
            // (`textformat.size` is Heading's, and Quotes' Display button's).
            Label(i18n.t("notebook.type.button"), systemImage: "textformat")
        }
        .help(i18n.t("notebook.type.button"))
        // Nothing to send a choice to without a live report.
        .disabled(bridgeHandler.commandTab == nil)
        .popover(isPresented: $isPresented, arrowEdge: .bottom) {
            NotebookTypePopoverContent(bridgeHandler: bridgeHandler, i18n: i18n)
        }
    }
}

struct NotebookTypePopoverContent: View {
    @ObservedObject var bridgeHandler: BridgeHandler
    @ObservedObject var i18n: I18n

    private var prefs: NotebookTypePrefs { bridgeHandler.notebookTypePrefs }

    /// The slider's value while it is being moved, and the bookkeeping that keeps
    /// it from stuttering: DisplayPopoverContent's Density slider, unchanged in
    /// kind (owner, 8 Dec 2026: "smooth like we did in the quotes"). The report
    /// echoes each value a moment later; showing the echo mid-drag would make the
    /// thumb jump.
    @State private var dragging: Double?
    @State private var editing = false
    @State private var lastSent = Date.distantPast
    /// A send held back by the throttle, so the last step is never dropped.
    @State private var trailing: Task<Void, Never>?
    /// Gives up waiting for an echo, so the thumb can never stay frozen.
    @State private var settle: Task<Void, Never>?

    private func choose(_ action: String, _ value: Any) {
        bridgeHandler.menuAction(action, payload: ["value": value])
    }

    // MARK: - Pieces (DisplayPopoverContent's metrics)

    private func sectionHeader(_ title: String) -> some View {
        Text(title)
            .font(.subheadline.weight(.semibold))
            .foregroundStyle(.secondary)
            .padding(.horizontal, 14)
            .padding(.top, 8)
            .padding(.bottom, 4)
    }

    /// One of a pair: "Aa" set in the face, the chosen row's disc in the accent.
    private func fontRow(_ value: String, title: String, face: Font) -> some View {
        let selected = prefs.font == value
        return Button {
            choose("setNotebookFont", value)
        } label: {
            HStack(spacing: 10) {
                Text(verbatim: "Aa")
                    .font(face)
                    .foregroundStyle(selected ? Color.white : Color.primary)
                    .frame(width: 28, height: 28)
                    .background(Circle().fill(selected ? Color.accentColor : Color.secondary.opacity(0.18)))
                    .accessibilityHidden(true)
                Text(title)
                Spacer(minLength: 0)
            }
            .padding(.horizontal, 14)
            .padding(.vertical, 3)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityAddTraits(selected ? .isSelected : [])
    }

    /// An on/off setting: the tick on the first line when the title wraps (it
    /// wraps in several locales, never truncates), and read as a toggle.
    private func tickRow(_ title: String, on: Bool, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            HStack(alignment: .firstTextBaseline, spacing: 8) {
                Image(systemName: "checkmark")
                    .font(.system(size: 12, weight: .semibold))
                    .opacity(on ? 1 : 0)
                    .frame(width: 14)
                    .accessibilityHidden(true)
                Text(title)
                Spacer(minLength: 0)
            }
            .padding(.horizontal, 14)
            .padding(.vertical, 5)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        // VoiceOver reads it as what it is, a switch with its state.
        .accessibilityRepresentation {
            Toggle(title, isOn: Binding(get: { on }, set: { _ in action() }))
        }
    }

    // MARK: - Text Size (Density's slider, by the same logic)

    /// The nearest named stop, for VoiceOver to say.
    private func sizeWord(_ s: Double) -> String {
        if s < 0.25 { return i18n.t("notebook.type.small") }
        if s > 0.75 { return i18n.t("notebook.type.large") }
        return i18n.t("notebook.type.medium")
    }

    private func sendSize(_ v: Double) {
        lastSent = Date()
        choose("setNotebookSize", DensitySliderLogic.rounded(v))
    }

    /// Live while dragging so the page follows, but not every pixel; a step the
    /// throttle holds back still goes out a moment later.
    private func scheduleSize(_ v: Double) {
        trailing?.cancel()
        if DensitySliderLogic.shouldSendNow(now: Date(), lastSent: lastSent) {
            sendSize(v)
        } else {
            trailing = Task {
                try? await Task.sleep(nanoseconds: DensitySliderLogic.trailingDelay)
                if !Task.isCancelled { sendSize(v) }
            }
        }
        armSettle()
    }

    /// After the last change, stop showing the slider's own value and follow the
    /// report again, whether or not an echo arrived.
    private func armSettle() {
        settle?.cancel()
        settle = Task {
            try? await Task.sleep(nanoseconds: DensitySliderLogic.settleDelay)
            if !Task.isCancelled { dragging = nil }
        }
    }

    private var sizeControl: some View {
        let shown = dragging ?? prefs.size
        return VStack(spacing: 2) { sizeSlider(shown); sizeWords }
            // The report's echo of what was sent hands the thumb back to it.
            .onChange(of: prefs.size) { _, newValue in
                if !editing, let d = dragging, DensitySliderLogic.echoMatches(shown: d, report: newValue) { dragging = nil }
            }
    }

    private func sizeSlider(_ shown: Double) -> some View {
        HStack(spacing: 10) {
            Image(systemName: "textformat.size.smaller")
                .foregroundStyle(.secondary)
                .accessibilityHidden(true)
            Slider(
                value: Binding(
                    get: { shown },
                    set: { v in
                        // Near Medium a mouse drag settles on it exactly, as Density on Normal.
                        let s = DensitySliderLogic.snapped(v, mouseEditing: editing)
                        dragging = s
                        scheduleSize(s)
                    }
                ),
                in: 0...1,
                onEditingChanged: { began in
                    editing = began
                    if !began, let d = dragging {
                        // The final value always goes, and the thumb stays where it was
                        // let go until the report echoes it.
                        trailing?.cancel()
                        sendSize(d)
                        armSettle()
                    }
                }
            )
            .accessibilityLabel(i18n.t("notebook.type.textSize"))
            // The nearest name and the number, so each step says something.
            .accessibilityValue("\(sizeWord(shown)), \(Int((shown * 100).rounded()))%")
            Image(systemName: "textformat.size.larger")
                .foregroundStyle(.secondary)
                .accessibilityHidden(true)
        }
        .padding(.horizontal, 14)
        .padding(.vertical, 2)
    }

    /// The three names under the slider, at its ends and its middle, as Density's.
    private var sizeWords: some View {
        ZStack {
            HStack {
                Text(i18n.t("notebook.type.small"))
                Spacer(minLength: 0)
                Text(i18n.t("notebook.type.large"))
            }
            Text(i18n.t("notebook.type.medium"))
        }
        .font(.caption)
        .foregroundStyle(.secondary)
        .padding(.horizontal, 14)
        .accessibilityHidden(true)
    }

    // MARK: - Body

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            sectionHeader(i18n.t("notebook.type.font"))
            // The report's serif is Georgia (--bn-font-editorial); its sans is the system face.
            fontRow("serif", title: i18n.t("notebook.type.serif"), face: .custom("Georgia", size: 13))
            fontRow("sans", title: i18n.t("notebook.type.sansSerif"), face: .system(size: 13))

            Divider().padding(.vertical, 6)

            sectionHeader(i18n.t("notebook.type.textSize"))
            sizeControl

            Divider().padding(.vertical, 6)

            // The Quotes setting, the same key (`setDisplayBreaks`), shown here
            // because the Notebook shows quotes.
            tickRow(i18n.t("common.toolbar.displayBreakParagraphs"), on: bridgeHandler.displayPrefs.breaksOn) {
                choose("setDisplayBreaks", bridgeHandler.displayPrefs.breaksOn ? "off" : "on")
            }
            .padding(.bottom, 4)
        }
        .frame(width: 270)
        .disabled(bridgeHandler.commandTab == nil)
    }
}
