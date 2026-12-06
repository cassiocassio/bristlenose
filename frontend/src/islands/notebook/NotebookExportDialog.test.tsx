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
    // No open clips unless a test says so: the one file downloads.
    vi.stubGlobal("fetch", vi.fn(async () => respond({ manifest: [] })));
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
    render(<NotebookExportDialog format="md" anonymise={false} onClose={onClose} />);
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
    render(<NotebookExportDialog format="html" anonymise={false} onClose={vi.fn()} />);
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
    render(<NotebookExportDialog format="docx" anonymise onClose={vi.fn()} />);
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
      render(<NotebookExportDialog format="html" anonymise onClose={vi.fn()} />);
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
    render(<NotebookExportDialog format="md" anonymise={false} onClose={onClose} />);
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
    render(<NotebookExportDialog format="html" anonymise={false} onClose={vi.fn()} />);
    await act(async () => {
      fireEvent.click(screen.getByTestId("bn-notebook-export-go"));
    });
    expect(clicked).toEqual([]);
    expect(screen.getByRole("alert").textContent).toBe("Your latest changes aren’t saved.");
  });

  it("takes open clips with it: the file and its clips, made together, as one download", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const posts: string[] = [];
    let polls = 0;
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        if (url.includes("/notebook/render")) return respond({ manifest: [{}, {}] });
        if (init?.method === "POST") {
          posts.push(url);
          return respond({ status: "running", progress: 0, total: 2 });
        }
        polls += 1;
        return respond(polls < 2 ? { status: "running", progress: 1 } : { status: "completed", missing: [] });
      }),
    );
    render(<NotebookExportDialog format="md" anonymise={false} onClose={vi.fn()} />);
    await act(async () => {
      fireEvent.click(screen.getByTestId("bn-notebook-export-go"));
    });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(2000);
    });
    await waitFor(() => expect(clicked).toHaveLength(1));
    expect(posts.some((u) => u.endsWith("/notebook/share"))).toBe(true);
    expect(clicked[0]).toBe("/api/projects/1/notebook/share/download?format=md");
    vi.useRealTimers();
  });

  it("downloads nothing when its export was cancelled: the folder holds an older one", async () => {
    // Security review, 6 Dec 2026: any status but "running" counted as done, so a
    // cancel (another window's) downloaded the previous export, names and all.
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        if (url.includes("/notebook/render")) return respond({ manifest: [{}] });
        if (init?.method === "POST") return respond({ status: "running", progress: 0, total: 1 });
        return respond({ status: "cancelled" });
      }),
    );
    render(<NotebookExportDialog format="md" anonymise onClose={vi.fn()} />);
    await act(async () => {
      fireEvent.click(screen.getByTestId("bn-notebook-export-go"));
    });
    await waitFor(() => expect(screen.getByRole("alert")).toBeTruthy(), { timeout: 4000 });
    expect(clicked).toEqual([]);
  });

  it("says which clips could not be made before it downloads the rest", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        if (url.includes("/notebook/render")) return respond({ manifest: [{}, {}, {}] });
        if (init?.method === "POST") return respond({ status: "incomplete", missing: [3] });
        return respond({ status: "incomplete", missing: [3] });
      }),
    );
    render(<NotebookExportDialog format="html" anonymise={false} onClose={vi.fn()} />);
    await act(async () => {
      fireEvent.click(screen.getByTestId("bn-notebook-export-go"));
    });
    await waitFor(() => expect(screen.getByRole("alert").textContent).toContain("1 clip couldn’t be made"));
    expect(clicked).toEqual([]);
    fireEvent.click(screen.getByTestId("bn-notebook-export-download"));
    expect(clicked).toEqual(["/api/projects/1/notebook/share/download?format=html"]);
  });
});
