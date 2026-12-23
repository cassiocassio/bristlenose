/**
 * A tag name means one tag however its accent is spelt (22 Dec 2026). Text pasted from macOS
 * file names and other apps often spells "é" as "e" + U+0301, which looks like the keyboard's
 * U+00E9 and compares unequal, so a pasted name made a second tag beside the typed one.
 */
import { render, screen, fireEvent } from "@testing-library/react";
import { TagInput } from "./TagInput";
import type { TagVocabularyGroup } from "./TagInput";
import { tagNameKey } from "../utils/tagName";

const COMPOSED = "Caf\u00e9";
const DECOMPOSED = "Cafe\u0301";

const GROUPS: TagVocabularyGroup[] = [
  {
    groupName: "Uncategorised",
    colourSet: "",
    frameworkId: null,
    tags: [{ name: COMPOSED, colourIndex: 0, id: 18 }],
  },
];

function setup(onCommit = vi.fn()) {
  render(
    <TagInput
      vocabulary={[COMPOSED]}
      groupedVocabulary={GROUPS}
      onCommit={onCommit}
      onCancel={vi.fn()}
    />,
  );
  return onCommit;
}

describe("TagInput accent spellings", () => {
  it("the two spellings share one key", () => {
    expect(COMPOSED).not.toBe(DECOMPOSED);
    expect(tagNameKey(DECOMPOSED)).toBe(tagNameKey(COMPOSED));
  });

  it("a pasted decomposed name commits the existing tag, composed", () => {
    const onCommit = setup();
    const input = screen.getByPlaceholderText("tag");
    fireEvent.change(input, { target: { value: DECOMPOSED } });
    fireEvent.keyDown(input, { key: "Enter" });
    expect(onCommit).toHaveBeenCalledWith(COMPOSED, {
      id: 18,
      groupName: "Uncategorised",
      colourSet: "",
      colourIndex: 0,
    });
  });

  it("a new decomposed name is committed composed", () => {
    const onCommit = setup();
    const input = screen.getByPlaceholderText("tag");
    fireEvent.change(input, { target: { value: "Ne\u0301e" } });
    fireEvent.keyDown(input, { key: "Enter" });
    expect(onCommit).toHaveBeenCalledWith("N\u00e9e");
  });

  it("the ghost completes an old decomposed name without a stray accent", () => {
    // A row stored decomposed before names were composed on write: one code unit longer
    // per accent, so slicing it at the typed length started the ghost on the U+0301.
    const stored = "Cafe\u0301 au lait";
    const { container } = render(
      <TagInput vocabulary={[stored]} onCommit={vi.fn()} onCancel={vi.fn()} />,
    );
    const input = screen.getByPlaceholderText("tag");
    fireEvent.change(input, { target: { value: COMPOSED } });
    expect(container.querySelector(".tag-ghost")?.textContent).toBe(" au lait");
    // And with the suggestion arrowed to, the other slicing path.
    fireEvent.keyDown(input, { key: "ArrowDown" });
    expect(container.querySelector(".tag-ghost")?.textContent).toBe(" au lait");
  });
});
