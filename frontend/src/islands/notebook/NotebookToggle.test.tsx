/**
 * Add to Notebook on a card (docs/design-notebook.md §13): the click puts the
 * quote in with the analysis id, the button says so at once, and a refusal puts
 * it back as it was.
 */

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { NotebookMenuState, NotebookToggle, isInNotebook, noteMembership, setInNotebook } from "./NotebookToggle";
import { getUndoState, undo } from "../../contexts/UndoStore";
import { initFromQuotes } from "../../contexts/QuotesContext";
import { postNotebookActionState, postNotebookAdded } from "./notebookBridge";
import { onNotebookPulse } from "../../utils/notebookPulse";
import i18n from "../../i18n";
import enNotebook from "@locales/en/notebook.json";

vi.mock("./notebookBridge", async (orig) => ({
  ...(await orig<typeof import("./notebookBridge")>()),
  postNotebookActionState: vi.fn(),
  postNotebookAdded: vi.fn(),
}));

function respond(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

describe("NotebookToggle", () => {
  let calls: { url: string; init?: RequestInit }[] = [];
  beforeEach(() => {
    calls = [];
  });
  afterEach(() => vi.unstubAllGlobals());

  it("relabels itself when the notebook's strings arrive after it is drawn", async () => {
    // i18n review, 6 Dec: the notebook namespace loads late, and the Quotes
    // lens's button kept its English label until something else redrew it.
    render(<NotebookToggle domId="q-p1-5" inNotebook={false} />);
    const btn = screen.getByTestId("bn-quote-q-p1-5-notebook");
    act(() => {
      i18n.addResourceBundle("en", "notebook", { addToNotebook: "LATE LABEL" }, true, true);
    });
    try {
      expect(btn).toHaveAttribute("aria-label", "LATE LABEL");
    } finally {
      i18n.addResourceBundle("en", "notebook", enNotebook, true, true);
    }
  });

  it("adds the quote with the analysis id and shows it as in at once", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        calls.push({ url, init });
        if (url.includes("/notebook?client=")) return respond({ analysisGen: "g1", blocks: [], doc: {} });
        return respond({ blockId: "b", revision: 1, attached: true });
      }),
    );
    render(<NotebookToggle domId="q-p1-10" inNotebook={false} />);
    const btn = screen.getByTestId("bn-quote-q-p1-10-notebook");
    expect(btn.getAttribute("aria-label")).toBe("Add to Notebook");
    await act(async () => {
      fireEvent.click(btn);
    });
    await waitFor(() => expect(calls.some((c) => c.url.endsWith("/notebook/blocks"))).toBe(true));
    const add = calls.find((c) => c.url.endsWith("/notebook/blocks"));
    expect(JSON.parse(String(add?.init?.body))).toEqual({
      ref: { kind: "quote", id: "q-p1-10", gen: "g1" },
      place: "end",
    });
    await waitFor(() => expect(btn.getAttribute("aria-label")).toBe("Remove from Notebook"));
  });

  it("puts the button back when the server refuses", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => {
        if (url.includes("/notebook?client=")) return respond({ analysisGen: "g1", blocks: [], doc: {} });
        return respond({ reason: "hidden", detail: "a hidden quote cannot be added" }, 422);
      }),
    );
    render(<NotebookToggle domId="q-p1-20" inNotebook={false} />);
    const btn = screen.getByTestId("bn-quote-q-p1-20-notebook");
    await act(async () => {
      fireEvent.click(btn);
    });
    await waitFor(() => expect(btn.hasAttribute("aria-disabled")).toBe(false));
    expect(btn.getAttribute("aria-label")).toBe("Add to Notebook");
    // Said, not silent: the toast region carries why.
    await waitFor(() => expect(document.body.textContent).toContain("A hidden quote can’t go in the notebook."));
  });

  it("takes a quote out with one click when it is in", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        calls.push({ url, init });
        return respond({ blockId: "b", revision: 2 });
      }),
    );
    render(<NotebookToggle domId="q-p1-30" inNotebook={true} />);
    const btn = screen.getByTestId("bn-quote-q-p1-30-notebook");
    expect(btn.getAttribute("aria-label")).toBe("Remove from Notebook");
    await act(async () => {
      fireEvent.click(btn);
    });
    await waitFor(() => expect(calls.some((c) => c.url.endsWith("/notebook/blocks/remove"))).toBe(true));
    await waitFor(() => expect(btn.getAttribute("aria-label")).toBe("Add to Notebook"));
  });

  it("reads the analysis id again after a re-analyse, and the add lands", async () => {
    let gen = "old";
    const posted: string[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        if (url.includes("/notebook?client=")) return respond({ analysisGen: gen, blocks: [], doc: {} });
        const body = JSON.parse(String(init?.body));
        posted.push(body.ref.gen);
        if (body.ref.gen !== "new") return respond({ reason: "stale_reference" }, 409);
        return respond({ blockId: "b", revision: 1, attached: true });
      }),
    );
    await setInNotebook(["q-p1-40"], true, () => false); // reads "old" and caches it
    gen = "new"; // a re-analyse
    await setInNotebook(["q-p1-50"], true, () => false);
    expect(posted.slice(-2)).toEqual(["old", "new"]);
    expect(isInNotebook("q-p1-50", false)).toBe(true);
  });

  it("is undone by Edit ▸ Undo, as the star is", async () => {
    const urls: string[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => {
        urls.push(url);
        if (url.includes("/notebook?client=")) return respond({ analysisGen: "g1", blocks: [], doc: {} });
        return respond({ blockId: "b", revision: 1, attached: true });
      }),
    );
    await setInNotebook(["q-p1-60"], true, () => false);
    expect(getUndoState().undoAction).toBe("addToNotebook");
    await undo();
    expect(urls.some((u) => u.endsWith("/notebook/blocks/remove"))).toBe(true);
    expect(isInNotebook("q-p1-60", true)).toBe(false);
  });

  it("does not undo a quote that was already in the notebook", async () => {
    // Three selected, one already placed in the writing: undo takes out only the
    // two this add put in (review, 6 Dec: it took all three out).
    const removed: string[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        if (url.includes("/notebook?client=")) return respond({ analysisGen: "g1", blocks: [], doc: {} });
        const body = JSON.parse(String(init?.body));
        if (url.endsWith("/notebook/blocks/remove")) {
          removed.push(String(body.quoteId));
          return respond({ blockId: "b", revision: 2 });
        }
        if (body.ref.id === "q-p1-81") return respond({ reason: "already_in_notebook" }, 409);
        return respond({ blockId: "b", revision: 1, attached: true });
      }),
    );
    await setInNotebook(["q-p1-80", "q-p1-81", "q-p1-82"], true, () => false);
    await undo();
    expect(removed).toEqual(["q-p1-80", "q-p1-82"]);
    expect(isInNotebook("q-p1-81", false)).toBe(true);
  });

  it("gives way to the quotes load once it says something new", () => {
    noteMembership(["q-p1-70"], true); // the editor added it
    expect(isInNotebook("q-p1-70", false)).toBe(true);
    noteMembership(["q-p1-70"], false); // the editor took it out
    expect(isInNotebook("q-p1-70", true)).toBe(false);
  });

  it("lets a later quotes load win over a click's answer", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => {
        if (url.includes("/notebook?client=")) return respond({ analysisGen: "g1", blocks: [], doc: {} });
        return respond({ blockId: "b", revision: 1, attached: true });
      }),
    );
    await setInNotebook(["q-p1-80"], true, () => false);
    expect(isInNotebook("q-p1-80", false)).toBe(true); // the load has not caught up
    expect(isInNotebook("q-p1-80", true)).toBe(true); // it has
    // ...and later it says out (the block was deleted in the editor elsewhere).
    expect(isInNotebook("q-p1-80", false)).toBe(false);
  });
});

// §13: what the Mac's Quotes menu is told, so its item reads Add or Remove and
// Show in Notebook dims when the focused quote isn't there.
// The Notebook row's gulp (owner, 8 Dec 2026): once per add that lands, from
// the one place every trigger reaches, and never for a remove or a refusal.
describe("the Notebook row's gulp", () => {
  let pulses = 0;
  let stop: () => void = () => {};
  beforeEach(() => {
    pulses = 0;
    stop = onNotebookPulse(() => (pulses += 1));
    vi.mocked(postNotebookAdded).mockClear();
  });
  afterEach(() => {
    stop();
    vi.unstubAllGlobals();
  });

  function serve(answer: (id: string, remove: boolean) => Response): void {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        if (url.includes("/notebook?client=")) return respond({ analysisGen: "g1", blocks: [], doc: {} });
        const body = JSON.parse(String(init?.body));
        const remove = url.endsWith("/notebook/blocks/remove");
        return answer(remove ? String(body.quoteId) : String(body.ref.id), remove);
      }),
    );
  }
  const ok = () => respond({ blockId: "b", revision: 1, attached: true });

  it("gulps once for an add, and tells the Mac once", async () => {
    serve(ok);
    await setInNotebook(["q-p2-10"], true, () => false);
    expect(pulses).toBe(1);
    expect(postNotebookAdded).toHaveBeenCalledTimes(1);
  });

  it("gulps once for a selection, not once a quote", async () => {
    serve(ok);
    await setInNotebook(["q-p2-20", "q-p2-21", "q-p2-22"], true, () => false);
    expect(pulses).toBe(1);
    expect(postNotebookAdded).toHaveBeenCalledTimes(1);
  });

  it("does not gulp for a remove", async () => {
    serve(() => respond({ blockId: "b", revision: 2 }));
    await setInNotebook(["q-p2-30"], false, () => true);
    expect(pulses).toBe(0);
    expect(postNotebookAdded).not.toHaveBeenCalled();
  });

  it("does not gulp when the server refuses", async () => {
    serve(() => respond({ reason: "hidden", detail: "a hidden quote cannot be added" }, 422));
    await setInNotebook(["q-p2-40"], true, () => false);
    expect(pulses).toBe(0);
    expect(postNotebookAdded).not.toHaveBeenCalled();
  });

  it("does not gulp for a quote already in the notebook", async () => {
    serve(() => respond({ reason: "already_in_notebook" }, 409));
    await setInNotebook(["q-p2-50"], true, () => false);
    expect(pulses).toBe(0);
  });

  it("gulps when the first quote of a selection that lands is not the first asked", async () => {
    serve((id) => (id === "q-p2-60" ? respond({ reason: "already_in_notebook" }, 409) : ok()));
    await setInNotebook(["q-p2-60", "q-p2-61", "q-p2-62"], true, () => false);
    expect(pulses).toBe(1);
  });
});

describe("NotebookMenuState", () => {
  const q = (dom_id: string, in_notebook: boolean) =>
    ({
      dom_id, text: "t", participant_id: "p1", session_id: "s1", speaker_name: "p1",
      start_timecode: 1, end_timecode: 2, tags: [], deleted_badges: [], proposed_tags: [], in_notebook,
    }) as unknown as Parameters<typeof initFromQuotes>[0][number];
  const last = () => {
    const calls = vi.mocked(postNotebookActionState).mock.calls;
    return calls[calls.length - 1];
  };

  it("says Remove only when every target is in, and follows a change made here", () => {
    initFromQuotes([q("q-m-1", true), q("q-m-2", false)]);
    const view = render(<NotebookMenuState focusedId="q-m-1" selectedIds={new Set()} />);
    expect(last()).toEqual([true, true]);
    view.rerender(<NotebookMenuState focusedId="q-m-2" selectedIds={new Set()} />);
    expect(last()).toEqual([false, false]); // not in: Add, and nothing to show
    view.rerender(<NotebookMenuState focusedId="q-m-1" selectedIds={new Set(["q-m-1", "q-m-2"])} />);
    expect(last()).toEqual([false, true]); // one of the two is out: the item adds
    act(() => noteMembership(["q-m-2"], true));
    expect(last()).toEqual([true, true]);
    view.rerender(<NotebookMenuState focusedId={null} selectedIds={new Set()} />);
    expect(last()).toEqual([false, false]); // nothing to act on
  });
});
