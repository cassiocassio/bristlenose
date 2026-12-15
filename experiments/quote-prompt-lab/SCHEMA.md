# Quote prompt lab: data contract

`build.py` (the runner's last step) writes `data.js` next to a copy of `lab.html`
in a gitignored folder (`trial-runs/quote-prompt-lab/`, because the data holds
participants' words). `lab.html` is a single file that loads `data.js` with
`<script src="data.js">` (works from `file://`) and reads `window.LAB`.

```
window.LAB = {
  generated: "2026-12-11T23:59:00Z",
  samples: [Sample],
  prompts: [Prompt],
  models:  [Model],
  runs:    [Run]
}
```

**Sample** — one interview (or a window of one), as turns of words.
```
{ id: "tal-s1", title: "IKEA website, moderated think-aloud",
  blurb: "one participant working through a purchase, researcher prompting",
  language: "en",
  turns: [ { i: 0, start: 12.0, speaker: "m1", role: "moderator|participant|observer",
             g: 0,                       // global index of this turn's first word
             words: ["So", "tell", "me", "about", ...] } ],   // whitespace-split tokens, punctuation kept
  n_words: 3137, n_participant_words: 1900 }
```
The global word index runs across every turn in order, so word `k` of turn `t` is
`t.g + k`. Everything below addresses source words by global index.

**Prompt** — a version being compared (shown in a picker, with its full text and a diff
against the previous one).
```
{ id: "p030", label: "0.3.0 (shipped)", version: "0.3.0", kind: "free-text|anchors",
  note: "one line on what changed", text: "full prompt markdown" }
```

**Model**
```
{ id: "sonnet-4-6", label: "Claude Sonnet 4.6", tag: "old claude", provider: "anthropic" }
```
Column order is the order of `models`. A model with `extra: true` was run by another script
(`EXTRA_MODELS` in `run.py`): the page lists it but starts with it unticked, and every ticked
model votes in the consensus.

**Run** — one (sample, prompt, model) cell.
```
{ sample: "tal-s1", prompt: "p030", model: "sonnet-4-6",
  status: "ok" | "partial" | "error",     // partial = a call was cut off and retried in halves, or some anchors missed
  error: null | "short plain sentence",
  seconds: 41.2, cost_usd: 0.12, tokens_in: 9000, tokens_out: 4100, calls: 1,
  stats: Stats,
  quotes: [Quote] }                        // in transcript order
```

**Quote**
```
{ id: 0,                        // index within the run
  g0: 120, g1: 188,             // first and last SOURCE word it was matched to (global, inclusive); -1 if it matched nothing
  start: 61.0, end: 90.5,       // seconds, as the model gave them
  text: "the cleaned quote the researcher would read",
  excerpt: "verbatim_excerpt as the model gave it (may be empty)",
  topic: "Search and filtering", sentiment: "frustration|…|null", intensity: 2,
  ops: [ { k: "same", w: "I" }, { k: "cut", w: "…" }, { k: "bracket", w: "[screen]" },
         { k: "new", w: "wanted" }, { k: "moved", w: "again" } ],
  dropped: [131, 132],          // global source words INSIDE g0..g1 that the quote left out with no "…" marking it
  cut: [140, 141],              // global source words INSIDE g0..g1 removed at a "…" the model marked (dim, not struck)
  ignored: [150],               // global source words INSIDE g0..g1 the quote left out that do not count as left out:
                                // fillers, stutters, bare punctuation, and a line's speaker label (drawn as cut)
  match: 0.83 }                 // share of the quote's words found in source, in order
```
`ops` is the quote text word by word. `same` = found in the source at that point in
order; `new` = not in the source (reworded, invented); `moved` = in the source but out
of order; `bracket` = inserted clarification in `[ ]`; `cut` = an ellipsis the model
used to mark a cut. Words of the source the quote kept are those in `g0..g1` that are
in none of `dropped`, `cut` and `ignored` (so the page can brighten them). The page's
count of "source words kept" subtracts only `dropped` and `cut`, so it runs a little high.

**Stats** (all numbers; percentages 0–100, one decimal at most)
```
{ n_quotes, median_quote_words,
  selected_pct,          // participant words covered by quotes (kept words / participant words)
  same_pct, new_pct, moved_pct, bracket_pct, cut_pct,   // share of QUOTE words by op kind
  exact_pct,             // quotes that are word for word or cut only at "…" (no new, no moved)
  excerpt_cover_median,  // median share of a quote's span its verbatim_excerpt covers (0 if no excerpt)
  third_pct: [a, b, c] } // selected_pct within the first, middle and last third of the participant's words
```

## What the page has to make a reader feel

The owner wants to see, not read numbers: that a model **misses stuff out**, **rewrites**
and **does not respect the original word order**. Models side by side, the same
transcript rows lined up so a gap in one column sits next to content in another.
Planned design: one grid row per transcript turn, a narrow left gutter (time, speaker),
then one column per chosen model. Cells show that turn's source words: kept words
bright, unkept words dim, one hue per quote; moderator turns greyed. A mode toggle
swaps each cell to the model's quote cards that start in that turn, with the `ops`
diffs coloured (new / moved / bracket / cut, and struck-through dropped source words).
Pickers: sample, prompt version (with the prompt text and a diff to the previous
version), and which models to show. Stats strip on top of each column. Hover a
quote to see its text, timing and topic. Light and dark.
