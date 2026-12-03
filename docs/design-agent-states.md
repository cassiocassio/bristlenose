# In-app research agent: states and events

**Status:** Draft, 3 Dec 2026; revised 3 Dec 2026 after review. Planning only; nothing built.

Corrected 3 Dec 2026: the turn-end rule, a typed yes, undo typed in the chat, history scrubbing and the blind-unhide preview are now stated in §1's rules; the pop-up's labels, menu and "No Model" state follow the owner's rulings, with Apple's models as one "Apple Intelligence" row and each status a short label with a glyph and a tooltip (d1); the panel drives the report and never copies it, so references are links and a click is a view change (c4, E18); the answer lands in the report, with live view changes and a transient mark on what the agent touched (rule 0, c1, c3, c5); the macOS 15 and 26 rows are gone (the agent is macOS 27 or later); F9 now describes the lazy restart; three missing events are added to machine (a); §1 lists which collapses are spike simplifications, and §6 says which questions block a spike.

**What this is.** Step 3 of the pre-spike plan for the Mac app's in-app research agent (a native right-hand inspector that drives the app: find, filter, count, open, hide and star, with preview and one undo). Four state machines, each written as a states × events table, so that every cell is decided before any code exists:

- (a) a conversation turn;
- (b) a proposed action (hide, star, unhide, rename, add to notebook, tag proposal);
- (c) the panel and the report together (filter chips, the shared undo stack, the researcher moving while the agent answers, citations to quotes that have changed, the mark on what the agent touched);
- (d) model availability (Apple Intelligence, on-device or Private Cloud Compute behind one row; the researcher's own key) and the free-to-paid and trial rules.

After the tables, §6 lists the awkward cases the tables exposed that neither the standing orders nor the panel research answer yet, each as a question for the owner.

**Read with:** [`design-agent-standing-orders.md`](design-agent-standing-orders.md) (the orders, the five modes of acting, the dictionary) and [`research/agent-panel-ux-2026-12.md`](research/agent-panel-ux-2026-12.md) (panel conventions and the macOS 27 Foundation Models APIs). The house precedent for this kind of table is [`design-azure-state-matrix.md`](design-azure-state-matrix.md) §5: states alone miss the bugs that live between them.

## 1. How this was built, and how far to trust it

- **Nothing is built, so most cells are design, not readings.** Every cell is a proposal unless it cites a file. A cell that cites a file leans on shipped behaviour read from `main` on 3 Dec 2026.
- **Apple API names** were read from the macOS 27.2 SDK in Xcode 27.2 (`FoundationModels.swiftmodule/arm64e-apple-macos.swiftinterface`) on 3 Dec 2026. What those APIs *do* in practice (what Private Cloud Compute reports when Apple Intelligence is off, whether a tool round counts against the daily quota, how often `resetDate` is present) is **unmeasured** and marked *spike*.
- **Notation.** "→ X" is the next state. *Impossible* means the design rules the event out, and the cell says how. *Ignored* means the event can happen and deliberately does nothing. "As T0" means the row behaves exactly like that row for this event.
- **Words** in quotation marks are the proposed English source text of what the researcher sees: British English, no em dashes, plain words, menu items in title case (HIG). Each would become a locale key in all 21 locales (a new key is a 21-file change). The agent's name is undecided (standing orders §9, question 6), so the copy avoids naming it.

### Shipped facts the tables lean on (read 3 Dec 2026)

| # | Fact | Where |
|---|---|---|
| F1 | The report has **one undo stack**, 100 deep, **page-scoped**: a reload, a project switch in the window, a renderer crash or a new run ends it. Entries carry an action id; the menu label is a whole per-language string. | `frontend/src/contexts/UndoStore.ts`; `docs/design-undo-catalog.md` |
| F2 | A gesture **none** of whose write landed is withdrawn from the stack (`dropUndo`); one that **partly** landed keeps its entry. A failed undo or redo stays where it was. | `recordGesture` in `frontend/src/contexts/QuotesContext.tsx` |
| F3 | Hiding N quotes is already **one gesture, one PATCH, one undo entry**, after a 300 ms collapse; ⌘Z during the collapse restores the quotes and nothing is committed. Its menu label is "Undo Hide", with no count. | `QuotesContext.tsx` (`HIDE_DURATION`, the hide gesture); `undo.undo.hide` in `bristlenose/locales/en/common.json` |
| F4 | `PATCH /hidden` (and `/starred`) commits once per request. Quote ids the server no longer has come back in `unresolved`; the rest land. So a single write can only partly land if the analysis changed under it. | `bristlenose/server/routes/data.py` (`patch_hidden`, `patch_starred`) |
| F5 | Starring mints `durable_id` and `frozen_form`; undoing the star does not unmint them. | `docs/design-undo-catalog.md` § Where the inverse genuinely doesn't exist |
| F6 | Search tokens (the filter chips) belong to the SPA, are addressed by person or tag (never position), last for the session, are **not restored** after a relaunch, do not follow a lens switch, and are **not on the undo stack** (view state, like the eye toggles). | `docs/design-search.md` §5, §7; `desktop/Bristlenose/Bristlenose/LensMemory.swift` |
| F7 | A pending sidebar removal wins Edit ▸ Undo until undone or settled; **any new report act settles it**. A focused native text field owns ⌘Z, and Edit ▸ Undo then reads plain "Undo". | `UndoRedoMenuContent` in `desktop/Bristlenose/Bristlenose/MenuCommands.swift` |
| F8 | Sibling windows on one project share a storage partition but each page has its own undo stack (module-level state per page). | `RendererRecovery.swift`; `UndoStore.ts` |
| F9 | Turning "Read shared screens" on or off (`BRISTLENOSE_SCREEN_TEXT`) restarts serves **lazily**. Restarted now: the fronted project's serve, serves exposed to agents, serves still booting on the old environment, and serves still reading screens after the setting went off. Every other serve is marked stale and restarts when its window is next fronted. So turning it on does not restart background windows. A renderer crash reloads the web views. | `ServeFleet.applyEnvChange` and `ServeEnvStaleness.action` in `ServeFleet.swift`; `RendererRecovery.swift` |
| F10 | Provider problems the Mac already names: key rejected, out of credit, network blocks, each with shipped words ("Your {{provider}} key was rejected.", "{{provider}} is out of credit.", "This network can’t reach {{provider}}."). | `ProviderProblem.swift`; `bristlenose/locales/en/desktop.json` |
| F11 | A free trial is `SubscriptionAccess.State.subscribed(inTrial: true)`, Apple's introductory offer. The app's floor is macOS 15; the agent itself is macOS 27 or later only (standing orders), so no table below has rows for earlier systems. | `SubscriptionAccess.swift` |
| F12 | Foundation Models, macOS 27.2 SDK: on-device `SystemLanguageModel.Availability.UnavailableReason` is `deviceNotEligible`, `appleIntelligenceNotEnabled`, `modelNotReady`. `PrivateCloudComputeLanguageModel`'s is only `deviceNotEligible`, `systemNotReady`. PCC errors: `networkFailure`, `quotaLimitReached` (optional `resetDate`, optional `limitIncreaseSuggestion`), `serviceUnavailable`. `QuotaUsage.status` is `belowLimit(isApproachingLimit)` or `limitReached`, `resetDate` optional, and the model is `Observable`. `LanguageModelError` is `@nonexhaustive`: `contextSizeExceeded` (with `contextSize`, `tokenCount`), `rateLimited` (optional `resetDate`), `guardrailViolation`, `refusal`, `unsupportedCapability`, `unsupportedTranscriptContent`, `unsupportedGenerationGuide`, `unsupportedLanguageOrLocale`, `timeout`. `LanguageModelSession.Error`: `concurrentRequests`, `transcriptMutationWhileResponding`. `SystemLanguageModel.Error.assetsUnavailable` (macOS 27; mapped to T9 here). On-device `supportsLocale` is synchronous; PCC's is `async throws`. On-device needs macOS 26; PCC needs macOS 27. | SDK swiftinterface |

### Two design rules that remove whole rows of trouble

These are proposals, and most of the tables depend on them.

0. **The answer lands in the report, and view changes are live** (owner direction, 3 Dec 2026). A find, filter, count or "show me" question is answered by the app changing the report during the turn: switch the lens, set the chips, scroll to the found items and mark them (c1, c5). The chat holds the step lines and one line of meaning (the count and its denominator). View changes are not writes, so they need no preview and no click; getting back to the researcher's own view is Q29, never Edit ▸ Undo.
1. **Nothing is written inside a model turn.** A turn may change the *view* (filter, open a view, go to a quote; rule 0) and may *draft* a preview. Every write (hide, star, unhide, rename, add) happens only when the researcher clicks the preview's button, after the turn has ended. So a stop, a crash, a quit, a closed project or a lost sidecar mid-turn can never leave a half-written project, and the model never narrates a write that has not happened yet. What follows from it:
   - **The turn-end rule.** A preview card is drawn, and its button enabled, only when the turn ends normally (T5). Any other end (T6 to T11) discards the drafted preview undrawn.
   - **A typed "yes" never applies anything.** It is a new question like any other (P1 stays P1); the answer points at the card's button.
   - **"Undo that" typed in the chat is never a write by the model.** There is no undo tool. The answer points to Edit ▸ Undo; the app may draw a one-button card carrying the Edit menu's own label ("Undo Hide"), which does exactly what Edit ▸ Undo does when clicked. The undone receipt is the app's (P5).
   - **The app writes the preview card's text and the receipt**, not the model. The model never says "I hid…" or "one undo reverses it".
   - **Showing or hiding a tag group** (`PATCH /hidden-tag-groups`) is not among the agent's tools in the spike: it is a persisted write that is not on the undo stack.
   - **PATCH, never PUT**, for every write: `PUT /hidden` with `{}` unhides everything, set-aside quotes included.
2. **One proposal is one write kind, one request, one undo entry.** A request that needs two writes ("unhide them and tag them old-checkout") becomes two proposals, one after the other. So a proposal can only partly land in the one way F4 allows.
3. **History keeps references, never quote text, and is scrubbed before every send.** Before each request, the app rewrites the conversation history: any cited quote that is now hidden, set aside or no longer in the project is replaced by "a quote that is now hidden" (or "…set aside", "…no longer in the project"), with no id, no speaker code and no timecode. So "no hidden or set-aside quote id or text in any prompt sent" holds by construction, even straight after a hide of a quote the conversation cited (c4).

### Spike simplifications

The tables keep every distinction a shipped panel would need. For the spike, these collapse, and nothing is lost by it:

- T8 (quota) and T9 (unavailable) are T7 with a different sentence; T10 and T11 are one "interrupted" state.
- F0 to F3 (machine c1) are one rule: "the live chips; add to them or replace them".
- The notebook, tag-proposal, move and Analyse kinds in machine (b) are not in the spike.
- P9 Superseded is **kept** as its own state, not folded into P7: its words differ ("Replaced by the preview below.").

---

## 2. (a) A conversation turn

**States**

| | State | What the researcher sees |
|---|---|---|
| T0 | Idle | Composer empty; the context chip; on a fresh conversation, up to three suggested prompts (standing orders §4b). Send is dimmed. |
| T1 | Composing | Text in the composer. Send is live when the selected source can answer, and dimmed, with machine d's status beside the pop-up, when it can't (d2). |
| T2 | Sending | The question is in the history; Send has become Stop; a small mark breathes (still under Reduce Motion). No text yet: never "Thinking…". |
| T3 | Running steps | One plain step line per tool call, written by the app from the tool and its result, never by the model. |
| T4 | Streaming | Answer text arriving under the steps; finished steps collapse to one line. |
| T5 | Done | The report already shows the answer (c1): the lens, the chips, the found items marked (c5). The panel holds the step lines and one line of meaning (the count and its denominator), any references drawn as links in the small form (speaker badge and timecode for a quote; never the quote's text), any preview (machine b, drawn now and only now: rule 1), any next-step cartouches. |
| T6 | Stopped by the researcher | The partial answer, ending "Stopped." |
| T7 | Error (typed) | The partial answer if any, then one sentence naming the fact (§2 Words), raw detail behind a disclosure. |
| T8 | Quota reached mid-turn | The record: the steps done, any partial text, and **Ask Again**, dimmed until some source can answer. The quota sentence appears once, as the tooltip of the "Allowance used" status beside the pop-up (d1), not in the record. The Apple Intelligence row is dimmed (machine d). |
| T9 | Model became unavailable mid-turn (including `assetsUnavailable`) | As T7, with the availability sentence from machine d. |
| T10 | Interrupted: the app quit, the sidecar was lost, or the report reloaded mid-turn | After relaunch or reconnection: the question, the partial answer if it was kept, and "This answer stopped when Bristlenose quit.", "…lost touch with the report." or "…when the report reloaded." |
| T11 | Interrupted: the project closed mid-turn | On reopening the project: "This answer stopped when the project was closed." |

T5 to T11 end a turn. The panel is then back at T0 (or T1, if the researcher has typed meanwhile) for the next question, and the ended turn stays in the history as a record.

**Events, part 1: the turn's own**

| State | E1 Type | E2 Send (↩ or the button) | E3 A tool call arrives | E4 Answer text arrives | E5 The stream ends | E6 Stop (⌘. or the button) | E7 A typed error |
|---|---|---|---|---|---|---|---|
| T0 Idle | → T1 | *Ignored*: Send is dimmed with an empty composer | *Impossible*: no request is open; a late entry from a cancelled request carries an old turn id and is dropped | *Impossible*, as E3 | *Impossible*, as E3 | *Ignored*: the button is Send, and Stop is dimmed in the menu | *Impossible* without a request; availability changes are E9 |
| T1 Composing | Text grows | Reached only when Send is live, so the selected source could answer when it was drawn (d2). Checks at Send, in order: the selected model is still available (machine d), the question's language is supported by it (d), the project's report is running. All pass: → T2. One fails: stay T1, text kept, Send dims, one line above the composer from machine d | *Impossible*, as T0 | *Impossible* | *Impossible* | *Ignored*, as T0 | *Impossible* |
| T2 Sending | Allowed: the text is for the next question and never reaches this turn | *Impossible*: the button is Stop and ↩ does nothing while a turn runs (no queue in v1). A second request would throw `concurrentRequests`, so this is prevented by construction, not caught | → T3; first step line | → T4 (an answer that needed no tools) | No tool call and no text: treated as E7, "came back empty" | → T6; the request is cancelled. A provider may still bill what it had already read; the panel makes no claim either way | → T7 |
| T3 Running steps | Allowed, as T2 | *Impossible*, as T2 | Another step line. A view tool (filter, open a view, scroll to and mark the found items) acts now, live, with no preview (c1), unless the researcher has moved since Send, when it is held to T5 (c3). A write tool only drafts a preview (machine b, P0), drawn at T5 and not before (rule 1); a second write tool in the same turn is refused to the model with "one change at a time". There is no undo tool and no tag-group tool (rule 1) | → T4; finished steps collapse to "4 steps" | Allowed with no text when the steps are the whole answer ("Clear that"): → T5, the step lines stand as the answer; a drafted preview is drawn now | → T6. The read in flight is cancelled; view changes already made stay, since they are on screen and the researcher can change them; a drafted, undrawn preview is discarded | A read that failed because the report was unreachable: see E10. Any other: → T7. "Nothing matched" is a result, not an error |
| T4 Streaming | Allowed | *Impossible* | Allowed (models interleave): → T3; new steps appear above the text so far | Text grows. A reference is drawn once it resolves against what the tools returned; one that never resolves is not drawn, and the answer ends "1 reference couldn't be shown." (the honesty rule, standing orders §3a) | → T5; a drafted preview is drawn now. One VoiceOver announcement at low priority (§2 Words) | → T6; partial text kept; a half-written reference is not drawn; a drafted preview is discarded | → T7; partial text kept above the sentence; a drafted preview is discarded |
| T5–T11 (ended) | As T0 or T1 | As T1: a new turn | *Impossible*: dropped by turn id, so a late entry from an ended request never lands in a later turn | *Impossible*, as E3 | *Impossible* | *Ignored* | *Impossible* |

**Events, part 2: the world around the turn**

| State | E8 Quota reached (PCC) | E9 The selected model becomes unavailable | E10 The sidecar restarts | E11 The app quits or crashes, then relaunches | E12 The project closes, or the window switches project | E13 The researcher changes the model in the pop-up | E14 The researcher acts on the report by hand | E15 New Chat |
|---|---|---|---|---|---|---|---|---|
| T0 Idle | Stay T0; machine d dims the row and shows its line if that row is selected | Stay T0; machine d | Stay T0; Send is dimmed until the report is running again (no line unless it lasts; the report shows its own loading) | → T0 with the history restored, if history is kept (Q1) | The panel goes with the window; the conversation stays with the project (Q2) | The selection changes for the next turn; no message | The context chip follows; nothing else | The conversation is put away; suggested prompts may return (standing orders Q23); stay T0 |
| T1 Composing | As T0; if Apple Intelligence (cloud route) is selected, Send dims and the "Allowance used" status shows (d2); text kept | As T0; Send dims if the selected row did | As T0; the draft is kept | Draft lost (a draft is not a document, Q3); history as T0 | Draft kept with the project's conversation while the app runs | As T0 | As T0 | The draft stays in the composer; the conversation behind it is put away |
| T2 Sending | → T8 | → T9 | → T10, "…when the report reloaded.", with Ask Again. A restart reloads the report (F1), so the turn's view changes and the undo stack are gone; carrying on would leave step lines that contradict the screen. Proposal; it also covers a provider key that runs through the sidecar and dies with it (an open spike choice, research §3.5.5) | → T10 on relaunch | Request cancelled: → T11. Nothing was written (rule 1) | *Ignored*: the pop-up is dimmed during a turn, because changing a session's model mid-response is a transcript change (`transcriptMutationWhileResponding`) | Allowed. The turn's context was taken at Send; from now on the researcher has moved (machine c3) | *Ignored*: New Chat is dimmed during a turn; Stop first |
| T3 Running steps | → T8; steps done stay listed | → T9 | → T10, as T2. Without this, a turn that carried on after the reload would show step lines such as "Filtered Quotes: said by p3" while the chips are gone (machine c1), an answer that contradicts the screen. The step lines already shown stay as the record of that moment. If the restart was "Read shared screens" changing, the screen tool appears or goes from the next turn, never mid-turn (Q10). The report being unreachable without a restart: wait (bounded), retry that read once; still failing: → T10, "lost touch with the report" | → T10 | → T11 | *Ignored*, as T2 | Allowed; later view changes are held to T5 (c3); the mark clears (c5) | *Ignored*, as T2 |
| T4 Streaming | → T8; partial text kept | → T9; partial text kept | → T10, as T2; partial text kept | → T10; whether the partial text survives depends on Q1 | → T11 | *Ignored*, as T2 | Allowed; references are redrawn against the live report when clicked (c4) | *Ignored*, as T2 |
| T5–T11 (ended) | The record stays; machine d updates the row | The record stays | The record stays: history lives in the app, not in the serve | Records restored if history is kept (Q1); a T2–T4 turn that was running becomes T10 | The record stays with the project | As T0 | As T0; the record's counts are a record of that moment, not live (c1) | Put away |

**Events, part 3: the panel and the analysis** (added 3 Dec 2026)

| State | E16 The panel is collapsed (the inspector hidden) | E17 The analysis is updated (an Analyse finishes) | E18 The researcher clicks a reference or a cartouche |
|---|---|---|---|
| T0, T1 | The panel is put away as it is; the draft stays | References in the history are resolved when next drawn (c4) | Just do it: the app switches the lens, selects the thing (quote, participant, tag, session, signal, heading, screen) and scrolls to it in the report (c4). Not a turn; writes nothing; the draft stays |
| T2–T4 | The turn carries on: hiding the panel is not Stop. A preview it drafts is drawn at T5 in the hidden panel and waits there; nothing writes until a click. On reopening, the panel shows where the turn got to. Nothing signals a finished answer in a hidden panel (none is designed) | As T0, and the turn carries on: from now on the researcher has moved (c3), so the turn's later view changes are held to T5 | The turn carries on. Reads after the update see the new analysis. Each reference is resolved when it is drawn (c4), so one the update removed draws as R4, and the honesty line counts it. A drafted preview's selection is re-run when it is drawn (B12) |
| T5–T11 (ended) | Put away with the panel; an open preview stays P1 | The records stay; their counts are of that moment (c1); a live preview is caught at the click (B12) | As T0, resolved against the live report (c4) |

**Ask Again.** T7 (for timeout, network and lost-report errors), T8, T10 and T11 offer one **Ask Again** button. On T8 it is dimmed until some source can answer (the allowance resets, or the researcher chooses another row). It sends the same question as a new turn with the model the pop-up shows *now*. It never changes the model (machine d's rule).

### Words, machine (a)

| When | English |
|---|---|
| Composer placeholder | "Ask about this study" |
| Step lines (examples; the app writes them from the tool call and its result) | "Searched quotes for “pricing”: 41 found" · "Counted quotes by participant" · "Opened Signals" · "Filtered Quotes: said by p3, contains “pricing”" · "Cleared the filter: said by p3, contains “pricing”" |
| Collapsed steps | "4 steps" (a disclosure) |
| Stopped | "Stopped." |
| Reference that didn't resolve | "1 reference couldn't be shown." |
| VoiceOver, once, low priority | "Answer ready, 3 quotes cited." |
| Empty reply | "{model} sent back an empty answer. Ask again." |
| `contextSizeExceeded` | "This question needs more room than {model} has. Ask about a smaller part of the study, or choose another model." |
| `rateLimited`, with `resetDate` / without | "{model} is busy. Try again after 14:05." / "{model} is busy. Try again in a minute." |
| `guardrailViolation` | "Apple's safety checks stopped this answer. Your study is unchanged. Another model may answer it." (Q15) |
| `refusal` | "{model} declined to answer this question." The model's own explanation goes behind the disclosure. |
| `unsupportedCapability` | "{model} can't use Bristlenose's tools, so it can't answer questions about this study. Choose another model." (Machine d should make this unreachable.) |
| `unsupportedLanguageOrLocale` | "{model} doesn't support {language} yet. Choose another model to ask in {language}." |
| `unsupportedTranscriptContent`, `unsupportedGenerationGuide` (our bug) | "This conversation can't carry on with {model}. Start a new chat; your study is unchanged." |
| `timeout` | "{model} took too long to answer. Ask again." |
| PCC `networkFailure` | "Couldn't reach Apple Intelligence. Check your connection." + when on-device is available: "Apple Intelligence on this Mac works offline." |
| PCC `serviceUnavailable` | "Apple Intelligence isn't available right now. Try again later, or choose another model." |
| Key rejected, out of credit, network blocks (reuse shipped strings, F10) | "Your Claude key was rejected." + Open Settings… · "Claude is out of credit." + Add funds… · "This network can’t reach Claude." |
| Provider offline | "Couldn't reach Claude. Check your connection." |
| Lost the report mid-turn (T10) | "This answer stopped: Bristlenose lost touch with this project's report. Ask again when the report has reloaded." |
| The report reloaded mid-turn (T10) | "This answer stopped when the report reloaded. Any filter it set has gone." |
| `assetsUnavailable` (T9) | "Apple Intelligence is downloading to this Mac." (the `modelNotReady` line, d1) |
| Quota reached (T8) | No sentence in the record; the "Allowance used" status's tooltip carries it once (d1) |
| Quit mid-turn (T10) | "This answer stopped when Bristlenose quit." |
| Project closed mid-turn (T11) | "This answer stopped when the project was closed." |
| Button | "Ask Again" |

---

## 3. (b) A proposed action

Covers hide, star and unhide a found set, rename a section or theme heading, add to notebook (provisional) and, later than v1, tag proposals. Per-kind differences are after the table.

**States**

| | State | What the researcher sees |
|---|---|---|
| P0 | Drafted | Nothing yet: the model has called a write tool and the app has run the selection; the turn is still running. At T5 → P1; at any other turn end (T6 to T11) the draft is discarded, undrawn (rule 1). |
| P1 | Previewed | A preview card, its text written by the app: what will change, the count and its denominator ("6 quotes tagged abandonment, from 4 of 12 sessions"), up to three quote references in the small form (never quote text: the panel points, the report shows), a "Show All 6 in Quotes" cartouche that applies the matching chip (a view change, allowed) so the researcher can see every quote before saying yes, **Cancel** and the action button with the count in it ("Hide 6 Quotes"). No default button: ↩ belongs to the composer. On the latest live card, ⌘↩ acts and Esc cancels, both shown in the buttons' tooltips. |
| P2 | Applying | The action button shows progress; Cancel is dimmed. For a hide, the 300 ms collapse (F3), then one PATCH. |
| P3 | Applied | A receipt drawn by the app. While this act is the top of the undo stack, the receipt also says how to undo it. |
| P4 | Partially applied | As P3, naming what didn't land and why (F4). |
| P5 | Undone | The receipt says so. Redo stays possible until a new act ends the redo branch. |
| P6 | Denied | "Cancelled. Nothing changed." Final. |
| P7 | Expired | "This preview has ended. Nothing changed." Final; the button is gone. |
| P8 | Stale | Found at the click: the set has changed since the preview. The card shows the new set and asks again. |
| P9 | Superseded | A newer preview replaced this one. Final. Kept apart from P7 because its words differ. |

**Events**

| State | B1 Apply | B2 Cancel | B3 Write lands, all | B4 Write lands, some (`unresolved`) | B5 Write fails, none landed | B6 Edit ▸ Undo | B7 Edit ▸ Redo | B8 The researcher changes a target quote by hand | B9 A newer preview is drafted | B10 A new question is sent | B11 The page ends (reload, renderer crash, sidecar restart, project switch, quit) | B12 The analysis is updated (an Analyse finishes) | B13 New Chat |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| P0 Drafted | *Impossible*: no button until drawn | *Impossible* | *Impossible*: nothing written (rule 1) | *Impossible* | *Impossible* | *Ignored*: not on the stack; undo acts on the stack's top | *Ignored* | The selection is re-run when the card is drawn, so the drawn count is current | *Impossible*: one write tool per turn (a second is refused to the model) | *Impossible*: the turn is still running | Discarded with the turn (T10, T11) | Re-run when drawn | *Impossible*: dimmed during a turn |
| P1 Previewed | The app re-runs the selection. The same set (ids and their current flag) → P2. A different set → P8. An empty set → P7, "None of these quotes still match." | → P6 | *Impossible*: nothing sent | *Impossible* | *Impossible* | *Ignored*: undo acts on the top of the stack, which this isn't on | *Ignored* | Not shown live (a card that changes under the pointer invites a wrong click); caught at B1 → P8 | → P9; the newer card is P1. One live preview at a time (Q8) | Stays P1: a follow-up ("which sessions are those from?") must not kill it. A typed "yes" is such a question: it applies nothing, and the answer points at the card's button (rule 1). The next turn's context names the open preview, so the model doesn't propose it again | → P7, "Ended when the report reloaded." | Stays P1; caught at B1 | → P7 |
| P2 Applying | *Impossible*: the button is dimmed and shows progress | *Impossible*: dimmed once applying | → P3 | → P4 | → P1 with "Couldn't hide these quotes. Nothing changed.", Cancel and Try Again; the undo entry is withdrawn (F2), so Edit ▸ Undo names the act before | Allowed: during the collapse the quotes come back and nothing is committed (F3); after the PATCH is sent, the undo waits for it (F2). → P5 | *Impossible*: nothing to redo | Per-quote writes are ordered (`unsettled` in `QuotesContext.tsx`); the server keeps the last. Rare; no special case | No effect on this act (superseding applies only to P1) | No effect | The server either committed the one request or didn't (F4). On reload the receipt reads the quotes' flags once and says which: P3 or P7 ("Not saved") | Race: ids the import removed come back unresolved → P4 | Allowed; the act finishes and is put away with the conversation |
| P3 Applied | *Impossible*: the button became the receipt | *Impossible* | *Impossible*: written once | *Impossible* | *Impossible* | On top: → P5. Not on top: undoes the act on top instead; one stack, no out-of-order undo (F1). The receipt's undo line shows only while this is on top | *Ignored*: not on the redo stack | Allowed; it is a newer act on top. The receipt stays a record of what this act did ("Hid 9 quotes") and does not track later changes | No effect | No effect; the next turn's context says the researcher applied it | The undo entry ends with the page (F1); the receipt drops its undo line; the text stays | No effect on the record; a later undo may partly land (F2) | Put away |
| P4 Partially applied | As P3 | As P3 | As P3 | As P3 | As P3 | As P3; the undo reverses only what landed | As P3 | As P3 | As P3 | As P3 | As P3 | As P3 | As P3 |
| P5 Undone | *Impossible*: the preview is over; ask again to redo it from the panel | *Impossible* | *Impossible* | *Impossible* | *Impossible* (an undo whose write fails stays where it was, F2, so P5 is reached only when it landed) | *Ignored*: undo acts on the next act down | On top of the redo stack: → P3, receipt back to "Hid 9 quotes." | A new act ends the redo branch (F1); stays P5 for good | No effect | The next turn's context says it was undone, so the model never claims the quotes are hidden | Redo ends with the page; stays P5 | No effect | Put away |
| P6 Denied | *Impossible* | *Impossible* | *Impossible* | *Impossible* | *Impossible* | *Ignored* | *Ignored* | No effect | No effect | The next turn's context says it was cancelled, so the model doesn't propose it again unasked | No effect | No effect | Put away |
| P7 Expired | *Impossible*: the button is gone | *Impossible* | *Impossible* | *Impossible* | *Impossible* | *Ignored* | *Ignored* | No effect | No effect | No effect | No effect | No effect | Put away |
| P8 Stale | Applies the **new** set: → P2 | → P6 | *Impossible* until B1 | *Impossible* | *Impossible* | *Ignored* | *Ignored* | Caught again at the next click (stays P8 with the newest set) | → P9 | Stays P8 | → P7 | Caught at the next click | → P7 |
| P9 Superseded | *Impossible*: the button is gone | *Impossible* | *Impossible* | *Impossible* | *Impossible* | *Ignored* | *Ignored* | No effect | No effect | No effect | No effect | No effect | Put away |

**What "the same set" means at B1.** The selection is kept as the query the model asked for (text, tag, section, session, or all), never as a list of ids the model chose. At Apply the app runs it again over the live project. For hide and star: the same ids, still in the state the preview said (visible, unstarred). For unhide: the same hidden ids. For rename: the heading still has the name the preview showed. Anything else is P8.

### Per kind

- **Hide, star** (preview, then one undo). `PATCH /hidden` or `PATCH /starred`, one request (F3, F4). Star mints `durable_id`, and undo does not unmint it (F5); the receipt says nothing about that, as a manual star doesn't.
- **Unhide** (blind preview, then one undo; standing orders §5, "Unhiding"). The app runs the selection over hidden quotes on the Mac. The preview card gives the count and references to the matching hidden quotes for the **researcher only** (small form, no text in the panel); clicking one opens it where the report lists its section's hidden quotes (proposal); the model is told only "shown to the researcher", **never a count**, so it can't be used to probe how many hidden quotes match a word. The card says so (Words). Stale and partial cells as above. Undo re-hides exactly that set. **A paid side effect:** a restored quote can arm AutoCode's catch-up (`patch_hidden` calls `note_quotes_counting` in `bristlenose/server/routes/data.py`, which arms the debounced pass when some codebook has quotes to code), which makes LLM calls on the researcher's key, and undo does not un-spend them. When that will follow, the card says so before the button. Whether unhide is allowed at all when it arms a paid catch-up is Q26.
- **Rename a section or theme heading** (preview, then one undo). `PATCH /edits` for one heading key, through `heading_names`. Stale: the heading was renamed by hand since the preview. A new name that matches an existing heading is standing orders open question 12, not answered here.
- **Show or hide a tag group.** Not an agent action in the spike (rule 1): `PATCH /hidden-tag-groups` is persisted and off the undo stack.
- **Add to notebook** (provisional, standing orders §5; not in the spike). Additive, one undo. Whether one undo can span blocks added to a notebook the researcher is also editing is standing orders open question 27; P5 is not designed until the notebook exists.
- **Tag proposal** (later than v1, through AutoCode's review list; not in the spike). Not one card but a list: each item accepted or denied, with accept all. **Partial is the normal outcome**, not an error. Accept and deny are **not on the undo stack today** ("no route returns a proposal to pending", `docs/design-undo-catalog.md`, 24 Oct 2026), so "one undo" does not hold for this kind until that route exists (Q9).
- **Ask, can't be undone** (moving quotes to another section or theme; Analyse; not in the spike, and whether the agent may start either is open, Q27). P5 is *impossible* by nature, and the preview says "This can't be undone." before the button. Analyse becomes a run with its own machine (`RunQueue`), and its preview gives the cost as an estimate.

### Words, machine (b)

All text in this table is the app's, never the model's (rule 1).

| When | English |
|---|---|
| Hide preview | Title "Hide 9 quotes?" · body "9 quotes contain “marshmallow”, from 4 of 12 sessions." (by tag: "6 quotes tagged abandonment, from 4 of 12 sessions.") · up to 3 quote references (small form) · cartouche "Show All 9 in Quotes" · buttons "Cancel" and "Hide 9 Quotes"; tooltips name ⌘↩ and Esc |
| Star preview | "Star 12 quotes?" · "Star 12 Quotes" |
| Unhide preview | "Unhide 5 hidden quotes?" · "5 hidden quotes contain “checkout”. Only you can see them here; the model isn't told which quotes or how many." · "Unhide 5 Quotes" |
| Unhide preview, when a catch-up will follow | adds: "AutoCode will then code these quotes, using your {provider} key." |
| Rename preview | "Rename the section “Checkout” to “Checkout flow problems”?" · "It holds 23 quotes; nothing else changes." · "Rename" |
| Move preview (ask) | "Move 4 quotes to the theme “Delivery”? This can't be undone." · "Move 4 Quotes" |
| Applying | "Hiding…" / "Starring…" / "Unhiding…" / "Renaming…" |
| Applied | "Hid 9 quotes." · and, only while it is the top of the stack: "Edit ▸ Undo Hide puts them back." |
| Partially applied | "Hid 8 of 9 quotes. 1 is no longer in the project: the analysis was updated after the preview." |
| Write failed | "Couldn't hide these quotes. Nothing changed." (per kind: star, unhide, rename) · "Cancel" and "Try Again" |
| Undone | "Undone. The 9 quotes are back." |
| Denied | "Cancelled. Nothing changed." |
| Expired, by reload / by New Chat / empty set / not saved | "This preview ended when the report reloaded. Nothing changed." · "This preview has ended. Nothing changed." · "None of these quotes still match. Nothing changed." · "This change wasn't saved." |
| Stale | "These quotes have changed since the preview: 8 match now, not 9." · "Hide 8 Quotes" |
| Stale rename | "This section has been renamed “Checkout journey” since the preview. Rename it “Checkout flow problems” anyway?" |
| Superseded | "Replaced by the preview below." |
| "Undo that" typed in the chat (optional one-button card) | the Edit menu's own label, for example "Undo Hide"; clicking it does what Edit ▸ Undo does. Then the Undone receipt above |

---

## 4. (c) The panel and the report together

### c1. Who owns a filter chip

**The answer lands in the report** (owner direction, 3 Dec 2026: "think more like the Copilot driving Excel experience"). A find, filter, count or "show me" question is answered by the app changing the report during the turn: it switches the lens, sets the chips, scrolls to the found items and marks them (c5). The chat carries only the step lines and one line of meaning, the count and its denominator. View changes are not writes, so they happen live, mid-turn, with no preview; data writes stay preview-then-click (§1 rule 1). Filtering is **done, not offered**: this replaces the earlier proposal that a researcher's own chips were never replaced, only offered as a cartouche.

**A chip carries no owner.** A chip the agent set is the same object as one the researcher set (F6): the native field shows it, the researcher can change or remove it, and the agent reads the **live** chips before every filter change. Ownership is not stored on the chip. The panel remembers two things only: which chips its own last filter set, and the chips and view as they were when the turn began, so the turn record can say what it replaced and the researcher can get back to their own view (how is Q29; never Edit ▸ Undo, which is for data).

What decides "add or replace" is the question, not whose chips they are: a follow-up that narrows ("…but not p9", "now only onboarding") adds to the live chips; a new question replaces them, and its step line names what it replaced. F0 to F3 below keep the cases apart for the full panel; for the spike they collapse to that one rule (§1, Spike simplifications).

"Clear that" clears every chip and the text, through the bridge that exists: one `removeSearchToken` per chip (`BridgeHandler.swift`) and `setSearchQuery("")`. There is no clear-all message today; N removes do the job. Whether it should also clear chips the researcher set by hand is Q6.

| State | C1 A question implies a new filter | C2 The researcher asks to add ("…but not p9", "now only onboarding") | C3 "Clear that" | C4 The researcher removes a chip | C5 The researcher adds or changes a chip, or types | C6 The researcher switches view | C7 ⌘Z | C8 The page ends |
|---|---|---|---|---|---|---|---|---|
| F0 No filter | Chips set live, mid-turn; Quotes opened; found items marked (c5); step line names the chips → F2 | As C1 (nothing to add to) → F2 | Nothing to clear; one step line, "Nothing is filtered." Stay F0 | *Impossible*: no chips | → F1 | Stay F0 | *Ignored* by the filter: filters are not on the undo stack (F6), so ⌘Z undoes whatever data act is on top (Q5) | Stay F0 |
| F1 Filter the researcher made | Replaced live; the step line names the chips it replaced, and the turn record keeps them so the researcher can get back (Q29) → F2 | Adds to the live chips → F2 | Clears everything; the step line lists what was cleared so it can be rebuilt → F0 (Q6) | → F1, or F0 if it was the last | Stay F1 | Chips stay with Quotes; they don't follow the view (F6) | As F0 | → F0: chips are not restored (F6) |
| F2 The agent's last filter, untouched | Replaces it; the step line names what it replaced → F2 | Adds → F2 | Clears → F0 (spike prompt 6) | → F3, or F0 if it was the last | → F3 | As F1 | As F0. The hazard: a researcher who expects ⌘Z to take back the agent's filter undoes an earlier data act instead (Q5, Q29) | → F0 |
| F3 The agent's filter, since changed by hand | As F1: replaced live, what it replaced named and kept | Adds to the live chips; a chip the researcher removed is never put back → F2 | As F1 → F0 | Stay F3, or F0 | Stay F3 | As F1 | As F0 | → F0 |

The line of meaning says what matched *then* ("41 quotes match"). If the researcher changes the chips, it is not rewritten; the context chip above the composer and the Quotes view show the live state.

### c2. One Edit ▸ Undo stack for agent and manual edits

An act the researcher applies from the panel goes on the same report stack as a manual act (F1), with the same action id (F3). The panel adds no undo of its own.

| State | D1 ⌘Z or Edit ▸ Undo | D2 ⇧⌘Z or Edit ▸ Redo | D3 The researcher applies a preview | D4 The researcher acts by hand | D5 The page ends (reload, renderer crash, sidecar restart, project switch, new run) | D6 The same project is open in a second window |
|---|---|---|---|---|---|---|
| U0 Stack empty | *Ignored*: Undo is dimmed | *Ignored*: dimmed | → U2 | → U1 | Stay U0 | That window's page has its own stack (F8); this one stays U0 |
| U1 Top is a manual act | Undoes it; the menu names it | Redo, if one is waiting | → U2 | → U1 | → U0 | As U0: the other window can't undo acts made here, though it shows their effect (Q2) |
| U2 Top is an agent act | Undoes it: "Undo Hide", the same label as a manual hide (Q7); the panel's receipt → P5 | Redo → P3 | → U2 (the newer one) | → U1; the receipt drops its undo line | → U0; the receipt drops its undo line (P3) | As U1 |
| U3 A sidebar removal is pending | Undoes the removal first (F7) | As the report's | The apply is a new report act, so it **settles** the pending removal (F7) → U2. Consistent with a manual act; worth knowing | Settles it, as today → U1 | The removal store is app-wide and unaffected | As U1 |
| U4 A native text field has focus (the composer, a sidebar rename) | Undoes typing in that field; Edit ▸ Undo reads plain "Undo" (F7). The hazard: after clicking a preview's button, focus is likely still in the composer, so ⌘Z undoes typing, not the hide (Q4) | The field's redo | Proposal: clicking a preview's button moves focus out of the composer, to the panel's answer list, so ⌘Z reaches the report stack. *Spike*: measure | Focus moves with the click | The field's own undo is unaffected | As U1 |

### c3. The researcher moves while the agent is answering

"Moved" means the researcher changed view, opened a transcript, or went to a quote after pressing Send. Scrolling is not moving. The agent's own navigation does not count as the researcher moving.

Revised 3 Dec 2026 for the report-first answer (c1): the agent's view changes are no longer turned into offers. What is kept is the one thing the old rule protected, that the report never moves under the researcher's hands mid-gesture. Proposal: once they have moved, the turn's later view changes are held and applied together when the turn ends (T5), and the step line says "Applied when the answer finished". Setting chips with no visible cause is still the trap `LensMemory.swift` names, so each held change is named in a step line when it lands. Whether to hold, apply live anyway, or offer is Q30.

| State | G1 A tool wants to open a view | G2 A tool wants to set a filter | G3 The answer cites a thing | G4 The researcher changes view mid-turn | G5 The turn ends | G6 The next question is sent |
|---|---|---|---|---|---|---|
| L0 Still where they sent from | Opens it live (just do it); stay L0 | Sets the chips live (c1), opens Quotes, marks the found items (c5) | Drawn as a link; a click switches the lens, selects it and scrolls to it | → L1 | Stay L0 | The context is the current view |
| L1 Moved since Send | Held; applied at T5 and named in a step line (Q30) | Held; applied at T5 with its mark, named in a step line (Q30) | Drawn; a click moves them, as they asked | Stay L1 | T5: the held changes land, in order. Any other end (T6 to T11): they are dropped, and the record lists them | → L0; the context chip shows the view they are in now |

### c4. A citation clicked after its quote changed

**The chat drives the report; it is not a second interface** (owner ruling, 3 Dec 2026). Quotes, participants, tags, sessions, screens, signals and headings appear in the panel only as links or small previews, never as copies; nothing the report shows is rebuilt in the panel. A click on one is a just-do-it view change (machine a, E18): the app switches the lens, selects the thing and scrolls to it. A big result set is answered in the report (c1): the app filters it, and the chat says the count and its denominator; never a list of quotes.

A reference is resolved **when it is clicked or redrawn**, against the live report, not trusted from when it was written. And before every send, the history is scrubbed (§1 rule 3): a quote now in R2, R3 or R4 is replaced by "a quote that is now hidden" (or set aside, or no longer in the project), with no id, speaker code or timecode, so column H4 holds by construction.

| State of the quote | H1 Drawn (streaming, or the history shown again) | H2 Clicked | H3 Dragged out or copied | H4 The next turn's history (scrubbed before the send, §1 rule 3) |
|---|---|---|---|---|
| R0 In Quotes and visible under the current chips | The quote reference (small form) | Just do it: switches the lens to Quotes, selects the quote and scrolls to it | Drags as text with its attribution | Kept as a reference (history holds references, not quote text); a tool that reads it returns it as usual |
| R1 In Quotes, filtered out by the current chips | The quote badge | Proposal: opens the quote in its transcript at its timecode and leaves the chips alone (Q12) | As R0 | As R0 |
| R2 Hidden since the answer | Redrawn dimmed with `eye.slash`; the panel never held its text (above) | Proposal: no navigation; a tooltip, "Hidden since this answer." (Q11) | **Blocked**: a hidden quote is never exported, and a drag out is an export | **Scrubbed**: the reference becomes "a quote that is now hidden", with no id, speaker code or timecode ("if it is not in Quotes, it is not shared") |
| R3 Set aside since (the speaker was recoded) | As R2, with "No longer a participant quote." | As R2 | Blocked, as R2 | Scrubbed, as R2: "a quote that is now set aside" |
| R4 Gone (the analysis was updated and the id no longer resolves) | Plain text, no badge, "(no longer in the project)" | *Ignored*: nothing to open | *Ignored* | Scrubbed: "a quote no longer in the project" |
| R5 Edited by the researcher since | The reference, unchanged; the panel holds no quote text, so the edit shows only in the report ("text means what the card shows", `docs/design-search.md` §5) | As R0 | The edited text, as the card shows it | As R0; a tool that reads it returns the edited text |

### c5. The mark on what the agent touched

The things the agent pointed at in the report (the quotes it found, the card it opened, the heading it scrolled to) carry a **transient mark**, so the researcher sees what it touched (owner direction, 3 Dec 2026). The mark is not a new invention: it borrows the nearest shipped sibling. Candidates, all read 3 Dec 2026: the search highlight (`highlightTermsOf` in `frontend/src/islands/QuoteSections.tsx`), the transcript's anchor highlight on arriving by a link (`frontend/src/islands/TranscriptPage.tsx`), AutoCode's playback flash on the cards a pass touched (`flashingCardKeys` in `frontend/src/contexts/AutoCodePlaybackView.ts`), and the new-material chisel highlighter, whose stroke follows the scroll and which scrolling never dismisses (commit `e4621c281`, `bristlenose/theme/atoms/badge.css`). The AutoCode flash is closest in meaning ("the app touched these"); the choice is the owner's under the UX gate, from a mockup.

| State | W1 A turn marks items (live, as its view change lands) | W2 The researcher scrolls | W3 The researcher acts on the report by hand (a chip, a lens switch, a click on a card, any data act) | W4 The next turn marks other items | W5 New Chat | W6 The page ends (reload, project switch, quit) | W7 Export |
|---|---|---|---|---|---|---|---|
| M0 No mark | → M1 | Stay M0 | Stay M0 | → M1 | Stay M0 | Stay M0 | Nothing to leave out |
| M1 Marked | Replaced: one turn's mark at a time → M1 | Stays: scrolling never clears it (as the chisel highlighter) | Cleared → M0 (proposal: the researcher has taken the report back) | Replaced → M1 | Cleared → M0 | Cleared → M0; never restored | Never in an export: view state, like the chips |

A mark is view state: it is not on the undo stack and writes nothing. A turn that ends at T6 to T11 keeps the marks of view changes that already landed (they are on screen); held changes (c3, L1) never mark.

---

## 5. (d) Model availability

### d1. Each source, what the pop-up shows

The pop-up lists sources, not models (the brief: "the provider is chosen, not the model"). Every limit is read at run time (standing orders §3c); nothing here is a constant.

**Its shape (owner rulings, 3 Dec 2026).**

- **The menu offers only the AI the researcher has set up:** one "Apple Intelligence" row if this Mac has Apple Intelligence, and one row per provider with a saved key, named by product ("Claude", "ChatGPT", "Gemini", "Azure OpenAI"). Then a separator, and last, plain text, no symbol: "LLM Provider…" (owner, 3 Dec 2026; the shipped Settings tab title, `desktop.settingsTabs.llm`, with the ellipsis a menu item that opens a window takes), which opens Settings on that tab (`SettingsWindow.shared.show(pane: .llm)`). There is no "Your Own Key" section, no "Add Key" row and no "Apple Intelligence" section header.
- **Apple's models are one source, "Apple Intelligence"** (owner, 3 Dec 2026). The app chooses behind it between the on-device model and Apple's cloud model (Private Cloud Compute, the API's name, which never appears to a researcher). In practice chat goes to the cloud model, since the on-device model passed 2 of 15 prompts; re-decide after the spike measures the cloud model (Q20). Rows below marked "cloud route" apply only while the app routes chat there.
- **Closed, the pop-up shows the source name only:** "Apple Intelligence" (never "· On This Mac" or "On This Mac"), "Claude". Status ("Used Up Until 14:00", "Doesn't Support Polish", "Downloading") never goes in the closed label: it is the menu row's secondary text, and the short status beside the pop-up when that row is selected (below the table). (A label carrying its status overflowed a 300 pt panel in the mockup's measurements; the spike re-measures at the native 13 pt.)
- **A row that can't be used** is shown dimmed, with the reason as its secondary text. It stays in the menu, so the researcher can see why.
- **Nothing set up:** the pop-up stays live, labelled "No Model" with the red failure glyph the projects sidebar uses for a failed run (`MessageKind.error`: `xmark.circle.fill`, red tint; owner, 3 Dec 2026), and its menu holds only "LLM Provider…". That is the whole route to a fix: no separate "Open Settings…" button and no prominent button anywhere in the composer (owner: "not an excuse for a giant blue button in the composer window"). At most one quiet secondary-text line says why.
- **Send** is a round button with an up arrow (`arrow.up`, as Claude Agent in Xcode; never the ↵ return glyph; owner, 3 Dec 2026). It sits at the trailing edge of the input row, aligned to the bottom of the field so it stays on the last line as a draft grows (owner, 3 Dec 2026; as in Messages). The composer floats over the chat transcript as a rounded card with a slight drop shadow, the transcript scrolling under it (owner, 3 Dec 2026). The model pop-up is outside the composer: below the field, aligned to the trailing edge, drawn borderless as text with a disclosure (owner, 3 Dec 2026, "like Claude does"; Claude's desktop app shows its model choice that way under the composer). Send is dimmed whenever the selected source can't answer (d2).
- **Local (Ollama)** is not in the pop-up for the spike (Q25).
- **The agent is macOS 27 or later only**, so there are no rows for earlier systems.

**Status beside the pop-up** (owner, 3 Dec 2026). When the selected source can't answer, or has something to say, a short label with a glyph sits beside the pop-up, and the long sentence is its tooltip. Glyphs come only from the shipped `MessageKind` set (`MessageKind.swift`): `warning` is `exclamationmark.triangle.fill` in orange, for a state that clears by itself or by the researcher choosing another row; `error` is red `xmark.circle.fill`, for "No Model" and for a failure only the researcher can fix; `info` is `info.circle`, for a state that is news, not a problem. The owner set "Allowance used" (`warning`) and "No Model" (`error`); every other glyph below is a proposal. The tooltip sentences are proposals too, except where marked shipped.

| Source and condition | Read from (API) | Menu row: title · secondary text | Selectable | Status beside the pop-up, when this row is selected: glyph · label; tooltip |
|---|---|---|---|---|
| Apple Intelligence, available (on either route) | `SystemLanguageModel.availability`, `PrivateCloudComputeLanguageModel.availability`, `supportsLocale`, `capabilities` contains `.toolCalling` | "Apple Intelligence" | Yes | None |
| … turned off | `appleIntelligenceNotEnabled` (on-device; PCC has no such reason, F12, Q24) | "Apple Intelligence" · "Turned Off" | No | `info` · "Turned off"; tooltip: "Apple Intelligence is turned off. Turn it on in System Settings to use Apple's free models." The way to System Settings is a plain link in the status, the shipped "Open System Settings" (`settings:general.notifyOpenSystemSettings`, no ellipsis): a system-owned setting is reported, never shadowed by a switch of ours |
| … still downloading, or its assets are missing | `modelNotReady`; `SystemLanguageModel.Error.assetsUnavailable` mid-turn (→ T9) | "Apple Intelligence" · "Downloading" | No | `info` · "Downloading"; tooltip: "Apple Intelligence is downloading to this Mac." |
| … this Mac can't run it | `deviceNotEligible` (both routes) | Row absent | No | None, unless nothing else can be chosen (d3) |
| … the cloud route isn't ready | PCC `systemNotReady` | "Apple Intelligence" · "Not Available" (only while the app routes chat to the cloud) | No | `warning` · "Not available"; tooltip: "Apple Intelligence isn't ready for chat on this Mac yet." |
| … doesn't support the study's language | `supportsLocale` with the study language, on the route in use | "Apple Intelligence" · "Doesn't Support Polish" | No | `warning` · "Doesn't support Polish"; tooltip: "Apple Intelligence doesn't support Polish yet, the language of this study. Choose another model to ask about it." |
| … the question is in an unsupported language | checked at Send (E2) | unchanged (the question doesn't exist until Send) | n/a | At Send, the turn doesn't start: `warning` · "Doesn't support Polish"; tooltip: "Apple Intelligence doesn't support Polish yet. Choose another model to ask in Polish." Text kept (Q17) |
| … no tool calling | `capabilities` | "Apple Intelligence" · "Can't Use Bristlenose's Tools" | No | `warning` · "Can't use tools"; tooltip: "This version of Apple Intelligence can't use Bristlenose's tools, so it can't answer questions about this study." |
| … approaching the daily allowance (cloud route) | PCC `quotaUsage`: `belowLimit(isApproachingLimit: true)` | unchanged | Yes | Once a day, quiet: `info` · "Allowance low"; tooltip: "Today's free Apple Intelligence allowance is running low." (no number: the API gives none) |
| … allowance used (cloud route) | PCC `limitReached`, or `quotaLimitReached` mid-turn | "Apple Intelligence" · "Used Up Until 14:00" ("Used Up" when `resetDate` is absent) | No | `warning` · "Allowance used"; tooltip: "Today's free Apple Intelligence allowance is used up. It resets at 14:00. To continue, choose another model." Without `resetDate`, the second sentence is left out (Q16). Said here only, not in the T8 record |
| … offline (cloud route) | PCC `networkFailure` at Send | unchanged until a request fails (offline isn't known before) | Yes | `warning` · "Offline"; tooltip: "No internet connection. Apple Intelligence needs one for chat on this Mac." |
| A provider with a saved key (Claude, ChatGPT, Gemini, Azure OpenAI), working | Keychain, the provider's last verdict (`ProviderProblemModel`) | "Claude" | Yes | None |
| … no key saved | Keychain | No row. "LLM Provider…" is always the menu's last item | n/a | n/a |
| … key rejected | 401, shared with `ProviderProblemModel` (F10) | "Claude" · "Key Rejected" | No | `error` · "Key rejected"; tooltip: the shipped "Your Claude key was rejected." The route to fix it is "LLM Provider…" in the menu |
| … out of credit | shared with `ProviderProblemModel` | "Claude" · "No Credit" | No | `error` · "No credit"; tooltip: the shipped "Claude is out of credit." |
| … offline, or the network blocks it | a failed request | unchanged | Yes | `warning` · "Offline"; tooltip: "Couldn't reach Claude. Check your connection." / the shipped "This network can’t reach Claude." |
| Nothing set up | no Apple Intelligence, no saved key | label "No Model" with `error` (red `xmark.circle.fill`); the menu holds only "LLM Provider…" | n/a | One quiet line, exactly "Chat needs an AI provider." (owner, 3 Dec 2026) |
| Set up, but nothing usable now | every row dimmed | the selected row's name, or "No Model" if none was selected; dimmed rows with their reasons, then "LLM Provider…" | n/a | the selected row's status |

### d2. The selection, against what changes

**The rule, both ways: the pop-up's selection changes only when the researcher chooses a row.** Nothing else changes it: not a quota, a language, an availability change, an error, a reset, a new chat, a relaunch, or a trial ending. When the selected source can't answer, Send is dimmed and the status beside the pop-up says why, its tooltip what the researcher can choose (d1). The line may name another row. A paid row is always one the researcher set up with their own key, and it is named by its product ("Claude"), never as Apple's. So **free never becomes paid silently**, and (proposal) paid never becomes free silently either, since the answers would change in quality without a word.

| Selected | K1 Apple Intelligence turned off | K2 Apple ready again (turned on, finished downloading) | K3 Question in an unsupported language (at Send) | K4 A study opened whose language the source doesn't support | K5 The daily allowance runs low (PCC) | K6 The daily allowance is used (PCC) | K7 The reset time passes | K8 A key is added | K9 Key rejected | K10 Out of credit | K11 Key removed | K12 Offline | K13 Back online | K14 A turn exceeds the context |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| S1 Apple Intelligence (the app picks the route) | Row dims; selection stays; its status shows; a running turn → T9 | Row live; Send live again; no message | The turn doesn't start; status from d1 | Row dims for this study; status from d1; selection stays | Cloud route: "Allowance low", once a day. On-device: *ignored* | Cloud route: row dims with its reset time; a running turn → T8; selection stays. On-device: *ignored* | Row live again; the status goes; no message | New row appears; selection stays | *Ignored* | *Ignored* | *Ignored* | Cloud route: Send live; the next request fails `networkFailure` → T7 with the "Offline" status. On-device: *ignored*, it works offline and the tools are local | Next Send works; no message | History is trimmed first (oldest turns to their stubs, then dropped), which is not a change of source; still too big: T7 `contextSizeExceeded`. Whether the app may switch route by itself (on-device to cloud for room, cloud to on-device when the allowance is used) is Q20 |
| S3 Your key | *Ignored* | Apple rows become live; selection stays | Providers cover all 21 locales by assumption (standing orders Q14) | As K3 | *Ignored* | *Ignored* | *Ignored* | Another key's row appears; selection stays | Row dims; a running turn → T7 with the shipped sentence; recorded with `ProviderProblemModel` so the sidebar pill agrees (Q13) | As K9, with out of credit | The row goes; the label reads "No Model" until the researcher chooses; Send dimmed; line "Your Claude key was removed in Settings." | Line on the next failure | No message | T7 `contextSizeExceeded` after trimming, as S1 |
| S4 Nothing can be chosen ("No Model", d3) | Stays S4 | → S1 **only if nothing had been selected before** (the first choice; it is free); otherwise a row lights and the researcher chooses | n/a | n/a | n/a | n/a | n/a | The new row appears; the label stays "No Model" and Send stays dimmed until the researcher chooses it. A key added while nothing is selected never selects a paid row by itself (never free to paid silently) | n/a | n/a | n/a | n/a | n/a | n/a |

**The first choice** (proposal, Q18). A conversation with no selection yet starts on Apple Intelligence if it is selectable for this study, then the provider that Settings has made current. The pop-up's label always shows which, so a paid first choice is visible before the first Send. After that, the rule above holds. A key added later, while nothing is selected, is not a first choice (S4, K8).

### d3. The free trial

**The rule (owner, 3 Dec 2026; worded here):**

1. In a free trial (F11), chat never runs on Bristlenose's money. If included AI ever exists, it is never offered to chat in a trial.
2. A trial researcher with Apple Intelligence available chats on it (the app's route; on the cloud route, while the daily allowance lasts).
3. A trial researcher with their own key may also choose it: it is their money (Q21).
4. A trial researcher with neither sees the composer dimmed, one line, and the pop-up labelled "No Model", whose menu holds only "LLM Provider…" (d1), and nothing else:

| Case | What the panel shows |
|---|---|
| Trial, no key, Apple available | Normal panel; the menu shows "Apple Intelligence", a separator and "LLM Provider…" |
| Trial, no key, Apple not available | Composer dimmed; the pop-up stays live, labelled "No Model" with the red failure glyph, its menu holding only "LLM Provider…" (no separate Open Settings… button, no prominent button). Line: "Chat needs an AI provider." (owner, 3 Dec 2026: terse; no second sentence pointing at the menu) |
| Trial, no key, Apple Intelligence turned off | Composer dimmed; the pop-up as above, with the "Turned off" status from d1 (its tooltip names the fix; "Open System Settings" is a plain link, never a prominent button) |
| Trial, no key, Apple Intelligence's allowance used | Composer dimmed; the "Allowance used" status from d1 |
| Trial ends and the researcher subscribes | Nothing changes in the panel |
| Trial ends and they don't subscribe | Q21 |

---

## 6. Awkward cases the tables exposed (questions for the owner)

Each is a cell the standing orders and the panel research leave open. Numbered for reference; Q1 to Q3 shape the most cells.

**Only Q4, Q6 and Q14 block a spike**; Q14 is now settled (rule 1). Every other question can be answered after the spike, or by what it measures. Q7, Q19, Q22 and Q28 were settled on 3 Dec 2026 and are kept, marked, so their numbers stay stable. Q25 to Q30 were added the same day; none blocks a spike (without Q29 answered, the spike's researcher removes chips by hand).

**Where the conversation lives**

1. **Is the conversation kept, and where?** Answers hold quotes, including quotes hidden later. Kept in the project folder, in the app's own container, or only while the app runs? Does it survive quit (T10 needs to know)? It must never go into an export, and removing a session should remove what the conversation holds about it (as with notebook pins).
2. **One conversation per project, or per window?** Sibling windows on one project each have their own undo stack (F8). An act applied from window A's panel can't be undone from window B, though B shows its effect. Does the panel follow the project or the window?
3. **Does "a draft is not a document" hold for the composer**, so a typed question is lost on quit, or is it kept like Mail's drafts?

**Undo**

4. *(Blocks a spike.)* **⌘Z right after clicking a preview's button** goes to the composer if it still has focus, and undoes typing instead of the hide (F7). Should the click move focus out of the composer (the proposal), or should Edit ▸ Undo skip an empty composer?
5. **Filters are not on the undo stack** (F6, by design for view state). A researcher who presses ⌘Z to take back a filter the agent set will undo an earlier hide instead. *Direction, 3 Dec 2026:* Edit ▸ Undo stays for data, so a filter never goes on the stack; how the researcher gets their view back is Q29.
6. *(Blocks a spike.)* **What does "clear that" clear?** Spike prompt 6 says no chips. When the chips include ones the researcher set by hand (F1, F3), clearing them all loses their work with no undo. Clear everything, or only the agent's last change?
7. **The undo label for a set.** *Settled 3 Dec 2026:* the shipped label, "Undo Hide" / "Undo Star", no count (F3). A hide of 9 quotes and a hide of 1 read the same; the count lives on the preview button and the receipt.
8. **One live preview at a time?** The tables assume a newer preview supersedes an older one (P9), which also settles "conflicting proposals". The later propose-for-review list (tier 3) is many proposals by nature. Is one-at-a-time right for v1?
9. **Tag proposals and undo.** Accept and deny are not on the undo stack today, and no route returns a proposal to pending. Does tier 3 wait for that route, or ship with "deny" as the only reversal, contrary to "one undo"?
10. **"Read shared screens" changed mid-conversation** restarts the fronted project's serve at once (F9; other windows' serves restart lazily) and adds or removes the screen tool. The tables say the tool changes from the next turn and the restart ends the current one (T10). What, if anything, does the panel say when the screen tool appears or goes?

**Evidence and the orders**

11. **A cited quote hidden since the answer.** It is drawn dimmed and never re-read by the model. The panel never shows quote text (owner ruling, 3 Dec 2026), so what is left: does a click do nothing, or open its section's hidden-quotes row?
12. **A cited quote filtered out by the current chips.** Open it in its transcript and leave the chips alone (the proposal), clear the chips, or ask?
13. **One provider verdict for chat and runs?** A key rejected or out of credit during a chat would be recorded with `ProviderProblemModel`, so the sidebar pill and the pop-up agree. Is a chat failure allowed to raise the same pill as a failed analysis?
14. *(Blocked a spike; settled 3 Dec 2026.)* **The receipt, not the model, narrates writes.** Rule 1 means the write happens after the turn, so the model can't truthfully say "I hid them; one undo brings them back". The app writes the preview text and the receipt; the orders' "after you act, say what you did" lines are removed.
15. **Apple's guardrails on research material.** Participants talk about health, money, abuse and self-harm, and the owner's own field includes medical research. `guardrailViolation` may stop ordinary answers about those quotes. Is "Another model may answer it" acceptable wording, or does it push the researcher towards sending sensitive material to a paid provider?

**Apple's models**

16. **`resetDate` is optional** for the quota and for `rateLimited`. With no date, the tables drop the reset sentence. Is that acceptable, or should the line say something like "Apple hasn't said when it resets"?
17. **The question's language is only known at Send.** The pop-up can't grey out Apple for a language nobody has typed yet. Detect the language at Send (short questions like "p3?" detect badly; fall back to the interface language when unsure)? Or treat the interface language as the question language for the pop-up?
18. **Where does "the study's language" come from**: the transcription language setting, detection over the transcripts, or a project field? And is a paid **first choice** acceptable when Apple isn't available (d2, "The first choice"), or must the researcher pick a row before the first question?
19. **Row names.** *Settled 3 Dec 2026 (owner):* one "Apple Intelligence" row for Apple's models (never "· On This Mac", and no "Private Cloud Compute" anywhere a researcher can see it); one row per provider with a saved key, named by product ("Claude"); "LLM Provider…" last, under the menu shape in d1 (Q28).
20. **Which route behind "Apple Intelligence", and may the app switch by itself?** The app chooses between the on-device model and Private Cloud Compute (Q28); in practice the cloud model for chat. May it switch route on its own: on-device to cloud when a question needs more room (the cloud route sends the matching quotes off the Mac and spends the daily allowance), or cloud to on-device when the allowance is used? Re-decide after the spike measures the cloud model; until then, one route for chat and no switching.
21. **The trial and after.** May a trial researcher choose their own key for chat (the tables say yes: their money)? And when a trial ends without a subscription, is chat still available on Apple's free models, or does it go with the subscription?
22. **The macOS floor for the agent.** Apple's on-device model needs macOS 26 and PCC macOS 27; the one-session API for every model (`LanguageModel` as a public protocol) is macOS 27 only. *Settled:* the agent is macOS 27 or later only (standing orders); d1 has no rows for earlier systems.
23. **Does a tool round count against the PCC allowance?** If each tool call is a request, one question can spend several. The copy says "allowance", not "questions", for that reason. *Spike* measurement first; the answer may change how many tool rounds the lean core allows.
24. **Private Cloud Compute with Apple Intelligence turned off.** Its availability has no `appleIntelligenceNotEnabled` reason (F12), so what it reports is unknown until the spike measures it. If the cloud route stays usable with Apple Intelligence off, may the "Apple Intelligence" row use it then, given the researcher turned Apple's AI off on purpose?

**Added 3 Dec 2026**

25. **Local (Ollama) in the pop-up.** It is a shipped provider, absent from the pop-up for the spike. Later: a row like the other providers', a row shown dimmed when its model can't call tools, or never?
26. **Unhide that arms a paid AutoCode catch-up.** A restored quote can start AutoCode's catch-up on the researcher's key (machine b, Unhide), and undo doesn't un-spend it. Given "never start paid jobs": allow it with the card saying so (the tables' proposal), refuse unhide when a catch-up would follow, or hold the catch-up until the researcher starts it?
27. **Four tiers or five.** The brief has four tiers, with "start paid jobs" under Never; the orders have five modes, adding "ask", and let the agent start Analyse and move quotes on a yes. Which holds? (The "Ask, can't be undone" kind in machine b depends on it.)
28. **The name of the second Apple row.** *Settled 3 Dec 2026 (owner):* there is no second row. "Private Cloud Compute" is developer speak and never appears to a researcher; Apple's models are one row, "Apple Intelligence", and the app chooses on-device or cloud behind it (Q20). The name survives only as the API's, in technical columns.
29. **Getting back to the researcher's own view.** The agent now changes the report live (rule 0): lens, chips, scroll and marks, replacing chips the researcher set by hand. How do they get back: the window's Back, a "Restore My View" link in the turn's record (the panel keeps the chips and view from when the turn began, c1), or removing the chips themselves? Never Edit ▸ Undo, which is for data.
30. **The researcher moves while the agent is driving.** If they change view mid-turn, should the agent's later view changes be held and applied when the turn ends (the tables' proposal, c3), applied live anyway, or turned into offers?

## 7. Not covered here

- The run machine Analyse starts (`RunQueue`, `PipelineRunner`).
- The notebook's own states (it doesn't exist yet).
- Suggested prompts' selection (standing orders §4b), which is a pure function with no states.
- Mockups of each visible state. Under the UX gate, every row with Words above needs a bn-accurate mockup, review and the owner's approval before any of it is built.
