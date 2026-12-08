/**
 * A generated card made the researcher's own (CardPieces.tsx, cardVersion.ts;
 * docs/design-notebook-editing-generated.md §0). What a researcher would notice
 * if these broke: a piece they removed comes back, or the last one can be
 * removed leaving an empty card; words they typed are lost on Return, or kept
 * on Escape; Revert leaves something behind; ⌘Z undoes two steps at once, or
 * none; an unchanged edit marks the card changed.
 */

import { act, fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { getUndoState, resetUndoStore, undo } from "../../contexts/UndoStore";
import { CardPieces, Piece, PieceText } from "./CardPieces";
import { tidy, withHidden, withText, type CardVersion } from "./cardVersion";

vi.mock("../../utils/dissolve", () => ({
  dissolve: () => Promise.resolve(),
  undissolve: () => {},
}));

function Card({ start = null, readOnly = false }: { start?: CardVersion | null; readOnly?: boolean }) {
  const [version, setVersion] = useState<CardVersion | null>(start);
  return (
    <>
      <CardPieces version={version} onChange={setVersion} readOnly={readOnly}>
        <Piece id="headline">
          <PieceText id="finding" generated="Bank details too early" />
        </Piece>
        <Piece id="claim">
          <PieceText id="claim" generated="People stopped at the bank step.">
            <mark>People stopped</mark> at the bank step.
          </PieceText>
        </Piece>
        <Piece id="footer">footer</Piece>
      </CardPieces>
      <output data-testid="version">{JSON.stringify(version)}</output>
    </>
  );
}

const version = () => JSON.parse(screen.getByTestId("version").textContent || "null");
const removeButton = (piece: string) =>
  document.querySelector(`[data-piece="${piece}"] > .bn-piece-remove`) as HTMLButtonElement;
const words = (id: string) => document.querySelector(`[data-piece-text="${id}"]`) as HTMLElement;

async function edit(id: string, typed: string, key: "Enter" | "Escape" | "blur" = "Enter") {
  await act(async () => fireEvent.click(words(id)));
  const el = words(id);
  expect(el.getAttribute("contenteditable")).toBe("true");
  await act(async () => {
    el.textContent = typed;
    if (key === "blur") fireEvent.blur(el);
    else fireEvent.keyDown(el, { key });
  });
}

beforeEach(() => {
  resetUndoStore();
});

describe("cardVersion", () => {
  it("is null when it says nothing, and sorted and unique when it does", () => {
    expect(tidy({ text: {}, hidden: [] })).toBeNull();
    expect(tidy({ hidden: ["q:2", "chip", "chip"] })).toEqual({ hidden: ["chip", "q:2"] });
  });
  it("treats words equal to the generated ones, spacing aside, or empty, as no edit", () => {
    expect(withText(null, "claim", "  Same  words ", "Same words")).toBeNull();
    expect(withText({ text: { claim: "Mine" } }, "claim", "   ", "Generated")).toBeNull();
    expect(withText(null, "claim", " Mine ", "Generated")).toEqual({ text: { claim: "Mine" } });
  });
  it("hides and shows a piece", () => {
    const v = withHidden(null, "chip", true);
    expect(v).toEqual({ hidden: ["chip"] });
    expect(withHidden(v, "chip", false)).toBeNull();
  });
});

describe("CardPieces", () => {
  it("removes a piece with its ×, and one undo step puts it back", async () => {
    render(<Card />);
    await act(async () => fireEvent.click(removeButton("footer")));
    expect(version()).toEqual({ hidden: ["footer"] });
    expect(document.querySelector('[data-piece="footer"]')).toBeNull();
    expect(getUndoState().undoAction).toBe("removePiece");
    await act(async () => void (await undo()));
    expect(version()).toBeNull();
    expect(document.querySelector('[data-piece="footer"]')?.className).toContain("bn-piece-arriving");
  });

  it("never removes the last piece left", async () => {
    render(<Card start={{ hidden: ["headline", "claim"] }} />);
    await act(async () => fireEvent.click(removeButton("footer")));
    expect(version()).toEqual({ hidden: ["headline", "claim"] });
    expect(getUndoState().canUndo).toBe(false);
  });

  it("keeps typed words on Return, as plain text, and draws them instead of the rich generated ones", async () => {
    render(<Card />);
    await edit("claim", "Two of five  gave up.", "Enter");
    expect(version()).toEqual({ text: { claim: "Two of five gave up." } });
    expect(words("claim").textContent).toBe("Two of five gave up.");
    expect(words("claim").querySelector("mark")).toBeNull();
    expect(words("claim").getAttribute("contenteditable")).toBeNull();
  });

  it("Return then the blur it causes is one edit, one undo step", async () => {
    render(<Card />);
    await edit("claim", "Mine.", "Enter");
    await act(async () => fireEvent.blur(words("claim")));
    await act(async () => void (await undo()));
    expect(version()).toBeNull();
    expect(getUndoState().canUndo).toBe(false);
  });

  it("keeps them on leaving the words too", async () => {
    render(<Card />);
    await edit("finding", "Bank details, before a price", "blur");
    expect(version()).toEqual({ text: { finding: "Bank details, before a price" } });
  });

  it("puts them back on Escape, and records nothing", async () => {
    render(<Card />);
    await edit("finding", "Something else", "Escape");
    expect(version()).toBeNull();
    expect(words("finding").textContent).toBe("Bank details too early");
    expect(getUndoState().canUndo).toBe(false);
  });

  it("records nothing when the words did not change", async () => {
    render(<Card />);
    await edit("finding", "Bank details too early", "Enter");
    expect(version()).toBeNull();
    expect(getUndoState().canUndo).toBe(false);
    expect(document.querySelector(".bn-piece-revert")).toBeNull();
  });

  it("undoes one step at a time: the edit, then the removal", async () => {
    render(<Card />);
    await act(async () => fireEvent.click(removeButton("footer")));
    await edit("claim", "Mine.", "Enter");
    expect(version()).toEqual({ hidden: ["footer"], text: { claim: "Mine." } });
    await act(async () => void (await undo()));
    expect(version()).toEqual({ hidden: ["footer"] });
    await act(async () => void (await undo()));
    expect(version()).toBeNull();
  });

  it("has one Revert once anything differs, which takes the whole card back and is itself one step", async () => {
    render(<Card />);
    expect(document.querySelector(".bn-piece-revert")).toBeNull();
    await act(async () => fireEvent.click(removeButton("footer")));
    await edit("finding", "Mine", "Enter");
    const revert = screen.getByRole("button", { name: "revertCard" });
    await act(async () => fireEvent.click(revert));
    expect(version()).toBeNull();
    expect(words("finding").textContent).toBe("Bank details too early");
    expect(document.querySelector('[data-piece="footer"]')).not.toBeNull();
    expect(document.querySelectorAll(".bn-piece-revert")).toHaveLength(0);
    await act(async () => void (await undo()));
    expect(version()).toEqual({ hidden: ["footer"], text: { finding: "Mine" } });
  });

  it("read only: the version as it is, and no ×, no Revert, no editing", async () => {
    render(<Card start={{ hidden: ["footer"], text: { claim: "Mine." } }} readOnly />);
    expect(document.querySelector(".bn-piece-remove")).toBeNull();
    expect(document.querySelector(".bn-piece-revert")).toBeNull();
    expect(words("claim").textContent).toBe("Mine.");
    fireEvent.click(words("claim"));
    expect(words("claim").getAttribute("contenteditable")).toBeNull();
  });

  it("outside a card that opted in, pieces draw as plain content", () => {
    render(
      <Piece id="x">
        <PieceText id="y" generated="Plain" />
      </Piece>,
    );
    expect(screen.getByText("Plain")).toBeTruthy();
    expect(document.querySelector(".bn-piece-remove, [data-piece], [data-piece-text]")).toBeNull();
  });
});
