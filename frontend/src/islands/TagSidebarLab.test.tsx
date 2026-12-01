import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";

import { resetSidebarStore } from "../contexts/SidebarStore";
import { TagSidebarLab, dropInCss } from "./TagSidebarLab";

function renderLab(search = "") {
  return render(
    <MemoryRouter initialEntries={[`/report/tag-sidebar-lab${search}`]}>
      <TagSidebarLab />
    </MemoryRouter>,
  );
}

/** A column's bar widths, row by row, for one tag name. */
function barWidth(col: HTMLElement, tag: string): string {
  const row = within(col).getAllByText(tag)[0].closest(".tag-row") as HTMLElement;
  const bar = row.querySelector<HTMLElement>(".tag-micro-bar, .tag-micro-bar-stack");
  return bar?.style.width ?? "none";
}

describe("TagSidebarLab", () => {
  beforeEach(() => {
    resetSidebarStore();
  });

  it("draws the shipped sidebar beside the two variants", () => {
    renderLab();
    const asIs = screen.getByTestId("bn-tsl-col-as-is");
    const scaled = screen.getByTestId("bn-tsl-col-scaled");
    const noTotal = screen.getByTestId("bn-tsl-col-scaled-no-total");
    // Context's only bar (social influence, 1 quote) fills its track as shipped,
    // and is one quote of thirteen on the codebook's one scale.
    expect(barWidth(asIs, "social influence")).toBe("100%");
    expect(barWidth(scaled, "social influence")).toBe("8%");
    expect(asIs.querySelectorAll(".group-total-row").length).toBeGreaterThan(0);
    expect(scaled.querySelectorAll(".group-total-row").length).toBeGreaterThan(0);
    expect(noTotal.querySelector(".group-total-row")).toBeNull();
    expect(noTotal).toHaveAttribute("data-separation", "flush");
    expect(asIs).not.toHaveAttribute("data-separation");
  });

  it("starts with Sentiment's codebook closed, as the study had it, and opens it locally", () => {
    renderLab();
    const asIs = screen.getByTestId("bn-tsl-col-as-is");
    expect(within(asIs).queryByText("frustration")).toBeNull();
    fireEvent.click(within(asIs).getAllByRole("button", { name: /Sentiment/ })[0]);
    expect(within(screen.getByTestId("bn-tsl-col-as-is")).getByText("frustration")).toBeInTheDocument();
  });

  it("follows the scale handle, and never rescales the shipped column", () => {
    renderLab("?scope=sidebar&hide=");
    expect(barWidth(screen.getByTestId("bn-tsl-col-scaled"), "friction")).toBe("41%");
    expect(barWidth(screen.getByTestId("bn-tsl-col-as-is"), "friction")).toBe("100%");
    fireEvent.change(screen.getByTestId("bn-tsl-scope"), { target: { value: "group" } });
    expect(barWidth(screen.getByTestId("bn-tsl-col-scaled"), "friction")).toBe("100%");
  });

  it("sets the track only on the variants' columns", () => {
    renderLab("?track=4");
    expect(screen.getByTestId("bn-tsl-col-scaled")).toHaveAttribute("data-track");
    expect(screen.getByTestId("bn-tsl-col-as-is")).not.toHaveAttribute("data-track");
  });
});

describe("dropInCss", () => {
  it("re-scopes the lab's rules to the sidebar and writes the track in", () => {
    const css = `/* header */\n.bn-tsl-col[data-separation="flush"] .codebook-body .tag-filter-group { margin-top: 0; }\n.bn-tsl-col[data-track] .tag-bar-track {\n    width: var(--bn-tsl-track, 2rem);\n}\n`;
    expect(dropInCss(css, 3)).toBe(
      ".tag-sidebar .codebook-body .tag-filter-group { margin-top: 0; }\n.tag-sidebar .tag-bar-track {\n    width: 3rem;\n}",
    );
  });
});
