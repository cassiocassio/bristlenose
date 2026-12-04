/**
 * Export Notebook…'s page (docs/design-notebook.md §12.1): the notebook drawn
 * from data, read-only, in a file someone else opens. What would be noticed:
 * typed markup that runs, a link to somewhere the editor never allows, a clip
 * that points at nothing.
 */

import { describe, expect, it } from "vitest";
import { render } from "@testing-library/react";
import { NotebookPage, clipUrl, type NotebookIr } from "./NotebookPage";

const ir: NotebookIr = {
  blocks: [
    { kind: "title", inlines: [{ kind: "text", text: "Findings" }] },
    { kind: "heading", inlines: [{ kind: "text", text: "Banking" }] },
    {
      kind: "paragraph",
      inlines: [
        { kind: "text", text: "<img src=x onerror=alert(1)>" },
        { kind: "text", text: "safe", href: "https://a.example" },
        { kind: "text", text: "unsafe", href: "javascript:alert(1)" },
      ],
    },
    { kind: "list", ordered: true, start: 3, items: [[{ kind: "paragraph", inlines: [{ kind: "text", text: "third" }] }]] },
    { kind: "evidence", title: "Linking", quote: "It broke", who: "p1", timecode: "00:10", clip: "clips/01 p1 00-10.mp4", note: "Twice" },
  ],
};

describe("NotebookPage", () => {
  it("draws the writing and the evidence as written, and runs nothing typed", () => {
    const { container } = render(<NotebookPage ir={ir} />);
    expect(container.querySelector("h1")?.textContent).toBe("Findings");
    expect(container.querySelector("h2")?.textContent).toBe("Banking");
    expect(container.querySelector("img")).toBeNull();
    expect(container.textContent).toContain("<img src=x onerror=alert(1)>");
    expect(container.querySelector("ol")?.getAttribute("start")).toBe("3");
    expect(container.querySelector("blockquote")?.textContent).toBe("“It broke”");
    expect(container.querySelector("figcaption")?.textContent).toBe("— p1, 00:10");
  });

  it("links only what the editor allows", () => {
    const { container } = render(<NotebookPage ir={ir} />);
    const links = [...container.querySelectorAll("a")].map((a) => a.getAttribute("href"));
    expect(links).toEqual(["https://a.example"]);
  });

  it("plays a clip from the folder beside the page, whatever its name holds", () => {
    const { container } = render(<NotebookPage ir={ir} />);
    // Encoded, and a millisecond in so WebKit draws a first frame.
    expect(container.querySelector("video")?.getAttribute("src")).toBe("clips/01%20p1%2000-10.mp4#t=0.001");
    expect(clipUrl("clips/01 p1 #2 50%41.mp4")).toBe("clips/01%20p1%20%232%2050%2541.mp4");
  });

  it("gives a sound-only clip an audio player", () => {
    const { container } = render(
      <NotebookPage ir={{ blocks: [{ kind: "evidence", quote: "q", clip: "clips/a.m4a", audio: true }] }} />,
    );
    expect(container.querySelector("video")).toBeNull();
    expect(container.querySelector("audio")?.getAttribute("src")).toBe("clips/a.m4a");
  });

  it("draws a signal card with its finding, and runs nothing typed in it", () => {
    const { container } = render(
      <NotebookPage
        ir={{
          blocks: [
            {
              kind: "signal",
              title: "Why it stalls",
              label: "Frustration",
              place: "Checkout",
              finding: "<b>The bank step</b>",
              narrative: "Three of five stopped.",
              note: "Ask design",
            },
          ],
        }}
      />,
    );
    const card = container.querySelector(".bn-nbp-signal")!;
    expect(card.querySelector("strong")!.textContent).toBe("Frustration");
    expect(card.textContent).toContain("· Checkout");
    expect(card.textContent).toContain("<b>The bank step</b>"); // text, not markup
    expect(card.querySelector("b")).toBeNull();
    expect(card.textContent).toContain("Three of five stopped.");
    expect(card.querySelector(".bn-nbp-note")!.textContent).toBe("Ask design");
  });

  it("keeps an empty line the researcher left", () => {
    const { container } = render(<NotebookPage ir={{ blocks: [{ kind: "paragraph", inlines: [] }] }} />);
    expect(container.querySelector("p br")).not.toBeNull();
  });
});
