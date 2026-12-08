import SwiftUI

/// The Notebook's toolbar Aa and its popover: Font, Text Size and the shared
/// Break Long Quoted Paragraphs (docs/design-notebook-type-menu.md §3.2; the
/// mockup docs/mockups/notebook-type-menu.html, frame "Toolbar").
///
/// The Display popover's structure (owner, 8 Dec 2026: "the right structure for
/// the menu from the toolbar"), with the Notebook's choices: Font as two rows
/// whose disc shows "Aa" in the face, the chosen one an accent disc; Text Size as
/// a slider with three detents named under it; the Break tick row. Same metrics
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
            Label(i18n.t("notebook.type.button"), systemImage: "textformat.size")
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

    /// The sizes in slider order, with their words.
    private var sizes: [(value: String, key: String)] {
        [("small", "notebook.type.small"), ("medium", "notebook.type.medium"), ("large", "notebook.type.large")]
    }

    private func choose(_ action: String, _ value: String) {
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

    private func tickRow(_ title: String, on: Bool, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            HStack(spacing: 8) {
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
        .accessibilityAddTraits(on ? .isSelected : [])
    }

    // MARK: - Text Size

    private var sizeIndex: Double {
        Double(sizes.firstIndex { $0.value == prefs.size } ?? 1)
    }

    private var sizeSlider: some View {
        HStack(spacing: 10) {
            Image(systemName: "textformat.size.smaller")
                .foregroundStyle(.secondary)
                .accessibilityHidden(true)
            Slider(
                value: Binding(
                    get: { sizeIndex },
                    set: { v in
                        let i = min(max(Int(v.rounded()), 0), sizes.count - 1)
                        if sizes[i].value != prefs.size { choose("setNotebookSize", sizes[i].value) }
                    }
                ),
                in: 0...Double(sizes.count - 1),
                step: 1
            )
            .accessibilityLabel(i18n.t("notebook.type.textSize"))
            .accessibilityValue(i18n.t(sizes[Int(sizeIndex)].key))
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
            VStack(spacing: 2) { sizeSlider; sizeWords }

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
