/**
 * Places the design system's block frame (bristlenose/theme/molecules/
 * block-frame.css, tokens --bn-block-frame-*) behind blocks of writing: the
 * look of a selected block, and of one being dragged. The look is the theme's;
 * this file only measures and places.
 *
 * One frame per block. In a run of adjacent blocks, two frames meet half way
 * across the gap between their blocks (`data-joined-start` / `data-joined-end`,
 * which square those corners and share one hairline), because a block's
 * margins, which differ by kind of block, are not something CSS can reach
 * across.
 *
 * The frames go on a layer the host keeps behind its content; the host carries
 * `.bn-block-frame-host`, which makes that layer sit behind the text.
 */

export interface BlockBox {
  top: number;
  bottom: number;
  left: number;
  right: number;
}

export interface FrameBox extends BlockBox {
  joinedStart: boolean;
  joinedEnd: boolean;
}

/** Where each block's frame goes: `runs` are runs of adjacent blocks, each in
 *  page order. A run's frames share its widest left and right edges. */
export function frameBoxes(runs: BlockBox[][]): FrameBox[] {
  const out: FrameBox[] = [];
  for (const run of runs) {
    if (!run.length) continue;
    const left = Math.min(...run.map((b) => b.left));
    const right = Math.max(...run.map((b) => b.right));
    run.forEach((b, i) => {
      const prev = run[i - 1];
      const next = run[i + 1];
      out.push({
        top: prev ? (prev.bottom + b.top) / 2 : b.top,
        bottom: next ? (b.bottom + next.top) / 2 : b.bottom,
        left,
        right,
        joinedStart: Boolean(prev),
        joinedEnd: Boolean(next),
      });
    });
  }
  return out;
}

/** An empty field nobody is typing in: its placeholder is all it shows. */
function unusedField(el: Element): boolean {
  return (
    (el instanceof HTMLInputElement || el instanceof HTMLTextAreaElement) &&
    el.placeholder !== "" &&
    el.value === "" &&
    el.ownerDocument.activeElement !== el
  );
}

/** What a block's frame wraps: the block, less any unused field (a card's empty
 *  title or note slot), so the frame hugs what shows. The slots keep their
 *  room on the page: collapsing them would move everything below the moment a
 *  block is selected, and move the block under the pointer as a drag starts
 *  (owner, 6 Dec 2026: "collapse them"). */
export function contentBox(el: HTMLElement): BlockBox {
  const whole = el.getBoundingClientRect();
  const field = [...el.querySelectorAll("input, textarea")].find(unusedField);
  const parts = field?.parentElement
    ? [...field.parentElement.children].filter(
        (c) => !unusedField(c) && getComputedStyle(c).position !== "absolute" && c.getBoundingClientRect().height > 0,
      )
    : [];
  if (!parts.length) return { top: whole.top, bottom: whole.bottom, left: whole.left, right: whole.right };
  const rects = parts.map((c) => c.getBoundingClientRect());
  return {
    top: Math.min(...rects.map((r) => r.top)),
    bottom: Math.max(...rects.map((r) => r.bottom)),
    left: whole.left,
    right: whole.right,
  };
}

const LAYER = "bn-block-frame-layer";

/** Draw a frame behind each element of `runs` (runs of adjacent blocks, in page
 *  order) on `host`'s frame layer; no runs clears it. */
export function drawBlockFrames(host: HTMLElement, runs: HTMLElement[][]): void {
  let layer = host.querySelector<HTMLElement>(`:scope > .${LAYER}`);
  if (!runs.some((r) => r.length)) {
    layer?.replaceChildren();
    return;
  }
  if (!layer) {
    layer = document.createElement("div");
    layer.className = LAYER;
    layer.setAttribute("aria-hidden", "true");
    host.prepend(layer);
  }
  const origin = layer.getBoundingClientRect();
  const boxes = frameBoxes(
    runs.map((run) =>
      run.map((el) => {
        const r = contentBox(el);
        return {
          top: r.top - origin.top,
          bottom: r.bottom - origin.top,
          left: r.left - origin.left,
          right: r.right - origin.left,
        };
      }),
    ),
  );
  while (layer.children.length > boxes.length) layer.lastElementChild?.remove();
  while (layer.children.length < boxes.length) {
    const frame = document.createElement("div");
    frame.className = "bn-block-frame";
    layer.append(frame);
  }
  boxes.forEach((b, i) => {
    const frame = layer.children[i] as HTMLElement;
    frame.style.top = `${b.top}px`;
    frame.style.left = `${b.left}px`;
    frame.style.width = `${b.right - b.left}px`;
    frame.style.height = `${b.bottom - b.top}px`;
    frame.toggleAttribute("data-joined-start", b.joinedStart);
    frame.toggleAttribute("data-joined-end", b.joinedEnd);
  });
}
