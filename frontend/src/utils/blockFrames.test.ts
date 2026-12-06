/**
 * The block frame's placement (utils/blockFrames.ts; the look is
 * theme/molecules/block-frame.css): one frame per block, adjacent frames meeting
 * half way across the gap, with their meeting corners square.
 */

import { afterEach, describe, expect, it } from "vitest";
import { contentBox, drawBlockFrames, frameBoxes } from "./blockFrames";

const box = (top: number, bottom: number, left = 0, right = 100) => ({ top, bottom, left, right });

describe("frameBoxes", () => {
  it("frames a block alone on its own box, with no joins", () => {
    expect(frameBoxes([[box(10, 30)]])).toEqual([
      { top: 10, bottom: 30, left: 0, right: 100, joinedStart: false, joinedEnd: false },
    ]);
  });

  it("in a run of three, the middle frame meets both neighbours: four square corners", () => {
    const [a, b, c] = frameBoxes([[box(0, 20), box(40, 60), box(70, 100)]]);
    expect([a.joinedStart, a.joinedEnd]).toEqual([false, true]);
    expect([b.joinedStart, b.joinedEnd]).toEqual([true, true]);
    expect([c.joinedStart, c.joinedEnd]).toEqual([true, false]);
    // They meet half way across each gap, so the run has no hole in it.
    expect([a.bottom, b.top]).toEqual([30, 30]);
    expect([b.bottom, c.top]).toEqual([65, 65]);
  });

  it("gives a run's frames its widest edges, and keeps separate runs apart", () => {
    const boxes = frameBoxes([[box(0, 10, 20, 80), box(20, 30, 0, 100)], [box(50, 60, 10, 90)]]);
    expect(boxes.map((b) => [b.left, b.right])).toEqual([[0, 100], [0, 100], [10, 90]]);
    expect(boxes[2]).toMatchObject({ joinedStart: false, joinedEnd: false });
  });
});

describe("contentBox", () => {
  afterEach(() => {
    document.body.replaceChildren();
  });

  /** A card block: an empty title slot (0–30), the card (30–100), an empty note slot (100–130). */
  function cardBlock() {
    const block = document.createElement("div");
    const title = document.createElement("input");
    title.placeholder = "Title";
    const card = document.createElement("div");
    const note = document.createElement("textarea");
    note.placeholder = "Note";
    block.append(title, card, note);
    document.body.append(block);
    const at = (el: Element, top: number, bottom: number) =>
      (el.getBoundingClientRect = () => ({ top, bottom, left: 0, right: 100, height: bottom - top }) as DOMRect);
    at(block, 0, 130);
    at(title, 0, 30);
    at(card, 30, 100);
    at(note, 100, 130);
    return { block, title, note };
  }

  it("leaves a card's empty title and note slots out of its frame (owner, 6 Dec: collapse them)", () => {
    const { block } = cardBlock();
    expect(contentBox(block)).toMatchObject({ top: 30, bottom: 100 });
  });

  it("takes a slot in once it holds words, or while it is typed in", () => {
    const { block, title, note } = cardBlock();
    title.value = "Why they stall";
    expect(contentBox(block)).toMatchObject({ top: 0, bottom: 100 });
    note.focus();
    expect(contentBox(block)).toMatchObject({ top: 0, bottom: 130 });
  });

  it("is the block's own box when it has no slots", () => {
    const p = document.createElement("p");
    document.body.append(p);
    p.getBoundingClientRect = () => ({ top: 5, bottom: 25, left: 0, right: 80 }) as DOMRect;
    expect(contentBox(p)).toEqual({ top: 5, bottom: 25, left: 0, right: 80 });
  });
});

describe("drawBlockFrames", () => {
  afterEach(() => {
    document.body.replaceChildren();
  });

  it("draws one frame per block on a layer behind the host's content, and clears it", () => {
    const host = document.createElement("div");
    const blocks = [document.createElement("p"), document.createElement("p")];
    host.append(...blocks);
    document.body.append(host);
    drawBlockFrames(host, [blocks]);
    const layer = host.firstElementChild as HTMLElement;
    expect(layer.className).toBe("bn-block-frame-layer");
    expect(layer.getAttribute("aria-hidden")).toBe("true");
    const frames = [...layer.children];
    expect(frames.map((f) => f.className)).toEqual(["bn-block-frame", "bn-block-frame"]);
    expect(frames.map((f) => [f.hasAttribute("data-joined-start"), f.hasAttribute("data-joined-end")])).toEqual([
      [false, true],
      [true, false],
    ]);
    drawBlockFrames(host, []);
    expect(layer.children).toHaveLength(0);
  });
});
