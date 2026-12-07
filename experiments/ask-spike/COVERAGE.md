# What a researcher can ask Ask, and what they get (6 Dec 2026)

An audit of the report's data model and lenses against the Ask spike. Each row is something a researcher can see in the report and might casually ask about. **Measured** rows (m) were asked in the running app on the Talismanic copy (harness conversations c01–c16, o1, o2 and the spike set); the rest are judged from what the tools can reach.

Marks: ✓ a useful answer · ◐ an answer, but not the one wanted · ✗ wrong, nonsense or nothing · — not reachable (no tool) · *by design* (a standing order).

**Inventory** (from `bristlenose/server/models.py`, `frontend/src/router.tsx` and the lens components): Project, Sessions (and transcript pages), Quotes, Codebooks, Signals, Discussion, Screens, plus the Project dashboard. Ask's eight tools reach the overview, quote search (person, words, tag, group, sentiment, section, theme, session, starred), Signals, one framework's definitions, the search field, five views (project, sessions, quotes, codebook, signals), marks and the hide card. They do not reach transcripts, Discussion, Screens, coverage, AutoCode proposals, view modes or export.

## The table

### Measured coverage conversations, 6 Dec (post-fact router)

Automatic answered all sixteen using Apple (no `handover` in `provider_calls`). The prior table below records the older baseline; this table records the new measurement. ✓ useful · ◐ partial · ✗ wrong · — unavailable.

After review fixes, c11 on Automatic reaches the AutoCode limitation and c13 orders its displayed percentages (50%, 46%, 32%). Subsequent Phase 1 checkpoints added AutoCode state and talk-time reads; this table preserves the earlier measurement.

**Talk share update:** c16 passed on Automatic, Apple and Claude (`222806Z`): speaking time as a share of each whole session, including sessions with hidden quotes. Missing stored statistics are reported as unavailable. MCP is unchanged.

**Coverage implementation awaiting live verification:** Ask now has a per-session read of the share of audible words represented by visible participant quotes. This differs from the dashboard's study-wide extracted coverage, which includes hidden quotes. The hidden-quote and missing-transcript cases have fixture tests; c12 has not yet been run against the app on the three routes.

| ID | Claude | Apple / Automatic | What the run showed |
|---|---|---|---|
| c01 | ✓ | ✓ | Duration; Apple rounds to 35m. |
| c02 | ◐ | ✓ | Claude incorrectly equated unnamed moderator slots; Apple says unnamed researcher. |
| c03 | ◐ | ◐ | Marks starred quote; does not select Starred view. |
| c04 | ✓ | ✓ | Six themes with counts. |
| c05 | ✓ | ✓ | Definition and count on Apple. |
| c06 | ✓ | ✓ | Tie at 13. |
| c07 | ✓ | ✓ | Marks quotes near 10:00. |
| c08 | ◐ | ✓ | Claude provides link; Apple opens transcript. |
| c09 | ◐ | ◐ | Says guide inaccessible; Apple opens Discussion. |
| c10 | ◐ | ◐ | Claude substitutes section; Apple opens Screens but cannot read it. |
| c11 | ✗ | ✗ | Claude infers AutoCode from analysis; Apple says off topic. |
| c12 | ◐ | ◐ | Opens Project; no coverage number. |
| c13 | ◐ | ✗ | Claude counts tags; Apple orders by count while displaying percentages. |
| c14 | ✓ | ✓ | Opens checkout section. |
| c15 | ✓ | ✓ | Earliest visible quote at 06:33. |
| c16 | ◐ | ◐ | Counts quotes and labels the limitation, not talk time. |

| Facet | A casual question | Claude today | Apple Intelligence today | Useful? What they'd want |
|---|---|---|---|---|
| **Project and meta** | | | | |
| Is Ask working | "are we connected?" (m) | ✓ yes, with counts | ✓ yes, with counts | Useful as is. |
| Size of the study | "how big is this?" | ✓ overview counts | ◐ only via "connected?" | Sessions, hours of recording, participants, quotes. Hours are not said today. |
| Names removed | "did you take the names out?" | — | — | Yes or no, and what was redacted. The PII badge is visible; Ask can't see it. |
| **Sessions** | | | | |
| List of sessions | "which sessions are there?" | ✓ | ◐ lists participants, not sessions | Session, date, duration, who. |
| Duration | "how long was session 2?" (m) | ✓ "35 minutes 35 seconds" | ✗ gave its quote count | The duration; the total for the study. Apple's plan has no field for it. |
| Date | "when was p3 interviewed?" | ✓ overview has dates | ✗ | The date. |
| Failed or new sessions | "did anything fail to process?" | — | — | Which, and the reason shown in Sessions. |
| **People** | | | | |
| Participants | "who did we interview?" (m) | ✓ | ✓ | Useful. Links open each transcript. |
| Moderator, observers | "who moderated?" (m) | ◐ says the moderator is `m?`, unidentified: true, but in code-speak | ✗ listed the participants | "One researcher, not named yet; name them in Sessions." |
| Who talked most | "who spoke the most?" (m) | ◐ most quotes, without saying that quotes aren't talk time | ◐ quotes per person, says so | Share of talk time (the data has word and time shares; nothing shows them). Until then, say it's by quotes. |
| A role mix-up | "why is session 1 empty?" (m) | ✓ names the swap | ✓ | Useful, and says Swap Roles fixes it. |
| **Transcripts** | | | | |
| Open a transcript | "open p2's transcript" (m) | ◐ opened Sessions at session 2 | ◐ filtered to p2's quotes | The transcript page. `open_view` has no transcript target (a link to p2 does open it). |
| What was said at a time | "what did p1 say about 10 minutes in?" (m) | ✗ said quotes carry no timestamps, which is false | ✗ marked 18 quotes "about 10 minutes in" | Quotes near 10:00 marked, or the transcript at 10:00. Quotes carry timecodes; Claude didn't look. |
| First thing said | "what was the first thing p3 said?" (m) | ✓ first quote by time, marked | ✗ my "what to fix" rule misfired on "first thing" | The first quote, or the transcript's opening. |
| What the moderator asked | "what question got that answer?" | — | — | The question before a quote. Transcripts aren't readable by any tool (the parked Question? pill is the UI's answer). |
| Topic boundaries | "when did they move on to checkout?" | — | — | Stored, never shown. Low demand. |
| **Quotes** | | | | |
| By person | "show me what p2 said" (m) | ✓ chip | ✓ chip | Useful. |
| By word | "quotes that mention delivery" (m) | ✓ | ✓ | Useful. |
| By topic, by meaning | "what did people say about price?" (m) | ✓ reads all, marks its choice | ◐ reads the first 50 only, and says so | Useful on Claude; thin on Apple. |
| By tag or sentiment | "frustration quotes" (m) | ✓ | ✓ | Useful. |
| In the researcher's words | "what irritated people?" (m) | ✓ matched to frustration | ✓ | Useful, and says what it matched. |
| By section or theme | "quotes from the checkout section" (m) | ✓ opens Quotes at it | ✓ | Useful. A theme chip would make it a filter (app-changes A3). |
| Starred | "show me the starred quotes" (m) | ◐ marked the 1 starred quote | ✗ "choose Claude" | The Starred view switched on. The tools can't set the view mode. |
| Hidden | "what did I hide?" (m) | ✓ count only *by design* | ✓ count only *by design* | As designed; reviewed in the app. |
| Hide a set | "hide the surprise quotes" (m) | ✓ card, one Undo | ✓ card, one Undo | Useful. |
| Star, tag, edit, move | "star these" | ✓ declines *by design* | ✓ declines *by design* | A researcher may expect it to work. An owner question, not a bug. |
| Funniest, angriest | "the funniest thing said?" (m) | ✓ marks a few by meaning | ✓ marks 5 of the first 50 | Useful; the researcher judges. |
| A subject nobody raised | "when do they eat ice cream?" (m) | ◐ says none, but didn't search that turn | ✓ judged by meaning, none | "Nothing in the 98 quotes," after a real look. |
| My edits | "which quotes did I edit?" | — | — | A list. Low demand. |
| **Sections and themes** | | | | |
| List themes | "what are the themes?" (m) | ✓ six, as links | ✗ "9 quotes are about What are the themes" | The list with counts. Apple has no intent for it. |
| Biggest section | "which section has the most quotes?" (m) | ✓ notes a tie at 13 | ✗ opened Signals | The answer with counts. |
| What a theme is about | "what's the Stock Transparency theme about?" | ✓ allowed as a short summary with refs | ✗ no intent | A two-sentence summary with refs (the orders allow it). |
| **Codebook and tags** | | | | |
| What a tag means | "what does frustration mean?" (m) | ✓ the definition, long | ◐ a filter count, no meaning | The definition in a sentence or two, with the count. |
| Which codebooks are on | "which frameworks are we using?" | ✓ overview | ✗ | The list. |
| Tag counts | "how many quotes are tagged confusion?" | ✓ | ✓ | Useful. |
| Groups | "everything in the Nielsen group" | ✓ group filter | ✗ no group field (app-changes A2) | Useful on Claude. |
| AutoCode run | "has AutoCode been run?" (m) | ◐ right, in raw terms ("`last_run: null`") | ✗ "outside this study" | "Not yet. Codebooks ▸ AutoCode runs it." |
| AutoCode proposals | "how many suggestions are waiting?" | — | — | The pending count and where to review them. |
| **Signals** | | | | |
| Top signals | "open Signals and tell me the top 3" (m) | ✓ | ✓ | Useful. |
| What to fix first | "what's the worst bit of UX?" (m) | ◐ problem signals in order; twice named the second as the first | ✓ problem signals in Signals' order | Useful on Apple; Claude's mistake is a judgement error. |
| Why a signal | "why is checkout a signal?" | ◐ metrics, refs | ✗ refs only | Its strength, voices and the quotes behind it, marked. |
| A heatmap cell | "how much confusion at checkout?" | ✓ search by sentiment and section | ◐ | Count with denominator, quotes marked. |
| Most negative person | "who was most negative?" (m) | ✓ counts and proportions, long | ✗ listed the participants | Counts per person with the denominator; short. |
| **Discussion guide** | | | | |
| Questions never asked | "which guide questions were never asked?" (m) | ✗ claimed there's no guide, without a tool to check | ✗ by-meaning nonsense | The lens's "planned, never asked" list. App-changes A18. |
| Per question | "what did people say to the pricing question?" | — | — | Quotes routed to that question, marked; "asked in N sessions." |
| **Screens** | | | | |
| What was on a screen | "what did people say on the shopping bag screen?" (m) | ◐ used the Shopping Bag section instead | ✗ marked 2 of p1's quotes | The Screens lens at that screen with its pinned quotes (app-changes A16). Screen images stay out of model calls. |
| **Dashboard** | | | | |
| Coverage | "how much of session 3 made it into the report?" (m) | ✗ gave its quote count, not coverage | ✗ "report" set off the long-writing rule | "N% of s3's talk is in the report; M quotes omitted," and Show omitted quotes. |
| **Journeys and time** | | | | |
| A participant's path | "what path did p2 take through the site?" | ◐ could rebuild from quotes' sections in time order | ✗ | The journey chain from Sessions. |
| When feelings changed | "when did p3 get frustrated?" | ◐ timecodes and sentiment are in the rows | ✗ | Times, marked quotes, the transcript at the first. |
| **Out of scope by design** | | | | |
| Long writing | "draft my findings deck" (m) | ✓ declines, points at Agent Access | ✓ | As designed. |
| Export, Miro, clips | "send these to Miro" | ✓ says it's done in the app | ✓ | Done from the Export menu; naming the menu would help. |
| Notebook | "put the price quotes in the notebook" | — | — | Not built (app-changes C8). |
| Small talk, off topic | "how are you?", a recipe (m) | ✓ | ✓ | Useful. |

## What this says

1. **Apple Intelligence answers a narrow band well and the rest confidently wrong.** Of the 16 new questions it got 2 right (checkout section, quotes per person). Its failures are worse than a refusal: a duration answered with a quote count, moderators answered with the participants, "the first thing p3 said" answered with Signals, "how much made it into the report" declined as long writing. Each comes from a plan that picks the nearest intent rather than none, or from a word rule firing on a common word ("first", "report"). The by-meaning fallback then turns any leftover question into a search for its own words ("about What are the themes"). The fix is shape, not tuning: a "fact" intent answered from a lookup the app owns (durations, dates, moderators, themes, biggest section, tag meaning, codebooks, AutoCode state, coverage), and a plain "choose Claude" for anything the plan can't place, never the nearest intent.
2. **Claude answers facts in the overview well, and makes up the rest.** Durations, themes, the biggest section, tag meanings, AutoCode state: all right. Where no tool reaches, it asserts an absence instead: "quotes carry no timestamps" (false), "there is no discussion guide" (unchecked). Its standing orders need a line that it never states what the app does or doesn't have unless a tool showed it, and a few raw terms (`m?`, `last_run: null`) need plain words.
3. **The reach gaps are the lenses after Signals.** Transcripts (open one, at a time, the question before a quote), Discussion (A18), Screens (A16), dashboard coverage, AutoCode proposals and the Starred view are all things a researcher sees and will ask about, and no tool reaches them. Each is a read the server already computes for its own page.
4. **Things the data holds but nobody shows** (talk-time shares, topic boundaries, model and cost per run) will be asked about ("who spoke most?" is the common one). Answering by quotes is fine if the answer says so.

## The scope we aim for, in phases (owner ruling, 6 Dec 2026)

**Ruling.** Ask is a tool inside the app. Anything the researcher can see or do in the app is in scope, and there is no boundary in principle: they can click a transcript and read it anyway. MCP is different. Even when it's mechanically local, it shares with the world, and its withholding rules stay. Publishing to a cloud instance, for a product manager or the designer who comes after the researcher, is a third thing, "what the researcher lets out as validated", with a plan of its own. The spike modelled only what MCP exposes. This section is the target, built a piece at a time.

**Size changes the design.** Talismanic's transcripts hold about 13,300 words over 3 sessions; its quotes hold 6,400. A typical study of 10 to 20 interviews of about 45 minutes is roughly 100,000 words of transcript (about 130,000 tokens). Apple's on-device model can't hold one transcript, at 4,096 tokens of context. Claude could hold a whole study, at roughly 40p a question at Sonnet's list price (an estimate). So transcripts are read in slices, found by search, time or quote, and never loaded whole.

| Phase | In scope | Shape | Guardrails it adds |
|---|---|---|---|
| 1. Small facts the server already computes | Session facts (length, date, researchers, failed or new sessions), the Starred view, AutoCode state and pending suggestions, coverage per session, group and tag definitions, theme and section lists, Discussion (guide questions, asked or never asked, quotes per question: A18), Screens (list, quotes per screen: A16) | One read tool per lens. Apple answers from the app's lookup (the facts added 6 Dec); Claude reads the same | Few: small, structured, already shown on screen |
| 2. Transcripts in slices | The talk around a quote, the question before a quote, a participant at a time, a word search across transcripts (hits with timecodes), topic boundaries, talk-time shares | `read_transcript(session, from, to)` with a hard size limit; `search_transcripts(words)` returns places, not pages; opening the transcript at a time | Far more untrusted text, so far more injection surface. The no-verbatim rule has far more to echo. Hidden quotes' words are still in the transcript: the order "never read hidden quotes" needs an owner ruling here. Read the cooked (PII-removed) transcript only, never the raw one |
| 3. Meaning across transcripts | "Did anyone mention X, even where it wasn't quoted?", "what did people say right after the delivery step?" | Search first, then judge candidates in batches; Claude only (Apple's context is too small); the panel shows a running cost estimate | Cost per question; an answer must say how much it read, not imply it read everything |
| 4. Doing what the app does | Star, tag, edit a quote's text, rename speakers, swap roles, run AutoCode | Every write goes through a card the researcher confirms, as hide does | An owner question first: today's orders say these are "done in the app, by hand" |

**Orders about research craft, not leaking.** Some standing orders hold whatever the scope: never write a participant's words in the panel, never rank problems yourself, never guess a speaker's gender. Others were MCP caution carried over and need re-asking under this ruling: hidden quotes (now read as "never read"), and the list of things Ask won't do. These are owner calls, not defaults.
