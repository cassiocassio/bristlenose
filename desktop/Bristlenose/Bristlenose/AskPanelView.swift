#if DEBUG
import SwiftUI

// The Ask panel (spike; see AskSession.swift). Word-accurate to
// docs/mockups/agent-panel.html where the spike reaches: step lines, one line
// of meaning with references drawn as links, next steps as cartouches, the
// preview card after the turn, a floating composer with a round up-arrow Send,
// and the model pop-up below it on the trailing side as borderless text.
//
// Strings are English only: a DEBUG-only spike surface (brief: ask before
// shipping English only; this does not ship).

struct AskWindowRoot: View {
    @ObservedObject private var host = AskHost.shared
    @Environment(\.dismissWindow) private var dismissWindow

    var body: some View {
        VStack(spacing: 0) {
            HStack {
                Spacer()
                Button {
                    host.presentation = .composer
                    dismissWindow(id: "ask")
                } label: { Image(systemName: "arrow.down.left.square") }
                    .buttonStyle(.plain).help("Move Ask to Report Window")
            }.padding(8)
            AskPanelView(session: host.session, draft: $host.draft)
        }
            .frame(minWidth: 300, idealWidth: 340, minHeight: 420)
            // The menu bar finds the front window's report through this value
            // (ContentView). Without it, Edit ▸ Undo after a hide reached no
            // report while Ask was in front (review finding 5, states Q4).
            .focusedSceneValue(\.bridge, host.session.bridge)
            .onDisappear { if host.presentation == .window { host.presentation = .fish } }
    }
}

/// The experimental native layer belongs to the report, not its web page.
struct AskOverlay: View {
    @ObservedObject private var host = AskHost.shared
    let bridge: BridgeHandler
    let reportSize: CGSize
    let openWindow: () -> Void
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @AppStorage("BristlenoseDebugAskSnap") private var snap = true
    @State private var resting = CGSize.zero
    @GestureState private var dragging = CGSize.zero

    private func drag(card: Bool) -> some Gesture {
        DragGesture(minimumDistance: 4)
            .updating($dragging) { value, state, _ in state = value.translation }
            .onEnded { value in
                if let window = bridge.webView?.window, !window.frame.contains(NSEvent.mouseLocation) {
                    host.attach(bridge)
                    host.presentation = .window
                    openWindow()
                    return
                }
                let width: CGFloat = card ? min(380, reportSize.width - 24) : 60
                let height: CGFloat = card ? (host.session.items.isEmpty ? 150 : 340) : 60
                let minX = min(0, 24 + width - reportSize.width)
                let minY = min(0, 24 + height - reportSize.height)
                let x = min(0, max(minX, resting.width + value.translation.width))
                let y = min(0, max(minY, resting.height + value.translation.height))
                withAnimation(reduceMotion ? nil : .spring(response: 0.4, dampingFraction: 0.8)) {
                    resting = snap ? CGSize(width: x < minX / 2 ? minX : 0,
                                            height: y < minY / 2 ? minY : 0) : CGSize(width: x, height: y)
                }
            }
    }

    var body: some View {
        let ownsSession = host.session.bridge === bridge
        let mode = ownsSession ? host.presentation : .fish
        Group {
            if mode == .fish {
                Button {
                    host.attach(bridge)
                    withAnimation(reduceMotion ? nil : .spring(response: 0.4, dampingFraction: 0.8)) {
                        resting.width = max(resting.width, min(0, 404 - reportSize.width))
                        resting.height = max(resting.height, min(0, 174 - reportSize.height))
                        host.presentation = .composer
                    }
                } label: {
                    Image("ask-fish").resizable().scaledToFit().frame(width: 50, height: 50)
                        .clipShape(Circle()).padding(5).background(.regularMaterial, in: Circle())
                        .shadow(radius: 5, y: 2)
                }
                .buttonStyle(.plain).help("Ask").accessibilityLabel("Ask")
                .simultaneousGesture(drag(card: false))
                .contextMenu {
                    Toggle("Snap to Corners", isOn: $snap)
                    Button("Hide Ask") { host.attach(bridge); host.presentation = .hidden }
                }
            } else if mode == .composer {
                VStack(spacing: 0) {
                    HStack {
                        Text("Ask").font(.headline).frame(maxWidth: .infinity, alignment: .leading)
                            .contentShape(Rectangle()).gesture(drag(card: true))
                        Button { host.session.reset(); host.draft = "" } label: { Image(systemName: "square.and.pencil") }
                            .help("New Ask Chat")
                        Button { host.presentation = .window; openWindow() } label: { Image(systemName: "arrow.up.right.square") }
                            .help("Open Ask in New Window")
                        Button { host.presentation = .fish } label: { Image(systemName: "xmark") }
                            .help("Close Ask")
                    }
                    .buttonStyle(.plain).padding(10)
                    AskPanelView(session: host.session, draft: $host.draft)
                        .frame(height: host.session.items.isEmpty ? 100 : 290)
                }
                .frame(width: 380)
                .background(.regularMaterial, in: RoundedRectangle(cornerRadius: 16))
                .clipShape(RoundedRectangle(cornerRadius: 16)).shadow(radius: 10, y: 4)
            }
        }
        .padding(12)
        .offset(x: resting.width + dragging.width, y: resting.height + dragging.height)
    }
}

struct AskPanelView: View {
    @ObservedObject var session: AskSession
    @Binding var draft: String
    @FocusState private var composerFocused: Bool
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        transcript
            .safeAreaInset(edge: .bottom, spacing: 0) {
                composer
                    .padding(.horizontal, 12)
                    .padding(.top, 8)
                    .padding(.bottom, 10)
                    .background(.bar)
            }
            .defaultFocus($composerFocused, true)
    }

    // MARK: Transcript

    private var transcript: some View {
        ScrollViewReader { proxy in
            ScrollView {
                LazyVStack(alignment: .leading, spacing: 10) {
                    ForEach(session.items) { item in
                        AskRow(item: item, session: session, latestLive: isLatestLive(item)).id(item.id)
                    }
                    if let line = reachLine {
                        Text(line)
                            .foregroundStyle(.secondary)
                    }
                    if session.busy {
                        ProgressView()
                            .controlSize(.small)
                            .accessibilityLabel("Working")
                    }
                    Color.clear.frame(height: 1).id("bottom")
                }
                .padding(14)
                .frame(maxWidth: .infinity, alignment: .leading)
            }
            .onChange(of: session.items.count) { _, _ in
                if reduceMotion {
                    proxy.scrollTo("bottom", anchor: .bottom)
                } else {
                    withAnimation { proxy.scrollTo("bottom", anchor: .bottom) }
                }
            }
        }
    }

    /// Only the newest waiting card answers ⌘↩ and Esc.
    private func isLatestLive(_ item: AskItem) -> Bool {
        guard case .preview(let p) = item, p.state == .waiting else { return false }
        for other in session.items.reversed() {
            if case .preview(let q) = other, q.state == .waiting { return q.id == p.id }
        }
        return false
    }

    // MARK: Composer

    private var composer: some View {
        VStack(alignment: .trailing, spacing: 6) {
            HStack(alignment: .bottom, spacing: 8) {
                TextField("Ask about this study", text: $draft, axis: .vertical)
                    .textFieldStyle(.plain)
                    .lineLimit(1...6)
                    .focused($composerFocused)
                    .onSubmit(send)
                sendOrStop
            }
            .padding(10)
            .background(
                RoundedRectangle(cornerRadius: 12)
                    .fill(Color(nsColor: .textBackgroundColor))
                    .shadow(color: .black.opacity(0.15), radius: 6, y: 3)
            )
            modelPopUp
        }
    }

    /// One button whose meaning follows the turn, so focus survives the swap.
    private var sendOrStop: some View {
        Button(action: session.busy ? session.stop : send) {
            Image(systemName: session.busy ? "stop.fill" : "arrow.up")
                .font(.system(size: session.busy ? 11 : 12, weight: .bold))
                .frame(width: 24, height: 24)
                .background(Circle().fill(buttonFill))
                .foregroundStyle(session.busy ? Color(nsColor: .windowBackgroundColor) : .white)
        }
        .buttonStyle(.plain)
        .disabled(!session.busy && !canSend)
        .help(session.busy ? "Stop (⌘.)" : "Send")
        .accessibilityLabel(session.busy ? "Stop" : "Send")
        .keyboardShortcut(session.busy ? KeyboardShortcut(".", modifiers: .command) : nil)
    }

    private var buttonFill: Color {
        if session.busy { return Color.primary.opacity(0.8) }
        return canSend ? Color.accentColor : Color(nsColor: .tertiaryLabelColor)
    }

    private var canSend: Bool {
        !draft.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty && session.reach == .ready
            && !session.isApplying
    }

    /// Why a question can't go yet, said before it is typed, not after.
    private var reachLine: String? {
        switch session.reach {
        case .ready: return nil
        case .noStudy: return "Open a study to ask about it."
        case .loading: return "Waiting for the study's report to load."
        case .notShowing: return "This study's report isn't showing, so there's nothing to ask about yet."
        }
    }

    private func send() {
        guard canSend, !session.busy else { return }
        if session.send(draft) { draft = "" }
    }

    private var modelPopUp: some View {
        Menu {
            Picker(selection: $session.route) {
                Text("Automatic").tag(AskRoute.automatic)
                Text("Apple Intelligence").tag(AskRoute.appleOnDevice)
                Text("Claude").tag(AskRoute.claude)
            } label: { EmptyView() }
            .pickerStyle(.inline)
            .labelsHidden()
            Divider()
            Button("LLM Provider…") { SettingsWindow.shared.show(pane: .llm) }
        } label: {
            Text(session.route.displayName)
        }
        .menuStyle(.borderlessButton)
        .fixedSize(horizontal: true, vertical: false)
        .foregroundStyle(.secondary)
        .disabled(session.busy)
        .accessibilityLabel("Model")
        .accessibilityValue(session.route.displayName)
    }
}

/// The transcript without the scroll view or composer, for the harness's
/// screenshot (ImageRenderer draws no ScrollView content).
struct AskTranscriptSnapshot: View {
    @ObservedObject var session: AskSession

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            ForEach(session.items) { AskRow(item: $0, session: session, latestLive: false) }
        }
        .padding(14)
        .frame(width: 360, alignment: .leading)
        .background(Color(nsColor: .windowBackgroundColor))
    }
}

/// One row of the transcript.
struct AskRow: View {
    let item: AskItem
    @ObservedObject var session: AskSession
    let latestLive: Bool

    var body: some View {
        switch item {
        case .user(_, let text):
            Text(text)
                .padding(.horizontal, 10).padding(.vertical, 6)
                .background(RoundedRectangle(cornerRadius: 10).fill(Color.secondary.opacity(0.12)))
                .frame(maxWidth: .infinity, alignment: .trailing)
                .textSelection(.enabled)
                .accessibilityLabel("You: \(text)")
        case .step(_, let text):
            Label(text, systemImage: "checkmark")
                .font(.callout)
                .foregroundStyle(.secondary)
        case .answer(_, let segments, let next, let dropped):
            VStack(alignment: .leading, spacing: 8) {
                answerText(segments)
                if dropped > 0 {
                    Text(dropped == 1 ? "1 reference couldn’t be shown." : "\(dropped) references couldn’t be shown.")
                        .font(.caption).foregroundStyle(.secondary)
                }
                if !next.isEmpty {
                    // Stacked, never squeezed: a label is never truncated
                    // (docs/design-control-labels.md).
                    VStack(alignment: .leading, spacing: 6) {
                        ForEach(next, id: \.handle) { ref in
                            Button(ref.label) { session.open(ref) }
                                .buttonStyle(.bordered)
                                .controlSize(.small)
                                .fixedSize(horizontal: true, vertical: false)
                                .accessibilityLabel(ref.spokenLabel)
                        }
                    }
                }
            }
        case .preview(let preview):
            previewCard(preview)
        case .notice(_, let text, let kind):
            switch kind {
            case .stopped, .info:
                Text(text).font(.callout).foregroundStyle(.secondary)
            case .error:
                Label(text, systemImage: "exclamationmark.triangle.fill")
                    .symbolRenderingMode(.multicolor)
                    .font(.callout)
            }
        }
    }

    private func answerText(_ segments: [AskSegment]) -> some View {
        var text = AttributedString()
        for segment in segments {
            switch segment {
            case .text(let s):
                text += AttributedString(s)
            case .ref(let ref):
                var link = AttributedString(ref.label)
                link.link = URL(string: "askref://\(ref.handle)")
                if ref.kind == "quote" { link.font = .body.monospacedDigit() }
                text += link
            }
        }
        var view = AnyView(Text(text)
            .textSelection(.enabled)
            .fixedSize(horizontal: false, vertical: true)
            .environment(\.openURL, OpenURLAction { url in
                guard url.scheme == "askref", let handle = url.host else { return .discarded }
                for case .ref(let r) in segments where r.handle == handle {
                    session.open(r)
                    break
                }
                return .handled
            }))
        // VoiceOver reaches each reference as a named action on the answer.
        for case .ref(let r) in segments {
            view = AnyView(view.accessibilityAction(named: r.spokenLabel) { session.open(r) })
        }
        return view
    }

    // MARK: Preview card (mockup frames 4a–4c)

    @ViewBuilder
    private func previewCard(_ p: AskPreview) -> some View {
        let n = p.ids.count
        let quotes = n == 1 ? "1 quote" : "\(n) quotes"
        VStack(alignment: .leading, spacing: 8) {
            Text(n == 1 ? "Hide 1 quote?" : "Hide \(n) quotes?")
                .font(.headline)
            Text(bodyLine(p, quotes: quotes))
                .font(.callout)
                .foregroundStyle(.secondary)
            VStack(alignment: .leading, spacing: 4) {
                ForEach(p.sample, id: \.handle) { ref in
                    Button(ref.label) { session.open(ref) }
                        .buttonStyle(.link)
                        .accessibilityLabel(ref.spokenLabel)
                }
            }
            Button(n == 1 ? "Show It in Quotes" : "Show All \(n) in Quotes") { session.showAll(p) }
                .buttonStyle(.bordered)
                .controlSize(.small)
                .fixedSize(horizontal: true, vertical: false)
            switch p.state {
            case .waiting, .failed:
                if p.state == .failed {
                    Label("Couldn’t save this change. Nothing changed.", systemImage: "exclamationmark.triangle.fill")
                        .symbolRenderingMode(.multicolor)
                        .font(.callout)
                }
                ViewThatFits(in: .horizontal) {
                    HStack { Spacer(); cardButtons(p) }
                    VStack(alignment: .trailing) { cardButtons(p) }
                }
            case .applying:
                HStack {
                    Spacer()
                    Button("Cancel") {}.disabled(true)
                    Button(n == 1 ? "Hiding…" : "Hiding…") {}.disabled(true)
                }
            case .applied(let hid):
                VStack(alignment: .leading, spacing: 2) {
                    Text(hid == n ? "Hid \(quotes)." : "Hid \(hid) of \(quotes).")
                    Text("Edit ▸ Undo Hide puts them back.")
                        .foregroundStyle(.secondary)
                }
                .font(.callout)
            case .alreadyHidden:
                Text("These quotes were already hidden. Nothing changed.").font(.callout).foregroundStyle(.secondary)
            case .cancelled:
                Text("Cancelled. Nothing changed.").font(.callout).foregroundStyle(.secondary)
            case .expired:
                Text("Not applied. Nothing changed.").font(.callout).foregroundStyle(.secondary)
            }
        }
        .padding(12)
        .background(RoundedRectangle(cornerRadius: 10).strokeBorder(Color.secondary.opacity(0.3)))
    }

    private func bodyLine(_ p: AskPreview, quotes: String) -> String {
        let from = p.sessions == 1 ? "1 session" : "\(p.sessions) sessions"
        if let total = p.studyTotal {
            return "\(quotes) from \(from), of \(total) quotes in the study."
        }
        return "\(quotes) from \(from)."
    }

    @ViewBuilder
    private func cardButtons(_ p: AskPreview) -> some View {
        let n = p.ids.count
        // No default button (states P1): ⌘↩ and Esc on the newest card only.
        Button("Cancel") { session.cancel(p) }
            .keyboardShortcut(latestLive ? KeyboardShortcut.cancelAction : nil)
            .disabled(session.busy)
            .fixedSize(horizontal: true, vertical: false)
        Button(n == 1 ? "Hide 1 Quote" : "Hide \(n) Quotes") { session.confirm(p) }
            .keyboardShortcut(latestLive ? KeyboardShortcut(.return, modifiers: .command) : nil)
            .disabled(session.busy)
            .help("⌘↩")
            .fixedSize(horizontal: true, vertical: false)
    }
}
#endif
