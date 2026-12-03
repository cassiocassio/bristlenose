---
status: brief
updated: 3 Dec 2026
---

# Brief: the in-app research agent spike

A prompt for a fresh session to build the spike of Bristlenose's in-app research agent on its own branch. Paste the section "The prompt" into a new session started in the branch's worktree.

**Spike run 3 Dec 2026 on `ask-spike`:** results, costs and the owner questions it raised are in `experiments/ask-spike/RESULTS.md`. Claude 15 of 15 in the app; Apple on-device 2 of 15; Apple's cloud model traps from a signed Debug build.

## The prompt

You are building a **spike** of Bristlenose's in-app research agent: a native chat panel in the Mac app that drives the report. Work on this branch only. It is an experiment, run while the App Store build waits for approval: never merge it to `main`, never push, and commit at each green checkpoint on the branch. The owner has waived the UX gate (28 Oct rule: no new UX without an approved mockup) for this branch only, 3 Dec 2026.

**Read these first, in this order.** They are the spec, and they already carry the owner's rulings of 3 Dec 2026:
1. `docs/design-agent-states.md`: the rules (§1), the state machines, and the open questions (§6). Rule 0: the answer lands in the report. Rule 1: nothing writes during a model turn.
2. `docs/design-agent-scenarios.md`: the 12 spike prompts (tagged `SPIKE 1`–`12`) and their end states as report state. That is your acceptance test.
3. `docs/mockups/agent-panel.html`: the panel, word-accurate. Open it in a browser and use its strings.
4. `docs/design-agent-app-changes.md`: the app changes the agent needs, with a **fallback** for each. Build on the fallbacks; don't build rows unless the brief below says so.
5. `docs/design-agent-standing-orders.md`: the system prompt (§3), tiers and verbs (§5), and what the app does around the model (strip markdown and em dashes, escape `[[`, scrub history).
6. `docs/design-agent-reference-format.md`: how the model writes references and how the panel draws them.
7. `experiments/agent-bakeoff/RESULTS.md` and `experiments/agent-screen-descriptions/RESULTS.md`: what was measured. Claude Sonnet passed 12–13 of 15; Apple on-device passed 2; Apple's cloud model is untested.
8. Repo rules: `CLAUDE.md`, `desktop/CLAUDE.md`, `docs/design-feature-flags.md`, `docs/design-control-labels.md`. Run the `is-this-bristlenosey` skill before each new surface.

**Owner rulings to hold on to:**
- The chat drives Bristlenose; it is not a second interface. Things in the chat are small links (speaker badge, timecode, a few words). A click switches the lens and selects and scrolls to the thing. No quote cards are rebuilt in the panel.
- Think of Copilot driving Excel. Where the app can show the answer, the app changes the report during the turn (lens, chips, scroll, a transient mark), and the chat says one line with the count and denominator. Where the app can't show it, the chat answers in words, with references. Mixed answers are fine.
- "About pricing" means by meaning, not the word: "it costs too much" counts. Until the set chip (app-changes A17) exists, use its fallback: a *said by* chip, with the judged quotes marked.
- The agent drives only what the researcher could do by hand. It never gets a private filter.
- The model never types quote text, and hidden or set-aside quotes are never read or sent ("if not in Quotes, not shared").
- Data writes only by the researcher's click on a preview card, after the turn. Use PATCH, never PUT. The undo label is the shipped "Undo Hide".
- The composer floats over the chat as a rounded card with a slight shadow. Send is a round up-arrow button, at the trailing edge and bottom-aligned; Stop is `stop.fill` in the same place. The model pop-up sits **outside** the composer, below it on the trailing side, as borderless text.
- The pop-up offers only what is set up: one "Apple Intelligence" row (the app picks on-device or cloud behind it; "Private Cloud Compute" never appears to a researcher), plus one row per saved key named by product. The last item is plain "LLM Provider…", which opens that Settings tab. With nothing set up it reads "No Model" with the red `xmark.circle.fill` and the line "Chat needs an AI provider.", and there is no big button.
- Statuses are short labels with a glyph and a tooltip ("Allowance used", orange triangle). Copy never names the control ("choose another model", never "…in the pop-up").
- macOS 27 or later only, behind `if #available`. The app's floor stays 15.0.

**Scope: the 12 spike prompts, end to end, on two routes.**
- **Apple Intelligence:** Foundation Models in Swift, with tools. Read every limit at run time: context size, languages, tool calling, quota.
- **Claude on the researcher's own key:** through the sidecar's existing provider code (`bristlenose/llm/`). Anthropic's Swift package allows an API key for development only.
- **One tool loop, in Swift,** is the recommended shape; confirm it with `is-this-bristlenosey` before building.
  - Read tools go to the sidecar over HTTP, built on `bristlenose/server/grounding.py`, the same core the MCP tools use. Never a parallel sibling.
  - View tools run natively through `BridgeHandler`: `activateLens`, `setQuotesSearch`, `applySearchSuggestion`, `setSearchTokenMode`, `removeSearchToken`, `clearQuotesSearch`, `scrollToAnchor`, `goToPlace`.
  - For the Claude route, the sidecar makes one model call per step with the key it already holds.
- **One write:** hide a found set, through a preview card (count, denominator, "Cancel" / "Hide 6 Quotes") and one undo.
- **References:** draw them as the mockup does, and make every click jump the report.
- **A harness** that runs the 12 prompts against the running app and checks the report's state (lens, chips, scroll target, marked ids, the network log) per `design-agent-scenarios.md`.

**Out of scope:** the set chip A17 (use its fallback), screens, unhide, the notebook, ChatGPT, Gemini and Azure, anything paid or tier 3. Also out are suggested prompts on an empty panel, beyond static text.

**First, two cheap measurements that change the plan** (the owner allows under £1 a proof without asking):
1. Does Apple's cloud model run from a team-signed Debug build, where the unsigned probe failed with ModelManagerError 1046? Re-run the bake-off's Apple arm from inside the app.
2. Claude on the lean instructions and lean tools, about $0.10, to separate the model from the trimming.

**Rules:**
- The test data is the public Talismanic study only (the one the bake-off used), and never modify the local test studies.
- Gate the panel behind a debug-only flag per `docs/design-feature-flags.md`.
- New user-facing strings need keys per `desktop/CLAUDE.md`. If adding them to all 21 locales is too heavy for a spike, ask the owner before shipping English only.
- Build and run with Xcode ⌘R (the build phases keep the sidecar fresh). Run `desktop/scripts/test-swift.sh` and the Python tests you touch.
- Keep the docs true. When a spike result changes a rule, edit the doc in the same commit. When an app-changes row gets built, mark it Built.
- Open owner questions that block: states doc §6 Q4 (⌘Z right after clicking a preview's button undoes typing in the composer, not the hide) and Q6 ("clear that": all chips, or only the agent's?). Ask before guessing. The rest are parked.

**Done looks like:**
- a harness report for the 12 prompts on both routes, with screenshots;
- a short results note under `experiments/`, with what was measured, what it cost, and what changed in the docs;
- the list of app-changes rows that turned out to matter;
- a one-line verdict for the owner: does the agent earn its place, on which route?
