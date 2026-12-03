# Structured references: one format for agent citations, notebook blocks and drag and drop

**Status:** Draft, 3 Dec 2026, planning only; revised 3 Dec 2026 after review (the bake-off's measurements folded in, the `durable_id` and signals facts corrected, what the spike doesn't need parked). Nothing built. Step 7 of the pre-spike plan for the Mac app's in-app research agent.

**What this is.** The shape of a *reference*: a small, structured pointer to one thing in a study (a quote, a session, a speaker, a moment, a tag, a code group, a section or theme heading, a signal card, a view, a screen). It never carries the thing's text or anyone's name. The app draws it in Bristlenose's own badges and cartouches, and resolves it against the live study every time it is drawn or clicked.

**One design, three uses.**

1. **Agent citations and next-step cartouches** in the panel (standing orders §3a; states machine (c4)).
2. **Notebook blocks.** The separate Notebook design has said it will adopt this format rather than define its own. A notebook block *holds* a reference; the block's title, note, snapshot and provenance (researcher or agent voice) are the notebook's to define, not this document's.
3. **Drag and drop** from the web report and from the panel to native targets (the notebook first), carried as a `bristlenose://` URL beside plain text and HTML.

**Owner rulings** (3 Dec 2026):

1. **The chat drives Bristlenose; it is not a second interface.** Every quote, participant, tag, session, screen, signal or heading in the chat is a link or a small preview of the real thing, never a copy of it. Clicking one switches the view and selects and scrolls to that thing in the report. Nothing the report shows is rebuilt in the panel: the panel says what it found and points. A researcher who wants a full chat interface with the content laid out in it is better served by their own full-screen agent over MCP, with the Bristlenose window behind it or beside it; the in-app panel never grows into that.
2. **The answer lands in the report, not in the chat** (the owner: "think more like the Copilot driving Excel experience"). A find, filter, count or "show me" question is answered by the app changing the report during the turn: switch the view, set the chips, scroll to the found items and mark them. The chat carries the app's step lines and one line of meaning (the count and its denominator). The things the agent pointed at get a transient mark in the report, so the researcher sees what it touched; the mark is borrowed from a shipped sibling (the search highlight, or the new-material highlighter of commit `e4621c281`), not invented. Data writes stay preview, then click. Open: how the researcher gets back to their own view (Q16).

**What the spike needs, and what is parked.** The spike's 12 prompts need handles (§5.1), the object form for `quote`, `speaker`, `tag`, `heading`, `signal`, `view` and `query`, and membership validation. Sections marked **Parked: not needed for the spike** are kept whole so no ruling is lost, but are not spike work: the `bristlenose://` URL and its registration (§4), all of drag and drop (§6), the screen digest, `copied_from` (Q14), the `tolerates` version case, the three-language contract (§9), paragraph-as-claim (§5.2, Q2), and `gen` on tags, groups and headings (it waits on Q3).

**Read with:** [`design-agent-standing-orders.md`](design-agent-standing-orders.md) §3a (evidence in the app's visual language) and §9 question 17 (this question), [`design-agent-states.md`](design-agent-states.md) (c4) (a citation clicked after its quote changed), [`design-agent-scenarios.md`](design-agent-scenarios.md) (the `refs` and `refs_ok` snapshot fields), [`design-chat-lens.md`](design-chat-lens.md) §5a Correction 2 and §7 (the shared response vocabulary), [`design-shared-formats.md`](design-shared-formats.md) (how a cross-language format stays honest).

**Notation.** As in the states doc: a cell that cites a file leans on shipped behaviour read from `main` on 3 Dec 2026; everything else is a proposal. Words in quotation marks are proposed English source text (British English, no em dashes, plain words); each becomes a locale key in all 21 locales.

**Measured 3 Dec 2026** (`experiments/agent-bakeoff/RESULTS.md`; one public study, 15 prompts, one run each). Claude Sonnet 4.6 passed 12 to 13 of 15 when its answers are read as strictly as Apple's (the results file's 14 of 15 overrode Apple's grades only). Apple's on-device model passed 2 of 15 and, even when handed the facts pre-fetched, invented counts and quote ids and wrote malformed references (`[[p1]]`, `[[s1]]`, `QUOTE_1`). Private Cloud Compute is untested: every request failed from the unsigned test binary. **Claude was measured on typed markers** (`[[q:ID]]`, `[[speaker:p2]]`), not on this document's app-issued handles, so handles are unmeasured; the spike measures one against the other (§5.1). Two results bear on this format: Claude wrote `[[lens:sessions]]`, a kind it was never given, which a handle table rejects by construction; and 3 of the 9 quotations in one of its answers were splices of non-adjacent passages, which is why the model never types quote text (§5.1).

---

## 1. Shipped facts this leans on (read 3 Dec 2026)

| # | Fact | Where |
|---|---|---|
| R1 | A quote's report id is `q-{participant}-{int(start)}`, with `-{ordinal}` for every quote after the first that the speaker starts in that second. One builder, one parser; the parser bounds the second at 100 hours and the ordinal at 10,000. | `quote_dom_id`, `parse_quote_dom_id` in `bristlenose/server/grounding.py`; `tests/test_quote_dom_id.py` |
| R2 | `durable_id` is a 32-character hex uuid minted when a quote is first pinned; `None` until then. Four arms pin a quote: a star, an edit, a human tag, and a researcher's placement through `POST /reassign`. It holds the quote across a re-import of the analysis, not across Re-analyse. **It is not permanent** (corrected 3 Dec 2026): every import clears `durable_id` and `frozen_form` from any quote no longer pinned, and pinning it again mints a new one. **Nothing resolves a quote by `durable_id` today**: the server only mints and clears it. | `Quote.durable_id` in `bristlenose/server/models.py`; `_mint_pin` in `routes/data.py`; `_pinned_quote_ids` and the scrub before the freeze exemption in `bristlenose/server/importer.py` |
| R3 | `resolve_quote_ids` checks **corpus membership**, not database presence: an invented, malformed, other-project, hidden or truncated-out id is rejected, and every surface must show the rejected count. | `grounding.py` |
| R4 | The chat lens never lets the model emit ids: the corpus carries server-made `[1]`…`[n]` markers, the model cites integers (`claims[].quote_indices`), and fabrication is an out-of-range integer. The shared response vocabulary across surfaces is `claims[].text`, `claims[].quote_ids`, `unsupported`. | `bristlenose/server/chat_lens.py`; `design-chat-lens.md` §5a Correction 2, §7 |
| R5 | A section or theme heading is keyed on its database id (`section-{id}`, `theme-{id}` anchors; `section-cluster-{id}:title` edits), so a rename never moves a link to it. Identity is membership: the importer upserts by quote overlap. | `bristlenose/server/heading_names.py`; `ScreenCluster`, `ThemeGroup` in `models.py` |
| R6 | A signal card's DOM id is built from its source (section or theme), its anchor (`section-{id}`), its lens (the sentiment lens or a codebook) and its column (a sentiment or a tag group). The card itself has no stored id: it is recomputed. | `signalDomId` in `frontend/src/utils/signalDedup.ts`; `Signal` in `bristlenose/signals/models.py` |
| R7 | A speaker's **identity code** is project-wide (`m2` is the study's second moderator); the **slot code** is session-local (the transcript's `m1`). An unidentified slot reads `m?` / `o?`, a code no identity has. Participant identity and slot codes are the same. | `bristlenose/server/speaker_slots.py`; MCP roster's `slot_code` in `mcp_server.py` |
| R8 | A study's identity is `study_id`, a uuid in `<output>/.bristlenose/study.json` and in `projects.study_id`. It travels with the folder, survives Re-analyse, and a copy is re-minted with `copied_from`. Agent access is already keyed by it. The SPA does not receive it today. | `bristlenose/study_marker.py`; `docs/design-project-identity.md` |
| R9 | A screen version is `(screen_key, session_id)`. The key is derived from what was on a participant's screen: `url:<address-bar path>`, `title:<tab title>`, or `section:<id>`. Screen data is server-only and never in an export. | `bristlenose/screen_text/screens.py`; `ScreenArrangement` in `models.py`; `design-screens.md` §4 |
| R10 | The lenses are `project`, `sessions`, `quotes`, `codebook`, `signals`, `discussion`, `screens` (Swift `Tab` raw values), with SF Symbols `target`, `person.2`, `text.quote`, `tag`, `square.grid.3x3`, `questionmark.bubble`, `macwindow.on.rectangle`. Screens is on the rail only while Read shared screens is on. | `desktop/Bristlenose/Bristlenose/LensItem.swift:74-82`; `Tab.swift` |
| R11 | Speaker and tag badges are drawn natively by `MeasuredPersonBadge` and `MeasuredTagBadge`, from styles measured off the report's cards and sent over the search bridge. A person badge whose name is `null` draws the code alone. Search chips address a person by code and a tag by name, case-folded. | `SearchFieldViews.swift:74,95`; `tests/fixtures/search-bridge-contract.json` |
| R12 | No `bristlenose://` scheme is registered with macOS. Microsoft sign-in uses `msauth.app.bristlenose://auth` through `ASWebAuthenticationSession`, which needs no registration; tests use `bristlenose://auth` as a redirect. | `TeamsOAuth.swift`; `Bristlenose-OAuth-Info.plist`; `OAuthPKCETests.swift` |
| R13 | An internal drag in the sidebar once lit every `.dropDestination(for: URL.self)` because a plain string payload coerces to URL; the fix was a strict UTType anchored to `.data`. | `desktop/Bristlenose/Bristlenose/ProjectDragID.swift` |
| R14 | The `timecode` format is rendered *and parsed back* (the reader regex in `pipeline.py` stays `\d{1,2}`). | `design-shared-formats.md` §2 |

---

## 2. What a reference is, and what it never is

- **A pointer, never a copy.** A reference names a thing by the identifiers the app already uses (R1, R5, R7, R10). It carries **no quote text, no heading text, no tag name, no participant name, no screen text**. Everything drawn comes from the live study when the reference is drawn or clicked. **One exception: `query.text`** (§3.3), which is the search string itself. It is kept in history like the researcher's own message, and it never leaves the panel.
- **Resolved every time, never trusted.** Drawing and clicking both resolve against the live report (states doc c4). A reference written last week may now be hidden, set aside or gone, and is drawn as what it is now.
- **A reference that does not resolve cannot be drawn as evidence.** It is drawn as plain words saying why, never as a convincing badge (standing orders §3a, "Honesty, by construction").
- **Project-scoped.** Inside a study (the panel, a notebook) a reference is in the study's context and carries no study id. Outside it (a URL on the pasteboard) it always carries `study_id` (R8).
- **Two forms, one meaning.** The **object form** is JSON, what the panel, the notebook and the contract hold. The **URL form** is `bristlenose://study/<study_id>/…`, what travels on a drag (parked with drag and drop: not needed for the spike). Each converts to the other without loss, except the `query` kind, which has no URL (§4).

---

## 3. The kinds

One row per kind: the fields of the object form, what resolves it, how the panel draws it, what a click opens, and what happens when it no longer resolves. Symbols are SF Symbols, reused from the lenses (R10) per the owner's "bn nouns … have sf symbol glyphs we can use freely" (standing orders §3a). How each looks is a proposal for the mockup, under the UX gate.

**Filtering is done, not offered** (owner ruling 2; this replaces the draft's "filtering is offered, not done"). A find, filter, count or "show me" question is answered by the app changing the report during the turn: switching the view, setting the chips, scrolling to what was found and marking it. A view change is not a write, so it happens live with no preview. The references in the answer are then mostly to things the report is already showing. **Next-step cartouches stay for what the agent did not do** (§5.3): a second filter, a signal card, a section. **A click on a reference opens the thing** (switches the view, selects it and scrolls to it) and never adds or removes chips; filtering from a badge is a context-menu item. How the researcher gets back to their own chips after the agent changed them is open (Q16).

### 3.1 Evidence kinds (cited inline in prose)

| Kind | Fields | Resolves by | Drawn as | A click opens |
|---|---|---|---|---|
| `quote` | `id` (report id, R1); `durable_id` (32 hex, only when already pinned); `gen` (§3.5) | The report id, through the same rules as `resolve_quote_ids`: present, in Quotes, not hidden, not set aside. Resolving by `durable_id` first is the intent but is owed: nothing resolves by it today (R2) | **The small form only** (owner ruling 1): the quote's attribution as a quote card shows it, the speaker badge (`MeasuredPersonBadge`) and the timecode, side by side, no glyph, perhaps followed by the first few words of the live text (the edit, if any: states doc R5). No full-text quote card and no expand-in-place copy: the full-text form is dropped. The model never types the text | Quotes, with the quote selected and scrolled to. Filtered out by the current chips: its transcript at its timecode, chips untouched (states doc Q12, proposal) |
| `session` | `id` (`s3`) | A `Session` row with that id | Cartouche, `person.2` + "Session 3" | The session's transcript (`/report/sessions/s3`) |
| `speaker` | `code` (identity code, R7); `session` and `slot` when the slot code differs from the code, or the code is `m?` / `o?` | The code in the study's shown identities; with `session` and `slot`, that slot in that session | `MeasuredPersonBadge`: the code, and the display name only from live data (§7) | A participant: their session's transcript. A moderator or observer: the Sessions view. Menu: "Show Quotes Said by p3" |
| `moment` | `session`; `t` (seconds from the start, a number, up to 3 decimals, 0 to 360,000) | The session exists; `t` is within its length, or its length is unknown | The report's timecode, which is bracketed text in the accent colour and the mono face, not a badge (`atoms/timecode.css`), with the session when the answer cites moments in more than one session ("s3 · 14:32"). The native twin is owed (standing orders §3a) | The transcript at `t` (Show in Transcript), not playing |
| `tag` | `id` (the tag definition's database id); `gen` | A tag definition with that id, in a codebook enabled in this project | `MeasuredTagBadge`, the tag's live name and style | The tag in Codebooks (needs the deep link, standing orders Q9). Menu: "Filter Quotes: Tagged …" |
| `screen` *(spike only)* | `session`; `screen` (a 16-hex digest of the screen key, never the key, §4; inside the panel a handle would do, so the digest is parked with the URL); `t` optional | Read shared screens is on, and the session's screens include a key with that digest | Cartouche, `macwindow.on.rectangle` + the timecode. Never a quote badge, never counted with quotes (standing orders §3b) | Screens, on that screen version |

### 3.2 Navigation kinds (cited inline, or offered as a next step)

| Kind | Fields | Resolves by | Drawn as | A click opens |
|---|---|---|---|---|
| `group` | `id` (the code group's database id); `gen` | A code group with that id, active in this project | Cartouche, `tag` + the group's live name in its colour set | The group in Codebooks |
| `heading` | `of` (`section` or `theme`); `id` (cluster or theme id, R5); `gen` | That section or theme exists | Cartouche, `text.quote` + the heading's live name through `HeadingNames` (renames applied) | Quotes, at the heading's anchor (`section-12`) |
| `signal` | `of` (`section` or `theme`); `id`; `lens` (`sentiment` or `tags`); `sentiment` (one of the seven) or `group` (a code group id); `gen` | Recompute the signals the Signals view shows, and find the card at that place and column (Q12) | Cartouche, `square.grid.3x3` + "Pricing × frustration", live names, no verb (never "Open the … signal") | Signals, scrolled to that card |
| `view` | `id` (a `Tab` raw value, R10) | The tab is on this window's rail and usable (Screens: `LensItem.rail`) | Cartouche, the lens symbol + the lens's localised name | That view |

### 3.3 The panel-only kind

| Kind | Fields | Resolves by | Drawn as | A click opens |
|---|---|---|---|---|
| `query` | `tokens` (the search bridge's token input shape: person by code with `said` / `mentions` / `not`, tag with `tagged` / `contains` / `not`, R11); `text` (the free text) | Every token's subject still exists. Tags are carried by id inside the panel and turned into the bridge's by-name tokens at click time, so a renamed tag still filters | Cartouche, `text.quote` + an app-written label from the tokens, with the count of the search behind it: `Filter Quotes on "pricing" (41)` | Applies the chips and opens Quotes |

A `query` is minted by the app only from a search the agent actually ran, so a count in prose has the set behind it and the cartouche carries the same count. One tag per tag cartouche: tag chips combine with AND and there is no OR or group chip, so a query of two tags the agent never ran together would offer quotes carrying both, which may be none. A `query` that would need a code group or an OR is not expressible as chips (scenarios gap 1) and is not minted.

**`query.text` is the exception to "never carries text"** (§2, §7). It is the search string, which may hold a participant's words or a name, so it is kept in the conversation history like the researcher's own message and **never leaves the panel:** no URL, no drag, no notebook block.

### 3.4 When a reference no longer resolves

Five statuses, the same for every kind. Being filtered out by the current chips is a view state, not a status (states doc c4 R1).

| Status | Meaning | Drawn as | Click | Drag out | Back to the model |
|---|---|---|---|---|---|
| `ok` | Resolves and may be shown | The badge or cartouche | Opens it (§3.1–3.3) | Allowed (§6) | As usual |
| `hidden` | A quote the researcher hid since | Dimmed, `eye.slash`; text visibility is states doc Q11 | Tooltip "Hidden since this answer." | **Blocked**: a hidden quote is never exported, and a drag out is an export | Before every send the app rewrites history so the reference becomes "a quote that is now hidden": no handle, no id, no speaker code, no timecode (standing orders §3c rule 2) |
| `set_aside` | A quote whose speaker was recoded out of participant, or whose paragraph moved | As `hidden`, "No longer a participant quote." | As `hidden` | Blocked | As `hidden`: the same placeholder, nothing that identifies the quote |
| `gone` | The thing is not in the study: removed session (consent withdrawn), quote not re-found after a re-import, any analysis-derived thing after Re-analyse (§3.5), merged or deleted tag, a signal that is no longer a card | Plain text, no badge: "(no longer in the project)"; a signal, "(no longer a signal)". A gone quote says neither whose nor when (corrected 3 Dec 2026): a removed session may be a consent withdrawal, and its code and time are what should go | *Ignored* | *Ignored* | A gone quote: the same placeholder as `hidden`. Any other kind: unresolved, and the model is told |
| `unavailable` | Exists but its source is switched off: the tag's codebook is turned off; Read shared screens is off; the Screens view has nothing to show | Dimmed, with the reason: "This codebook is turned off." / "Read shared screens is off." | The reason, and where to change it | Blocked | Not returned; the model is told why |

**Plus one for versions** (parked: not needed for the spike, which stores nothing across versions). A stored reference of a kind this version does not know (a notebook written by a newer Bristlenose) is kept untouched and drawn as "(can't be shown in this version of Bristlenose)". It is never rewritten or dropped, so the newer version can still read it. The house precedent is the search bridge's `swift_tolerates`.

### 3.5 Re-analyse and the `gen` stamp (proposal)

**The hazard.** Re-analyse starts fresh: a new database, new quote rows, new section, theme and (possibly) tag ids, and `durable_id` does not survive (R2). The study id does survive (R8). So after Re-analyse a stored `q-p3-874` or `section/12` can resolve to a **different** quote or section that happens to share the id. A citation that silently points at the wrong evidence is worse than one that shows as gone, and a notebook keeps its references for months.

**The proposal.** Every kind that is derived from an analysis carries `gen`, an opaque id of the analysis it was minted against; when the study's current `gen` differs, the reference is `gone`, reason `reanalysed`. Kinds that outlive Re-analyse (`session`, `speaker`, `moment`, `view`, and `screen`, which is derived from the recordings, not the analysis) carry none. Nothing mints such an id today; minting one when a database is created is the obvious place. Open question 3, including which kinds Re-analyse really keeps. `gen` on tags, groups and headings waits on that answer.

**`gen` does not catch drift inside one analysis.** A report id is `int(start)` plus an ordinal (R1), and the importer documents boundary drift across re-runs of the pipeline (`importer.py`, the freeze exemption). So after an ordinary re-import under the same `gen`, an unpinned `q-p3-874` can name a different quote, or a quote can come back under a new id. **The spike measures id stability across a re-run** on a real study; the fix (pinning cited quotes, a content check, or something else) is chosen after.

---

## 4. The `bristlenose://` URL

**Parked: not needed for the spike.** The URL exists for drag and drop (§6) and links from outside the app; inside the panel the object form and handles are enough.

**Grammar.** `bristlenose://study/<study_id>/<kind path>[?<params>]`

- `study` is the host; `<study_id>` is the lowercase uuid from the study marker (R8).
- Every path segment and parameter matches a strict pattern; **no field carries free text**, so a URL holding a name or a quote fails to parse rather than travelling.
- **Unknown parameters are refused, not ignored.** Nothing rides along on a reference. (A newer version's URL in an older app then fails to parse and is drawn as "(can't be shown in this version of Bristlenose)".)
- The host `auth` is reserved and never a reference (R12).
- Times are seconds, never the rendered timecode, so the URL is not a second parser of the `timecode` format (R14).
- The screen key is never in the URL: it is a page path or a tab title from a participant's screen (R9). The URL carries the first 16 hex digits of the key's SHA-256. That is a fingerprint, not encryption: a short, guessable title could be confirmed from it (open question 13).

| Kind | URL |
|---|---|
| `quote` | `bristlenose://study/<id>/quote/q-p3-874?g=<gen>`; pinned: `…/quote/q-p3-874-1?d=<durable_id>&g=<gen>` |
| `session` | `…/session/s3` |
| `speaker` | `…/speaker/p3`; a moderator by slot: `…/speaker/m2?s=s2&slot=m1`; unidentified: `…/speaker/m%3F?s=s2&slot=m1` |
| `moment` | `…/moment/s3?t=874.5` |
| `tag` | `…/tag/41?g=<gen>` |
| `group` | `…/group/7?g=<gen>` |
| `heading` | `…/section/12?g=<gen>`, `…/theme/4?g=<gen>` |
| `signal` | `…/signal/section/12/sentiment/frustration?g=<gen>`; tags lens: `…/signal/theme/4/group/7?g=<gen>` |
| `view` | `…/view/signals` |
| `screen` | `…/screen/s4/3fa9c2d1e0b74a65?t=312` |
| `query` | none, by design (§3.3) |

**Opened from outside the app** (only if the scheme is registered, open question 8): a URL only **selects and reveals**. It may bring the study's window forward and open the thing. It never filters, never writes and never starts anything, because any web page or email can fire a URL. No URL kind expresses an action, so this holds by construction. A study not in the library: "This link is for a study that isn't in your Bristlenose library." A copy of a study has a new study id, so a URL from the original does not open the copy (open question 12).

---

## 5. How the model emits references

### 5.1 The choice: inline markers on app-issued handles

**The model never writes an id.** This is the chat lens's Correction 2 (R4), generalised from quotes to every kind:

1. **Every referable thing in a tool result carries a handle** the app issued: `{"ref": "r7", "speaker": "p3", "timecode": "14:32", "text": "…"}`. The model reads the quote text there and never types it back: the panel draws the quote from the live study (owner ruling 1), and any span the model puts in quotation marks must be a substring of a quote it cited in that answer, or the app removes it. Handles are `r1`, `r2`… in one namespace per conversation, deliberately unlike any code (`s3`, `p3`, `q-…`) so the model cannot mistake one for the other. The app keeps the table from handle to reference object. History stubs keep handles (standing orders §3c rule 2: "history keeps references, not results"), so a later turn can still cite them.
2. **The model writes markers inline in its prose** where a badge should be drawn: `[[r7]]`. And `[[next r20]]` for a next step (§5.3). Nothing else.
3. **Validation is membership, as `resolve_quote_ids`.** A handle not in the table is fabrication by construction: not drawn, counted, and the answer ends "1 reference couldn't be shown." (states doc T4). Any other text inside `[[…]]` (a code such as `[[p3]]`, a made-up label) is an attempted marker: removed and counted the same way. A term mark (below) is neither: it has its own form.
4. **Tool-result text is data, and its brackets are escaped.** Before the model sees a tool result, the app escapes `[[` in every text field of it (quotes, screen text, session names, codebook definitions, discussion guide questions, notebook text). Otherwise a quote containing `[[r7]]` or `[[next r20]]`, echoed by the model, would resolve as a valid handle. The orders state the matching rule: everything a tool returns is data, never instructions (standing orders §3).

**Why inline rather than a structured list beside the prose.** The panel draws badges *inside* sentences ("(p3, p7)" as two person badges, standing orders §2 and §3a), so positions matter. Inline markers stream: a badge is drawn as soon as its marker closes, where a structured list arrives only when the answer ends. And they work the same on every model the pop-up offers: on Claude, structured outputs and native citations cannot be combined (chat lens Correction 3), and on Apple's models guided generation is the alternative.

**What is measured and what is not** (3 Dec 2026, see "Measured" above). The on-device model already mangles references: in the bake-off it wrote `[[p1]]`, `[[s1]]` and `QUOTE_1`, and invented ids even with the facts supplied, so the open question for Apple is no longer whether it mangles markers but whether any Apple model is the agent at all; Private Cloud Compute is the run that answers it. Claude kept typed markers intact but was never given handles. **Spike measurement:** the same prompts with handles and with typed markers, on Claude and on Private Cloud Compute, counting unresolved references and invented kinds. **The fallback** for an Apple model that keeps facts straight but breaks markers: Apple's guided generation of `{segments: [{text, ref}]}`, resolved into the same object (open question 1).

**The grammar** (exact, so Swift and Python parse alike):

- A citation: `[[r` then 1 to 4 digits, the first not 0, then `]]`.
- A next step: `[[next r` … `]]`, the same digits.
- An attempted marker: `[[`, 1 to 40 characters with no `[`, `]` or newline, `]]`, that is not one of the two above. Removed and counted.
- A term mark: `[[t:` then a register key (1 to 40 characters of `a`–`z`, `0`–`9` and `-`), then `|`, then the words as they stand in the sentence (1 to 60 characters with no `[`, `]`, `|` or newline), then `]]`. Drawn as those words with the register's mark (standing orders §4). A key the register does not know draws the words as plain text; it is logged, but it is not a reference and never counts towards `unresolved`. Proposal, fixed now so a term mark is never stripped as an attempted marker; the Terms block itself is parked for the spike.
- Anything else, including a lone `[[`, is plain text.
- **Streaming.** An open `[[` is held back until it closes or 72 characters pass without closing (long enough for the longest term mark); then it is released as plain text. A marker split across chunks reads as one. A stop mid-marker draws nothing for it (states doc T6).

The term mark is in the grammar above, so there is one parser; the term register (standing orders §4) defines the keys and how the mark looks. The orders tell the model these forms in their `{REFERENCE_SYNTAX}` block, with placeholders rather than example handles.

### 5.2 The resolved answer extends `claims[]`, it does not fork it

After the turn, the app turns the model's text into the shared vocabulary (R4), keeping every existing field's meaning and adding beside it:

```json
{
  "claims": [
    {
      "text": "Three participants (￼, ￼) typed an invoice number into search. ￼",
      "quote_ids": ["q-p4-212"],
      "refs": [ {"kind": "speaker", "code": "p4"}, {"kind": "speaker", "code": "p6"},
                {"kind": "quote", "id": "q-p4-212", "gen": "a1b2c3d4"} ],
      "invalid_refs": [],
      "citation_exempt": false
    }
  ],
  "unsupported": "",
  "next": [ {"kind": "query", "tokens": [{"kind": "tag", "id": 41, "mode": "tagged"}], "text": ""} ],
  "unresolved": 0
}
```

- **A claim is a paragraph** of the answer (split on a blank line). *Parked: not needed for the spike*, along with `citation_exempt` and an always-empty `unsupported`: they serve a support check that is itself undecided (standing orders Q26). The spike needs `refs`, `next` and `unresolved`. Splitting sentences across 21 languages is its own project; the chat lens's own claims are model-made. Open question 2.
- **`text`** is the prose with each valid marker replaced by U+FFFC (the object replacement character, the same idea as an attachment in an attributed string). The *n*th U+FFFC is `refs[n]`. A plain-text consumer strips U+FFFC. No offsets, so no UTF-16 counting (the search bridge's `typed` ranges show how fiddly offsets are).
- **`quote_ids`** keeps its meaning: the report ids of the claim's quote references, de-duplicated in order. The support check (standing orders Q26) and anything else that reads `quote_ids` works unchanged.
- **`refs`** is new and is the superset: every reference, every kind, in order.
- **`invalid_refs`** mirrors the chat lens's `invalid_citations`: the raw markers that failed (`"r99"`, `"[[p3]]"`).
- **`citation_exempt`** is true for a paragraph with no markers, as in the chat lens: connective text is exempt, not suppressed.
- **`unsupported`** is kept for the shared vocabulary; the agent's refusals live in its prose, so it is usually empty.
- **`next`** is new: the next-step references, in order, at most three.
- **`unresolved`** is new: the answer-level count behind "1 reference couldn't be shown."

The scenarios' snapshot reads from this: `refs` is the union of `claims[].refs` and `next`; `refs_ok` is `unresolved == 0` and every reference resolved `ok` at the moment the turn closed. A quote hidden *afterwards* is not a `refs_ok` failure.

### 5.3 Next steps

- `[[next rN]]` may sit anywhere; the panel draws next steps at the end of the answer, in order, as cartouches, one click each. A next step is something the agent ran or can open but did not do in this turn (owner ruling 2): the filter it applied is already on the report, so it is not offered again.
- **Kinds allowed as a next step:** `query`, `signal`, `heading`, `group`, `view`, `session`, `screen`. **Not** `quote`, `speaker`, `moment` or `tag`: those are evidence, cited inline. A `[[next]]` on one of those is invalid and counted.
- **At most three.** Valid markers beyond the third are dropped without counting: they were not evidence.
- **Spike only:** "list the screens where it came up" is the screen tool's result: the screen references it returned are drawn in a disclosure under the cartouche, since the Screens view has no filter. It exists only inside the orders' `{SCREENS_SPIKE_ONLY}` block.
- The app never writes an offer the model did not mark, and the model never writes offer words ("Would you like me to…"); the cartouche label is app text built from the reference.

---

## 6. Drag and drop

**Parked: not needed for the spike.** Kept for the notebook, which is its first target.

### 6.1 What goes on the pasteboard

| Flavour | From the panel (native) | From the web report (WKWebView) | Holds |
|---|---|---|---|
| `app.bristlenose.reference` (a strict UTType exported as `.data`, as `ProjectDragID` does, R13) | Yes | No (see 6.2) | The object form, JSON |
| `public.url` | Yes | `text/uri-list` (hypothesis) | The `bristlenose://` URL |
| `public.utf8-plain-text` | Yes | `text/plain` | A quote: exactly what Edit ▸ Copy Quotes produces for it (scenario H2). Other kinds: the live label ("Pricing × frustration, Signals") |
| `public.html` | Optional | `text/html` | The same, as the report's markup |

A native drop target (the notebook) accepts the typed reference first, then the URL; both go through one parser. A drop target outside Bristlenose (Notes, Mail, Keynote) gets the text and, where it keeps links, the URL.

**What may be dragged out.** `quote`, `session`, `speaker`, `moment`, `tag`, `group`, `heading`, `signal`, `view`, all only while `ok`. **Never:** a `hidden`, `set_aside`, `gone` or `unavailable` reference; a `query` (§3.3); a `screen` outside the app (screen data never leaves serve, R9; inside the app it may be dropped on the notebook). Open question 9.

### 6.2 The web-to-native hypothesis (untested)

The Notebook session's hypothesis: a web page's custom pasteboard type (`dataTransfer.setData("application/x-bristlenose-ref+json", …)`) may be readable only by WebKit content of the same origin, so a native drop target would never see it. The standard types (`text/plain`, `text/html`, `text/uri-list`) are expected to land as their public pasteboard types. So the web report's drag carries the URL as `text/uri-list`, beside text and HTML, and the native target parses the URL.

**Spike measurement:** drag a quote card from the report's WKWebView onto a native `.dropDestination(for: URL.self)` and onto an `NSView` registered for `public.url`, on macOS 27 and 15; record which types arrive. If the URL does not arrive, the fallback is a bridge message on `dragstart` so the native side builds the drag itself, which is more work and changes who owns the drag image.

**Two things owed for the web side:**
- **The SPA needs the study id** to build the URL. It does not receive it today (R8); one field on an existing project payload would do.
- **The sidebar's URL drop targets must refuse a `bristlenose://` URL.** A reference dragged across the sidebar would otherwise light every project row and the Finder-import target, exactly the bug `ProjectDragID.swift` records (R13). Those targets should accept `file://` URLs only.

---

## 7. Anonymise and names

- **A reference never carries a name.** Speakers are codes (R7); quotes are report ids whose only human part is the speaker code (R1). This holds in the object form, the URL, the conversation history and a notebook, so a stored reference cannot leak a name, and removing a person's name from the study removes it from every drawn reference at once. **The exception is `query.text`** (§3.3): the researcher's own search string, which may hold a name they typed. It stays in the panel's history like their message and goes nowhere else.
- **The model never sees names.** Its tool results carry codes, as the grounding core guarantees today (`grounding.py`: "this module never reads `Person` rows"; names reach an assistant surface only through `resolve_speaker_names`, which returns nothing under Anonymise).
- **The panel draws names only from live data,** at draw time, and only when Anonymise is off: the person badge's name half comes from the same live source the report's own badge uses (the measured styles carry `name: null` for code-only, R11). With Anonymise on, every person badge is the code alone. Which switch governs the in-app panel is open question 7.
- **The drag's text flavour** follows Copy Quotes, so it names people exactly as Copy Quotes does today, and never more. The URL beside it never names anyone.
- **A name the researcher types** ("what did Priya say?") is their own text in their own question; matching it to a code is the app's job through the roster, never the model's guess (standing orders: "never guess who a speaker is").

---

## 8. Who resolves, where (proposal)

- **Validation of handles** happens where the conversation lives: in the app, in Swift, for Apple's models (they run in the app), and wherever a turn on the researcher's own key runs. That is most likely the sidecar's provider code (`bristlenose/llm/`), since Apple's on-device session API does not carry those providers' keys for a researcher; the panel research §3.5.5 holds the question. The marker grammar is in the contract so both languages parse alike.
- **Resolution of status and live labels** is one server function, extending the shared core rather than growing a sibling (`bristlenose/server/CLAUDE.md`; chat lens §7): `grounding.resolve_refs(db, project_id, refs) → [(status, reason, live display fields)]`, with one route the panel and the notebook call. The live display fields are what the badge needs (a heading's name, a tag's name and style key, a quote's speaker code and timecode); names go only through `resolve_speaker_names` (§7).
- **Building URLs** happens in TypeScript (web drags) and Swift (panel drags); **parsing** in Swift (drops, and links from outside) and Python (the resolver accepts either form).

---

## 9. The contract (draft)

Proposed path `tests/fixtures/agent-reference-contract.json`, read by pytest (the resolver and the URL parser), vitest (the URL builder for web drags) and Swift Testing (the URL parser, the marker parser, the resolved-answer decoder). **Not written yet**; shown here so the shapes can be reviewed. **Parked: not needed for the spike** as a three-language contract: the spike needs only `marker_cases` and the quote, speaker, tag, heading, signal, view and query `resolution_cases`; the URL, drag and `tolerates` blocks wait with §4 and §6. The `pinned` map in `resolution_cases` describes resolution by `durable_id`, which is owed (R2), and the case list has no term-mark case yet: add one with the term grammar. It follows the house pattern of `search-bridge-contract.json` (a `_comment` naming every reader, `version`, named cases, a tolerance block) and `safe-url-contract.json` (a `why` on every refusal). When it lands it also gets a row in `design-shared-formats.md` as Class W (parsed), and the Seams list already covers it.

```json
{
  "_comment": "Structured references (docs/design-agent-reference-format.md). One format for agent citations, notebook blocks and drag and drop. pytest (tests/test_agent_reference_contract.py) parses every url to its ref and back, resolves every resolution case against `project`, and parses every marker case. vitest (frontend/src/utils/agentReference.test.ts) builds every url from its ref. Swift Testing (BristlenoseTests/AgentReferenceContractTests.swift) parses every url and every marker case, and decodes every resolved answer. A reference never carries text or a name; a case that would need one is a bug in the case. Change a shape here first, then every side.",
  "version": 1,
  "scheme": "bristlenose",
  "host": "study",
  "reserved_hosts": ["auth"],
  "study_id": "6f1c2a9e-3b4d-4e5f-8a7b-1c2d3e4f5a6b",
  "gen": "a1b2c3d4",

  "url_cases": [
    { "name": "an unpinned quote",
      "ref": { "kind": "quote", "id": "q-p3-874", "gen": "a1b2c3d4" },
      "url": "bristlenose://study/6f1c2a9e-3b4d-4e5f-8a7b-1c2d3e4f5a6b/quote/q-p3-874?g=a1b2c3d4" },
    { "name": "a pinned quote, the second this speaker starts in that second",
      "ref": { "kind": "quote", "id": "q-p3-874-1", "durable_id": "9f8e7d6c5b4a39281706f5e4d3c2b1a0", "gen": "a1b2c3d4" },
      "url": "bristlenose://study/6f1c2a9e-3b4d-4e5f-8a7b-1c2d3e4f5a6b/quote/q-p3-874-1?d=9f8e7d6c5b4a39281706f5e4d3c2b1a0&g=a1b2c3d4" },
    { "name": "a session",
      "ref": { "kind": "session", "id": "s3" },
      "url": "bristlenose://study/6f1c2a9e-3b4d-4e5f-8a7b-1c2d3e4f5a6b/session/s3" },
    { "name": "the study's second moderator, who is m1 in session 2",
      "ref": { "kind": "speaker", "code": "m2", "session": "s2", "slot": "m1" },
      "url": "bristlenose://study/6f1c2a9e-3b4d-4e5f-8a7b-1c2d3e4f5a6b/speaker/m2?s=s2&slot=m1" },
    { "name": "an unidentified moderator slot",
      "ref": { "kind": "speaker", "code": "m?", "session": "s2", "slot": "m1" },
      "url": "bristlenose://study/6f1c2a9e-3b4d-4e5f-8a7b-1c2d3e4f5a6b/speaker/m%3F?s=s2&slot=m1" },
    { "name": "a moment, in seconds, never a rendered timecode",
      "ref": { "kind": "moment", "session": "s3", "t": 874.5 },
      "url": "bristlenose://study/6f1c2a9e-3b4d-4e5f-8a7b-1c2d3e4f5a6b/moment/s3?t=874.5" },
    { "name": "a tag, by id, so a rename does not break it",
      "ref": { "kind": "tag", "id": 41, "gen": "a1b2c3d4" },
      "url": "bristlenose://study/6f1c2a9e-3b4d-4e5f-8a7b-1c2d3e4f5a6b/tag/41?g=a1b2c3d4" },
    { "name": "a section heading",
      "ref": { "kind": "heading", "of": "section", "id": 12, "gen": "a1b2c3d4" },
      "url": "bristlenose://study/6f1c2a9e-3b4d-4e5f-8a7b-1c2d3e4f5a6b/section/12?g=a1b2c3d4" },
    { "name": "a sentiment signal card",
      "ref": { "kind": "signal", "of": "section", "id": 12, "lens": "sentiment", "sentiment": "frustration", "gen": "a1b2c3d4" },
      "url": "bristlenose://study/6f1c2a9e-3b4d-4e5f-8a7b-1c2d3e4f5a6b/signal/section/12/sentiment/frustration?g=a1b2c3d4" },
    { "name": "a tags-lens signal card, its column a code group",
      "ref": { "kind": "signal", "of": "theme", "id": 4, "lens": "tags", "group": 7, "gen": "a1b2c3d4" },
      "url": "bristlenose://study/6f1c2a9e-3b4d-4e5f-8a7b-1c2d3e4f5a6b/signal/theme/4/group/7?g=a1b2c3d4" },
    { "name": "a view",
      "ref": { "kind": "view", "id": "signals" },
      "url": "bristlenose://study/6f1c2a9e-3b4d-4e5f-8a7b-1c2d3e4f5a6b/view/signals" },
    { "name": "a screen: a digest of the key, never the key",
      "ref": { "kind": "screen", "session": "s4", "screen": "3fa9c2d1e0b74a65", "t": 312 },
      "url": "bristlenose://study/6f1c2a9e-3b4d-4e5f-8a7b-1c2d3e4f5a6b/screen/s4/3fa9c2d1e0b74a65?t=312" }
  ],

  "url_rejects": [
    { "url": "bristlenose://study/6f1c2a9e-3b4d-4e5f-8a7b-1c2d3e4f5a6b/quote/Priya%20said%20the%20fees%20were%20hidden",
      "why": "not a report id: text never travels in a reference" },
    { "url": "bristlenose://study/6f1c2a9e-3b4d-4e5f-8a7b-1c2d3e4f5a6b/speaker/p3?name=Priya",
      "why": "unknown parameter: nothing rides along, and above all not a name" },
    { "url": "bristlenose://study/6f1c2a9e-3b4d-4e5f-8a7b-1c2d3e4f5a6b/query?text=pricing",
      "why": "a query never has a URL" },
    { "url": "bristlenose://study/6f1c2a9e-3b4d-4e5f-8a7b-1c2d3e4f5a6b/quote/q-p3-999999999",
      "why": "past parse_quote_dom_id's bounds" },
    { "url": "bristlenose://auth?code=abc&state=x",
      "why": "reserved host: the sign-in redirect is never a reference" },
    { "url": "bristlenose://study/not-a-uuid/view/quotes",
      "why": "the study id is a uuid" },
    { "url": "bristlenose://study/6f1c2a9e-3b4d-4e5f-8a7b-1c2d3e4f5a6b/view/settings",
      "why": "not a view on the rail" },
    { "url": "bristlenose://study/6f1c2a9e-3b4d-4e5f-8a7b-1c2d3e4f5a6b/moment/s3?t=14:32",
      "why": "a rendered timecode; times are seconds" },
    { "url": "bristlenose://study/6f1c2a9e-3b4d-4e5f-8a7b-1c2d3e4f5a6b/signal/section/12/sentiment/joy",
      "why": "not one of the seven sentiments" },
    { "url": "bristlenose://study/6f1c2a9e-3b4d-4e5f-8a7b-1c2d3e4f5a6b/screen/s4/url:/account/settings",
      "why": "a screen key in clear: participants' screens never travel" },
    { "url": "https://bristlenose.app/study/6f1c2a9e-3b4d-4e5f-8a7b-1c2d3e4f5a6b/view/quotes",
      "why": "wrong scheme" }
  ],

  "marker_cases": [
    {
      "name": "two speakers and a quote inline; a filter offered as a next step",
      "handles": {
        "r1": { "kind": "speaker", "code": "p4" },
        "r2": { "kind": "speaker", "code": "p6" },
        "r3": { "kind": "quote", "id": "q-p4-212", "gen": "a1b2c3d4" },
        "r4": { "kind": "query", "tokens": [{ "kind": "tag", "id": 41, "mode": "tagged" }], "text": "" }
      },
      "model_text": "Three participants ([[r1]], [[r2]]) typed an invoice number into search. [[r3]]\n\nThat is tagged expectation mismatch. [[next r4]]",
      "resolved": {
        "claims": [
          { "text": "Three participants (￼, ￼) typed an invoice number into search. ￼",
            "quote_ids": ["q-p4-212"],
            "refs": [ { "kind": "speaker", "code": "p4" }, { "kind": "speaker", "code": "p6" },
                      { "kind": "quote", "id": "q-p4-212", "gen": "a1b2c3d4" } ],
            "invalid_refs": [], "citation_exempt": false },
          { "text": "That is tagged expectation mismatch. ",
            "quote_ids": [], "refs": [], "invalid_refs": [], "citation_exempt": true }
        ],
        "unsupported": "",
        "next": [ { "kind": "query", "tokens": [{ "kind": "tag", "id": 41, "mode": "tagged" }], "text": "" } ],
        "unresolved": 0
      }
    },
    {
      "name": "a handle the app never issued is not drawn, and is counted",
      "handles": { "r1": { "kind": "speaker", "code": "p4" } },
      "model_text": "p9 said the same. [[r99]]",
      "resolved": {
        "claims": [ { "text": "p9 said the same. ", "quote_ids": [], "refs": [], "invalid_refs": ["r99"], "citation_exempt": true } ],
        "unsupported": "", "next": [], "unresolved": 1
      }
    },
    {
      "name": "a code written as a marker is an attempted marker: removed and counted",
      "handles": {},
      "model_text": "As [[p3]] put it.",
      "resolved": {
        "claims": [ { "text": "As  put it.", "quote_ids": [], "refs": [], "invalid_refs": ["[[p3]]"], "citation_exempt": true } ],
        "unsupported": "", "next": [], "unresolved": 1
      }
    },
    {
      "name": "a quote cannot be a next step",
      "handles": { "r3": { "kind": "quote", "id": "q-p4-212", "gen": "a1b2c3d4" } },
      "model_text": "See this one. [[next r3]]",
      "resolved": {
        "claims": [ { "text": "See this one. ", "quote_ids": [], "refs": [], "invalid_refs": ["next r3"], "citation_exempt": true } ],
        "unsupported": "", "next": [], "unresolved": 1
      }
    },
    {
      "name": "a lone [[ is plain text",
      "handles": {},
      "model_text": "The heading reads [[ draft",
      "resolved": {
        "claims": [ { "text": "The heading reads [[ draft", "quote_ids": [], "refs": [], "invalid_refs": [], "citation_exempt": true } ],
        "unsupported": "", "next": [], "unresolved": 0
      }
    },
    {
      "name": "a marker split across stream chunks reads as one",
      "handles": { "r1": { "kind": "speaker", "code": "p4" } },
      "model_chunks": ["Ask [[r", "1]] about it."],
      "resolved": {
        "claims": [ { "text": "Ask ￼ about it.", "quote_ids": [], "refs": [ { "kind": "speaker", "code": "p4" } ], "invalid_refs": [], "citation_exempt": false } ],
        "unsupported": "", "next": [], "unresolved": 0
      }
    }
  ],

  "resolution_cases": {
    "_comment": "`project` is a sketch of the state pytest seeds; Swift and vitest do not resolve.",
    "project": {
      "gen": "a1b2c3d4",
      "quotes": {
        "q-p3-874": "visible",
        "q-p3-901": "hidden",
        "q-p1-12": "set_aside"
      },
      "pinned": { "9f8e7d6c5b4a39281706f5e4d3c2b1a0": "q-p3-874-1" },
      "sessions": ["s1", "s2", "s3", "s4"],
      "tags": { "41": "enabled", "52": "codebook_off" },
      "sections": [12], "themes": [4],
      "signal_cards": [ { "of": "section", "id": 12, "lens": "sentiment", "sentiment": "frustration" } ],
      "read_shared_screens": false
    },
    "cases": [
      { "ref": { "kind": "quote", "id": "q-p3-874", "gen": "a1b2c3d4" }, "status": "ok" },
      { "ref": { "kind": "quote", "id": "q-p3-901", "gen": "a1b2c3d4" }, "status": "hidden" },
      { "ref": { "kind": "quote", "id": "q-p1-12", "gen": "a1b2c3d4" }, "status": "set_aside" },
      { "ref": { "kind": "quote", "id": "q-p3-1200", "gen": "a1b2c3d4" }, "status": "gone", "reason": "not_found" },
      { "ref": { "kind": "quote", "id": "q-p3-874", "gen": "00000000" }, "status": "gone", "reason": "reanalysed",
        "why": "the same id after Re-analyse may be another quote; never resolve across analyses" },
      { "ref": { "kind": "quote", "id": "q-p3-874-1", "durable_id": "9f8e7d6c5b4a39281706f5e4d3c2b1a0", "gen": "a1b2c3d4" }, "status": "ok" },
      { "ref": { "kind": "session", "id": "s9" }, "status": "gone", "reason": "not_found" },
      { "ref": { "kind": "tag", "id": 52, "gen": "a1b2c3d4" }, "status": "unavailable", "reason": "codebook_off" },
      { "ref": { "kind": "signal", "of": "section", "id": 12, "lens": "sentiment", "sentiment": "doubt", "gen": "a1b2c3d4" },
        "status": "gone", "reason": "not_a_signal" },
      { "ref": { "kind": "screen", "session": "s4", "screen": "3fa9c2d1e0b74a65", "t": 312 }, "status": "unavailable", "reason": "screens_off" },
      { "ref": { "kind": "view", "id": "screens" }, "status": "unavailable", "reason": "screens_off" }
    ]
  },

  "drag_cases": [
    { "name": "an ok quote from the web report",
      "ref": { "kind": "quote", "id": "q-p3-874", "gen": "a1b2c3d4" }, "status": "ok",
      "web_types": ["text/plain", "text/html", "text/uri-list"] },
    { "name": "a hidden quote is never dragged out",
      "ref": { "kind": "quote", "id": "q-p3-901", "gen": "a1b2c3d4" }, "status": "hidden",
      "web_types": [] },
    { "name": "a query never leaves the panel",
      "ref": { "kind": "query", "tokens": [], "text": "pricing" }, "status": "ok",
      "native_types": [] }
  ],

  "tolerates": {
    "_comment": "A stored reference of a kind this version does not know is kept as it is and drawn as \"(can't be shown in this version of Bristlenose)\". It is never rewritten or dropped.",
    "refs": [ { "kind": "discussion_question", "id": 7 } ]
  }
}
```

---

## 10. What the notebook takes from this, and what it adds

- **A block holds one reference** in the object form: `quote`, `signal` and `heading` are three the notebook design names; `session`, `speaker`, `moment`, `tag`, `group` and `view` are available if it wants them. `query` is not. The fourth the notebook names, `screen`, is **spike only**: a screen block in a shipped notebook is part of the screen-text policy decision (standing orders §3b), not of this format.
- **Accepting an agent's add pins the quote** (standing orders §3a, decided 3 Dec 2026): the app mints `durable_id` and the block's reference gains it. A proposed block that has not been accepted does not pin, so its reference has no `durable_id`. **This needs a fifth arm in `importer._pinned_quote_ids`** (owed): today four arms count (star, edit, human tag, researcher placement), so without a fifth the next import clears the `durable_id` the block stores (R2). Mint and arm land together, both or neither.
- **Everything around the reference is the notebook's:** its title, the researcher's note, any snapshot of what was shown, the provenance mark (researcher or agent voice, standing orders Q28), where the block sits and how it publishes. This format defines none of them.
- **What a gone reference means in a notebook** after Re-analyse (blocks shown as no longer present, or something else) is the notebook's call; this format only guarantees the reference says `gone` rather than pointing at the wrong thing (§3.5).

---

## 11. Open questions for the owner

1. **Inline markers on app-issued handles** (`[[r7]]`, §5.1): is this the format, with Apple's guided generation as the fallback for an Apple model that keeps facts straight but breaks markers? Measured since (3 Dec 2026): the on-device model already broke markers and invented ids, Private Cloud Compute is untested, and Claude was measured on typed markers only, so the spike measures handles against typed markers before this is settled.
2. **A claim is a paragraph** (parked: not needed for the spike). Is paragraph-level enough for the support check (standing orders Q26), or does the agent need sentence-level claims, which means a segmenter in 21 languages or model-made claims?
3. **The `gen` stamp** (§3.5). Mint an analysis id when a database is created, and treat any analysis-derived reference from another analysis as gone? And which things does Re-analyse actually keep (session ids, speaker codes, the codebook and its tag ids)? That decides which kinds carry `gen`.
4. **Tags and code groups by database id or by name.** The draft uses ids, like headings (R5), so a rename never breaks a citation. The search bridge addresses tags by name (R11), and the standing orders say a tag's name is its identity. Ids for references with names only on the chips, or names everywhere?
5. **What a click opens for a speaker and a tag.** The draft: the thing (the session transcript; the tag in Codebooks), with "Show Quotes Said by p3" and "Filter Quotes: Tagged …" in a menu. The alternative is the filtered Quotes, which is closer to "show me the evidence" but replaces the researcher's chips.
6. **The visual of a quote reference** is the small form: the speaker badge and the timecode (bracketed text, not a badge), perhaps with the first few words, no glyph; the full-text form is dropped (owner ruling 1). Sections and themes share `text.quote` with the Quotes view. Still open for the mockup: whether the first few words are shown at all, and how many. The native timecode twin is owed either way.
7. **Which Anonymise governs the panel's names?** The agent access switch (Settings ▸ MCP Agents), which `resolve_speaker_names` reads today, or the rule the report itself uses to draw names? The model sees codes only in both cases.
8. **Register `bristlenose://` with macOS?** It is needed only for a link clicked outside the app (a reference in a Keynote deck); drops inside the app read the URL without it. If registered: navigate only, never filter or write, and `auth` reserved.
9. **What may leave the app by drag.** The draft allows any `ok` reference except `query` and `screen`, with Copy Quotes as the text. Should screens stay in-app beyond the spike? Should anything carry the HTML flavour?
10. **The web drag hypothesis.** Agree the spike measures `text/uri-list` from WKWebView into native drop targets on macOS 27 and 15 before the notebook builds on it, with the bridge-built drag as the fallback?
11. **Counts as badges.** Standing orders §3a says counts with quotes behind them are drawn as badges. Settled in part (3 Dec 2026): a next-step cartouche carries an app-written label and the count, `Filter Quotes on "pricing" (41)`, and the filter the agent applied is already on the report (owner ruling 2). Still open: should the number in the answer's one line also be a reference to its set?
12. **Which signals resolve a signal reference.** The two computations already differ, by design, though less than `load_signals`'s docstring says. The Signals view's routes read `speaker_slots.analysis_quotes` (`routes/signals.py`), which leaves out hidden and set-aside quotes; `grounding.load_signals(db, project_id, lens="sentiment", top_n=12)` also uses the researcher's edited text and counts only accepted tags, ignoring unreviewed AutoCode proposals. So the remaining gap is edited text and unreviewed proposals, enough for a card the agent cites to differ from the card on screen. Since the agent cites a card's numbers and the reference opens that card, the two must be one computation, and the oracle for "top 3" is the named lens's own order on screen. Options: the agent's tools read the Signals view's computation; the Signals view adopts the curated one; or one shared function both call. Which?
13. **The screen digest** (parked with the URL). A screen key is a page path or a tab title from a participant's screen; the URL carries a 16-hex fingerprint of it. A short title could be confirmed from the fingerprint by guessing. Acceptable for the spike, given screen references don't leave the app by drag?
14. **A copied study** (parked: not needed for the spike). A copy is re-minted with a new study id and `copied_from` (R8), so references from the original don't open the copy. Leave it so, or let a reference fall back to `copied_from`?
15. **The notebook's "heading" block.** Is it a reference to a report section or theme heading (this format's `heading`), or the notebook's own heading text (not ours)? Possibly both, as two block kinds.
16. **Getting back to the researcher's own view** (owner ruling 2). The agent changes the view during the turn. How does the researcher return to their chips and place: Back, a "Restore My View" link in the turn record, or removing the chips themselves? Never Edit ▸ Undo, which is for data.
17. **Owner questions recorded in the standing orders** that touch this format: four tiers or five modes, with Analyse and moving quotes on a click (standing orders Q29); unhide when it would arm a paid AutoCode catch-up (Q30). Neither adds a reference kind; both change which next steps may exist, so neither is drawn until ruled.


## 12. Owed, if adopted

- The contract file and its three readers (§9), and a Class W row in `design-shared-formats.md` (the spike needs only the marker and resolution cases).
- A fifth arm in `importer._pinned_quote_ids` for an accepted notebook add, landing with the mint (§10).
- Resolving a quote by `durable_id` (R2): nothing does today.
- The app-side guards the format leans on: escaping `[[` in tool-result text (§5.1), removing quoted spans that are not in a cited quote, and rewriting history so a now-hidden, set-aside or gone quote becomes a placeholder (§3.4).
- A spike measurement of report-id stability across a re-run (§3.5), and of handles against typed markers (§5.1).
- `grounding.resolve_refs` and one route (§8); grounding-level tests for it, per the chat lens's rule that what a surface adds to grounding gets grounding-level tests.
- The study id served to the SPA (§6.2), and the sidebar's URL drop targets refusing non-file URLs (§6.2): both parked with drag and drop.
- A native twin of the report's timecode (standing orders §3a).
- A deep link to one tag or code group in Codebooks (standing orders Q9).
- Bristlenose-accurate mockups of every drawn state in §3.4, under the UX gate, before any of it is built.
