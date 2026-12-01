import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { CodebookGroupColumn, MergeConfirm } from "./CodebookAuthoring";
import type { CodebookTagResponse } from "../utils/types";

const tag = (id: number, name: string): CodebookTagResponse => ({
  id,
  name,
  count: 1,
  colour_index: 0,
});

const noop = () => {};

describe("MergeConfirm", () => {
  it("renders a hostile tag name as text, never as markup", () => {
    const hostile = "<img src=x onerror=alert(1)>";
    render(
      <MergeConfirm
        pending={{ source: tag(1, hostile), target: tag(2, "Navigation") }}
        onConfirm={noop}
        onCancel={noop}
      />,
    );
    const dialog = screen.getByTestId("bn-merge-confirm");
    expect(document.querySelector("img")).toBeNull();
    // The name still reads, inside the copy's own <strong>.
    const strongs = dialog.querySelectorAll("strong");
    expect(Array.from(strongs, (s) => s.textContent)).toContain(hostile);
  });
});

describe("CodebookGroupColumn bar scale", () => {
  const group = {
    id: 7,
    name: "Pain points",
    subtitle: "Where things break down",
    colour_set: "emo",
    order: 0,
    tags: [
      { id: 1, name: "friction", count: 4, tentative_count: 0, colour_index: 0 },
      { id: 2, name: "dead end", count: 2, tentative_count: 0, colour_index: 1 },
    ],
    total_quotes: 6,
    is_default: false,
    framework_id: "uxr",
  };
  const noop = () => {};
  const renderColumn = (maxCount?: number) =>
    render(
      <CodebookGroupColumn
        group={group}
        allTagNames={["friction", "dead end"]}
        maxCount={maxCount}
        onUpdateGroup={noop}
        onDeleteGroup={noop}
        onCreateTag={noop}
        onDeleteTag={noop}
        onRenameTag={noop}
        onDragStart={noop}
        onDragEnd={noop}
        onDropTag={noop}
        onMergeDrop={noop}
      />,
    );
  const widths = (container: HTMLElement) =>
    [...container.querySelectorAll<HTMLElement>(".tag-micro-bar")].map((b) => b.style.width);

  it("scales to the group's own largest count by default", () => {
    expect(widths(renderColumn().container)).toEqual(["100%", "50%"]);
  });

  it("scales to the count the caller passes", () => {
    expect(widths(renderColumn(8).container)).toEqual(["50%", "25%"]);
  });
});
