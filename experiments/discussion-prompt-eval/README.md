# Discussion lens: classify-turns prompt 1.1.0 against 1.0.0 (27–28 Nov 2026)

Does the proposed `discussion-classify-turns` 1.1.0 (same definitions; `kind`
and `role` numbered apart, each with its allowed words on one line, one worked
example) stop small local models without a grammar writing `role`'s `core`
into `kind`, without moving Claude's labels for the worse?

Not shipped. The owner decides from a turn-by-turn comparison page kept in the
maintainer's private notes (it quotes real moderator turns).

## Method

- **Inputs, frozen once** (`build_inputs.py`): the stage's own turns (same
  loader as `analyze`, same moderator check, turn ids and askable-length
  filter as `stage.py` step 2a) and spine. Talismanic s2 comes out at 57
  askable turns, the session tonight's Gemma failure was measured on.
- **Arms** (`run_arm.py`): the stage's own `_classify` (system prompt,
  language steer, untrusted envelopes, `SessionLabelsOut`, the real client)
  with only the prompt FILE swapped (`prompts/v1.0.0` is byte-identical to the
  shipped file: same sha as Talismanic's telemetry). Every attempt's raw reply
  is recorded before validation, so a first-attempt failure the salvage hides
  is still counted. Sessions one at a time; a local arm waits while another
  `bristlenose analyze` or `ollama pull` runs (by binary path: a shell that
  only mentions the words, such as another session's `pgrep` heartbeat,
  matches `pgrep -f "bristlenose analyze"` forever).
- **Checks** (`check.py`): first-attempt validity; out-of-set values per
  field and the kind/role swaps by name; each turn once, no unknown ids;
  item/section ids that exist and fit `kind`; `terse` length (read from the
  raw reply, before the model's 30-character clip) and presence; cluster-name
  variants; attempts and salvage; agreement with Claude 1.0.0 per field
  (percent and Cohen's kappa over every turn sent, a missing label counted as
  a disagreement); kind against hand-labelled gold on the synthetic corpus;
  and a replay of the last reply through the product's own last resort, as
  is and with JSON nulls in the string fields read as `""`.
- **Noise floor**: Claude 1.0.0 run twice. A prompt's difference from the
  reference means something only beyond Claude's own run-to-run difference.

## Data

Only one real study on this Mac has a discussion guide (Talismanic).
"IKEA with uxfriends" and `speaker-split/p3-run` are the same recordings
diarised differently, so they are not further studies.

| Study | What | Sessions · turns |
|---|---|---|
| `talismanic` | real, its own guide, the owner moderating (public test data) | 3 · 134 |
| `talismanic-noguide` | the same turns without the guide (the measured failure's condition) | 3 · 134 |
| `fossda` | real, no guide, FOSSDA oral histories, several interviewers (public); sessions under 5 moderator turns dropped (diarisation folded the interviewer in) | 6 · 242 |
| `rockclimbing` | synthetic, no guide | 7 · 64 |
| `synthetic-gold` | synthetic, guide, hand-labelled gold (`experiments/discussion-lens/synthetic`) | 3 · 51 |

## Run

`EVAL_DIR` is a gitignored folder: it receives turn text and raw replies.

    .venv/bin/python experiments/discussion-prompt-eval/build_inputs.py EVAL_DIR
    .venv/bin/python experiments/discussion-prompt-eval/run_arm.py EVAL_DIR claude-v100 --prompt 1.0.0 --llm anthropic
    experiments/discussion-prompt-eval/run_local.sh EVAL_DIR      # the local arms, in turn
    .venv/bin/python experiments/discussion-prompt-eval/check.py EVAL_DIR

## Results (28 Nov 2026)

Arms: Claude Sonnet 4.6 on 1.0.0 (reference), 1.0.0 again (noise floor),
1.1.0 and 1.1.0b (the example in words, no braces; three studies); Gemma 4 E4B
on Ollama's MLX runner (no grammar: the 501 path) on 1.0.0, 1.1.0 and 1.1.0b,
with repeats of 1.0.0 and 1.1.0 on Talismanic; Qwen 3.5 4B on the MLX runner
(also no grammar) on 1.0.0 and 1.1.0, three studies. qwen3.5:9b was removed
from the Mac mid-night by another session and not re-pulled. Claude spend
$2.17.

**As written, 1.1.0 cannot run.** The worked example's braces raise
`KeyError` in `str.format`: 22 of 22 sessions failed before a call. Doubled
braces render as one (that is what was measured as 1.1.0), but
`test_no_double_braces` forbids them, so the shippable form is 1.1.0b.

**Gemma 4 E4B, the target.** Over every attempt, `kind = "core"` 157 under
1.0.0, 0 under 1.1.0, 1 under 1.1.0b; role words in `kind` overall 183 → 40.
Sessions lost 4 of 22 → 1 of 22. Talismanic s2 without the guide (the measured
failure) failed in all three 1.0.0 runs (32, 33, 33 bad kinds), in one of two
1.1.0 runs, and not in the one 1.1.0b run. Kind against the synthetic gold 72.5% →
82.4%. New under 1.1.0: `closing` in `kind` stays (37), a reverse swap
`role = "chat"` (16; none under 1.1.0b), and JSON nulls in `section_id` (88).
The one session 1.1.0 lost was lost to nulls; replayed with null read as `""`
it keeps 54 of 57 labels (1.0.0's lost sessions are real bad kinds, which the
coercion does not rescue). Under both prompts, with no guide, Gemma labels
most turns `planned`/`adlib` against items that do not exist and agrees with
Claude on kind for 6–31% of turns.

**Claude.** Both prompts mechanically clean (22/22 first replies valid,
nothing out of set). 1.0.0 against itself: kind 93–99.6%. 1.1.0 against
1.0.0 sits inside that except on Talismanic with its guide (kind 78%, κ 0.71)
and role on FOSSDA (90% against 96%) and Rockclimbing (86% against 94%): more
`instruction` (the tech set-up the definitions call `chat`) and more
`opening`. 1.1.0b: Talismanic kind 88%. Kind against gold 94.1% for 1.0.0,
1.1.0 and 1.1.0b (the 1.0.0 re-run 90.2%).

**Qwen 3.5 4B.** No drift under either prompt; every first reply valid.
Quality mixed at one run (Talismanic kind 51% → 58%, gold 71% → 65%).

**Also seen.** Gemma sometimes writes malformed JSON on a long reply
(`"item_id "",`, the colon dropped), under every prompt; Claude writes `terse`
over 24 characters on a quarter to a third of unplanned turns under both
prompts (the model's 30-character clip catches it).

Verdict: the owner's call (not shipped).

---

# Is each cloud provider good enough? Claude and ChatGPT as raters (28 Nov 2026)

Card d-crossmodel. The question was not "how far is ChatGPT from Claude" but whether
**each** cloud provider matches a researcher's guide well enough for the Discussion
tab, with no model treated as correct. The prompt stays the shipped 1.0.0; nothing in
the product changed.

## Method

- **Raters, not a reference.** Claude (`claude-sonnet-4-6`, temperature 0.1 as the
  product sends it) and ChatGPT (`gpt-5.6-terra`, no temperature, so the API default
  of 1, as the product sends it), three runs each through the stage's own `_classify`
  on frozen inputs. Each model's own repeats are its noise floor; agreement between
  models means something only against both floors. Gemini (`gemini-3.8-flash`, 0.1)
  joined late as a smaller third rater: three runs on Talismanic and the Food shop,
  one on Le Foll (it thinks at length: a 57-turn session took 5 minutes and 35k output
  tokens). Its guide parse cannot run (a product bug, below).
- **Decision rule declared before any data** (plan review, 28 Nov). Per model, on
  Talismanic, its modal label over 3 runs. Error rates are estimated from the owner's
  blind adjudication, weighted back to every turn:
  - OK: kind error ≤10%, planned-target error ≤15%, run-to-run kind agreement ≥85%,
    ≤1% missing labels, and guide items' asked-in-session sets stable across runs.
  - With caveats: ≤20% and ≤25%, or one flip per session.
  - No: worse.
  - The headline is kind and planned-target on guided studies. Everything else is
    exploratory.
- **Agreement** (`crossmodel.py`):
  - Mean pairwise percent and Cohen's κ per field, within each model (3 pairs) and
    between models (9 pairs).
  - Item agreement only where both said `planned`; section agreement only where both
    said `adlib`.
  - Each session's value is shown, with a macro average.
  - Turn-bootstrap CIs (2,000 resamples, stratified by session) treat turns as
    independent, so read them as optimistic.
  - "Converge" requires the between-minus-within κ gap CI to sit entirely within
    ±0.10; a wide CI reads "can't tell".
- **Ground truth that isn't a model.**
  - The synthetic Food shop gold (it flatters every model).
  - A blind adjudication page for the owner on Talismanic: every turn where the
    models' modal labels differ on kind or target, plus 20 agreements as controls,
    each with a decoy so a control looks like any other item. Candidates appear in
    random order, in plain words, with no model name, `terse` or cluster name.
- **The guide parse** (`parse_gate.py`). Every rater arm classifies against one
  frozen spine. A user gets their own provider's parse, so the stage's own
  `_parse_guide` ran 3 times per provider on each guided study, and `e2e_inputs.py`
  + `run_arm.py` classified the same turns on each provider's own parses
  (`<study>~<provider><k>`).
- **What the researcher sees** (`outcomes.py`, `downstream.py`):
  - Per guide item and session, whether it was asked. Computed from labels; this is
    what the Planned view's dots show.
  - Flips between a model's own runs, and differences between models.
  - The e2e arms mapped back to the frozen items by text.
  - The stage's consolidate and route calls on each run's labels, with that run's
    provider, on Talismanic's quotes and the Food shop gold quotes. Spine and quotes
    are held fixed (Claude's parse and Claude's extraction); a second Claude
    downstream on the same labels is the noise floor.
- **More real data** (`build_public_inputs.py`), two public studies that publish
  their guide, downloaded 28 Nov 2026 with the owner's approval, each into its own empty
  folder, read as data only (no file from them is executed):
  - Elen Le Foll (2025), *Semi-structured interviews with linguists about Open
    Science*, Zenodo, https://zenodo.org/records/17630137
    (doi:10.5281/zenodo.17630137), licence CC BY-SA 4.0. Taken: the 26 transcripts
    (A01, the German interview, is not used), `00_Interview_Structure.odt`,
    `00_README.md`; the coded-passages CSV was not downloaded.
  - Marshall, Freitas & Jay (2020), *Scholarly Neural Network Diagram Interviews*,
    figshare, https://figshare.com/articles/dataset/Scholarly_Neural_Network_Diagram_Interviews/12765596
    (doi:10.6084/m9.figshare.12765596), licence CC BY 4.0. Taken: `Neural Network
    Interview Full Transcripts.docx`, `NN Interview Script.pdf`, `NN Interview Task
    List.pdf`.

  Six interviews from each, picked by seeded random. Each spine was transcribed by
  hand from the guide's own numbering. Turn times are synthetic, because neither
  dataset has timestamps. Data and spines stay in the gitignored
  `trial-runs/public-guided/`.
- **Spend guard.** `run_arm.py --cap` stops before a cloud call once the folder's
  stamped records reach the cap, counting arms, downstream runs and parse gates.
  Arms copied in from the earlier card carry no stamp and do not count.

## Run

    E=EVAL_DIR   # gitignored; holds turn text and raw replies
    .venv/bin/python experiments/discussion-prompt-eval/build_public_inputs.py $E
    .venv/bin/python experiments/discussion-prompt-eval/run_arm.py $E chatgpt-v100 --prompt 1.0.0 --llm openai
    .venv/bin/python experiments/discussion-prompt-eval/parse_gate.py $E talismanic trial-runs/talismanic-fresh --repeat 3
    .venv/bin/python experiments/discussion-prompt-eval/e2e_inputs.py $E talismanic
    .venv/bin/python experiments/discussion-prompt-eval/downstream.py $E chatgpt-v100
    .venv/bin/python experiments/discussion-prompt-eval/crossmodel.py $E --models claude,chatgpt
    .venv/bin/python experiments/discussion-prompt-eval/outcomes.py $E

## Results (28 Nov 2026)

These are aggregate numbers only. Turn-level detail and examples are in the maintainer's
private verdict page, `discussion-crossmodel.verdict.html`.

Spend: $9.15 in all (Claude $3.88, ChatGPT $3.26, Gemini $2.02), covering rater runs,
end-to-end runs, downstream runs and parse gates. The $10 cap held. Gemini cost more than
estimated because its thinking varies: one 16-turn session took 62k output tokens.

**Kind agreement, guided studies.** Each cell is mean pairwise percent and κ.

| Study | Claude vs itself | ChatGPT vs itself | Claude vs ChatGPT |
|---|---|---|---|
| Talismanic (134 turns) | 96%, κ 0.95 | 88%, κ 0.83 | 72%, κ 0.63 |
| Le Foll (127 turns) | 98%, κ 0.97 | 95%, κ 0.91 | 87%, κ 0.79 |
| NN (310 turns) | 92%, κ 0.86 | 76%, κ 0.55 | 57%, κ 0.34 |
| Food shop (51 turns) | 96%, κ 0.94 | 76%, κ 0.66 | 78%, κ 0.68 |

- **Talismanic:** the κ gap is −0.26, CI [−0.34, −0.19], so the models differ.
- **NN:** the κ gap is −0.37, so the models differ.
- **Le Foll and Food shop:** the gap CI is too wide to tell.
- **Studies without a guide:** the models agree on kind 83–95% of the time. The
  divergence is in matching turns to a guide.
- **Guide item:** where both models call a turn `planned`, they pick the same guide item
  92–100% of the time.
- **Food shop gold** (modal label): kind is right for Claude 90%, ChatGPT 78%; target is
  right for both 97%. Both models' main error is a new topic read as a follow-up within a
  guide section.

**Outcomes on the same spine.** The "asked in this session" matrix of the modal labels
differs between the models on 2 of 39 cells (Talismanic), 0 of 66 (Le Foll), 10 of 132
(NN) and 0 of 45 (Food shop).

What does differ:
- **Ad-libs:** ChatGPT labels far fewer turns as ad-libs. On NN it gives 44–72 a run
  against Claude's 160–164; it files the moderator's probes under the guide item they
  elaborate.
- **New topics:** ChatGPT gives 0–4 a run.
- **Quote routing:** quotes route to the same section 98–100% of the time on Talismanic,
  whatever the labels. On the Food shop, ChatGPT never forms the emergent "Budget &
  prices" section that every Claude run forms. Every run routes 63–66% of quotes to the
  gold section, so routing is weak on that corpus with either model.

**The guide parse** (3 parses per provider):
- **ChatGPT drops lead questions.** It turns a question with sub-questions into a section
  title with no item. It drops all six lead questions of the NN guide in every parse. On
  its own parse it shows 74 asked cells on NN where the hand-transcribed guide gives 104;
  35 of the 37 it misses are those lead questions.
- **Claude splits, and sometimes drops too.** It makes 31–33 items from Le Foll's 11 questions, and two of its three NN parses also fold two lead questions into section titles.
- **Both mis-type flat guides.** Both sometimes type the flat Le Foll guide as one
  `instruction` section (Claude 1 of 3 parses, ChatGPT 2 of 3). The stage keeps only an
  instruction section's title, so the Planned view then lists no questions.

**Format.**
- ChatGPT once wrote the session id as every turn's id: 1 of 54 guided session runs. The
  stage would mark that session failed.
- Claude, run on Talismanic without its guide, once labelled 8 turns against items that
  don't exist.

**Declared rule.**
- **Stability clause:** both models fail it as written. Claude has 2 asked-status flips
  in each of two Talismanic sessions, ChatGPT 2 in one.
- **Stability clause, relaxed after the data (owner's call, 28 Nov 2026):** it now counts
  turns, not cells. A turn flips when its runs disagree on whether it asks an item whose dot
  changes; its label is stable when 2 of the 3 runs agree. OK allows at most one flipping
  turn per session, and that turn must be stable; more than one is No. Both models still
  fail. The failing sessions hold 2 flipping turns each (Claude, s2 and s3) and 3 (ChatGPT,
  s2), every one of them stable on 2 of 3 runs. `outcomes.py` writes these as
  `<model>_flip_turns_per_session` and `<model>_flip_turns`. An earlier note here said each
  flip was a single turn; that was wrong.
- **Owner ruling (28 Nov 2026): "Stop here".** The relaxed rule stands, and "no" for both
  is the intended reading. Both cloud models vary on 2–3 turns per session between runs.
- **Error-rate clauses:** these wait for the owner's blind adjudication.
- **Prompt follow-ups** (guide parse; kind and role in classify) wait until after
  submission (owner, 29 Nov 2026), with the adjudication answers as their yardstick.
- **On the rule as it stands, the two are level.** Nothing in the labels yet shows which
  model is more correct. Everything else here is exploratory.

**Review (Fable, 28 Nov).** It corrected the first draft of the verdict, which had read
"fewer ad-libs" as a ChatGPT deficit. That is Claude's reading used as the reference, and
on NN the prompt's "however reworded, merged" arguably supports ChatGPT. It also corrected
two things in the NN parse comparison. The "37 fewer asked dots" is mostly the parse (35
of the 37 are the six lead questions, which cannot map by construction). And Claude loses
the same way, less often (10 of its 12).

Changes made after the review:
- a session-cluster bootstrap for studies of six sessions or more;
- per-session and macro run-to-run agreement in the rule table;
- adjudication fixes: a note alone no longer counts as an answer; wider context;
  intervals on the weighted estimates; planned precision; a "visible kind" error; and an
  optional NN part on the planned/follow-up line.

**Gemini.** The first refusal (401) did not reproduce later through the same path. That
path then hit a product bug: `_flatten_schema_for_gemini` in `bristlenose/llm/client.py`
strips every key named `title`, including the `title` property of `SpineSectionOut`. So
`required: ["title"]` names a property that is gone, Gemini answers 400, and every Gemini
guide parse fails. Gemini's classify step is unaffected. The bug was fixed on `main` in `1d6159e70` (not
released; releases 0.33.0 to 0.48.0 have it), and the parse then ran live: 3 parses of
every guide.

**Gemini as a third rater** (frozen spine: 2 runs on Talismanic, 1 on the Food shop;
end to end on its own parse of Talismanic and Le Foll):
- Talismanic kind agreement: 92% with itself, 79% with Claude, 80% with ChatGPT.
- Where exactly one of the three models disagrees with the other two on Talismanic
  (modal kind and target): Claude alone 20 turns, ChatGPT alone 18, Gemini alone 6;
  all three agree on 87 of 134. So neither Claude nor ChatGPT is the consistent
  outlier on the real guided study.
- Food shop: ChatGPT alone 8, Gemini 2, Claude 1. Gemini's modal kind is right 84% of
  the time against the gold; its guide item or section is right 97%.
- Its NN parse matches ChatGPT's: all six lead questions become section titles, in
  every parse. It never typed a guide as `instruction`. Its Le Foll parse (one section
  of questions, 10 of 11 found) gives end to end the same 59 asked cells as the hand
  spine.
