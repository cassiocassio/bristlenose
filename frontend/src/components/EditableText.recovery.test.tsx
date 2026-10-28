import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
vi.hoisted(() => {
  (window as unknown as Record<string, unknown>).__BRISTLENOSE_REPORT_GENERATION__ = "e44127a3-604e-41ec-a6c5-22cebb3c67f9";
});
import { EditableText } from "./EditableText";
import { QuoteCard } from "../islands/QuoteCard";
import type { QuoteResponse } from "../utils/types";
import { captureReportDraft, installReportDraftCapture } from "../utils/reportDrafts";

let stop: () => void;
let active: Map<string, { revision: string; text: string }>;
let counter = 0;
const noop = () => undefined;

beforeEach(() => {
  active = new Map();
  vi.stubGlobal("fetch", vi.fn(async (_url: unknown, init: RequestInit) => {
    const body = JSON.parse(init.body as string);
    let answer: unknown;
    if (init.method === "PUT") {
      active.set(body.draft.field, body.draft);
      answer = { revision: body.draft.revision };
    } else {
      const removed = active.get(body.field)?.revision === body.revision;
      if (removed) active.delete(body.field);
      answer = { removed };
    }
    return new Response(JSON.stringify(answer), { status: 200 });
  }));
  stop = installReportDraftCapture(vi.fn());
});
afterEach(() => { cleanup(); stop(); vi.unstubAllGlobals(); });

function type(text: string) {
  const editor = screen.getByRole("textbox");
  editor.textContent = text;
  fireEvent.input(editor);
  return editor;
}

it("clears an actual unchanged editor cancellation after typing back to the original", async () => {
  const field = `section-cluster-${++counter}:title`;
  const commit = vi.fn(); const cancel = vi.fn();
  render(<EditableText value="original" originalValue="original" trigger="click" onCommit={commit}
    onCancel={cancel} data-edit-key={field} data-testid="editor" spacingIsNoEdit />);
  fireEvent.click(screen.getByTestId("editor"));
  type("changed");
  await waitFor(() => expect(active.get(field)?.text).toBe("changed"));
  const editor = type(" original ");
  fireEvent.blur(editor);
  await waitFor(() => expect(active.has(field)).toBe(false));
  expect(cancel).toHaveBeenCalled(); expect(commit).not.toHaveBeenCalled();
});

it("requires the exact commit token before announcing a repeated A as Saved", async () => {
  const field = `section-cluster-${++counter}:title`;
  const commit = vi.fn();
  const props = { originalValue: "original", trigger: "click" as const, onCommit: commit,
    onCancel: noop, "data-edit-key": field, "data-testid": "editor" };
  const view = render(<EditableText {...props} value="original" />);
  const enter = (value: string) => {
    fireEvent.click(screen.getByTestId("editor"));
    fireEvent.keyDown(type(value), { key: "Enter" });
    return commit.mock.calls[commit.mock.calls.length - 1]?.[1] as string;
  };
  const oldA = enter("A"); view.rerender(<EditableText {...props} value="A" />);
  enter("B"); view.rerender(<EditableText {...props} value="B" />);
  const newA = enter("A");
  expect(newA).not.toBe(oldA);
  const saved = (saveToken: string) => act(() => document.dispatchEvent(new CustomEvent(
    "bn:report-edit-saved", { detail: { field, text: "A", saveToken } },
  )));
  saved(oldA);
  expect(view.container.querySelector("[aria-live]")?.textContent).not.toBe("Saved");
  saved(newA);
  expect(view.container.querySelector("[aria-live]")?.textContent).toBe("Saved");
  await captureReportDraft(field, "original", "A");
});

it("retains normal Saved feedback for untracked codebook-style editors", () => {
  const view = render(<EditableText value="original" trigger="click" onCommit={noop}
    onCancel={noop} data-testid="editor" />);
  fireEvent.click(screen.getByTestId("editor"));
  fireEvent.keyDown(type("codebook edit"), { key: "Enter" });
  expect(view.container.querySelector("[aria-live]")?.textContent).toBe("Saved");
});

it("clears recovery when the real quote editor stops Escape propagation", async () => {
  const id = `q-p1-${++counter}`;
  const quote: QuoteResponse = {
    dom_id: id, text: "one two three", verbatim_excerpt: "one two", participant_id: "p1", session_id: "s1",
    speaker_name: "Alice", start_timecode: 0, end_timecode: 3, sentiment: null, intensity: 1,
    researcher_context: null, quote_type: "screen_specific", topic_label: "Screen", is_starred: false,
    is_hidden: false, edited_text: null, tags: [], deleted_badges: [], proposed_tags: [], segment_index: 0,
  };
  render(<QuoteCard quote={quote} displayText={quote.text} isStarred={false} isHidden={false}
    userTags={[]} allTagNames={[]} deletedBadges={[]} isEdited={false} tagVocabulary={[]} sessionId="s1"
    hasMedia={false} hasModerator={false} proposedTags={[]} flashingTags={new Set()} moderatorQuestion={null}
    isQuestionOpen={false} isPillVisible={false} onToggleStar={noop} onToggleHide={noop} onEditCommit={noop}
    onTagAdd={noop} onTagRemove={noop} onBadgeDelete={noop} onBadgeRestore={noop} onProposedAccept={noop}
    onProposedDeny={noop} onToggleQuestion={noop} onQuoteHoverEnter={noop} onQuoteHoverLeave={noop}
    onPillHoverEnter={noop} onPillHoverLeave={noop} />);
  fireEvent.click(screen.getByTestId(`bn-quote-${id}-text`));
  const editor = type("unsent quote typing");
  await waitFor(() => expect(active.get(`${id}:text`)?.text).toBe("unsent quote typing"));
  fireEvent.keyDown(editor, { key: "Escape" });
  await waitFor(() => expect(active.has(`${id}:text`)).toBe(false));
});
