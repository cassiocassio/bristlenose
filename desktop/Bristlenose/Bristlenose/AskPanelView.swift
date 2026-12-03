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

    var body: some View {
        AskPanelView(session: host.session)
            .frame(minWidth: 300, idealWidth: 340, minHeight: 420)
    }
}

struct AskPanelView: View {
    @ObservedObject var session: AskSession
    @State private var draft = ""
    @FocusState private var composerFocused: Bool

    var body: some View {
        ZStack(alignment: .bottom) {
            transcript
            composer
                .padding(.horizontal, 12)
                .padding(.bottom, 10)
        }
        .onAppear { composerFocused = true }
    }

    // MARK: Transcript

    private var transcript: some View {
        ScrollViewReader { proxy in
            ScrollView {
                LazyVStack(alignment: .leading, spacing: 10) {
                    if session.bridge == nil {
                        Text("Open a study, then choose Ask again.")
                            .foregroundStyle(.secondary)
                    }
                    ForEach(session.items) { item in
                        AskRow(item: item, session: session).id(item.id)
                    }
                    if session.busy {
                        ProgressView().controlSize(.small)
                    }
                    Color.clear.frame(height: 120).id("bottom")
                }
                .padding(14)
                .frame(maxWidth: .infinity, alignment: .leading)
            }
            .onChange(of: session.items.count) { _, _ in
                withAnimation { proxy.scrollTo("bottom", anchor: .bottom) }
            }
        }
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
                if session.busy {
                    Button(action: session.stop) {
                        Image(systemName: "stop.fill")
                            .font(.system(size: 11, weight: .bold))
                            .frame(width: 24, height: 24)
                            .background(Circle().fill(Color.primary.opacity(0.8)))
                            .foregroundStyle(Color(nsColor: .windowBackgroundColor))
                    }
                    .buttonStyle(.plain)
                    .help("Stop")
                } else {
                    Button(action: send) {
                        Image(systemName: "arrow.up")
                            .font(.system(size: 12, weight: .bold))
                            .frame(width: 24, height: 24)
                            .background(Circle().fill(canSend ? Color.accentColor : Color.secondary.opacity(0.3)))
                            .foregroundStyle(.white)
                    }
                    .buttonStyle(.plain)
                    .disabled(!canSend)
                    .help("Send")
                    .keyboardShortcut(.return, modifiers: [])
                }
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

    private var canSend: Bool {
        !draft.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty && session.bridge != nil
    }

    private func send() {
        guard canSend, !session.busy else { return }
        session.send(draft)
        draft = ""
    }

    private var modelPopUp: some View {
        Menu {
            Picker("Model", selection: $session.route) {
                Text("Apple Intelligence").tag(AskRoute.appleOnDevice)
                Text("Claude").tag(AskRoute.claude)
            }
            .pickerStyle(.inline)
            Divider()
            Button("LLM Provider…") { SettingsWindow.shared.show(pane: .llm) }
            Divider()
            Picker("Apple route (debug)", selection: $session.route) {
                Text("On this Mac").tag(AskRoute.appleOnDevice)
                Text("Apple's cloud (traps; needs -BristlenoseAskAllowPCC)").tag(AskRoute.appleCloud)
            }
            Button("New Conversation") { session.reset() }
        } label: {
            Text(session.route == .claude ? "Claude" : "Apple Intelligence")
        }
        .menuStyle(.borderlessButton)
        .fixedSize()
        .foregroundStyle(.secondary)
    }
}

/// The transcript without the scroll view or composer, for the harness's
/// screenshot (ImageRenderer draws no ScrollView content).
struct AskTranscriptSnapshot: View {
    @ObservedObject var session: AskSession

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            ForEach(session.items) { AskRow(item: $0, session: session) }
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

    var body: some View {
        switch item {
        case .user(_, let text):
            Text(text)
                .padding(.horizontal, 10).padding(.vertical, 6)
                .background(RoundedRectangle(cornerRadius: 10).fill(Color.secondary.opacity(0.12)))
                .frame(maxWidth: .infinity, alignment: .trailing)
                .textSelection(.enabled)
        case .step(_, let text):
            Label(text, systemImage: "checkmark")
                .font(.callout)
                .foregroundStyle(.secondary)
        case .answer(_, let segments, let next, let dropped):
            VStack(alignment: .leading, spacing: 8) {
                answerText(segments)
                if dropped > 0 {
                    Text(dropped == 1 ? "1 reference couldn't be shown." : "\(dropped) references couldn't be shown.")
                        .font(.caption).foregroundStyle(.secondary)
                }
                if !next.isEmpty {
                    HStack(spacing: 6) {
                        ForEach(next, id: \.handle) { ref in
                            Button(ref.label) { session.open(ref) }
                                .buttonStyle(.bordered)
                                .controlSize(.small)
                        }
                    }
                }
            }
        case .preview(let preview):
            previewCard(preview)
        case .notice(_, let text):
            Label(text, systemImage: "exclamationmark.triangle.fill")
                .symbolRenderingMode(.multicolor)
                .font(.callout)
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
                link.foregroundColor = .accentColor
                if ref.kind == "quote" { link.font = .body.monospacedDigit() }
                text += link
            }
        }
        return Text(text)
            .foregroundStyle(.primary)
            .textSelection(.enabled)
            .fixedSize(horizontal: false, vertical: true)
            .environment(\.openURL, OpenURLAction { url in
                guard url.scheme == "askref", let handle = url.host else { return .discarded }
                for case .ref(let r) in segments where r.handle == handle {
                    session.open(r)
                    break
                }
                return .handled
            })
    }

    @ViewBuilder
    private func previewCard(_ p: AskPreview) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            Text(p.ids.count == 1 ? "1 quote" : "\(p.ids.count) quotes")
                .font(.headline)
            HStack(spacing: 8) {
                ForEach(p.sample, id: \.handle) { ref in
                    Button(ref.label) { session.open(ref) }
                        .buttonStyle(.link)
                }
            }
            switch p.state {
            case .waiting:
                HStack {
                    Spacer()
                    Button("Cancel") { session.cancel(p) }
                    Button(p.ids.count == 1 ? "Hide 1 Quote" : "Hide \(p.ids.count) Quotes") { session.confirm(p) }
                }
            case .applied(let n):
                Text(n == 1 ? "Hid 1 quote." : "Hid \(n) quotes.").foregroundStyle(.secondary)
            case .cancelled:
                Text("Cancelled.").foregroundStyle(.secondary)
            }
        }
        .padding(12)
        .background(RoundedRectangle(cornerRadius: 10).strokeBorder(Color.secondary.opacity(0.3)))
    }
}
#endif
