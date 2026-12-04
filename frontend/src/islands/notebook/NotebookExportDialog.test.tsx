/**
 * Export Notebook… and Save Notebook As (docs/design-notebook.md §12.2–12.3).
 * What a researcher would notice: an export of an older draft than the one on
 * screen; a participant named in a file they asked to anonymise, with no word
 * of warning; a click that does nothing.
 */

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { NotebookExportDialog } from "./NotebookExportDialog";
import { resetNotebookFlushForTests, setNotebookBlock, setNotebookFlusher } from "./notebookFlush";
import { ensureNotebookStrings } from "./notebookStrings";

const respond = (body: unknown) =>
  new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });

let clicked: string[] = [];

describe("NotebookExportDialog", () => {
  beforeEach(async () => {
    await ensureNotebookStrings();
    clicked = [];
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
      clicked.push(this.getAttribute("href") ?? "");
    });
  });
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
    resetNotebookFlushForTests();
    cleanup();
  });

  it("saves what is on screen first, then downloads", async () => {
    const order: string[] = [];
    setNotebookFlusher(async () => {
      order.push("flush");
      return true;
    });
    const onClose = vi.fn();
    render(<NotebookExportDialog format="md" onClose={onClose} />);
    await act(async () => {
      fireEvent.click(screen.getByTestId("bn-notebook-export-go"));
    });
    await waitFor(() => expect(clicked).toHaveLength(1));
    expect(order).toEqual(["flush"]);
    expect(clicked[0]).toMatch(/\/notebook\/export\.md\?/);
    expect(onClose).toHaveBeenCalled();
  });

  it("does not export when the screen could not be saved, and says so", async () => {
    setNotebookFlusher(async () => false);
    render(<NotebookExportDialog format="html" onClose={vi.fn()} />);
    await act(async () => {
      fireEvent.click(screen.getByTestId("bn-notebook-export-go"));
    });
    expect(clicked).toEqual([]);
    expect(screen.getByRole("alert").textContent).toBe("Your latest changes aren’t saved.");
  });

  it("stops on names found in the writing when names are removed, then exports on Export Anyway", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => respond({ names: { status: "found", hits: [{}, {}] } })),
    );
    render(<NotebookExportDialog format="docx" onClose={vi.fn()} />);
    fireEvent.click(screen.getByRole("checkbox"));
    await act(async () => {
      fireEvent.click(screen.getByTestId("bn-notebook-export-go"));
    });
    expect(clicked).toEqual([]);
    expect(screen.getByRole("alert").textContent).toContain("2 places");
    // The override is never the default: the primary button is now Cancel.
    expect(screen.queryByTestId("bn-notebook-export-go")).toBeNull();
    expect(document.querySelector(".bn-btn-primary")?.textContent).toBe("Cancel");
    const anyway = screen.getByTestId("bn-notebook-export-anyway");
    expect(anyway.textContent).toBe("Save Anyway");
    await act(async () => {
      fireEvent.click(anyway);
    });
    await waitFor(() => expect(clicked).toHaveLength(1));
    expect(clicked[0]).toMatch(/export\.docx\?anonymise=true/);
  });

  it("exports at once when the check finds none, or had nothing to look for", async () => {
    for (const status of ["found_none", "not_checked"]) {
      clicked = [];
      vi.stubGlobal("fetch", vi.fn(async () => respond({ names: { status, hits: [] } })));
      render(<NotebookExportDialog format="html" onClose={vi.fn()} />);
      fireEvent.click(screen.getByRole("checkbox"));
      await act(async () => {
        fireEvent.click(screen.getByTestId("bn-notebook-export-go"));
      });
      await waitFor(() => expect(clicked).toHaveLength(1));
      expect(clicked[0]).toMatch(/export\.html\?anonymise=true&locale=/);
      cleanup();
    }
  });

  it("downloads nothing when Cancel comes while it is still saving", async () => {
    let release: (v: boolean) => void = () => {};
    setNotebookFlusher(() => new Promise<boolean>((r) => (release = r)));
    const onClose = vi.fn();
    render(<NotebookExportDialog format="md" onClose={onClose} />);
    await act(async () => {
      fireEvent.click(screen.getByTestId("bn-notebook-export-go"));
    });
    fireEvent.click(screen.getByText("Cancel"));
    await act(async () => {
      release(true);
    });
    expect(clicked).toEqual([]);
  });

  it("will not export while unsent text waits elsewhere (a lens reloading, carried text)", async () => {
    setNotebookBlock("loading", true);
    render(<NotebookExportDialog format="html" onClose={vi.fn()} />);
    await act(async () => {
      fireEvent.click(screen.getByTestId("bn-notebook-export-go"));
    });
    expect(clicked).toEqual([]);
    expect(screen.getByRole("alert").textContent).toBe("Your latest changes aren’t saved.");
  });
});
