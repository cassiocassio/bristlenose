# Prompt ledger: wordings and input changes tried, kept and not kept

Opened 14 Dec 2026. One list of what has been tried on the LLM prompts and on the text handed to the model, with the measurement and the outcome, so that an idea that failed is not tried again by someone who did not see it fail. **Read it before rewording a prompt; add an entry for every wording you test, kept or not.**

Every claim is labelled **measured** (counted for this file from saved model replies, and repeatable from them without a new call) or **reported** (taken from another round's write-up and not re-counted here). Costs are estimates from token counts. Most figures are one run per model. The lab report treats a difference under about 5 points between two runs of one prompt as noise, and a model's count of quotes moves by more than that.

Where the rest lives: the text of each retired prompt version is in `bristlenose/llm/prompts-archive/` (text only, no analysis). A round's own account stays with the experiment that ran it (`experiments/quote-prompt-lab/REPORT-2026-12-14.md`, `experiments/signal-highlight-lab/`, `experiments/discussion-prompt-eval/`). Model replies hold participants' words and are kept in the private runs directory, never here.

## Scoreboard

### Not kept

| What was tried | Where | Outcome | The figure that decided it | Basis |
|---|---|---|---|---|
| A length range for quotes: "most quotes come out between 20 and 120 words, split where the reasoning turns" | quote extraction 0.3.0, 0.4.0, 0.5.0 | Removed in 0.6.0 | Sonnet 5.5 read it as a cap: it kept 50% of the participant's words (43% in long turns) and was the odd one out in 43 rows; 78% without it. Sonnet 4.6, Gemini and ChatGPT read the same line as advice | reported: lab report, findings 1 and 2 |
| "The two should be about the same length" (a quote's text against its excerpt) | quote extraction 0.4.0, rule 9 | Replaced in 0.6.0 by a statement that can be checked word by word | Quotes with words cut and no mark, Sonnet 5.5, tal-s1 and tal-s2: 14 of 22 and 4 of 16 with the vague sentence, 4 of 21 and 1 of 27 with the checkable one, at the same cost | reported: lab report, finding 3 |
| The 0.5.0 restructure (a closed list of allowed edits, output fields defined once, one worked example), as 0.5.0 and 0.6.0-c | quote extraction | Not shipped (owner, 14 Dec 2026) | No unmarked cuts on Sonnet 5.5, but 1.7 times the cost through thinking, Sonnet 4.6 the odd one out in 26 to 30 rows, a reply that stopped early with no error about once in 6 to 8 runs, and affordable only with a per-model client setting | reported: lab report, Decision and Thinking test |
| Thinking off for Sonnet 5.5, to halve its cost | client setting, coupled to the prompt | Not adopted | With the shipped 0.6.0: 17 of 47 quotes with words cut and no mark, against 2 of 136 with thinking on. A setting that suits one prompt breaks another | reported: lab report, Thinking test |
| Effort low or medium on Sonnet 5.5 | client setting | Closed | Quotes per interview fall to 3 to 12, from 20 to 26 | reported: lab report |
| A length rule tuned on a cheaper model | signal elaboration | Retuned on the model that ships | Told "at most 5 words and a quarter", Haiku 4.5 returned a median of 8 words and Sonnet 4.6 returned 5 | reported: `bristlenose/llm/gotchas.md`, 30 Oct 2026 |
| A worked JSON example with literal braces | classify-turns 1.1.0 | The proposed version never ran; write the example in words | 22 of 22 sessions failed before anything was sent (`str.format`) | reported: `bristlenose/llm/gotchas.md`, 27 Nov 2026 |
| **An exception in rule 3 for a brief acknowledgement from the researcher** | quote extraction 0.6.0 | **Not kept (14 Dec 2026)** | Brief asides carried through did not rise on the Claude models (5 to 5, and 3 or 4 to 4, of 10); five longer researcher turns were run across where none had been; words cut with no mark rose | measured: entry below |

### Measured, not built

| What was tried | Where | Result | Basis |
|---|---|---|---|
| The brief aside taken out of the transcript and the participant's lines joined, wording unchanged | the transcript handed to quote extraction | Every model carries the quote through at 8 or 9 of the 10 places (from 0 to 5); no longer researcher turn crossed; no rise in unmarked cuts | measured: entry below |

## The problem both of today's entries are about

In a moderated session the researcher says "Okay." or "Mm-hmm." while the participant is in the middle of a thought. The transcript gives that word a line of its own, and rule 3 of quote extraction ends: "A quote never joins speech from two separate turns: where the researcher speaks in between, or the participant starts a new turn, start a new quote." So one thought can come out as two quotes.

The measure, used for both entries. Samples: the two IKEA interviews, tal-s1 and tal-s2 (public test data; tal-s2 capped at 3,300 words), as the lab's working transcripts. Models: Sonnet 4.6, Sonnet 5.5, Gemini 4 Hydrogen, ChatGPT 6.1. Base prompt: the lab's 0.6.0-b text, which the shipped 0.6.0 matches apart from one stray clause in rule 9. A **place** is a break between two lines of the same participant. The two interviews hold 107 of them:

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
2. **How safe the rule for picking an aside is.** The asides were taken out by rule: one to three words from the researcher between two lines of the same participant. Two counts bear on it (measured). In the lab's five samples, none of the 11 such runs holds a question mark, and 3 of the 7 runs of four to seven words do ("How many tokens do you have?"). In the Teams transcript of a Talismanic session (public test data), where the speaker of every turn is known, 49 of the researcher's 107 turns are one to three words, all 49 sit between two turns of the participant, and none holds a question mark ("Okay." nine times, then "Mm.", "Mhm.", "Yeah." and the like, two cut-off starts and one "Yes, that's fine."); 4 of the 17 turns of four to seven words do. That is one researcher, in English. A one-word question ("Why?") would be taken out by the same rule and no sample holds one, so the rate of wrongly removed questions is unmeasured.
3. **Researcher's words that the transcript puts inside the participant's line.** tal-s2 has 57 such words in five phrases (labelled by hand). Joining lines does nothing for them: two of the Claude runs still quote six of those words as the participant's, as before. That half is a matter for the speaker step.
4. **Where it would go in the product.** Whether the join happens only in the text shown to the model or in the transcript itself, and what a joined quote does to timecodes and to the transcript page, is not designed.

**The line structure of the transcript decides where a quote ends, more than the rule's wording does.** A change to what the model is shown moved every model the same way in one run; a change to the wording moved one model and did harm on three.

## Scoring traps found on the way

- **A cut mark typed against a word is still a mark.** The models often write the ellipsis straight after a word ("what's new.... I clicked"). A scorer that reads only a free-standing `...` as a mark counts those cuts as unmarked. Measured 14 Dec 2026 with the lab's own aligner on tal-s1 and tal-s2 under 0.6.0-b, participant words dropped with no mark, as tokenised and then with any run of three or more dots (or the ellipsis character) read as a mark: Sonnet 4.6 448 and 91, Sonnet 5.5 786 and 200, Gemini 123 and 71, ChatGPT 653 and 26. The repeat run of Sonnet 5.5 reads 49 and 47, because that run typed its marks with spaces (5 of 159 against a word, where the first run had 120 of 146). So two runs of one prompt can look far apart on a page for a reason that is typing, not fidelity. The lab report lists glued ellipses among its scorer's known artefacts; its decision figures came from a separate check that reads the mark wherever it sits.
- **Count on the transcript the model was given.** Two of the lab's samples are capped at 3,300 words. A count made on the full transcript, or by searching for a quote's excerpt, includes lines the model never saw.
- **One run is one run.** A model's quote count, and whether it lets a quote span lines, can flip between two runs of the same prompt. Before crediting a change with an effect, look for the same movement in a run where the change was absent.

## The rule each entry follows

An entry gives the exact wording or input change, the text it was added to, the samples and models, the count before and after with the test defined, the cost as an estimate, what the result does not show, and one line of lesson. A scoreboard row carries the figure that decided the outcome and where the full account is. Words quoted from a transcript come only from public test data.
