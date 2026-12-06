# Notebook grip lab: checks

Playwright scripts that drive `docs/mockups/notebook-grip-lab.html` in Chromium and WebKit and print what they measured. Every number quoted about the lab's drag (in the lab's commentary and in `docs/design-notebook-margin-states.md`) comes from one of these. They print results; they don't assert. Read the output against the expectations below.

## Running

```bash
cd experiments/notebook-grip-lab-checks
node scattered.cjs                     # the lab in this checkout, screenshots to the temp folder
node scattered.cjs path/to/lab.html out/
```

They need Playwright with its browsers. They use this checkout's `e2e/node_modules/playwright`. A worktree has none, so point at the main checkout's:

```bash
PLAYWRIGHT_MODULE=/path/to/main/checkout/e2e/node_modules/playwright node scattered.cjs
```

## What each one checks, and what a good run prints

| Script | Checks | Good |
|---|---|---|
| `sweep.cjs` | The pointer swept down the margin and across from text to the +: frames where no block's controls show | `dropoutFrames: 0` in both sweeps |
| `drag.cjs` | Every drag preset carries a block to the end; Escape; two blocks; fixed against live drop targets | `moved: true`, `leftovers: 0`, `reversals: 0` |
| `cells.cjs` | A drag that loses its pointer (window blur, L1), a resize mid-drag (L3), a press during the glide (L2) | `unchanged: true`, `hiddenInGhost: 0`, `leftovers: 0` |
| `section.cjs` | A heading dragged by its grip carries its section | the heading's paragraph follows it |
| `scattered.cjs` | ⌘-click picks across the pile; the drop gathers them in order; undo; Delete and undo; a short run as a true picture; the Finder preset leaves the originals in place, selected | `after` has the picked quotes together in page order, `left: 0`, `runKind: lifted` |
| `room.cjs` | The room a gap opens under each setting, with the gap high and low in the window | head setting: `opens` equals `full` high and is smaller low, with `nextHeadVisible: true` |
| `macfeel.cjs` | The Finder behaviours from the Mac-feel review: a press picks alone, a Shift-drag carries the run, Control-click picks nothing on the Mac, a modified click in text keeps the picks, ⌘A, undo keeps the picks, edge autoscroll, the badge by the pointer, a cancelled section drag, a scattered drop inside its own span | each case as its name says; `dropInsideOwnSpan` gathers after "My sister"; `scrolledUp` in the hundreds and `first` the quote dragged; `sectionCancel_*` back to the heading alone |
| `frames.cjs` | The block frame (theme/molecules/block-frame.css): a run of three picks in light and dark, a scattered pick, the lifted card while dragging; screenshots of each | `run3_*`: `(= == =)`, gaps `-1` (one shared hairline), the middle radii all `0px`; `scattered` two runs; `lifted.radius` `3px` with the hairline and a shadow |
| `gripmenu.cjs` | The grip's menu switch: off by default; Move Up greyed at the top; Move Down by click and Move Up by keys; Remove and ⌘Z; a scattered selection greys both moves; a run moves as one and stays picked | `offByDefault.menu: 0`, `atTop` has `(off)` on Move Block Up, `scattered` has both moves `(off)`, `run.picked` is the moved run |
| `edge.cjs` | Drop and Escape mid-flight, Reduce Motion, the dark frame, a page switch or blur mid-drag, two undos, the row cap and fade, the Finder preset's cancel, Shift-click after ⌘-clicks | every case `left: 0`, `errs: []`; `finderCancel` keeps the lone block picked after a cancel, as the Finder does |

A sticky control bar sits at the top of the lab page, so the scripts scroll each block to the middle of the window before pressing its grip; a grip under the bar gets the bar's click instead. The drags in `scattered.cjs` put the pile's top just below the bar instead, because a target under the bar would set off the edge autoscroll, as a real drag there would.
