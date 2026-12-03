# In-app agent panels, and what a native Mac panel can do (3 Dec 2026)

_Research, 3 Dec 2026; nothing built. This is input to the planned in-app research
agent: Mac only, macOS 27 or later; its timing is undecided. It is a right-hand native
inspector opened from a toolbar button and a shortcut. It drives the app's own
controls, cites quotes, transcripts and clips in place, and has a pop-up in the
composer that chooses the provider. The agent's persona and standing orders are being
drafted in a separate session and are not covered here._

_Revised 3 Dec 2026 after review: "one session API for every model" is downgraded and
is now the headline risk (Summary, §3.4); two toolbar APIs that don't exist on the Mac
and `UndoableIntent` are removed; no intents are published outside the app for now;
the target quarter is struck; the pop-up follows the owner's naming and chooses a
provider, not a model; the macOS 27 floor, the language gate and the 4,096-token
on-device context are added; the "native apps are retreating" sourcing is corrected._

**Scope.** Part 1 lists what today's AI side panels do, grouped into six feature
families. Part 2 sets out what macOS 27 provides natively for each family. Part 3
recommends what Bristlenose should adopt.

**How this was checked.** Product behaviour comes from vendor help centres, release
notes and changelogs, read on 3 Dec 2026. Help-centre pages rarely carry a date;
"undated" below means the page showed none on that day. Apple APIs were checked in two
ways:

1. against the macOS 27.2 SDK in Xcode 27.2, by reading the `.swiftinterface` and
   header files (`xcrun --sdk macosx --show-sdk-path`);
2. against Apple's documentation, HIG and WWDC session pages.

A claim marked **(secondary)** rests on a review, forum or press report. A claim marked
**(unconfirmed)** could not be found on a vendor or Apple page.

**Related, not reconciled here:**
- [`design-chat-lens.md`](../design-chat-lens.md): parked on 4 Oct 2026. The MCP
  extension is the chat lens, and `grounding.py` is shared.
- [`design-research-agent.md`](../design-research-agent.md): the *published* agent
  for people other than the researcher, a different product.
- [`design-mcp-server.md`](../design-mcp-server.md).

## Sources

**Apple: design guidance**
- HIG, Generative AI (created 9 Jun 2025, updated 8 Jun 2026): https://developer.apple.com/design/human-interface-guidelines/generative-ai
- HIG, Machine learning (updated 8 Jun 2026): https://developer.apple.com/design/human-interface-guidelines/machine-learning
- HIG, Panels; Materials; Motion: https://developer.apple.com/design/human-interface-guidelines/panels · /materials · /motion

**Apple: WWDC sessions**
- WWDC24 10151, Create custom visual effects with SwiftUI (`TextRenderer`): https://developer.apple.com/videos/play/wwdc2024/10151/
- WWDC23 10036, accessibility announcement priority: https://developer.apple.com/videos/play/wwdc2023/10036/
- WWDC25:
  - 219 Meet Liquid Glass; 323 Build a SwiftUI app with the new design; 310 AppKit
  - 280 rich text; 337 SF Symbols 7; 265 Dive deeper into Writing Tools
  - 286 / 301 / 259 Foundation Models; 260 / 275 / 281 App Intents, Spotlight and
    snippets; 248 prompt design
  - All at https://developer.apple.com/videos/play/wwdc2025/NNN/
- WWDC26:
  - 102 Platforms State of the Union; 269 What's new in SwiftUI; 289 Modernize your
    AppKit app; 370 TextKit
  - 241 / 319 / 242 / 339 Foundation Models; 240 / 343 / 344 / 345 App Intents and
    Siri; 259 Xcode, agents, and you; 227 UI prototypes with agents
  - All at https://developer.apple.com/videos/play/wwdc2026/NNN/

**Apple: documentation**
- SwiftUI `inspector`: https://developer.apple.com/documentation/swiftui/view/inspector(ispresented:content:)
- `TextRenderer`: https://developer.apple.com/documentation/swiftui/textrenderer
- `glassEffect`: https://developer.apple.com/documentation/swiftui/view/glasseffect(_:in:)
- `backgroundExtensionEffect`: https://developer.apple.com/documentation/swiftui/view/backgroundextensioneffect()
- `writingToolsBehavior`: https://developer.apple.com/documentation/swiftui/view/writingtoolsbehavior(_:)
- `NSWritingToolsCoordinator`: https://developer.apple.com/documentation/appkit/nswritingtoolscoordinator
- `DrawOnSymbolEffect`: https://developer.apple.com/documentation/symbols/drawonsymboleffect
- `dragContainer`: https://developer.apple.com/documentation/swiftui/view/dragcontainer(for:in:_:)
- `accessibilityReduceMotion`: https://developer.apple.com/documentation/swiftui/environmentvalues/accessibilityreducemotion
- `AccessibilityNotification.Announcement`: https://developer.apple.com/documentation/accessibility/accessibilitynotification/announcement
- Foundation Models `Transcript`, `PrivateCloudComputeLanguageModel`, `LanguageModel`: https://developer.apple.com/documentation/foundationmodels/transcript · /privatecloudcomputelanguagemodel · /languagemodel
- `SnippetIntent`: https://developer.apple.com/documentation/appintents/snippetintent
- Xcode coding assistant: https://developer.apple.com/documentation/xcode/writing-code-with-intelligence-in-xcode
- Writing Tools in the Mac User Guide (macOS 27): https://support.apple.com/guide/mac-help/mchldcd6c260/mac
- Siri AI announcement (8 Jun 2026): https://www.apple.com/newsroom/2026/06/apple-introduces-siri-ai-a-profoundly-more-capable-and-personal-assistant/

**Products: primary sources**
- **Notion**
  - Agent help: https://www.notion.com/help/notion-agent
  - Release notes: https://www.notion.com/releases/2025-09-18 · /2026-08-14 · /2026-08-28 · /2026-09-15 · /2026-10-19
  - Design write-up (21 Sep 2023): https://www.notion.com/blog/the-design-thinking-behind-notion-ai
  - The face, from the studio that animated it: https://buck.co/work/notion-ai
- **Microsoft 365 Copilot**
  - How chat works: https://support.microsoft.com/en-US/Microsoft-365-Copilot/how-copilot-chat-works-in-Microsoft-365-apps
  - Word chat: https://support.microsoft.com/en-gb/word/copilot/chat-with-copilot-about-your-word-document
  - Excel Agent Mode: https://support.microsoft.com/en-gb/office/agent-mode-in-excel-a2fd6fe4-97ac-416b-b89a-22f4d1357c7a
  - Word with a screen reader: https://support.microsoft.com/en-us/Accessibility/copilot/use-copilot-in-word-with-a-screen-reader
  - Building Agent Mode in Excel (29 Sep 2025): https://techcommunity.microsoft.com/blog/excelblog/building-agent-mode-in-excel/4457320
- **Gemini in Workspace**
  - Docs: https://support.google.com/docs/answer/14206696
  - Gmail: https://support.google.com/mail/answer/14355636
  - Conversation history (26 Feb 2026): https://workspaceupdates.googleblog.com/2026/02/gemini-conversation-history-is-coming-to-side-panel-in-google-workspace.html
- **Figma**
  - Agent: https://help.figma.com/hc/en-us/articles/37998629035799
  - Make: https://help.figma.com/hc/en-us/articles/42009840449175
  - Announcement (20 May 2026): https://www.figma.com/blog/the-figma-agent-is-here/
- **Linear**
  - Docs: https://linear.app/docs/linear-agent
  - Changelog: https://linear.app/changelog.md (24 Mar to 12 Nov 2026)
- **Slack**
  - Help: https://slack.com/help/articles/202026038
  - Announcement (13 Mar 2026): https://slack.com/blog/news/slackbot-context-aware-ai-agent-for-work
- **Cursor.** Its docs now redirect to `docs.grok.com/build/…`, branded "Grok Build".
  The changelog is still on cursor.com: https://cursor.com/changelog/3-0 (2 Apr 2026).
- **VS Code Copilot Chat**
  - Overview: https://code.visualstudio.com/docs/chat/chat-overview
  - Reviewing edits: https://code.visualstudio.com/docs/agents/run/review-code-edits
  - Approvals: https://code.visualstudio.com/docs/agents/approvals
  - AI settings: https://code.visualstudio.com/docs/agents/reference/ai-settings
  - Accessibility: https://code.visualstudio.com/docs/configure/accessibility/accessibility
  - Release notes: https://code.visualstudio.com/updates/v1_110 · /v1_126
- **ChatGPT for Mac**
  - Release notes: https://help.openai.com/en/articles/9703738-chatgpt-macos-app-release-notes
  - New desktop app: https://help.openai.com/en/articles/20001276
- **Claude desktop**
  - Quick entry: https://support.claude.com/en/articles/12626668
  - Research: https://support.claude.com/en/articles/11088861
- **Raycast**
  - AI Chat: https://manual.raycast.com/ai/ai-chat.md
  - 2.3 (11 Sep 2026): https://www.raycast.com/changelog/macos/2-3
- **Dovetail**
  - Chat: https://docs.dovetail.com/help/chat
  - Verifying answers: https://docs.dovetail.com/help/chat/verify-answers
  - Creating from chat: https://docs.dovetail.com/help/chat/create-from-chat.md
  - Chat updates (21 May 2026): https://dovetail.com/changelog/chat-updates/
- **Marvin**
  - Ask AI: https://help.heymarvin.com/en/articles/10130400-how-to-use-ask-ai
  - Citations (21 Oct 2026): https://help.heymarvin.com/en/articles/10130397-referencing-the-ai-citations-in-marvin
  - Agentic Ask AI (27 Jan 2026): https://heymarvin.com/resources/introducing-agentic-ask-ai
- **Condens**
  - Home AI chat (7 Jul 2026): https://condens.io/product-updates/home-ai-chat
  - AI search and analysis: https://condens.io/help/how-to-guides/best-practices/ai-search-and-analysis/

**Secondary sources**
- Daring Fireball, 9 Jul 2026, on the new ChatGPT desktop app.
- 9to5Mac on ChatGPT Classic and on Siri in macOS 27. Its "retirement" framing is
  contradicted by OpenAI's own release notes (9 Jul 2026), which say the app can still
  be used and no migration is required.
- MacStories on the Siri look in macOS 27 and on Claude quick entry.
- designcompass.org (27 Sep 2024) on the Notion face's "thinking" and "reading" states.
- 9to5Google (9 Sep 2026) on Gemini side panels getting the same features.
- Microsoft Message Center notices MC1240704 and MC1139489, read through the
  mc.merill.net mirror.

**Screenshots worth opening**
- Notion:
  - Agent personalisation: https://images.ctfassets.net/spoqsaf9291f/2FzNcpGRbGfjaTUuoTRBmI/2a7489994bbb30bc5711ac5d12216b74/Sept_17_Screenshot_from_Personal_Agent.png
  - Sidebar mode: https://images.ctfassets.net/spoqsaf9291f/YUxk7SfW6xvvLs92dN4iN/fc6420ce07583849dd196888d2186bc9/Sept_17_Screenshot_from_Personal_Agent__2_.png
  - The face: https://images.ctfassets.net/spoqsaf9291f/2GFW47HIym67mTxMpY8C9T/69e2abb3b7e1ce3a7c51bba122265dfa/Notion_AI_face.png
- Dovetail, chat with context: https://mintcdn.com/dovetail-e5aa4160/M9f1iIkOO4FDZkg5/images/MultiContext_Chat_736x492-2.png
- Marvin, thinking log: https://downloads.intercomcdn.com/i/o/aq1kpg64/2670939725/f5624942f2cbdb672efe26d9903f/4_2%2BAsk%2BAI%2Bthinking%2Bprocess.png
- Figma, undo in chat: https://help.figma.com/hc/article_attachments/44029810968343
- Slack, Slackbot: https://slack.zendesk.com/hc/article_attachments/48244420379411
- Xcode: the history, plan-mode and artifacts-pane images in Apple's coding-assistant
  article linked above.

---

## Summary

1. **What is now expected.** The following are standard in every panel surveyed:
   - a panel docked on the right, opened by a toolbar button and a shortcut;
   - context that follows the current page or selection and is shown as a chip;
   - one button that is Send while idle and Stop while running;
   - visible steps while the agent works;
   - citations you can click;
   - undo or confirm for anything the agent changes;
   - a history list and New chat;
   - a model picker in the composer.

   Products differ mainly in how well they do these, not in whether they have them.
2. **Research tools have raised the bar for citations.**
   - Dovetail opens a cited source in a peek without leaving the chat, and plays the
     cited video clips inline.
   - Marvin shows each citation's interview timestamp and opens the exact line or
     clip.
   - Condens lets you drag an answer block into a report.

   That is the standard a research agent is judged against.
3. **Almost nobody documents motion or screen-reader handling.** No vendor publishes
   how its text reveals, shimmers or opens, or how it behaves under Reduce Motion. Only
   VS Code documents screen-reader behaviour for streamed answers. Microsoft says only
   that screen readers announce the status of a draft. Doing this well, and
   documenting it, is open ground.
4. **On the Mac, several AI panels have moved to web stacks.**
   - OpenAI renamed its native app "ChatGPT Classic" on 9 Jul 2026 (primary). The
     same release notes say it can still be used and no migration is required, so it
     is renamed, not retired. The new desktop app is reported to be Electron
     (secondary).
   - Cursor and VS Code are Electron.
   - Xcode's assistant is native and under active development. Whether it is the
     only one is an inference: Raycast and the Siri app were surveyed too, and
     Raycast's current stack was not checked.
5. **Four things a native panel can do that a web panel can't** (Part 3, §3.4):
   1. Free Apple models (on-device and Private Cloud Compute, shown to the researcher
      as one "Apple Intelligence" row) behind one session API,
      with an honest quota. Not every provider: see the headline risk below.
   2. Agent tools defined once as App Intents inside the app, so the agent and the
      researcher share one code path. None are published outside the app for now.
   3. Answers that behave like Mac text: selectable across turns, draggable as cited
      quotes, available to Services.
   4. Accessibility and motion that are the system's own: priority announcements, the
      Reduce Motion setting, and Liquid Glass applied without custom code.
6. **Headline risk: one session API does not cover the researcher's own key.** The
   vendor packages don't support it (checked 3 Dec):
   - Anthropic's Swift package allows an API key for development only, and asks for
     App Attest or a proxy before release.
   - Google's Gemini package goes through Firebase AI Logic with App Check, billed to
     the developer's Firebase project, not to a researcher's own key.
   - ChatGPT and Azure OpenAI have no package.

   So own-key chat most likely goes through the sidecar's existing provider code
   (`bristlenose/llm/`), and only Apple's models use Foundation Models. That is two
   transcript types, not one, and switching provider mid-conversation is not free
   (`LanguageModelError.unsupportedTranscriptContent` exists in the SDK). The other
   route, writing our own `LanguageModelExecutor` for each provider, is a second LLM
   stack beside `bristlenose/llm/`.

---

## Part 1: what today's panels do

The tables are compressed. Each row records only what a primary source showed, and a
cell is left out when nothing was found.

### 1.1 Before you type

| Product | Greeting / empty state | Suggestions | Adapts to page or selection |
|---|---|---|---|
| Notion | Opens from the face at the bottom of the window | Suggested actions such as action items or "make more concise" | Yes. The 2023 inline AI changed its menu by state: a new page offered drafting, a block offered Continue / Summarise, a selection offered Improve / Change tone |
| M365 Copilot | Sample prompts marked with a sparkle-document icon | "Summarize this document" and similar | A selection shows Copilot in the selection menu (right-click on Mac) |
| Gemini Workspace | Suggested prompts plus "More suggestions" | Summarise, refine, rephrase | Gmail suggests prompts from the open thread |
| Xcode 27 | A new conversation shows suggested prompts and is named after the first prompt | Yes | — |
| VS Code | Contextual tips (experimental, 1.110). A screen reader announces the welcome heading | — | — |
| Marvin | — | Asks **one clarifying question** with several readings plus "Something else" | Scope follows where you ask from: home, project, file or Analyze |

**Apple's guidance** (HIG Generative AI, 8 Jun 2026): "offer varied example inputs
that hint at what's possible"; set expectations with curated suggestions and known
limitations.

### 1.2 The composer

| Product | Context chips / @ | Model picker | Attach | Slash | Send/Stop | Voice |
|---|---|---|---|---|---|---|
| Notion | Defaults to the current page; a selection narrows it; `@` adds pages or people; "All sources" covers connectors and MCP | "Auto" or manual. Sep 2026: speed, intelligence and cost markers; a shortlist, pinning and effort control | PDF, CSV, XLSX, DOCX, PPTX, ZIP | `/` lists skills (Sep 2026) | — | — |
| M365 Copilot (Excel) | The selection is the context | — | Paste images | — | Stop at the right of the input; Esc stops | — |
| Gemini | `@` for files and skills; "Sources → Add from Drive" limits answers to chosen files | Gems picker | Drive | — | — | — |
| Figma agent | `@` for library components, variables and styles | — | Files, images | — | Send / Stop | Dictate |
| Dovetail | A **context lozenge** shows the scope (doc, project or workspace); `@` adds projects | **Fast / Deep research** mode, remembered | Thumbnails with a ✓ when uploaded, 32 MB each | — | Stop mid-stream | — |
| Marvin | Filters for tags, dates and file type; a Respondents / Interviewer toggle | Standard / Advanced (2–4 vs 5–10 min) | — | — | — | — |
| Cursor | `@` files, folders, terminals, chats, commits, browser | Picker; picking a disabled model turns it on (3.0) | — | Modes cycled with Shift-Tab | Stop takes the Send spot; Enter queues; "Send now" steers | A voice-chat button takes Send's place when the input is empty |
| VS Code | `#file`, `#codebase`, `#fetch`; `!` runs a shell command | Auto first, then featured and recent, provider groups, search; context size and effort merged (1.126) | — | `/` commands | While running, Send becomes a menu: **Add to Queue / Steer with Message / Stop and Send** | Voice Mode with spoken progress |
| Xcode 27 | `@` symbols and files; an Attachments menu | **Model pop-up at lower left** | Project content, uploads | `/plan`, `/exit-plan` | **Submit toggles to Stop at lower right**; messages can be queued | — |
| Raycast | `@` ordered by frecency: files, Notes, clipboard, tabs, focused window, selection | `/` opens model and settings; Auto has Lightweight / Balanced / Flagship | Yes | `/` | Queue or Steer (⌘↩ swaps them); an empty input cancels | ⌃M dictation |
| Claude desktop | Click a window to attach its contents; drag to take a screenshot | (unconfirmed) | Yes | — | — | Caps Lock voice shortcut, off by default |
| ChatGPT Classic | "Work with Apps" | Picker and Temporary Chat in the chat bar | — | — | ⌘. stops | Advanced Voice |

**What recurs:**
- The model picker sits **inside the composer**, at the lower left in Xcode and in the
  chat bar in ChatGPT. It leads with "Auto" and groups the rest.
- Send and Stop are **one button in one place**.
- Scope is a **visible, removable chip**. Dovetail's lozenge and Notion's page default
  are the clearest examples.

### 1.3 While it runs

| Product | What you see |
|---|---|
| Excel Agent Mode | Writes a **step-by-step plan** first. A mode menu (**Allow editing** / **Plan** / **Chat only**) decides whether it acts or waits. You "watch Copilot's reasoning in the pane" while the changes appear live in the grid |
| Figma agent | An **animated indicator on the canvas** where the work is happening; clicking it opens the steps. Several prompts can run in parallel |
| Dovetail | A **"Show thinking"** panel listing sources scanned, interviews read and highlights found. "Citations still loading" states. Stop mid-stream |
| Marvin | A **live step log** ("Scanned your research", "Analyzing"), each step expandable to show search terms and documents. An **"Early answer from a few initial sources"** without citations, replaced by the full answer. A notification when it's done |
| Slack | Shows its steps (searches, calendar checks, document creation) and a Stop button |
| Linear | A progress indicator. Open chats appear as toolbar tabs with an unread dot and a working marker. The thinking indicator stays below the newly sent message (5 Nov 2026) |
| VS Code | Compact view collapses finished tool groups into "Completed N steps". Every tool or command waits for approval, scoped as once, for a command prefix, or for all |
| Cursor | Todo cards; collapsible thinking blocks; **Plan Mode** writes an editable plan, then "Click to build the plan" |
| Xcode 27 | The transcript shows progress commentary, tool calls and sub-agents. A toolbar "Jump to Next Active Conversation" button spins while one is working and shows a warning when one needs input |
| Raycast | Tool confirmations that describe the action and its impact (2.3); an "Ask User Question" multiple-choice prompt |

**Apple's guidance** (HIG Generative AI): use specific progress text ("Summarizing key
themes from your notes") rather than "Processing…"; "avoid automating destructive
actions… ask for confirmation before performing a significant action".

### 1.4 Results

| Product | Citations | Actions on the answer | Edits and undo |
|---|---|---|---|
| Dovetail | Hover shows a source card. Click opens a **source peek overlay without leaving the chat**. Cited **video highlights play inline** in a carousel | **Create doc** keeps the citations and embeds the reels; **Create agent** | — |
| Marvin | "X citations" on each insight, each with file, folder, date and **interview timestamp**. **Open file** goes to the exact line or clip. Sources show a "% match" | Add to Insights; read-only link; post to Slack | — |
| Condens | Evidence "linked underneath" each answer | Save as an Artifact in two clicks, or **drag an answer block into an Artifact**, which opens a split screen | — |
| Gemini | "Sources" at the foot of the answer (Gmail) | **Insert / Copy / Retry / Retry with Google Search**, thumbs | **Accept all / Reject all** on a refined selection |
| M365 Copilot | "References" into the document (Word) | **Replace / Insert below / Regenerate**; **Keep it / Regenerate / Discard** | Word Agent Mode previews changes in a shared document before applying them |
| Notion | — | Thumbs | Suggested edits approved **one at a time, top to bottom**; "You can always undo any changes made by your Notion Agent" |
| Figma | — | — | Make stages edits **above the prompt box until Apply**; **Undo** in the agent chat; version history with Restore |
| Slack | "Clear citations" | Forward as prompt | Canvas edits need **Confirm / Cancel** |
| VS Code | — | Follow-ups | **Keep / Undo** for each change, each file or everything, with ⌘Y / ⌘N; Restore Checkpoint; Fork |
| Cursor | — | — | A diffs view with Reject; Restore Checkpoint reverts files and keeps the messages |
| Xcode 27 | — | **Follow-up suggestions** at the end of an answer; an arrow opens a file with change bars | **History slider** to unwind and reapply, then Restore or Cancel (needs Git) |
| Raycast | — | ⌘R regenerates; edit the last message; Branch Chat | — |

**Apple's guidance** (HIG Generative AI): put "Edit, Undo, Retry, or Adjust near
generated content"; give a clear sign when an adjustment has taken effect. HIG
Machine learning: show the steps the app took so people can refine or undo them, and
use plain attribution ("Because you've read…").

### 1.5 Animation and motion

This is the least documented family by a wide margin.

- **Notion's face** is the only avatar with a documented design. The animation studio
  Buck describes it as eyes, brows and a nose. The brows wave while thinking and the
  face briefly falls apart on an error. It began as hand-drawn cel animation and now
  runs as a Rive state machine, so expressions blend into one another. The stated aim
  was "delightful but not distracting", avoiding sparkle and magic clichés
  (https://buck.co/work/notion-ai). Named "thinking" and "reading" states are reported
  only secondarily. Since Notion 3.0 the face can be renamed and given accessories.
  Reduce Motion handling: not found.
- **Figma** shows an animated indicator on the canvas at the spot being changed.
- **VS Code** has an experimental persistent progress indicator with a "Draw"
  animation, and `chat.agent.thinking.phrases` customises the loading text.
- **Writing Tools** rewrites text in place with an animation (WWDC25 265).
- **Siri on macOS 27**: no primary source describes the glow. MacStories calls the look
  "very futuristic", blended with Liquid Glass (secondary).
- **Not found anywhere:** a specification for streaming text reveal or shimmer, panel
  open and close motion, or Reduce Motion handling.

### 1.6 Panel chrome

| Product | Open | Placement and size | History | Keyboard and accessibility |
|---|---|---|---|---|
| Notion | The face | **Sidebar (docked right) or floating window**, switchable | Searchable, auto-named, pinnable | — |
| M365 Copilot | Alt-H, F, X (Word) | Pane on the right | — | **F6 / Shift-F6 move between the document and the pane**; arrow keys move through prompts and replies; Tab reaches follow-ups |
| Gemini | — | Side panel or bottom bar; Expand / Collapse | Per app, private (Feb 2026) | — |
| Figma | ⌘↩ on a selection gives an **on-canvas prompt**; there is also a sidebar | **Pops out into its own window** on desktop | By recency, with previews | — |
| Linear | ⌘J | Maximised overlay (Apr 2026); double-click the split divider to widen (Nov 2026) | Today / Last week / Older | A **"Latest" button** after you scroll up; output follows new text after you send |
| Dovetail | ⌘J or the sidebar | Corner view or full page | Collapsible, rename, delete | — |
| Cursor | ⌘I sidepane, plus an Agents window | Tabs, grid, tiles | ⌘K searches chats; ⌘F finds in a chat | "Scroll to bottom" button |
| VS Code | — | Chat view | — | ⌥⌘↑ / ↓ previous and next prompt. Screen-reader settings: `accessibility.signals.chatResponseReceived`, `chatRequestSent`, `chatUserActionRequired`; `accessibility.verboseChatProgressUpdates`; `accessibility.verbosity.panelChat`. **Accessible View (⌥F2)** reads a streamed answer by character and line and keeps its place while it streams; there is a toggle to include the reasoning |
| Xcode 27 | ⌘0 sidebar | Conversation sidebar with groups and Archive; ⌥⇧-click opens a conversation in its own pane | Rename, archive | — |
| Raycast | Hotkey | **Always on Top**; ⌘J moves Quick AI into a full chat | Search, pin, archive, Projects; ⌘1–9; Recently Deleted for 60 days | ⌘K action panel; ⌘+ / − text size |
| Claude desktop | Double-tap ⌥ (or ⌥Space) for quick entry | — | Five recent chats under New chat | — |
| ChatGPT Classic | ⌥Space companion window that floats above other apps | Position and reset time configurable | — | ⌘. stops |
| Siri, macOS 27 | — | A dedicated Siri app; Siri inside Spotlight | Synced through iCloud | — |

---

## Part 2: what macOS 27 provides natively

**Key.** In each section, "SDK" means confirmed in the macOS 27.2 SDK in Xcode 27.2.
"Doc" means confirmed on an Apple page. The version in brackets is the earliest macOS.

**macOS 27 only.** `LanguageModel`, `LanguageModelExecutor`,
`PrivateCloudComputeLanguageModel` and `LanguageModelCapabilities` are all
`@available(macOS 27.0)` (SDK). The app's floor is macOS 15, so the agent is macOS 27
or later; nothing below describes a fallback for 15 or 26.

### 2.1 The panel itself

- **`inspector(isPresented:content:)`** [14] and
  **`inspectorColumnWidth(min:ideal:max:)`** (SDK, Doc).
  - A trailing column that shows and hides with the system's animation.
  - Its open state is restored with the window.
  - **`InspectorCommands`** (SDK) adds the standard menu command.
  - Apply it to the `NavigationSplitView` itself so the inspector sits opposite the
    sidebar (WWDC25 323).
  - The repo already uses this pattern in a lab:
    `SidebarLabView.swift`, `.inspectorColumnWidth(min: 300, ideal: 340, max: 440)`.
- **Toolbar.** `ToolbarSpacer` and `sharedBackgroundVisibility` group items under the
  macOS 26 toolbar (SDK). `visibilityPriority` [26.1] (SDK) says which items leave
  first when the window narrows. On the Mac the overflow chevron (») is automatic: no
  API is needed for it. Exactly where toolbar items declared *inside* an inspector
  land on macOS: (unconfirmed).
- **Liquid Glass** [26].
  - Available: `glassEffect`, `GlassEffectContainer`, `.buttonStyle(.glass)`,
    `backgroundExtensionEffect()`, `scrollEdgeEffectStyle` (SDK, Doc).
  - `backgroundExtensionEffect()`'s own documentation names the main use as the
    content column under a sidebar *or inspector*.
  - HIG Materials: glass belongs to the controls and navigation layer, never the
    content. Glass would suit the composer bar, not the answers.
  - On macOS 27, existing glass gets a bounce when clicked, harder scroll edges under
    the title, and concentric corners (WWDC26 289), all with no code.

**Compared with a web panel:** width, restore, the menu command, glass and the
toolbar's overflow chevron (») all come with the control. A web panel in a `WKWebView`
re-creates each of them, and never quite matches the window's own toolbar.

### 2.2 Before you type

Nothing platform-specific is needed: suggestions are ordinary buttons.

**App Intents** are the native lever. Since macOS 26, Spotlight runs an app's intents
(WWDC25 260). Interactive snippets (`SnippetIntent` [26], SDK) and the new Siri app in
macOS 27 mean a question can start outside the panel, for example "Ask Bristlenose
about onboarding friction" in Spotlight, and arrive in it. This matters for entry
points more than for empty states. Publishing any intent outside the app also exposes
project entities outside the per-project **Turn On Agent Access** consent, so none is
published for now (§3.4 #2).

### 2.3 The composer

- **The pop-up.** It chooses the provider, not the model.
  - A native `Picker` with `.menu` style, sized to its label.
  - `LanguageModelCapabilities` [27] (SDK) reports `.vision`, `.guidedGeneration`,
    `.reasoning` and `.toolCalling` for each model, so the pop-up can dim a row that
    can't drive the app's tools, instead of failing later.
  - `PrivateCloudComputeLanguageModel.availability` [27] (SDK) returns `available`,
    `deviceNotEligible` or `systemNotReady`. `SystemLanguageModel.availability` [26]
    does the same for on-device.
  - **Language gate.** Both Apple models report `supportedLanguages` and
    `supportsLocale(_:)` (SDK): synchronous on-device, `async throws` for Private Cloud
    Compute. A row whose model can't use the question's language is dimmed with the
    reason, and `unsupportedLanguageOrLocale` covers a mid-turn miss.
  - **Context size.** The on-device model reports `contextSize` = 4,096 tokens on
    macOS 27 (measured 3 Dec 2026, input plus output). That holds a lean prompt, a few
    quotes and a short answer, not the full tool set and history a provider key gets,
    so "one tool set for every model" is doubtful on-device. Private Cloud Compute's
    `contextSize` is `async throws` and was not probed.
- **Writing Tools in the composer.**
  - `writingToolsBehavior` [15] (SDK, Doc) applies to `TextField`, `TextEditor` and
    *selectable* `Text`. Leave it on in the composer so researchers can proofread or
    rewrite a long question.
  - Consider `.disabled` on the answers, so nobody "rewrites" a citation by accident.
  - `writingToolsAffordanceVisibility` is in the SDK too.
  - Custom text engines use `NSWritingToolsCoordinator` [15.2] (SDK, Doc).
- **Rich composer.** `TextEditor` bound to `AttributedString`, with
  `AttributedTextSelection` [26] (SDK, WWDC25 280). Chips could be attributed runs
  inside the text, though a row of chips above the field is simpler and is what
  Dovetail and Notion do.
- **Attachments.** Foundation Models takes images (`Attachment(NSImage)` in
  `_FoundationModels_AppKit` [27], SDK). Not obviously needed: the agent's material is
  the project, not uploads.
- **Voice.** System dictation works in any native text field with no code (Edit ▸
  Start Dictation). This makes a custom voice button optional.

### 2.4 While it runs

- **Foundation Models streaming.**
  - `streamResponse(…)` returns `ResponseStream` [26], an async sequence of
    *snapshots* of partially generated content, which can be a `@Generable` struct
    rather than plain text.
  - On macOS 27 each snapshot also carries **`transcriptEntries`** and **`usage`**
    (SDK). Tool calls (`Transcript.ToolCalls`, `.toolOutput`) and reasoning
    (`Transcript.Reasoning`) therefore arrive with the text, in order, as typed values.
  - A step list is a `ForEach` over transcript entries, not a parser over a text
    stream.
- **Errors are typed.**
  - `LanguageModelError` [27] (SDK): `contextSizeExceeded`, `rateLimited`,
    `guardrailViolation`, `refusal`, `unsupportedCapability`,
    `unsupportedLanguageOrLocale`, `timeout`.
  - PCC adds `networkFailure`, `quotaLimitReached` (with an optional `resetDate`) and
    `serviceUnavailable`.
  - Each maps to a specific sentence instead of "Something went wrong". That is what
    the HIG asks for, and it suits the house rule that failure copy names the fact to
    act on.
- **Indicators.**
  - SF Symbol effects (SDK, Symbols framework):
    - `Pulse`, `VariableColor`, `Bounce` [14];
    - `Breathe`, `Wiggle`, `Rotate` [15];
    - `DrawOn` / `DrawOff` [26].
  - `.breathe` or `.variableColor` on a small mark reads as "working". `.drawOn` on a
    checkmark reads as "this step is done".
  - `PhaseAnimator` and `KeyframeAnimator` [14] (SDK) cover anything bespoke.
  - Every one of these is a modifier that can be switched off by the Reduce Motion
    setting (§2.6).
- **Stop.** Cancelling the Swift `Task` that iterates the stream stops generation. One
  button swaps between `paperplane` and `stop.fill` with `contentTransition(.symbolEffect(.replace))`.
  The Mac convention for Stop is ⌘. (ChatGPT Classic uses it); Esc is the other
  candidate.
- **Built-in tools.** macOS 27 ships `SpotlightSearchTool` (`_CoreSpotlight_FoundationModels`,
  SDK) and OCR and barcode tools (WWDC26). Bristlenose does not index its quotes in
  Spotlight today (no `CoreSpotlight` import in `desktop/`), so this is an option, not
  something already in place.

### 2.5 Results

- **Long, selectable, linkable answers.**
  - SwiftUI `Text` with `.textSelection(.enabled)` [12] selects within one `Text`
    only; a selection can't span several messages.
  - Apple's WWDC26 State of the Union says selection on macOS "now supports custom text
    renderers, text vibrancy, and vertical text" (Doc, session 102; no API page
    found).
  - AppKit's new **`NSTextSelectionManager`** [27] brings classic Mac text selection to
    any `NSView` (WWDC26 289). That is the route to selecting across a whole
    conversation.
  - `NSTextView` on TextKit 2 is still the safe choice for one long answer with
    links, Look Up, Services and the standard context menu.
- **Citations as links.** An `AttributedString` link with a custom URL scheme, handled
  by `openURL` in the environment, can route a click to the report: open the quote,
  the transcript at its timecode, or the clip. VoiceOver reads each one as a link.
- **Drag out.**
  - `.draggable` with `Transferable` [13]; `dragContainer` with multiple selection
    [26] (SDK, Doc).
  - A dragged quote can carry several representations at once: plain text with the
    attribution line, rich text, and a file or URL. Keynote, Notes, Mail and Finder
    each take the one they understand. This is Condens's "drag an answer into an
    Artifact", but out to the whole Mac.
- **Undo.**
  - SwiftUI and AppKit give `UndoManager` and the Edit menu.
  - **Bristlenose deliberately does not route undo through `NSUndoManager`.**
    `UndoableRemovalStore.swift` explains that the report's `WKWebView` owns
    text-editing undo. Undo goes through `MenuCommands.UndoRedoMenuContent`, which
    names its action ("Undo Remove N Projects").
  - The agent's hide and star changes happen in the React report. They need to join
    that same route, so the menu reads the shipped label, "Undo Hide" or "Undo Star".
  - App Intents' `UndoableIntent` is not a fit: it carries an `NSUndoManager`
    (SDK), which Bristlenose deliberately doesn't use.
- **Follow-ups and actions.** Ordinary buttons. Nothing native-specific.

### 2.6 Accessibility, motion and the panel

- **Reduce Motion.** `@Environment(\.accessibilityReduceMotion)` [10.15] (SDK, Doc).
  With it on, streamed text appears as a block and symbol effects stay still. HIG
  Motion: animate only with a purpose, make motion optional, and keep it brief and
  cancelable.
- **Announcements.**
  - `AccessibilityNotification.Announcement` [14] (Doc) and AppKit's
    `NSAccessibility.post(… .announcementRequested, …)` [10.7] (SDK).
  - Priority is set with the `accessibilitySpeechAnnouncementPriority` attribute on an
    `AttributedString` (SDK; WWDC23 10036), with values `.high`, `.default` and
    `.low`.
  - So VoiceOver can say "Answer ready, three quotes cited" once, at low priority,
    instead of reading every token as it arrives.
  - No Apple page describes a macOS equivalent of ARIA live regions (unconfirmed);
    announcements are the documented route.
- **Focus.** Microsoft's F6 pattern (jump between document and pane) has a Mac
  equivalent in pane-to-pane keyboard navigation, built with `focusSection()` and
  `@FocusState` in SwiftUI. Which key moves between the report and the panel is a
  spike question; the report's `WKWebView` holds focus differently from native views.
- **Entry points.**
  - `MenuBarExtra` [13].
  - The Services menu (`NSServicesMenuRequestor`, SDK). For example, "Ask Bristlenose
    about selection" from any app.
  - `AppShortcutsProvider`, and Spotlight running intents [26].
  - Onscreen entities (`appEntityIdentifier` [15.4]) and App Schemas for the macOS 27
    Siri (WWDC26 240 / 343 / 344).
  - The last two publish intents outside the app, which nothing does for now
    (§3.4 #2).

---

## Part 3: recommendations for Bristlenose

> **Owner direction, 3 Dec 2026.** The chat should show its evidence in Bristlenose's
> own visual language. In the owner's words: "bn nouns like quote session screen from
> the lenses have sf symbol glyphs we can use freely and naturally in the chat, possibly
> in clickable cartouches. we should also use the existing timecode and speaker badges,
> obviously - the chat should visibly evidence things using bn's natural visual
> language - it's of the app." This shapes the Citations row in §3.1.

The house rules this applies:

- not needy;
- no chatty copy;
- the evidence is never covered;
- native Mac primitives first;
- controls never truncate in any of the 21 locales
  ([`design-control-labels.md`](../design-control-labels.md));
- glossary terms ([`glossary.md`](../glossary.md)): quote, session, lens, tag, hide /
  star, Moderator, participant.

### 3.1 Table stakes: build these, or the panel reads as unfinished

| Feature | Recommendation |
|---|---|
| Open and close | A toolbar button plus the system Show / Hide Inspector command (`InspectorCommands`). The panel is an **inspector that pushes the report narrower and never overlays it**. That rules out Linear's maximised overlay, Notion's floating window and Dovetail's corner view as defaults |
| Context chip | One chip above the composer naming the scope: the lens name and any active filter chips ("Quotes · frustration · p3"). It can be removed. It **sizes to its label**: lens names are our words and never truncate, while a project or tag name is the researcher's own and may middle-truncate with a floor and ceiling |
| The pop-up | The composer floats over the transcript as a rounded card with a slight drop shadow (owner, 3 Dec 2026). Reference: Claude Agent in Xcode (owner screenshot, 3 Dec 2026) draws the same floating card, and floats its suggested prompts above it as pills with the same soft shadow; it keeps its model and mode inside the card's bottom row, where Bristlenose puts the model below the card, as Claude's desktop app does. The pop-up sits outside it: below the field, aligned to the trailing edge, a borderless text pop-up (owner, 3 Dec 2026, "like Claude does"); it **chooses the provider, not the model**. The closed label is the source name only. **The menu lists only the AI the researcher has set up** (owner, 3 Dec 2026): **one row, "Apple Intelligence"**, if this Mac has it, with the app choosing on-device or Apple's cloud model behind it (owner, 3 Dec 2026; "Private Cloud Compute" never appears to a researcher, only as the API name in technical notes), then one row per provider with a saved key, named by product ("Claude", "ChatGPT", "Gemini", "Azure OpenAI"). There is no "Your Own Key" section and no "Add … Key" item. After a separator, the last item is plain "LLM Provider…" (`desktop.settingsTabs.llm`), opening Settings on that tab. With nothing set up, the label reads "No Model" with the red failure glyph the projects sidebar uses (`MessageKind.error`: `xmark.circle.fill`), and no prominent button appears in the composer. A status beside the pop-up is a **short label with a glyph**, and the long sentence goes in its tooltip (owner, 3 Dec 2026): "Allowance used" with the orange warning glyph (`MessageKind.warning`, `exclamationmark.triangle.fill`), since it resets by itself; likewise "Downloading", "Turned off", "Key rejected", "Offline". The same short status is a menu row's secondary text, never the label. An Apple row that can't use the question's language, or can't call tools (`LanguageModelCapabilities`), is dimmed with the reason. With nothing set up the pop-up stays live, labelled "No Model", and its menu holds only "LLM Provider…". **It never changes provider on its own, and never switches free to paid silently**: a key added while nothing is selected does not select itself. When Apple's cloud model's daily allowance runs out, the status reads "Allowance used"; its tooltip carries the sentence ("Today's free Apple Intelligence allowance is used up. It resets at 14:00. …"). `QuotaUsage.resetDate` is optional, so the tooltip has a variant with no time. `isApproachingLimit` (on `QuotaUsage.Status.BelowLimit`) can warn once beforehand, quietly. The words are in [`design-agent-states.md`](../design-agent-states.md) |
| Send / Stop | One round button with an up arrow (`arrow.up`; Stop shows `stop.fill` in the same place during a turn; owner, 3 Dec 2026: the up arrow, not the ↵ return glyph), in one place, at the trailing edge of the input row, aligned to the bottom of the field so it stays on the last line as the draft grows (owner, 3 Dec 2026; as Messages), ↩ to send, ⌘. to stop. Send is dimmed whenever the selected source can't answer. Queueing and steering (VS Code, Cursor, Raycast) are optional |
| Progress | Plain, specific step lines from the transcript entries: "Filtered Quotes to frustration (41)", "Counted by participant". Collapse them to one line when done, as VS Code's "Completed N steps" does. No "Thinking…" and no reasoning dump by default |
| Citations | Every citation **opens in the report beside the panel**: the quote scrolled to and highlighted, the transcript at its timecode, or the clip. That gives Dovetail-quality navigation, and because the report is already on screen next to the panel, no peek layer is needed over either. **In Bristlenose's own visual language** (owner direction, 3 Dec 2026). The model emits structured references (quote ID, session, speaker code, timecode, tag, lens), and the panel draws each one as a clickable cartouche or badge. A reference that doesn't resolve can't be drawn. A quote reference is the small form only (speaker badge and timecode, perhaps the first few words); it never expands in place, because the chat drives the report rather than copying it (owner, 3 Dec 2026: clicking any reference switches the lens and selects and scrolls to the thing). The pieces: <br>• **Nouns** carry the lens glyphs from `LensItem.swift:74-82`: `text.quote` Quotes, `person.2` Sessions, `tag` Codebook, `square.grid.3x3` Signals, `questionmark.bubble` Discussion, `macwindow.on.rectangle` Screens, `target` Project. <br>• **Speaker and tag badges** reuse `MeasuredPersonBadge` and `MeasuredTagBadge` (`SearchFieldViews.swift`). Their styles are measured from the report's own cards and sent over `tests/fixtures/search-bridge-contract.json`, so the chat's badges match the report in every palette and appearance with no copied CSS. <br>• **The timecode** is the report's bracketed accent mono text, not a badge (`TimecodeLink.tsx`, `atoms/timecode.css`). It is not in that measured set yet, and is the one style to add to the contract |
| Preview and undo | Any hide or star shows a preview card before it applies: the count and its denominator, "Cancel" and a button carrying the count ("Hide 12 Quotes"), with no default button. It then joins the existing Edit ▸ Undo route as one named undo, "Undo Hide". This is the HIG's "ask for confirmation before performing a significant action", in Bristlenose's own words |
| History and New chat | A plain list per project with New chat. Auto-naming is fine; search can wait |
| Errors | One specific sentence per typed error (`LanguageModelError`, PCC errors), with the raw detail behind a disclosure, as house failures already do |
| Accessibility | Reduce Motion honoured everywhere. One low-priority announcement when an answer finishes. Composer and answers reachable by keyboard |

### 3.2 Optional: worth having, not needed for launch

- **Suggested prompts on an empty panel.** Two or three, chosen from the current lens
  (Signals: "What's behind the strongest signal?"), not a greeting. Hide them after the
  first question in a project. They follow the HIG's "examples that hint at what's
  possible" without being needy.
- **Follow-up suggestions after an answer**, as Xcode does. Keep them to one row, and
  drop them if testing shows they read as nagging.
- **One clarifying question** when a request is ambiguous, as Marvin does.
- **An early answer, replaced by the cited one**, as Marvin does. This is only worth it
  if Private Cloud Compute or own-key latency turns out long. Risky for a
  citation-first tool, since an uncited answer briefly shows on screen.
- **Drag a cited quote out** (§3.4). Low cost, a real Mac win.
- **Pop-out window**, as Figma and Notion offer. Useful on a second display. The
  inspector comes first.
- **Slash commands, @-mentions, attachments, voice button.** System dictation already
  covers voice. @-mentions for sessions or participants would help, but the context
  chip covers most of the need. Attachments don't fit: the material is the project.

### 3.3 Avoid, or decide deliberately

- **An avatar with feelings.** The owner is looking at Notion's face. It is
  well made: restrained, no sparkle, and it blends between states. But a face that
  frowns, thinks and falls apart on errors reads as the panel's personality, and a
  face draws the eye to the agent rather than the evidence. That runs against "not
  needy" and against a quiet researcher-first tool.
  - Suggested middle course: a **single SF Symbol mark** (or a custom symbol in the
    Bristlenose style). It `.breathe`s while working, settles with `.drawOn` when
    done, and stays still with Reduce Motion on.
  - The owner's call. This document only records that the face is the outlier among
    the products surveyed, and that its maker had to work to keep it "not
    distracting".
- **Streaming reveal effects and shimmer.** No product documents one, and they add
  motion where the researcher is reading. Plain streaming, or whole lines appearing,
  is calmer. If any reveal is used, a line-level opacity fade via `TextRenderer` is
  the most a calm tool needs, and none at all with Reduce Motion on.
- **Greeting copy** ("Hi! How can I help with your research today?"). Not needy, no
  chatty copy. The empty state is the context chip, the composer and, at most, the
  suggestions.
- **Reasoning shown by default.** Keep reasoning (`Transcript.Reasoning`) behind a
  disclosure, if shown at all. Steps are the useful transparency; raw reasoning is
  noise for a researcher.
- **Glass on content.** HIG: glass is for controls. Answers sit on the plain inspector
  background.

### 3.4 Four places where native gives what a web panel can't

1. **Free Apple models behind one session, with an honest quota.**
   - macOS 27 makes `LanguageModel` a public protocol, with a public
     `LanguageModelExecutor` and `LanguageModelSession(model: some LanguageModel,
     tools:)` (SDK). All macOS 27 only.
   - On-device Apple and `PrivateCloudComputeLanguageModel` can therefore sit behind
     one session and one transcript type. **A researcher's own key can't, today**
     (corrected 3 Dec 2026; Summary item 6). Anthropic's Swift package exists (beta)
     but allows an API key for development only; Google's routes through Firebase,
     billed to the developer; ChatGPT and Azure OpenAI have none. Own-key chat most
     likely goes through the sidecar's provider code (`bristlenose/llm/`), so the
     pop-up chooses between two paths, not one session's model.
   - Even among Apple's models, one tool set is doubtful: the on-device window is
     4,096 tokens (measured 3 Dec 2026;
     [`agent-free-tier-trimming-2026-12.md`](agent-free-tier-trimming-2026-12.md)), so
     the on-device model gets a lean prompt and fewer tools.
   - PCC costs the developer nothing below 2M downloads (Apple's guides; one adds a
     Small Business Program condition), and each person has a daily limit (WWDC26).
     A separate managed entitlement was not confirmed (unconfirmed). Its
     `QuotaUsage` / `quotaLimitReached` / `resetDate` support the **"never switch
     free to paid silently"** rule: a short "Allowance used" status beside the
     pop-up, with a tooltip saying the free Apple Intelligence allowance is used up,
     when it resets if `resetDate` is present (it is optional), and that another row
     can be chosen. The researcher sees one "Apple Intelligence" row; the app picks
     on-device or PCC behind it. The words are in the states doc.
   - `LimitIncreaseSuggestion.show()` exists, but it presents Apple's own upsell (an
     iCloud+ prompt, per WWDC26). Whether to show it at all is a product decision.
   - A web panel can reach none of the Apple models.
2. **The agent's tools are App Intents, so the agent never does anything a person
   can't.**
   - Define "filter quotes", "open lens", "count", "hide", "star" and "open quote" once
     as App Intents (`AppIntent`, `SnippetIntent`, SDK). Not `UndoableIntent`: it
     carries an `NSUndoManager`, which Bristlenose deliberately doesn't use (§2.5).
   - Wrap them as Foundation Models `Tool`s, which take `@Generable` arguments.
   - "Drives the same chips the native toolbar search sets" becomes structural: there
     is one code path, and anything the agent does a person could do by hand.
   - It also gives the agent a natural boundary: its tools are exactly the app's
     verbs.
   - **No intents are published outside the app for now.** The same definitions
     could serve Shortcuts, Spotlight and the macOS 27 Siri, but a hide or star run
     from there would skip the preview card, and any published intent would reach
     project entities without the per-project **Turn On Agent Access** consent.
3. **Answers behave like Mac text.**
   - Selection across the whole conversation (`NSTextSelectionManager` [27]).
   - Look Up, Services, Share and the standard context menu, from `NSTextView`.
   - Writing Tools in the composer and off on the answers.
   - Most distinctive: **drag a cited quote out** as rich text with its attribution,
     using `Transferable` with several representations, and drop it into Keynote,
     Notes or Mail.
   - A web panel inside `WKWebView` gets some of this, but not drag-out with
     attribution to other apps, and not the native selection model.
4. **Accessibility and motion that belong to the system.**
   - `accessibilityReduceMotion` reaches every symbol effect and any `TextRenderer`
     reveal.
   - VoiceOver hears one announcement with a set priority, not a stream of tokens.
   - Focus moves between report and panel the way every Mac app's panes do.
   - The inspector, toolbar and glass pick up macOS 27's changes without code.
   - The survey found almost no product that documents any of this, so getting it
     right, and saying so in the help, is a real difference.

### 3.5 For the spike to measure

1. **Inspector width floor.** The composer rows (the pop-up on the row below the floating composer, trailing; the input
   with Send) must fit in
   German, French, Polish and Russian at the inspector's minimum width, or stack with
   `ViewThatFits`. Set the floor from that measurement, not from the 300 pt in the lab
   view. Measure the row of citation cartouches and badges at the same minimum width
   in German, French, Polish and Russian.
2. **Answer surface.**
   - SwiftUI `Text` against `NSTextView` (TextKit 2) for long cited answers.
   - Measure selection across turns, link handling and VoiceOver reading order.
   - Check whether the macOS 27 renderer-plus-selection claim holds with a custom
     `TextRenderer`.
3. **Streaming.** Snapshot streaming of a `@Generable` answer type (text plus a list
   of cited quote IDs) against streaming plain text and resolving citations afterwards.
4. **PCC in practice.** Latency, the daily quota on a non-iCloud+ account, what
   `isApproachingLimit` reports, how often `resetDate` is absent, and whether
   Bristlenose qualifies for free use (the 2M-download rule and any Small Business
   Program condition).
5. **Own-key chat through the sidecar.** Moved up to the headline risk (Summary item
   6). The spike measures the consequence: own-key chat through the sidecar's
   provider code beside Apple's models through Foundation Models, how the panel shows
   both kinds of turn, and what happens to a conversation when the researcher changes
   provider mid-way.
6. **Undo bridging.** A hide or star made by the agent in the React report shows up
   as one named Edit ▸ Undo entry through `UndoRedoMenuContent`.
7. **VoiceOver.** One announcement per answer. Check that it does not cut off what the
   user is currently reading at the chosen priority.

### 3.6 Left to the standing-orders session

The agent's persona, voice, refusals, and what it may change without asking are being
written in a separate session. This document covers only how the panel looks and
behaves, and what the platform makes possible.
