# Prompt ledger: wordings and input changes tried, kept and not kept

Opened 14 Dec 2026. One list of what has been tried on the LLM prompts, on the text handed to the model and on checks of the reply, with the measurement and the outcome, so that an idea that failed is not tried again by someone who did not see it fail. **Read it before rewording a prompt; add an entry for every wording you test, kept or not.**

Every claim is labelled **measured** (counted for this file from saved model replies, and repeatable from them without a new call) or **reported** (taken from another round's write-up and not re-counted here). Costs are estimates from token counts. Most figures are one run per model. The lab report treats a difference under about 5 points between two runs of one prompt as noise, and a model's count of quotes moves by more than that.

Where the rest lives: the text of each retired prompt version is in `bristlenose/llm/prompts-archive/` (text only, no analysis). A round's own account stays with the experiment that ran it (`experiments/quote-prompt-lab/REPORT-2026-12-14.md`, `experiments/signal-highlight-lab/`, `experiments/discussion-prompt-eval/`). Model replies hold participants' words and are kept in the private runs directory, never here.

## Scoreboard

### Not kept

| What was tried | Where | Outcome | The figure that decided it | Basis |
|---|---|---|---|---|
| A length range for quotes: "most quotes come out between 20 and 120 words, split where the reasoning turns" | quote extraction 0.3.0, 0.4.0, 0.5.0 | Removed in 0.6.0 | Sonnet 5.5 holds to it as a cap on a quote's length: 1 of 88 quotes passes 120 words under 0.3.0, 9 of 119 under 0.4.0 and 1 of 139 under 0.5.0, against 8% to 18% in six runs without it. The other three models pass 120 words in 9% to 15% of quotes with it and 3% to 15% without. What the cap cost in words kept depended on the rest of the prompt: Sonnet 5.5 kept 50% under 0.3.0 (the odd one out in 43 rows), 71% under 0.4.0 and 83% under 0.5.0, all three with the range, and 77% once rule 7 was rewritten without it | lengths measured: the lab's saved replies, four English samples (two of the six runs without it cover three). Shares kept reported: lab report, results table |
| "The two should be about the same length" (a quote's text against its excerpt) | quote extraction 0.4.0, rule 9 | Replaced in 0.6.0 by a statement that can be checked word by word | Quotes with words cut and no mark, Sonnet 5.5, tal-s1 and tal-s2: 14 of 22 and 4 of 16 with the vague sentence, 4 of 21 and 1 of 27 with the checkable one, at the same cost | reported: lab report, finding 3 |
| The 0.5.0 restructure (a closed list of allowed edits, output fields defined once, one worked example), as 0.5.0 and 0.6.0-c | quote extraction | Not shipped (owner, 14 Dec 2026) | No unmarked cuts on Sonnet 5.5, but 1.7 times the cost through thinking, Sonnet 4.6 the odd one out in 26 to 30 rows, a reply that stopped early with no error about once in 6 to 8 runs, and affordable only with a per-model client setting | reported: lab report, Decision and Thinking test |
| Thinking off for Sonnet 5.5, to halve its cost | client setting, coupled to the prompt | Not adopted | With the shipped 0.6.0: 17 of 47 quotes with words cut and no mark, against 2 of 136 with thinking on. A setting that suits one prompt breaks another | reported: lab report, Thinking test |
| Effort low or medium on Sonnet 5.5 | client setting | Closed | Quotes per interview fall to 3 to 12, from 20 to 26 | reported: lab report |
| A length rule tuned on a cheaper model | signal elaboration | Retuned on the model that ships | Told "at most 5 words and a quarter", Haiku 4.5 returned a median of 8 words and Sonnet 4.6 returned 5 | reported: `bristlenose/llm/gotchas.md`, 30 Oct 2026 |
| A worked JSON example with literal braces | classify-turns 1.1.0 | The proposed version never ran; write the example in words | 22 of 22 sessions failed before anything was sent (`str.format`) | reported: `bristlenose/llm/gotchas.md`, 27 Nov 2026 |
| **An exception in rule 3 for a brief acknowledgement from the researcher** | quote extraction 0.6.0 | **Not kept (14 Dec 2026)** | Brief asides carried through did not rise on the Claude models (5 to 5, and 3 or 4 to 4, of 10); five longer researcher turns were run across where none had been; words cut with no mark rose | measured: entry below |
| A rule for the Discussion lens's short labels (`terse`, `nav`, `heading`): a noun phrase, or a question only when the whole question fits; shorthand allowed but grammatical; a shorter topic name rather than a squeezed sentence | discussion classify-turns, consolidate, parse-guide (proposed 1.2.0, 1.1.0, 1.2.0) | **Not kept (owner, 23 Dec 2026)**; the mid-word cuts it was meant to stop are fixed in code instead | Labels cut at 30 characters: 1 and 6 in two runs of the shipped prompts, 2 with the rule, 8 with a first wording that put grammar first. Broken labels by the owner's line: 2–3 and 2 shipped, 1 with the rule. Inside one prompt's run-to-run spread | measured: entry below |

### Measured, not built

| What was tried | Where | Result | Basis |
|---|---|---|---|
| The brief aside taken out of the transcript and the participant's lines joined, wording unchanged | the transcript handed to quote extraction | Every model carries the quote through at 8 or 9 of the 10 places (from 0 to 5); no longer researcher turn crossed; no rise in unmarked cuts. The rule that picked the asides is not safe on its own: in a second study 7 of the researcher's 20 such lines are questions or prompts. A narrower rule takes out none of those and reaches 20 of the IKEA sessions' 30 asides; it has been counted, not run | measured: two entries below |
| A sentence appended to the quote-extraction system prompt when the interface is not English: write each `researcher_context` in the interface language, never translate the quotes, keep every other field's values | quote extraction 0.6.0 (`quote_context_steer`) | Lead-ins follow the interface (27 of 27 Spanish with it, 16 of 16 English without); no quote translated, including a German interface on an English interview; no malformed reply in 18 calls. Kept: committed 15 Dec 2026 (owner) | measured: entry below |
| A check on a quote-extraction reply: flag it when its last quote sits before a set share of the participant's words | the reply to each call | Any share from 50% to 90% flags the three replies on file that fall far short and none of 414 others (the lab's samples, and whole sessions of 500 words or more). It needs a floor on session length, and it has to count the participant's words, not all words | measured: entry below |

## The researcher's brief aside: one thought comes out as two quotes

In a moderated session the researcher says "Okay." or "Mm-hmm." while the participant is in the middle of a thought. The transcript gives that word a line of its own, and rule 3 of quote extraction ends: "A quote never joins speech from two separate turns: where the researcher speaks in between, or the participant starts a new turn, start a new quote." So one thought can come out as two quotes.

The measure, used for the entries in this section. Samples: the two IKEA interviews, tal-s1 and tal-s2 (public test data; tal-s2 capped at 3,300 words), as the lab's working transcripts. Models: Sonnet 4.6, Sonnet 5.5, Gemini 4 Hydrogen, ChatGPT 6.1. Base prompt: the lab's 0.6.0-b text, which the shipped 0.6.0 matches apart from one stray clause in rule 9. A **place** is a break between two lines of the same participant. The two interviews hold 107 of them:

- 10 **brief asides**: the researcher says one to three words between the two lines ("Oh, interesting. Okay.", "Interesting.", "That's the thing.", "Yeah.", "Okay.", "I'm sorry.", "Mm-hmm.", "Hmm.", "Okay.", "I see.")
- 4 where the researcher says four to seven words
- 50 where the researcher says eight words or more
- 43 **plain line breaks**: nothing is said between the two lines

A quote **runs across** a place when at least two of its kept words sit before the break and two after. Scored by word position on the transcript the model was given (`rule3_score.py` and `joined_score.py`, with the result files, in `trial-runs/quote-prompt-precheck-f52/`, which is local and not in git).

Before either change (measured, one run each; Sonnet 5.5 has a repeat):

| | brief asides, of 10 | 4 to 7 words, of 4 | 8+ words, of 50 | plain line breaks, of 43 |
|---|---|---|---|---|
| Sonnet 4.6 | 5 | 2 | 0 | 19 |
| Sonnet 5.5 | 3 and 4 | 0 and 0 | 0 and 0 | 17 and 14 |
| Gemini | 0 | 0 | 0 | 0 |
| ChatGPT | 1 | 0 | 0 | 11 |

The Claude models already run a quote across a brief aside about as often as across a plain line break (3 to 5 in 10, against 14 to 19 in 43). For them the researcher's "Okay." is not a special barrier: the line break is. Sonnet 4.6's 2 of 4 are "Hang on. You go around some door." and one real question, "How many tokens do you have?", so under the unchanged wording a quote ran across a short real question once in these five runs.

### The same counts under 0.3.0: neither complaint is new in 0.6.0 (14 Dec 2026)

The question, asked before a release: did 0.6.0 bring in the split thoughts, or the researcher's words quoted as the participant's? The lab's grid holds one run per model of 0.3.0, the prompt 0.6.0 replaced (the lab's `p030.md` is the archived text), on the same two interviews. 0.3.0, then 0.6.0-b (measured; `v3_vs_v6_score.py`, same folder):

| | brief asides, of 10 | 8+ words, of 50 | researcher's words quoted as the participant's, of 57 | words cut with no mark | quotes | share of participant words kept |
|---|---|---|---|---|---|---|
| Sonnet 4.6 | 7, then 5 | 2, then 0 | 6, then 6 | 77, then 5 | 39, then 43 | 67%, then 70% |
| Sonnet 5.5 | 7, then 3 and 4 | 5, then 0 and 0 | 0, then 6 and 0 | 681, then 4 and 0 | 29, then 48 and 47 | 45%, then 66% and 62% |
| Gemini | 0, then 0 | 0, then 0 | 0, then 0 | 2, then 0 | 50, then 61 | 61%, then 66% |
| ChatGPT | 0, then 1 | 0, then 0 | 2, then 0 | 1, then 0 | 56, then 70 | 78%, then 82% |

1. **The split thought is older than 0.6.0.** Under 0.3.0 the Claude models carried a quote through 7 of the 10 brief asides, and also ran one across a researcher turn of eight words or more 2 and 5 times. Under 0.6.0-b they cross no such turn in three runs and carry 3 to 5 of the 10. Gemini and ChatGPT carried none under 0.3.0 and one between them under 0.6.0-b. The two counts fell together on the Claude models. 0.3.0 does not have the sentence in rule 3 that forbids joining two turns and 0.6.0-b does, but the two prompts differ in other ways too, so this does not show the sentence did it.
2. **The researcher's words inside a participant's line are quoted as rarely under both.** The 57 are the five phrases in tal-s2 labelled by hand. No run under either prompt quotes more than 6 of them as the participant's.
3. Words cut with no mark fell on every model, and the share of the participant's words kept rose on every model.

One run per model and prompt, so read the direction and not the size.

### Tried and not kept: an exception in rule 3 for a brief acknowledgement (14 Dec 2026)

The sentence, added at the end of rule 3:

> The one exception is a bare acknowledgement or nudge from the researcher in the middle of an answer ("uh huh", "okay", "I see", "go on"): it does not end the participant's turn, so carry the quote on through it and leave the researcher's words out.

Eight runs, $0.83 by estimate. Before, then with the sentence (measured):

| | brief asides, of 10 | 8+ words, of 50 | words cut with no mark | quotes |
|---|---|---|---|---|
| Sonnet 4.6 | 5, then 5 | 0, then 1 | 5, then 11 | 43, then 46 |
| Sonnet 5.5 | 3 and 4, then 4 | 0 and 0, then 3 | 4 and 0, then 53 | 48 and 47, then 38 |
| Gemini | 0, then 0 | 0, then 0 | 0, then 1 | 61, then 47 |
| ChatGPT | 1, then 3 | 0, then 1 | 0, then 0 | 70, then 68 |

Why it was not kept:

1. **It did not move the models it was written for.** The Claude models carried the same number of brief asides as before; only ChatGPT moved, by two.
2. **It joined answers across real questions.** Five researcher turns of eight words or more were run across, by three of the four models. Four are questions or prompts to the participant (two open with "Okay." or "Mm.", which may be what the exception caught); the fifth is set-up chatter. In the nine model runs without the sentence (five before, four in the next entry) no such turn was crossed.
3. **More words went missing with no mark** on both Claude models. Sonnet 5.5's 53 include 31 in a single quote, so read it as a warning from one run, not a rate.

What it does not show: Gemini's fall from 61 quotes to 47 and its 8 plain line breaks crossed cannot be put down to the sentence, because Gemini moved as far in the next entry, where the wording was not changed (61 to 43 quotes, 0 to 16 plain line breaks).

**A reworded version of the same exception is the same experiment.** Naming kinds of researcher speech for the model to ignore widens what it treats as ignorable, and a real question that opens with "Okay." is the first casualty. An earlier count in the working notes, "0 of 14 brief asides crossed by the three newer models", was wrong: it matched on quoted excerpts, which missed real cases and counted lines beyond the 3,300 words the models were given. Count by word position on the transcript the model saw.

### Measured, not built: the brief aside taken out of the transcript (14 Dec 2026)

The wording is the unchanged 0.6.0-b. The only change is in the transcript handed to the model: each of the 10 brief asides is removed, and the participant's lines either side are joined into one line under the first line's timecode. The participant's words are the same, in the same order (2,185 and 1,846 words, checked). Eight runs, $0.76 by estimate. Before, then with the lines joined (measured):

| | the 10 places, carried through | 8+ words, of 50 | words cut with no mark | quotes | share of participant words kept |
|---|---|---|---|---|---|
| Sonnet 4.6 | 5, then 8 | 0, then 0 | 5, then 2 | 43, then 43 | 70%, then 69% |
| Sonnet 5.5 | 3 and 4, then 8 | 0 and 0, then 0 | 4 and 0, then 1 | 48 and 47, then 44 | 66% and 62%, then 62% |
| Gemini | 0, then 8 | 0, then 0 | 0, then 1 | 61, then 43 | 66%, then 64% |
| ChatGPT | 1, then 9 | 0, then 0 | 0, then 0 | 70, then 67 | 82%, then 80% |

Seven of the ten places are carried through by all four models and one more by three. At "I'm sorry." no model carries on, before or after: the talk either side is off-task chatter with no thought running through it. At "Mm-hmm." two do, and both quotes end two words past the join. Where the participant's sentence runs straight through the aside ("I could have", "Interesting.", "search for crock pot"), three models mended the grammar across the join with a bracketed word, as rule 4 allows.

What it does not show:

1. **One run per model, and the models' habits at a line break vary more between runs than this change moved anything else.** With the wording unchanged, Gemini went from no quote spanning two lines (of 61) to 12 of 43, and ChatGPT from 11 of 70 to none of 67. In that ChatGPT run every quote stayed inside one line, and it still carried 9 of the 10 places, because the places were now inside a line.
2. **How safe the rule for picking an aside is.** The asides were taken out by rule: one to three words from the researcher between two lines of the same participant. Two counts bear on it (measured). In the lab's five samples, none of the 11 such runs holds a question mark, and 3 of the 7 runs of four to seven words do ("How many tokens do you have?"). In the Teams transcript of a Talismanic session (public test data), where the speaker of every turn is known, 49 of the researcher's 107 turns are one to three words, all 49 sit between two turns of the participant, and none holds a question mark ("Okay." nine times, then "Mm.", "Mhm.", "Yeah." and the like, two cut-off starts and one "Yes, that's fine."); 4 of the 17 turns of four to seven words do. That is one researcher, in English. A one-word question ("Why?") would be taken out by the same rule and these samples hold none. A count over every moderated session on disk, the same day, found the questions they lack: the next entry.
3. **Researcher's words that the transcript puts inside the participant's line.** tal-s2 has 57 such words in five phrases (labelled by hand). Joining lines does nothing for them: two of the Claude runs still quote six of those words as the participant's, as before. That half is a matter for the speaker step.
4. **Where it would go in the product.** Whether the join happens only in the text shown to the model or in the transcript itself, and what a joined quote does to timecodes and to the transcript page, is not designed.

**The line structure of the transcript decides where a quote ends, more than the rule's wording does.** A change to what the model is shown moved every model the same way in one run; a change to the wording moved one model and did harm on three.

### The rule for picking an aside, counted on every moderated session on disk (14 Dec 2026)

Free: transcripts only, no model call. The rule the trial used takes out a run of researcher lines of one to three words in all that sits between two lines of the same participant. Counted over the pipeline's own transcripts, one per recording: 31 moderated sessions in English from four studies (measured; `short_lines_score.py`, same folder). Three of the studies are private, so their lines are counted and sorted here and never quoted.

| Study | sessions | participant words | researcher lines | runs the rule takes out | of those, with a question mark | runs of four to seven words | of those, with a question mark |
|---|---|---|---|---|---|---|---|
| The IKEA sessions (Talismanic, public) | 3 | 8,410 | 165 | 30 | 0 | 12 | 3 |
| One private IKEA session | 1 | 2,538 | 9 | 1 | 0 | 1 | 1 |
| A private study of 20 interviews | 20 | 58,391 | 669 | 20 | 6 | 48 | 28 |
| A private study of 7 sessions | 7 | 4,454 | 75 | 0 | 0 | 2 | 2 |
| All | 31 | 73,793 | 918 | 51 | 6 | 63 | 34 |

1. **The rule is not safe on its own.** In the 20-interview study, 7 of the 20 runs it would take out are the researcher asking for the next answer: 6 short questions with a question mark and one leading statement with none. The other 13 are reactions, echoes of the participant's word and agreement. Joining the participant's lines across any of the 7 would present an answer as if nothing had prompted it. The IKEA sessions hid this because that researcher's short lines are acknowledgements: 24 of the 30 are made only of "okay", "yeah", "yes", "right", "hmm", "mm-hmm", "I see", "great" and "um", and the other six are "Oh, interesting. Okay.", "Interesting.", "That's the thing.", "I'm sorry.", "Life hack." and "Drying matte beige.".
2. **"And no question mark" removes most of the risk in English, not all of it.** It leaves 45 runs, one of them the leading statement. It costs nothing here in the other direction: all six runs with a question mark ask the participant for something.
3. **A short researcher line can also be an answer.** 8 of the 51 runs follow a participant line that ends in a question mark. In the IKEA sessions that is 5 of 30: three are the researcher answering a practical question during set-up ("Do I allow?", "Um, yes.") and two follow a rhetorical question. A join there stitches the participant's question to what they said after the answer.
4. **How many asides a session holds depends on the researcher and on who transcribed it.** The IKEA sessions hold 5, 9 and 16. In the 20-interview study 12 sessions hold none and none holds more than 5; the 7-session study holds none. Session 3 of the IKEA set is on disk in three transcriptions: 16 runs in the pipeline's transcript, 5 in a second pipeline run that split the speakers differently, and 49 in the Teams transcript of the same meeting.
5. **Counting words by spaces fails in a language written without them.** In the two Japanese demo sessions (fictional) all 21 of the researcher's lines count as one to three words, at a median of about 20 characters a line and up to 40. 19 of them sit between two lines of the participant, 17 end as a question, and none carries a question mark. The rule would take out nearly every question in the session and the question-mark test would not stop it. In the two Spanish demo sessions (fictional) the rule finds two runs: an acknowledgement, and a three-word question that the question-mark test keeps.
6. Runs of four to seven words carry a question mark more often than not (34 of 63), so three words is not a limit to stretch.
7. **A narrower rule takes out no question on file, and reaches fewer asides.** The rule: the run is made only of the nine acknowledgements listed in 1, holds no question mark, does not follow a participant line that ends in one, and the text has spaces. By count it picks 20 of the 30 runs in the IKEA sessions (6 of the trial's 10 places), none of the 21 in the other three studies, and none of the 7 prompts. It is also a list of spellings. The Teams transcript of session 3 spells its acknowledgements "Mm.", "Mhm.", "Mmh.", "OK." and "Ohh." as well as "Okay." and "Yeah.", and the same list picks 16 of its 49.

What it does not show: every question found comes from one study, and how many researchers the four studies have was not counted. The sorting of that study's 20 runs into question, prompt and reaction is one reading, not a second coder's. The 10 oral-history interviews (FOSSDA) hold one such run in 49,064 participant words and were left out, as were the generated stress fixtures. The narrower rule has been counted, not run: what the models do when 6 of the 10 places are joined and 4 are left has not been measured.

**A rule tuned on one researcher's sessions measures that researcher.** The IKEA moderator never asks a question in three words; another study's does, one time in three.

## A reply that stops early

### Measured, not built: a check on where the last quote sits (14 Dec 2026)

The failure is a quote-extraction reply that covers only the first part of the session, with a normal finish and no error. The lab saw it on Sonnet 5.5 and proposed a check: flag a reply whose last quote ends before 85% of the participant's words (lab report, open item 3, which asks for it to be measured on the participant's words before it is built). This is that measurement. Free: saved replies only (`early_stop_score.py`, same folder).

Two sets of replies:

- **208 lab-style replies with quotes**, on the lab's five samples: its grid (163), its thinking and effort runs (15) and three smaller trials (30). Sonnet 4.6 46, Sonnet 5.5 80, Gemini 36, ChatGPT 46. The last quote is placed two ways. By word: the last of the participant's words the reply kept, aligned on the transcript the model was given. By line: the participant's words in lines that start at or before the last quote's start timecode, which is what the pipeline can compute, since a quote carries the timecode of the line it starts in.
- **283 whole-session replies** kept on disk by 82 pipeline runs: 47 recordings, 11 models, prompt versions 0.1.0 to 0.4.0 (222 on 0.3.0), placed by line. They end where a session really ends; three of the lab's five samples are cut at 3,300 words, mid-interview. 209 are from sessions of 500 participant words or more, 54 from shorter ones, and 20 from four short Japanese test sessions (513 to 977 characters), which are counted in characters.

What was found (measured):

1. **Three replies fall far short, all on Sonnet 5.5, none on 0.6.0-b.** Two stopped early with thinking on: a draft of 0.5.0 (4 quotes from 23,913 output tokens, the last at 13% of the participant's words) and the repeat run of 0.6.0-c (7 quotes from 11,587 tokens, at 24%). The third is a thin reply at effort medium (0.6.0-c, 3 quotes from 1,550 tokens, at 44%). Between 1,301 and 2,113 of the participant's words follow the last quote's line.
2. **Among the lab-style replies and the whole sessions of 500 words or more, no other reply sits under 82%.** By word, the next lowest lab-style replies are at 82% and 91.5% (0.6.0-c at effort low and medium, 4 and 9 quotes in all), and every other one is at 99.0% or more, the 34 on 0.6.0-b included. By line, the lowest whole-session reply from a session of 500 words or more is at 93.8%.
3. **Replies flagged at each threshold, by line:**

| Last quote before | the 3 that fall short | the other 205 lab-style | 209 whole-session, 500 words or more | 20 Japanese | 54 whole-session, under 500 words |
|---|---|---|---|---|---|
| 50% | 3 | 0 | 0 | 0 | 6 |
| 60% to 80% | 3 | 0 | 0 | 0 | 8 |
| 85% or 90% | 3 | 0 | 0 | 1 | 8 |
| 95% | 3 | 10 | 4 | 2 | 9 |

So the lab's 85% holds for sessions of ordinary length counted in words: it flags the three and none of 414. At 80% nothing over 500 words or characters is flagged; at 85% one Japanese test session is (4 below). At 95% it starts to flag good replies: 8 of the 10 lab-style ones are a last quote that starts in one line and runs into the next (93.8% by line, 99.9% by word).

4. **It needs a floor on session length.** The 8 flagged from short sessions are all sessions of 28 to 96 participant words with one quote each. The one Japanese reply flagged at 85% has nine quotes and 117 of 776 characters after its last quote's line; the same recording's eight other replies reach the last line.
5. **It has to count the participant's words.** Counted on all words, 9 whole-session replies from two recordings read 7% and 21% and are flagged at every threshold. Counted on the participant's words they read 97% and 100%. Both are oral-history sessions (FOSSDA) in which the speaker who talks most carries the researcher's code, 11,287 of 12,014 words in one and 2,960 of 3,515 in the other, so nearly every word after the last quote is in lines labelled as the researcher's.
6. **A count of the words left over separates as well as a share, and needs no floor.** "More than 400 of the participant's words after the last quote's line" flags the three and none of the other 488 replies: the most any of them leaves is 367. A session counted in characters would need a figure of its own.

What it does not show:

1. **Three replies are the whole sample of the failure**, all one model, all under 45%. No reply that stopped at 70% is on file, so nothing here says how late a stop can be and still be caught. The rate on 0.6.0-b is known only as none in 34 replies.
2. **By line means to the nearest line.** A reply that stops inside a long line is credited with the whole line. In the 26 recordings behind the whole-session replies of 500 words or more, the participant's longest line holds a median 14% of their words, 52% at the 90th percentile and 57% at most. In the lab-style replies the two placings differ by more than 5 points in 9 of 208, and by 9.4 at most. A quote's end timecode is no better a guide: the thin reply at 82% by word reads 100% by its end timecode.
3. **A reply with no quotes has no last quote.** Three sessions on disk with participant speech have a call that finished normally and no quote in the saved result (two Japanese demo sessions under 0.1.1, one Spanish demo session under 0.3.0). The check as worded says nothing about them.
4. **A session split into chunks.** The pipeline re-runs a session in chunks when a reply hits the output cap (2 of the 283). A position taken over the whole session then sees only the last chunk, so the check belongs on each call's reply.
5. **A thin reply is a different failure.** At effort low and medium Sonnet 5.5 returned 3 to 12 quotes a sample. Of those six replies the check at 85% catches one by line and two by word.
6. What the pipeline does when the check trips (retry, warn or stop) is not decided, and nothing is built.

**Count the participant's words, not all words, and give the check a floor.** On file, a reply that fell short sits under 45%, and a good one from a session of ordinary length never under 82%.

## Lead-ins in the interface language

### Measured: the interface-language sentence (8 and 15 Dec 2026)

**Wording**, appended to quote extraction's system prompt only when the interface is not English (`_QUOTE_CONTEXT_STEER` in `bristlenose/llm/output_language.py`): "Write each researcher_context in {language} ({code}). Do not translate or alter the quotes themselves: a quote stays exactly as the participant said it, in the language they spoke. Every other field keeps the exact values the instructions above give." It is not the other stages' sentence (`_STEER`), which asks for every generated label in the language and would invite the model to translate the fixed values the code validates against.

**15 Dec, prompt 0.6.0, `claude-sonnet-4-6` (the shipped Claude default), quote extraction only, $1.39 estimated.** Escuela demo session 1 with a Spanish interface, 6 calls with the sentence and 6 without; Talismanic session 1 (public test data) with a German interface and the sentence, 3 calls, and with an English interface (no sentence sent), 3 calls. Measured from the saved replies: no reply in the wrong shape in 18; every excerpt matches its transcript (209 of 209); topic labels, quote types and sentiments identical between the Spanish arms; lead-ins 27 of 27 Spanish with the sentence ("Cuando se le preguntó cómo se había sentido con el sacrificio económico de su familia"), 16 of 16 English without; on Talismanic every quote stayed English under the German interface, and one card in about sixteen had a lead-in in both arms, the same question ("Auf die Frage, ob der Begriff „Shopping Bag" …" and "When asked if 'shopping bag' is a normal term …").

**Reported, 8 Dec, prompt 0.3.0, six full runs ($1.25 estimated):** lead-ins in the interface language 54 of 54 on Claude and ChatGPT, Spanish and Japanese; quotes verbatim 104 of 104; Claude on Spanish returned 3 of 6 replies in the wrong shape. The 15 Dec Spanish arms, with and without the sentence, returned none, so those failures were not the sentence's doing.

**What it does not show:** one Spanish session and one English session, one model; no Japanese at 0.6.0; ChatGPT's current default already writes Spanish lead-ins unasked, so there the sentence changes nothing. That Talismanic session 1 gets almost no lead-ins at 0.6.0 on Sonnet 4.6 (it had 8 of 14 on 11 Dec, with Sonnet 5.5 and prompt 0.3.0) is a question for the quote prompt, not for this sentence. Full account: `docs/research/non-english-data-side-2026-12.md` §7.

**Lesson:** when a change only fires for one setting, the control is the same input with that setting off, on the same prompt and model; a baseline from another day differed in two other ways at once.

## Discussion lens labels: short, and occasionally ungrammatical

### Tried and not kept: a grammar rule for the labels (23 Dec 2026)

**The complaint (owner, 23 Dec):** the labels in the Normalised questions panel are rightly short, but some read as broken. The owner's line: telegraphic questions that read clearly are fine ("Left in driveway?", "Visited site before?", "Pay more for narrow window?"), and so are noun phrases with slashes, arrows or "vs"; broken or fragmentary ones are not ("Clicked not searched — why?", "Why like it/discovery", "What choice says of you", "Self-chosen"). The section headings in that panel are the researcher's guide titles in sentence case and are not generated: in Talismanic, "tell me about one of your favourite object" is the guide's own text.

**What was on disk:** 2,132 labels (1,096 distinct) in the stored records of about 60 trial runs. About 200 run past the 24 characters asked for, and 19 were longer than 30, where the code cut them at character 29 whatever it was ("Usually have something in min…", "Balance: connection/aesthetic…"). A question with no label showed the first 24 characters of the moderator's words ("Good. Uh, but if you can"). Broken wording by the owner's line was rarer than the cuts.

**Wordings**, appended to each prompt's `terse` instruction (and in consolidate for `nav` and `heading` too):
- v1: "Write a label in one of two shapes: a noun phrase … or a short question that reads correctly on its own … keep the plurals, articles and word order the phrase needs … When a question will not fit, name its topic as a noun phrase instead of squeezing the question."
- v2: "Count the characters: the limit is firm. Write the label as a noun phrase that names the topic …, or as a question only when the whole question fits … what remains must read as correct grammar in the language you write; never a question missing its verb, never a phrase that stops on a dangling word. Do not copy the moderator's sentence. If a correct label will not fit, choose a shorter topic name, never a squeezed sentence."

**Measure:** the stage's own `_parse_guide`, `_classify` (3 sessions) and `_consolidate` on Talismanic (public test data, its own guide; the frozen inputs of `experiments/discussion-prompt-eval/`), `claude-sonnet-4-6` (the shipped Claude default), English interface, one run per arm, every raw reply recorded before the 30-character cut. Labels counted from the raw replies; broken labels judged by hand against the owner's line over the labels the panel shows. About $0.17 an arm, $0.68 in all (estimated from tokens).

| Arm | Labels | Over 24 | Over 30 (cut) | Broken |
|---|---|---|---|---|
| shipped, run 1 | 112 | 24 | 1 | 2–3 |
| shipped, run 2 | 103 | 39 | 6 | 2 |
| v1 | 103 | 49 | 8 | 1 |
| v2 | 103 | 35 | 2 | 1 |

v1 made the labels longer: told to keep articles and plurals, the model kept them and ran past the limit. v2 sits inside the two shipped runs on every count. Under both rules the per-session labels from classify came back cleaner, but consolidate's label replaces them in the panel, and consolidate still copies the moderator's sentence ("Best way to find what you need", "You said you come with a reas…").

**Built instead:** an over-long label is cut at the last whole word (a space or a slash), and a question with no label from consolidate takes its session's label before it falls back to the moderator's words, also cut at a word (`clip_words` in `bristlenose/discussion/models.py`, pinned by `tests/test_discussion_labels.py`). "Usually have something in min…" now reads "Usually have something in…".

**What it does not show:** one study, one model, one run per arm; no non-English interface (classify and consolidate are steered to the interface language, parse-guide writes in the guide's); no ChatGPT, Gemini or local model. A wording that hands consolidate the session labels to reuse was not tried.

**Lesson:** a "keep the grammar" rule costs characters, and a model given both a limit and a grammar rule keeps the grammar; where the limit is enforced by a cut, fix the cut first.

## Scoring traps found on the way

- **A cut mark typed against a word is still a mark.** The models often write the ellipsis straight after a word ("what's new.... I clicked"). A scorer that reads only a free-standing `...` as a mark counts those cuts as unmarked. Measured 14 Dec 2026 with the lab's own aligner on tal-s1 and tal-s2 under 0.6.0-b, tokens in the participant's lines left out with no mark, as tokenised then and with any run of three or more dots (or the ellipsis character) read as a mark: Sonnet 4.6 448 and 91, Sonnet 5.5 786 and 200, Gemini 123 and 71, ChatGPT 653 and 26. The repeat run of Sonnet 5.5 reads 49 and 47, because that run typed its marks with spaces (5 of 159 against a word, where the first run had 120 of 146). So two runs of one prompt can look far apart on a page for a reason that is typing, not fidelity. The lab's aligner has read a mark wherever it sits since `211dafd3f`, the same day. The second figure of each pair is still not a count of words a model cut: the next three traps. The lab report lists glued ellipses among its scorer's known artefacts; its decision figures came from a separate check that reads the mark wherever it sits.
- **A speaker label is not a word.** The lab's transcript lines open with a label ("(Speaker A)"), and until `737cc93be` (14 Dec 2026) its aligner counted every token on a line, so a quote that ran across a line break was charged two words left out at each break. Of the second figures above, 24, 36, 4 and 20 are labels (16 of the repeat run's 47): for ChatGPT, 20 of the 26. When the label stopped counting, the page's share of quotes with nothing left out and nothing reworded rose in 64 of 163 runs, by a median of 15 points and 43 at most. The labels stay in the word stream, because the owner's marks are kept by word number, so they are still in the base of the lab's share of participant words kept: 4.0% of the tokens in the participant's lines on tal-s1 and 6.4% on tal-s2, the same for every model on a session.
- **A common word at the head of a quote can be matched far too early.** The lab's aligner lays a quote over the transcript with `difflib`, which takes the earliest of several equal matches. Where a quote opens with a word or two and then leaves words out ("Okay... maybe I'd have to try the room seating"), the opening word was matched to the first "okay" in the minute before, not to the one beside the rest of the quote. The quote then seemed to start early, and everything in between counted as cut: at a mark where a mark followed the opening word, with no mark where it did not. Measured 14 Dec 2026 over the lab's grid against the check behind this file's counts of words cut with no mark (it finds the quote's own excerpt first, then lays the text over it): 105 of 4,113 quotes started more than 8 words apart (76 of 819 on tal-s1, 4 of 802 on tal-s2), and none ended more than 8 apart. The lab's start was the earlier one in 101, by a median of 85 words, and the later one in 4. In the 16 read on those two sessions under 0.6.0-b the lab's start was the wrong one each time. Two such quotes held 259 of the 325 tokens the lab counted as left out with no mark for Sonnet 5.5, and one held 92 of Gemini's 124. The lab report lists "phantom cross-speaker runs" among its scorer's artefacts; this is one cause. Fixed in `737cc93be`: a first match more than 12 words before the rest of the quote is moved to the same words within 12 words before it, or left unmatched when it is one or two words and they are not there. The starts of 101 quotes moved (100 of the early ones, and one that had been right), in 56 of the 172 runs, and no end moved. Of the 101 early starts, 99 came right. Seven starts are still more than 8 words apart. The four late ones, all on fossda-s1, are untouched: the quote opens in a line that began 100 to 183 seconds before the quote's timecode, and the aligner looks back 60. One on tal-s2 is untouched: the opening phrase is said twice, 32 words apart, and the aligner takes the first. Two on tal-s1 come from the fix: an opening of one or two words that sits 13 or 14 words before the rest, just past the 12 it looks back, is left unmatched, so the quote starts 15 words late. One of those two had been right. Looking back further where a cut mark follows the opening (14 to 60 words, tried in memory) puts that one right and changes no other quote on the grid. Not built.
- **The lab page's count of words left out with no mark is an upper bound.** After that fix it reads 67, 47, 34 and 6 on tal-s1 and tal-s2 under 0.6.0-b (31 for the repeat run), against 5, 4, 0 and 0 (0) by the check behind this file's counts. With a bracket read as a mark and two-word fillers ("you know", "I mean") forgiven, 39, 26, 16 and 2 participant words remain (16). Of those 99, that check finds 83 kept, cut at a mark or said twice. Decide on its count, not the page's.
- **A gold score reads the same spans.** The lab counts a passage the owner marked as kept when it lies inside one quote's span with nothing in it left out unmarked. Two things followed from that before `737cc93be`, measured with stand-in passages under 0.6.0-b. A passage in the stretch a misplaced start covered could score as kept for a model that had not quoted it: with a passage for each participant line of 12 words or more on tal-s1 (37), the four models' first runs scored 2 to 5 more as kept than after the fix, and each scored one as kept that had none of its words in any quote (tal-s2 moved by 0 or 1 of 35). After the fix none does. And a passage that ran across a line break scored as hollowed in a quote that kept all of it, because of the label: of the 11 such passages that one ChatGPT quote spans on tal-s2, 1 scored as kept before and 11 after. The two passages the owner had marked by then, both on tal-s2, scored the same before and after in all 35 runs. Two things still hold. Words cut at a mark do not count against a passage, so kept does not mean quoted in full: of the 161 stand-in passages that score as kept on the two sessions (the four first runs and the repeat), 13 have under half their words in the quote. And a label inside a marked passage counts as a word a quote must cover, so a passage that a model splits at the line break reads as clipped, not split: on tal-s1, ChatGPT's quotes cover every word but the label in 13 of the 17 stand-in passages laid across a line break, and all 17 read as clipped.
- **Count on the transcript the model was given.** Two of the lab's samples are capped at 3,300 words. A count made on the full transcript, or by searching for a quote's excerpt, includes lines the model never saw.
- **One run is one run.** A model's quote count, and whether it lets a quote span lines, can flip between two runs of the same prompt. Before crediting a change with an effect, look for the same movement in a run where the change was absent.
- **One transcript per recording, and say whose.** The runs directory holds 398 transcripts of the 105 recordings that have both a researcher and a participant, so a count over every file counts the much-used sessions many times. The same meeting is also a different object in each transcription: session 3 of the IKEA set holds 16, 5 or 49 brief asides.
- **A session written without spaces has no words to count.** A count by spaces reads a Japanese sentence as one word. Count such sessions in characters and report them apart.
- **The call log names a session by its participant code.** In a run's `llm-calls.jsonl` the `session_id` field holds `p1`, not `s1`. Joining a session's saved quotes to the call that produced them goes through the session's participant code.

## The rule each entry follows

An entry gives the exact wording or input change, the text it was added to, the samples and models, the count before and after with the test defined, the cost as an estimate, what the result does not show, and one line of lesson. A scoreboard row carries the figure that decided the outcome and where the full account is. Words quoted from a transcript come only from public test data.
