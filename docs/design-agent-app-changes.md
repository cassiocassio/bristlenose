---
status: draft
updated: 3 Dec 2026
---

# App changes the in-app agent needs

Draft, 3 Dec 2026, planning only; nothing built. This is the register of changes to Bristlenose itself that the proposed in-app research agent would need, with a fallback for each, so the agent still works if only some of them get built. Companion to `design-agent-standing-orders.md`, `design-agent-scenarios.md`, `design-agent-states.md` and `design-agent-reference-format.md`.

## The rule

**The agent drives only what the researcher could do by hand** (owner, 3 Dec 2026). The answer lands in the report wherever the app can show it, and a filter the agent sets is a filter the researcher can see, read and remove in the shipped search field. So when the agent needs a filter the search field doesn't have, the fix is to build that filter into the search UI, designed and shipped for everyone, not to give the agent a private one. Most of what follows is already designed in `docs/mockups/search-ideas.html` (ideas 01–15), `docs/design-search.md` and `docs/research/search-best-practice.md`, and should be built to go with the agent.

**Every row has a fallback** (owner, 3 Dec 2026: "have a fallback position for those if you don't get everything"). The fallback is what the agent does with today's app. That is nearly always the "sane mixture" (also owner, 3 Dec 2026): the chat answers in words, with references that jump to the evidence, instead of the report showing the answer.

## How to keep it

- **Add a row** whenever a doc, scenario, mockup or spike finds something the agent needs that the app can't do. Name the scenarios that need it.
- **Status** is one of: **Built** (usable today; listed so nobody builds it twice), **Designed** (a design exists; link it), **Parked design** (a design exists but is parked), **Needs design**, **Measure** (a question for the spike).
- **When a row ships,** set it to Built with the date, and remove its fallback from the orders and the scenarios.
- Scenario ids are from `design-agent-scenarios.md`; states questions from `design-agent-states.md` §6; orders questions from `design-agent-standing-orders.md` §9.

## A. Search and filter (the search field)

| # | Change | Status | Needed by | Fallback without it |
|---|---|---|---|---|
| A1 | **Person and tag chips with meaning menus** (said by / mentions / not; tagged / contains / not tagged), set and removed over the bridge (`setQuotesSearch`, `applySearchSuggestion`, `setSearchTokenMode`, `removeSearchToken`, `clearQuotesSearch` in `BridgeHandler.swift`) | **Built** (0.33.0, 4 Oct 2026) | F1, F2, C1–C3 | — |
| A2 | **A code-group chip, first-class beside a single tag** ("any tag in Pain points", "the Norman mental-model codes"): a group is something a researcher asks about and filters by, as a tag is (owner, 3 Dec 2026: "codebook groups as well as individual codes/tags"). Same meaning menu as a tag chip (tagged / not); the chip says which tags it stands for. OR within a group is what the chip means | Designed in part: idea 15's saved view ("hidden costs or price surprise") implies OR; "OR in text" is step 10 of the search sequence, "later, on demand". `search_quotes(group=)` already reads a group (MCP); the spike's Apple plan step can be given the group list as it is given tags | V1, V2, B1 (search-gap 1), every "what were the pain points" question | The chat answers in words: one tag cartouche per tag, each with its count and filtering on that tag alone. Never a two-tag cartouche, which would mean quotes carrying both |
| A3 | **A section or theme chip** (and its recogniser) | Designed: idea 01 ("delivery is a tag, a section and a signal"); `design-search.md` D5 lists section as "later" | F1 when the word is a section, B1 (search-gap 3) | Open Quotes and scroll to the section heading (`scrollToAnchor("section-<id>")`, built). The chat says the section holds N quotes |
| A4 | **A session chip** ("quotes from session 3") | Designed: D5 "later"; idea 14 | Session-scoped questions, E1 follow-ups | A *said by* chip for that session's participant (one participant per session in ~98% of studies). Otherwise open the session's transcript (`navigateToSession`, built) |
| A5 | **A sentiment chip** ("frustrated quotes about pricing") | Designed: idea 02 ("a feeling in her own language"); D5 "later" | Signal-shaped questions, V1 | Open Signals and scroll to the sentiment column. The chat names the cell as a signal reference |
| A6 | **A timecode recogniser** | Designed: idea 02; D5 "later" | N2 | Open the transcript at the time (`goToPlace` with path, anchor and play, built) |
| A7 | **Chips that follow a lens switch** ("p2 · hidden costs" in every lens) | Designed: idea 14. Today tokens don't follow a lens switch (`design-search.md` §5) | N1 with a filter, cross-lens follow-ups | The agent re-sets the chips in Quotes after a switch, and says so in a step line when the other lens can't show them |
| A8 | **Everything grouped: "where did this come up?" across lenses**, with "Show all 23 in Quotes →" | Designed: idea 04 | B1, big result sets | A count line in the chat with one cartouche per lens that has hits |
| A9 | **Find in a transcript with ⌘G**, the playhead following | Designed: idea 06; search sequence step 7 | N2, E1, "what did the moderator say" | Open the transcript at the first hit (`goToPlace`). The chat lists the other hits as timecode references |
| A10 | **Why it matched** (the reason shown on each hit) | Designed: idea 07 | The agent's "marked" items explaining themselves | The step line names what was searched; the search highlight already shows *mentions* and *contains* matches |
| A11 | **Participants first** (moderator turns folded and not counted) | Designed: idea 08 | Every count and denominator the agent states | The agent counts from `search_quotes`, which returns quotes, and quotes are participants' words already |
| A12 | **No dead ends** (zero results: did-you-mean, widen, counts before clicking) | Designed: idea 09; search sequence step 3 | V3 | The chat says "nothing matches, out of N quotes" and suggests one wider search the researcher can click |
| A13 | **Save as a view** | Designed: idea 15 | "Keep this filter" from the chat | The filter stays until removed; the chat can repeat it on request |
| A14 | **The curation filter menu** (starred, hidden, edited, needs review) | Parked design: `design-quotes-filter-menu.md` | "Only the starred ones about X", review flows | Starred: the existing Star toggle. Hidden: the agent never shows hidden quotes anyway (X1) |
| A15 | **Search, then code** (tick hits, tag them at once) | Designed: idea 05 | R2 (Homepage A/B), tier 3 "propose for review" | None in v1. Tagging many quotes is later than v1 |
| A17 | **An agent-chosen set chip**: a token labelled with the researcher's words ("about pricing ▾ 9") that filters to exactly the quotes the model judged to match by **meaning**, so "what p3 said about pricing" finds "it costs too much" and "that's expensive" (owner, 3 Dec 2026: that is the whole point of the agent). Visible and removable like any chip; its menu could offer "Why these?" (idea 07). Meaning is the agent's job, not the search field's (search sequence, 4 Oct 2026), so this chip is how the agent's judgement becomes something the report can show | Needs design. The most important row in this table | F1, V1, B1, B2, L1 and every "about X" question | Set the chips the search field can show (e.g. *said by p3*, no text), put the transient mark (B4) on the quotes judged to match, and scroll to the first. Without B4 too: the chat lists them as quote references, each jumping to the quote |
| A16 | **Screen text as a filter in Screens and a facet in global search** | Idea, 100days §4 Could (3 Dec 2026) | S1, S2, R2 (spike only) | The agent's screen-text tool returns screen references that open the session at the timecode |
| A18 | **Discussion-guide territories and questions as things to ask about and filter by** ("what came up in the onboarding part of the guide?", "what did people say when we asked about saving?"): a chip for a territory or big question from the Discussion lens, and a reference that opens the lens at it. Evidence lands at territory level, not per written question (`design-discussion-lens.md`: routing at ~10-minute territory granularity, no 1:1 question→answer), so the territory is the primary unit and a big question narrows within it. **Matching the researcher's words** (owner, 3 Dec 2026), in this order: (1) the normalised layer first: each item's `terse` label, section titles, emergent sections and consolidated topic names (`bristlenose/discussion/structure.py` `Item`, `Section`, `Consolidated`, `Topic`), compact and the same across sessions; (2) the guide's own words: section headings and each item's `verbatim`, because researchers ask in their guide's terms; (3) the raw moderator turns attached to an item as evidence only, never as the match on their own (long, noisy, different per session); (4) nothing in the guide: fall back to the by-meaning search over quotes, as "about X" works today. Emergent sections (asked but not planned) are askable like planned ones. The answer names what it matched and on which layer ("Matched your words to the guide section Saving habits"), as it names a tag | Needs design (owner, 3 Dec 2026). Not in the search ideas; the Discussion lens's routing (`structure.py decide_route`) is the data | New: guide-shaped questions ("what did they say about X" where X is a guide topic), cross-session comparison by territory | Open the Discussion lens and scroll to the territory; the chat names it and gives its quote count. Without the lens (no guide supplied), the chat says the study has no discussion guide |

**A revisit to note, not to decide here:** on 4 Oct 2026 the search sequence withdrew the in-app "Ask the report" row because "MCP is the chat lens" (`research/search-best-practice.md`). Planning an in-app agent reopens that question for the Mac. Whether a question typed in the search field should hand off to the agent panel (idea 13) is an owner decision.

## B. Navigation, selection and marks (the report)

| # | Change | Status | Needed by | Fallback without it |
|---|---|---|---|---|
| B1 | **Open a lens; open a session; scroll to an anchor; go to a place** (path, anchor, play) | **Built** (`activateLens`, `navigateToSession`, `openSession`, `scrollToAnchor`, `goToPlace` in `BridgeHandler.swift`) | Every reference click | — |
| B2 | **Select a quote** (not just scroll to it), so a reference click leaves the quote visibly chosen | Needs checking: scrolling to a quote's DOM id works through `scrollToAnchor`; a selection state the native side can set may not exist | Every quote reference (owner ruling: a click "selects and jumps") | Scroll to it, and draw the transient mark (B4) on it |
| B3 | **Open one signal card, section or theme** as a verb | Needs design (search-gap 5) | N1, B1 next steps | `scrollToAnchor` with the card's or heading's anchor (`signalDomId`, `section-<id>`) |
| B4 | **A transient "the agent pointed here" mark** on what the agent touched | Needs design. Reuse a shipped sibling: the search highlight, or the new-material highlighter (commit `e4621c281`); states doc c5 lists the candidates | Every "answer lands in the report" turn | The search highlight that the chips already produce |
| B5 | **Getting back to my own view** after the agent changed it | Needs design; owner question (orders Q33, states Q29) | Every view change | The researcher removes the chips; the step lines say what was set |
| B6 | **A screen ↔ quote join by time** (quotes said while a screen was showing) | Needs design (search-gap 6) | S2, R2 (spike only) | The chat names the screen's time range and opens the transcript there |

## C. Data and server

| # | Change | Status | Needed by | Fallback without it |
|---|---|---|---|---|
| C1 | **A distinct-participant count and the study's total** in `search_quotes` | Needs building (search-gap 8) | B1, every denominator | The agent counts distinct speaker codes in the returned page, and says "at least" when the page is capped |
| C2 | **A transcript tool** ("what did the moderator say?") | Designed as search sequence step 4's MCP counterpart | E1, X2 follow-ups, moderator questions | Open the transcript; the chat can't quote it |
| C3 | **One signals computation** shared by the Signals view and the agent | Needs building: `load_signals` and the signals routes still differ on edited text and unreviewed AutoCode proposals (reference format Q12) | N1, signal references | The agent opens Signals and refers to cards by what the view shows, never by its own numbers |
| C4 | **Resolve a quote by `durable_id`**, and **a fifth pin arm** for notebook adds | Needs building (reference format R2) | Notebook adds; references that survive a re-import | References use the report id and may break after a re-run; a broken one draws as "no longer in this study" |
| C5 | **Report-id stability across a re-run** | **Measure** in the spike (reference format §3.5) | Conversation history after a re-run | Treat history references as stale after any import |
| C6 | **Know whether an unhide would arm a paid AutoCode catch-up** before it happens (`patch_hidden` → `note_quotes_counting`) | Needs building | U4, blind unhide (orders Q30) | Unhide is parked; if allowed, the preview says a catch-up *may* follow |
| C7 | **The timecode's style in the measured badge contract** (`search_badge_styles`) | Needs building (panel research §3.1) | Every timecode reference drawn natively | Draw the timecode in the system monospaced font in the accent colour |

## D. Words

| # | Change | Status | Needed by | Fallback without it |
|---|---|---|---|---|
| D1 | **Canonical nouns** for set-aside quote, role change, Settings ▸ MCP Agents, agent access, another project | Needs adding to `docs/glossary.md` and the orders' dictionary (search-gaps 7, 9) | E1, X2, H1 refusals | The agent uses the UI's own labels (Change Role, Swap Roles) and says "that's done in the app" otherwise |
| D2 | **One "Apple Intelligence" row** for Apple's models, the app choosing on-device or cloud behind it | Settled (owner, 3 Dec 2026): "Private Cloud Compute" never appears to a researcher | The pop-up | — |
| D3 | **Short statuses with a glyph and a tooltip** beside the pop-up ("Allowance used", "Downloading", "Key rejected"), the long sentence in the tooltip | Settled (owner, 3 Dec 2026) | The pop-up row | — |
