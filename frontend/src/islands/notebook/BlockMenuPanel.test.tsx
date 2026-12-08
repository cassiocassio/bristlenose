/**
 * The block menu as a browser draws it. What a researcher would notice: a
 * menu that leaves the keyboard nowhere when it closes, a key that also fires
 * a report shortcut behind it, or a tick on an item that is not a state.
 */

import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { BlockMenuPanel } from "./BlockMenuPanel";
import type { BlockMenu } from "./blockMenu";
import { ensureNotebookStrings } from "./notebookStrings";

beforeAll(() => ensureNotebookStrings());
afterEach(cleanup);

const MENU: BlockMenu = [
  [{ command: "copy" }],
  [{ command: "star", on: true }, { command: "toggleClip", on: true }],
  [{ command: "heading", on: true }],
];

function draw(onRefocus = vi.fn(), onClose = vi.fn(), onChoose = vi.fn()) {
  const page = document.createElement("div");
  document.body.append(page);
  const r = render(
    <BlockMenuPanel menu={MENU} x={10} y={10} page={page} onRefocus={onRefocus} onClose={onClose} onChoose={onChoose} />,
  );
  return { ...r, onRefocus, onClose, onChoose };
}

describe("the block menu in a browser", () => {
  it("says the other state in words, and ticks only Heading", () => {
    draw();
    expect(screen.getAllByRole("menuitem").map((r) => r.textContent)).toEqual(["Copy", "Unstar", "Hide Clip"]);
    const heading = screen.getByRole("menuitemcheckbox");
    expect(heading.getAttribute("aria-checked")).toBe("true");
    expect(heading.querySelector("svg")).not.toBeNull();
    expect(screen.getByText("Unstar").parentElement!.querySelector("svg")).toBeNull();
  });

  it("closes on Escape, and gives the page its focus back when it goes", () => {
    const { onClose, onRefocus, unmount } = draw();
    screen.getAllByRole("menuitem")[0].focus();
    fireEvent.keyDown(screen.getByRole("menu"), { key: "Escape" });
    expect(onClose).toHaveBeenCalled();
    unmount();
    expect(onRefocus).toHaveBeenCalled();
  });

  it("leaves focus where a press elsewhere put it", () => {
    const { onRefocus, unmount } = draw();
    const field = document.createElement("input");
    document.body.append(field);
    field.focus();
    unmount();
    expect(onRefocus).not.toHaveBeenCalled();
  });

  it("shows the focused row once a key is used, not when opened by the mouse", () => {
    draw();
    const menu = screen.getByRole("menu");
    expect(menu.hasAttribute("data-keys")).toBe(false);
    fireEvent.keyDown(screen.getAllByRole("menuitem")[0], { key: "ArrowDown" });
    // block-menu.css draws the focused row under [data-keys]: WebKit does not
    // count a row focused on ↓ as :focus-visible (seen in WebKit, 8 Dec).
    expect(menu.hasAttribute("data-keys")).toBe(true);
  });

  it("keeps its keys from the report's shortcuts behind it", () => {
    const behind = vi.fn();
    document.addEventListener("keydown", behind);
    draw();
    fireEvent.keyDown(screen.getAllByRole("menuitem")[0], { key: "m" });
    document.removeEventListener("keydown", behind);
    expect(behind).not.toHaveBeenCalled();
  });
});
