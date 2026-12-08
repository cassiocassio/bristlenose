import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { NotebookTypeMenu } from "./NotebookTypeMenu";
import { _resetNotebookType, getNotebookType, setNotebookType } from "../../contexts/NotebookTypeStore";
import { _resetDisplayPrefs, getDisplayPrefs } from "../../contexts/DisplayPrefsStore";

beforeEach(() => {
  localStorage.clear();
  _resetNotebookType();
  _resetDisplayPrefs();
});
afterEach(() => {
  _resetNotebookType();
  _resetDisplayPrefs();
});

function openMenu() {
  render(<NotebookTypeMenu />);
  fireEvent.click(screen.getByTestId("bn-nb-type-trigger"));
  return screen.getByTestId("bn-nb-type-menu");
}

describe("NotebookTypeMenu", () => {
  it("opens with Serif, Medium and Break ticked, and five choices besides Break", () => {
    const menu = openMenu();
    expect(menu).toHaveAttribute("role", "menu");
    expect(screen.getByTestId("bn-nb-type-font-serif")).toHaveAttribute("aria-checked", "true");
    expect(screen.getByTestId("bn-nb-type-font-sans")).toHaveAttribute("aria-checked", "false");
    expect(screen.getByTestId("bn-nb-type-size-medium")).toHaveAttribute("aria-checked", "true");
    expect(screen.getByTestId("bn-nb-type-breaks")).toHaveAttribute("aria-checked", "true");
    expect(screen.getAllByRole("menuitemradio")).toHaveLength(5);
  });

  it("sets the Notebook's type and stays open to try another", () => {
    openMenu();
    fireEvent.click(screen.getByTestId("bn-nb-type-font-sans"));
    fireEvent.click(screen.getByTestId("bn-nb-type-size-large"));
    expect(getNotebookType()).toEqual({ font: "sans", size: 1 });
    expect(screen.getByTestId("bn-nb-type-menu")).toBeInTheDocument();
    expect(screen.getByTestId("bn-nb-type-size-large")).toHaveAttribute("aria-checked", "true");
  });

  it("ticks a size only on exactly a stop, as Display's Density rows", () => {
    setNotebookType("size", 0.62); // set between the stops by the Mac's slider
    openMenu();
    for (const stop of ["small", "medium", "large"]) {
      expect(screen.getByTestId(`bn-nb-type-size-${stop}`)).toHaveAttribute("aria-checked", "false");
    }
    fireEvent.click(screen.getByTestId("bn-nb-type-size-small"));
    expect(getNotebookType().size).toBe(0);
  });

  it("switches the shared Break setting, the one the Quotes menu shows", () => {
    openMenu();
    fireEvent.click(screen.getByTestId("bn-nb-type-breaks"));
    expect(getDisplayPrefs().breaks).toBe("off");
  });

  it("sets each Font row in the face it chooses", () => {
    openMenu();
    const serifAa = screen.getByTestId("bn-nb-type-font-serif").querySelector(".bn-nb-type-aa") as HTMLElement;
    const sansAa = screen.getByTestId("bn-nb-type-font-sans").querySelector(".bn-nb-type-aa") as HTMLElement;
    expect(serifAa.style.fontFamily).toBe("var(--bn-font-editorial)");
    expect(sansAa.style.fontFamily).toBe("var(--bn-font-body)");
  });
});
