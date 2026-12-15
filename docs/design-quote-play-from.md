# Quote place and time — where a quote is, said once

_Proposal, 15 Dec 2026, fourth revision. Step 1 of §5.4 is committed (`b924e2063`); nothing else is built or approved. It began as a quick fix for quotes that open early, and an audit the same day showed the early opening is one symptom of a wider gap: Bristlenose has no single statement of where a quote sits in its transcript. The doc follows a double diamond: what was found (§2), what the problem really is (§3), the alternatives compared (§4), and what to build in what order (§5)._

## 1. The ask

The owner, 15 Dec 2026: "we should get more accurate at opening on or just before the first word in the quote. the user sees the timecode and expects the playhead to be there." And later the same day: this "seems like a core piece of the schema that should be unequivocal"; do it "properly once and for all".

## 2. Discover: what is true today

All measured or read on 15 Dec 2026; free and read-only, on copies of studies.

### 2.1 The click is exact; the number is the paragraph's

Every timecode is one link and one path to the player. It lands on the second the label shows: system WKWebView (the Mac app's engine) 69 of 69 clicks within 0.002 s; Playwright WebKit and Chrome the same over 100 clicks each.

The number shown is `quotes.start_timecode`, which the model returns at stage 9 and which in practice is the time of the paragraph the quote was cut from.

| Kind of study | Quotes | On or up to 3 s before the first word | 3 to 10 s early | Over 10 s early | Late |
|---|---|---|---|---|---|
| Moderated sessions, 0.38.0 or later (public IKEA study, three analyses) | 210 | 81% | 19% | none | 1 quote, 2.8 s |
| Long-answer interviews analysed on 0.15.0 (public FOSSDA) | 242 | 47% | 4% | 15% | 33% |

"None over 10 s" is true of those stored studies. The prompt lab's runs of prompt 0.6.0 on two IKEA sessions have a tail: ChatGPT 5 of 70 quotes more than 10 s early (worst 40.4 s), Sonnet 5.5 one of 48 at 17.1 s.

The stored **end** depends on the model. On the two Sonnet analyses it is after the start for every quote; on one older ChatGPT analysis it is not for 17 of 24. Against speech it runs short either way: a clip cut today stops before the quote's last word for 6 of 70 and 6 of 66 quotes on the Sonnet analyses.

One fault in the click path itself: a second click on another quote of the same recording, made while the player is still opening, is lost and the first quote plays (reproduced in all three engines).

### 2.2 One number, six jobs

An audit of every read of a quote's start found about ninety sites. Sorted by the job the read is doing:

| Job | Examples | What it needs from the number |
|---|---|---|
| **Key** | The unique key `(session, participant, start, ordinal)`; the card's id `q-<participant>-<second>`; every edit, tag, star and hide write, which finds its row from that id; the importer's re-analysis match; Signals snapshot ids (a hash that includes the start); the Discussion's match (`|card.start − sec| < 0.01`); Screens arrangements | Never to change |
| **Paragraph** | The transcript link `#t-<second>`; context expansion; which paragraph shows the quote's highlight; journey steps | To be a paragraph's time |
| **Label** | The card, the hidden-quotes counter, CSV, clipboard, Miro and FigJam stickies, the assistant's and MCP's citations, clip file names | To be when the quote is said |
| **Seek** | `TimecodeLink`, the keyboard shortcut, the card that lights while playing | To equal the label |
| **Order** | Sorting on every surface, continuation grouping | Any consistent time |
| **Clip bounds** | Clip export padding, subtitle windows, tapestry, screen frames | When the quote is said, start and end |

Key and Paragraph want a coarse, stable number. Label, Seek and Clip want the moment of speech. One stored value cannot be both, and today it is tuned for the first pair. Three conflations are literal in the code: `TimecodeLink` makes label and seek from one prop (good); the card id is the key and also contains the label's second; and the Miro export re-parses the formatted label back into a start and a clip file name.

### 2.3 Nine locators that do not agree

A second audit found nine separate pieces of code that work out where a quote sits in the transcript or which paragraph a time belongs to, and four more that align related things (a paragraph's text to its words, a quote to its row). Between them: seven ways of normalising a word (apostrophes kept or dropped, different Unicode folding), three different texts to match on (the quote's text, the researcher's edited text, the model's `verbatim_excerpt`), and different windows (±1 s, −1/+10 s, ±2 s, "the last paragraph starting at or before").

| Locator | Matches on | Used for |
|---|---|---|
| `board_layout.quote_pauses` via `miro_export.load_pauses` | shown (edited) text, session words ±1 s | where to break a sticky |
| `clip_subtitles.apply_correction` | original against edited text | subtitles in a clip |
| `routes/transcript.py` + `_highlight_quoted_text` | `verbatim_excerpt`, substring | highlight on the transcript page |
| `frontend quoteExtents.ts` | `verbatim_excerpt`, head and tail anchors | the transcript gutter |
| `s09._resolve_segment_index`, `getContextByTimecode`, the moderator-question lookup, `coverage.py` | time only | paragraph of a quote |

A rule that says "a paragraph owns a quote if the paragraph *starts* inside the quote's time range" (transcript page, coverage) would miss the paragraph a quote starts in the middle of. On current studies it does not: it finds the right paragraph for 173 of 174 quotes, because the stored start is the paragraph's own time. It depends on the very number that makes playback early, so it must keep that number (§5.2). It fails only on the old FOSSDA analysis.

`docs/design-quote-anchor.md` (3 Nov 2026) already designs the cure, a stored anchor from each quote to a range of transcript words. None of its core is built: there is no `quote_anchors` table, no stored tokenisation, no base coordinates. One of its assumptions is also wrong today: word positions are **not** stable. Every import deletes and re-creates the paragraphs; a split slices the words; a join of a timed and an untimed paragraph drops them; turning redaction on drops them all.

## 3. Define: the problem and the rules a fix must keep

**The problem.** A quote's place in its transcript is not stated anywhere. It is re-guessed, differently, by each feature that needs it, from a model-returned paragraph time that is also the quote's key. "Opens ten seconds early" is the most visible symptom; the transcript highlight that misses a paragraph, the unreliable end time and the sticky that breaks in the wrong place are the same fault.

**Rules for any fix.**

1. **The key is opaque and never changes.** `start_timecode` and the ids built from it keep their values in every existing study.
2. **Place is said once.** One function answers "where is this quote in the transcript", with one tokeniser and one choice of text (the quote's original text; never the researcher's edit, never the excerpt, which can begin 27 s after the card does).
3. **Time comes from place.** When a quote is said is the time of its first placed word. Label and seek are the same value by construction.
4. **Every surface agrees.** One quote shows one time in one build: card, Dashboard, Signals, CSV, sticky, assistant.
5. **Refuse, never guess.** A quote that cannot be placed says so and keeps the paragraph's time. A wrong placement that opens late is worse than a run-up.
6. **Old studies open with all their work.** No stored value is rewritten; nothing needs a re-analysis.

## 4. Develop: the alternatives

| | Option | Fixes the early opening | One truth on every surface | Repairs old studies | Identity safe | Removes duplicate locators | Migration | Size |
|---|---|---|---|---|---|---|---|---|
| A | Click fixes only | no | n/a | n/a | yes | no | none | tiny |
| B | Speech time on the quote card only, derived on read (this doc's second revision) | on cards | **no** | yes | yes | no, adds a fourteenth | none | small |
| C | **One place resolver on the server, derived on read; every surface reads its time** | yes | yes | yes | yes | starts it | none | medium |
| D | Stored anchors (the quote-anchor design, phase 5): a table of word ranges, everything derived from it | yes | yes | yes, by backfill | yes | yes | yes, and a stored tokenisation first | large |
| E | Stage 9 writes a word-level start and the key moves to something else | new analyses | yes | **no** | **no**: every id, snapshot and arrangement re-keyed | no | heavy | large |
| F | Ask the model for exact times or word positions | partly; the tail moves with each model | no | no | yes | no | none | prompt change, ruled out |
| G | Locate on the page, as the transcript gutter does | on pages that hold the transcript | no | yes | yes | no | none | medium |

**B** was the skinny cut. It gives the biggest visible gain for the least work (measured: 81% to 96% of moderated quotes within 3 s, none made late), and it breaks rule 4 on purpose and rule 2 by adding one more locator.

**D** is the right end state and the wrong next step. Its foundations are unbuilt, it needs a migration under the flawless-upgrade rule, and the audit shows its coordinate system is not yet stable under join and redaction. Its value over C is durability across transcript editing, which is not before 2027.

**E** is the only option that makes the stored number itself honest, and it does so by re-keying every study. It fails rules 1 and 6.

**C** keeps all six rules with no migration. Its weakness is that a derived answer can change when the rule improves, so a card that read 33:23 in one build could read 33:22 in the next. That is held by pinned fixtures and by rule 5 (it refuses when unsure), and it is the same trade the house already makes for speaker codes.

## 5. Deliver: the single reviewed plan

**Build C, start times first, shaped so that D can replace its inside later.** This section is the fourth revision. It joins three inputs and one round of review (§7): this audit; an independent diagnosis by Codex, made blind from a clean copy of the code; and a fact-check of the third revision against the studies.

### 5.1 Two diagnoses, compared

Codex and this audit agree on the cause (§2.1), the one-number-many-jobs conflict (§2.2), the disagreeing locators (§2.3), the fragile word times, the unbuilt anchor design, and the shape of the cure: one server-side resolver, time as a hint and never proof, refuse when ambiguous, the stored value as fallback, no model call, no re-analysis.

They differ on four points.

| Question | Codex | Ruling | Why |
|---|---|---|---|
| Store the place, or derive it | Store versioned anchors over an immutable transcript revision now, with a backfill | **Derive now; store later** | Deriving costs about 190 ms for the largest public study (704 quotes, 133,878 timed words). Storing needs a migration, a persisted tokenisation and a backfill, in a phase whose rule is that study upgrades are flawless. Nothing a researcher sees needs storage until transcript editing lands. |
| A new permanent identity for every quote | Yes, with aliases for old ids | **Not now** | The stored start does not move in this plan, so every id, link and snapshot stays valid. Codex is right that `durable_id` cannot serve (it is cleared on unpin); that matters when the key changes, which is the stored-anchor step. |
| Text to match | The excerpt, then the cleaned wording | **`quotes.text`** | Measured: the excerpt can begin later than the card (27 s in one public case). Never the researcher's edit: trimming a card must not move its time. |
| Which consumers move | All, including transcript highlight, coverage and speaker attribution | **Only the numbers a person reads** | Measured: the paragraph rule finds the right paragraph for 173 of 174 quotes on current studies *because* the stored start is the paragraph's time. Feed it the first word's time and it breaks. |

### 5.2 Two values, named

- **Stored start and end** (`quotes.start_timecode`, `end_timecode`): never rewritten. They stay the key, the paragraph, the order, the Signals hash, the Discussion match, the card id, the assistant's `quote_id`, and **clip file names** (which are keys in the researcher's own storage: links to clips already uploaded must not break).
- **Speech start** (derived): the time of the card's first word. It is what a person reads and where the recording opens: the card label, the playhead, the CSV cell, the Miro and FigJam label, the assistant's citation, the Signals row's time. The export carries it in the same payload.

The server always sends `speech_start` on the quote row, equal to the stored start when the quote cannot be placed, so no page has a fallback branch. It lives on the row and nowhere else, so a hidden quote's value leaves an export with its row.

### 5.3 The resolver

`bristlenose/server/quote_place.py`, a pure function with no database access. Rules, each from a review finding:

- Words come only from `transcript_segments.words_json`, taken from paragraphs whose speaker is the quote's. It never opens the intermediate files, which still hold raw words on a redacted project. A redacted project therefore places nothing and keeps today's times.
- Tokeniser: `board_layout._word`, quotation marks stripped, empty tokens dropped.
- The match must begin at the card's first word. Lengthen the run of opening words until exactly one place fits, counted across the stored start ± 30 s; if none or more than one, refuse. The two-sided count is what stops a late stored start from being placed later still.
- Placed once per session for the whole list, never per quote; mutation responses that return a quote carry the same field.

Three more rules came from building and measuring it (step 2, 15 Dec):

- The opening run ends at a cut however it is written (`...`, `. . .`, a dash), at a bracketed insertion, and at a word that trails off (`So...`). After any of these the extraction may have dropped words, so later words cannot settle where the quote starts.
- Once one place fits, the next two words must fit there too (`CONFIRM`). When the extraction cleaned a filler or false start out of the opening, the true place no longer matches and a later similar sentence can be the one survivor.
- A place is refused if the quote's last four words are said shortly before it and not after it: that place is after the quote's own ending.

**Measured, 15 Dec, with `scripts/report-quote-place.py` and the scoring of §7:**

| Studies | Quotes | Opens within 3 s today | With the rule | Fine today, made late |
|---|---|---|---|---|
| Three moderated analyses (public sessions) | 210 | 170 (81%) | 200 (95%) | 0 |
| FOSSDA, current analysis | 242 | 111 (46%) | 144 (60%) | 0 |
| Every study on hand with a checkable first word, 35 databases | 1,098 | 781 (71%) | 857 (78%) | 0 |

Before the last two rules, 3 of 400 placements were wrong (one opened 2.2 s late on a quote that is fine today; the tail check found another; two were off the head check). With them, none of 390 is, for 10 fewer placed. Across the 35 databases 93% of quotes are in studies with no stored word times at all, which the rule leaves exactly as they are; they gain when re-analysed. One old public analysis credits every paragraph to the moderator, so none of its 704 quotes can be placed; the report counts that case separately.

**Whose words the caller hands it (a rule for step 4, not a change to the resolver).** A second, independent measurement of the built resolver on those 1,315 quotes agreed: 390 placed, none wrong. It also measured the alternative below, which step 4 should use:

| Words handed to `place()` | Placed | Within 3 s | Wrong |
|---|---|---|---|
| The quote's own speaker | 390 | 988 (75%) | 0 |
| Own speaker, or everyone's when that speaker has no timed words in the session | 1,000 | 1,154 (88%) | 0 |
| Everyone's | 1,073 | 1,177 (90%) | 0 |

The moderated analyses are the same under all three. The middle row keeps the guard against another speaker's identical words wherever the study knows who spoke.

**A third lost click, after a reload.** When the report tab reloads with the player left open, the next timecode click did nothing: the reloaded tab holds no window, so it opens the player by name, and on a player that is already open that only changes the address fragment, which the player page reads once at load. Measured 15 Dec on a public study, on a freshly started server, in WebKit and Chromium: a different quote and the same quote both stayed where the viewer had left the recording. The fix says the opening seek in a message as well; with it all four cases land. This paragraph first said the opposite. That reading was taken on a dev server still serving an older copy of the page code, with the fix in it, after the fix had been taken out of the files; the same staleness was caught and confirmed later the same day. A browser measurement of a page change is taken on a server started after the change.

Neither check is ground truth: both read the same word times as the rule (the report's docstring says how each is built). The hand-labelled set of step 5 is the first independent one.

### 5.4 The order

| Step | What | State |
|---|---|---|
| **1** | Player: the latest click wins. Report: a seek made while the player opens is sent again once | **Committed 15 Dec, `b924e2063`** |
| **2** | `place()` with its fixtures and no callers, plus a script that reports per study: placed, unplaced by reason, how far each start moves, time taken | **Committed 15 Dec, `a18f54685`**; figures in §5.3 |
| **3** | The owner reads that report for every study on hand | A decision, not code |
| **4** | One commit: the quote row gains `speech_start`; label, playhead, CSV, Miro and FigJam label, assistant citation and Signals time read it. The Miro re-parse of its own label goes. `momentPlace` takes the paragraph time and the media time separately | **Built 15 Dec**, as below; undo is one `git revert` |
| **5** | The end of a quote: about thirty hand-checked quotes from the public studies, a bar of no wrong ends, a bounded search; then clip padding reads the speech pair and refuses a clip whose end is not after its start | **Built 15 Dec**, as below |

**Step 4 as built (15 Dec).** `quote_times.speech_starts` is the one caller of `place()`: it hands a quote its own speaker's words, or everyone's in the session when that speaker has none (§5.3), and keeps the stored start when the place found is at or after the quote's own stored end. The quote row, the dashboard's featured quotes, the CSV, the Miro, FigJam and Screens board labels, the assistant's quote search and every Signals quote carry it; the page reads it in one function, `speechStart()` in `utils/quoteTime.ts`. The id, the transcript link, the sort order and the clip file names still read the stored start. A stored Signals report never holds it: it is put on at the route and taken off before the report is written, so the stored bytes are what they were. On a public study of 98 quotes, 69 starts move, by 7.8 seconds at most, none earlier and none past its end; in WebKit a card with the key `q-p1-577` shows 09:41 and its recording opens at 581.6 seconds.

**Step 5 as built (15 Dec).** `place_end()` finds when the quote's last word finishes. It looks for the quote's closing run of words, back to its last cut, from the found start to 30 seconds past the stored end, and answers only when they are said in exactly one place there. It keeps the stored end when the quote ends on an editor's bracket, when its closing words recur, when fewer than five closing words follow its last cut (too few to confirm the place), and when the words spoken from the start to the place found are too few or, in a quote with no cut, too many for the words in the quote. The last two rules came from review, which built a case for each: closing words said once early with the real ending out of reach, and a later repeat matching where a filler had been cleaned out of the real ending. It is asked only for a quote whose start was found. On the three public studies, of 191 quotes with a found start an end is found for 170. The stored end stops more than half a second before the last word for 60 of those, and runs more than two seconds past it for 64. Two checks that no found end is wrong: 64 were read by hand against the timed words, and for every found end the words spoken between start and end were counted against the words in the quote (0.93 to 1.21 for quotes with no cut, never under 0.93). Nobody listened to a recording for this: the check is of the timed transcript, which is also what a clip's subtitles are cut from.

**Checked by ear of a second model (15 Dec, a separate session).** A second speech model, run offline, wrote down what it hears when the recording is cut at each time, on the three-session public study. Starts the rule moved open on the first word for 66 of 76 judged (the stored start: 35 of 71). Ends it moved stop on the last word for 62 of 64 (the stored end: 22 of 37), and all 48 ends moved by more than half a second are within half a second of that model's last word. No person has listened. Two things it showed that the rule does not fix: a short first word ("Yeah", "Okay", "Oh") may be clipped when the recording opens exactly on its onset (7 of the 81 moved starts; opening 0.2 to 0.5 s early made more starts worse than better), and where the transcript's own word times are wrong the rule passes the error through (one quote opens about 0.8 s early because five words share one time; it was 1.2 s early before). Not run by anyone: the Mac app's own player window, scripts written without spaces, split recordings.

**Every surface pinned (15 Dec).** The same session put each surface back on the stored pair, one line at a time: 37 of 46 were caught by a test. The nine that were not (the length sort's spans, the dashboard's plain label and card-body click, the hidden-quotes counter's rows in both card hosts, both Signals row shapes, the Mac menu's Copy as CSV) each have a test now.

A clip is cut by the spoken pair with the padding it had, and is still named by the stored start. Where the pair has no length (an analysis that stored the end on the start, and no words to find the end by) the cut runs to the end of the paragraph the start falls in; until now such a quote got five seconds around the paragraph's start. A pair still without length gets no clip and is counted as skipped, and the export's chip now says how many were skipped, which it never did for clips that failed either. A researcher's correction to a clip's subtitles covers the span the clip is cut by. The session tapestry's quote bar is the spoken span, and an AutoCode review row shows and plays the speech start as its card does.

**Nothing a person reads is left on the paragraph's time (15 Dec).** The assistant search's end and length, and its length filter, are of the words said. The in-app assistant's cited quote carries `speech_start` beside its key. The quote row and the dashboard's featured quote carry `speech_end`, and the card's glow stops there. `search_quotes` sorts by that length (`shortest`, `longest`), and `scripts/report-quote-place.py` reports ends beside starts. The Sessions journey was listed here by mistake: a step is a link to a paragraph and shows no time, so it stays on the key.

**Cut by review, with reasons.** An accessor layer across every reader (six surfaces read one field; a layer is more than that needs). A shadow log in the product (the script already measures, and a log line is a second instrument with a privacy surface). A switch (Python has no parked-flag mechanism, a page flag cannot park server surfaces, and a default-off switch tends to stay off; the commit is the switch). A locator-count ratchet. Moving the nine existing locators onto the resolver is real work and a separate backlog item: it changes no number a researcher sees.

### 5.5 Tests

- `place()`: plain, lead-in, quotation marks, repeated opening words (refuse), another speaker's identical words, no word times, redacted (unplaced), edited card (unedited result), empty input (never raises).
- Agreement, through the test client on one fixture study: the row's `speech_start`, the CSV cell and the Miro label are the same number, and it differs from the stored start, so the test can fail. One page test that the label and the seek read the field.
- A list of the functions that show a time, each asserted to read `speech_start`. It pins the known-good shape; it is not a ban on reading the column, which key and paragraph jobs do rightly.
- The upgrade corpus stays green untouched: no migration in steps 1 to 5.
- Not tested here: label wording, timing, whether a recording's format seeks correctly.

### 5.6 Accepted, in writing

- A CSV time column holds placed and unplaced times with no marker: it shows what the card shows.
- Placement can change when the transcript does (a paragraph joined, redaction turned on). The label follows; ids and clip names do not move.
- A quote whose words cannot be found is still cut from the stored pair: it starts a little early and can stop before the last word, as before.
- The assistant's `quote_id` contains the stored second and its citation the speech time. `INVARIANTS` gains one line: the id is opaque.

### 5.7 Stored formats: what this plan writes to disk

Checked 15 Dec 2026 against `docs/design-schema-evolution.md` and the register (`bristlenose/data/persisted-files.json`), as the first plan to be put through that rulebook.

**Steps 1 to 5 change no stored format.** No migration, no new table or column, no new file, no register entry, no version bump. An old study opens exactly as it does today, and a study opened by a build with this plan still opens in a build without it.

| Store | Kind | What the plan does to it |
|---|---|---|
| Study database | Researcher work | Nothing. `quotes.start_timecode` and `end_timecode` are read, never written. The Mac's own SQL readers are unaffected |
| Signals snapshots (JSON in the database, payload version 6) | Paid to rebuild | **Must stay untouched; see the trap below** |
| Elaboration cache | Paid to rebuild | Keyed on the stored start, which does not move, so nothing is paid for again |
| Stage outputs (`extracted_quotes.json`) | Paid to rebuild | Read by the importer as today; not written |
| HTML export | Export | New exports carry `speech_start` on each quote row. An old export runs its own old page and is unaffected |
| Clip exports | Export | File names unchanged. After step 5 the `start` and `end` values in `clips_manifest.json` are speech times: same shape, new values, and each export already replaces the last |
| Screens arrangements, saved links, card ids | Researcher work, identity | Unchanged: all are built from the stored start |
| Report preferences in the browser | Setting | None is keyed by a time |
| Baked player page in a static report folder | Free to rebuild | Step 1 changes it for reports rendered from now on; serve always uses the running build's copy |

**The trap.** A Signals snapshot is stored as one whole response payload (`store_completed_snapshot`). If `speech_start` is added to the Signals response model, the next snapshot stores it without anyone deciding to: a derived value frozen into a paid cache, where it goes stale when the rule improves, and the only way to refresh it is a payload version bump, which re-pays the narrative on the next start. So the speech time is attached **after** the snapshot is read or stored, for fresh and stored reports alike, and a test asserts that a freshly stored payload contains no `speech_start`. The payload version stays 6.

**Step 6 of the wider road (stored anchors) is a migration**, and the rulebook applies in full when it comes: started with `scripts/new-migration.py`, additive only (R3), a new table rather than a rewritten column, classified before it is written (R1), filled by a local backfill with no model call and never by re-analysis (R12), and archived in the upgrade corpus at its release tag. An anchor the resolver computed is free to rebuild; an anchor a researcher corrected is researcher work. Those are two kinds, so they need two columns or two tables, decided then.

**What the rulebook did not catch, found by this exercise.**

1. **JSON stored inside a database column has no guard of its own.** The once-per-session reminder fires on `models.py`, the migrations and the file readers, not on `routes/signals.py` or `signal_snapshots.py`, and no test pins the field set of a stored snapshot payload. The trap above would have shipped quietly. Proposed: a test that pins the keys of a stored payload's quote rows, and those two files added to the reminder.
2. **Tables are not in the register yet** (R1 says so). A future anchors table has nowhere to declare its kind until they are.
3. **"Derived but shown" has no name in the kinds.** A value computed on read is not persisted, so the rulebook is silent on it, yet it reaches two places that are files: an export and a clip manifest. The rule this plan follows, which the rulebook could adopt: a derived value may be written into an export, never into anything a later build reads back.

## 6. Risks

- **A wrong placement reads as right.** Held by refusal on any ambiguity, the other-speaker fixture, and the step 3 report before step 4.
- **Step 4 touches many files in one commit.** It must, for the surfaces to agree; the agreement test and the list of time-showing functions are its guard.
- **Words near a speaker change can sit under the wrong paragraph.** No case seen; a fixture when one is.
- **Deriving on every list request.** Measured 15 Dec 2026 in process on the ten-session public study (242 quotes, 67,000 timed words), with the step and without: quotes 126 ms (26), dashboard 216 (96), tapestry 146 (33), Signals 105 to 136 (19 to 24), CSV 107 (26); on the three-session one, quotes 50 (17). No memo yet. An earlier version of this line said one would be added when the existing 100 ms warning on the quotes request fired: that warning is the end-to-end suite's, which serves a fixture that answers in about 6 ms, so it cannot fire for a large study, and the ten-session figure is already past it. The memo is a decision to take, not something a gate will prompt.

## 7. Reviews and measurements, 15 Dec 2026

- **Start rule**: on 210 moderated quotes, within 3 s of the first word rises from 81% to 96% with no fine quote made late; across 1,315 quotes in 13 databases (7 private studies, 6 public databases) no fine quote is made late. Scripts and outputs are in the maintainer's private notes.
- **Fact-check of the third revision** (prompt-evaluation session): corrected the paragraph rule, the end claim, the locator count and the flag; measured clip ends and the cost of deriving.
- **Codex, blind**: §5.1.
- **Plan review**: code review, silent-failure, performance, test placement and privacy reviewers raised 27 findings; a parsimony pass kept 15 as changes, 8 as one-line notes, and dropped 4 with the mechanisms they belonged to. Raw findings are in the maintainer's private notes.
- **Step 1**: plan reviewed, built, reviewed again. 52 tests pass; each fix removed alone fails its tests; in WebKit, Chrome and the system web view the Mac app uses, the second click wins at every gap from 0 to 700 ms. Not covered: a reused player window that is playing and is sent to a different page can lose a click made in that moment, as before.

## 8. Not checked

- Text in a script written without spaces (Japanese, Chinese): a quote is one token, so it is never placed and keeps today's time. Safe, and not a fix for those studies.
- Any rule for the end of a quote (step 5).
- The site lists of §2.2 and §2.3 line by line.
- Recordings split across several files, and transcripts from a meeting platform with its own clock.
