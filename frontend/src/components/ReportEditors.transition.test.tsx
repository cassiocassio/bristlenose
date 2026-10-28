import { act, cleanup, fireEvent, render } from "@testing-library/react";
import { createPortal } from "react-dom";
import { afterEach, expect, it, vi } from "vitest";
vi.hoisted(() => {
  (window as unknown as Record<string, unknown>).__BRISTLENOSE_REPORT_GENERATION__ = "e44127a3-604e-41ec-a6c5-22cebb3c67f9";
});
import i18n from "../i18n";
import { EditableText } from "./EditableText";
import { CodebookGroupColumn } from "./CodebookAuthoring";
import { PersonPicker } from "./PersonPicker";
import { QuoteCard } from "../islands/QuoteCard";
import { useCodebookAuthoring } from "../hooks/useCodebookAuthoring";
import { personPickerLabels, type PersonPickerSlot } from "../utils/personPicker";
import { installReportDraftCapture, stopAndFlushReportEditors, isReportEditorFlushCurrent } from "../utils/reportDrafts";
import type { CodebookGroupResponse, QuoteResponse } from "../utils/types";

let dispose: (() => void) | undefined;
afterEach(() => { cleanup(); dispose?.(); vi.unstubAllGlobals(); vi.restoreAllMocks(); });
const noop = () => undefined;

it("stops actual quote/heading/new-code/portaled-person editors without blur or unmount saves", async () => {
  const active = new Map<string, { revision: string; original: string; text: string }>();
  vi.stubGlobal("fetch", vi.fn(async (url: unknown, init?: RequestInit) => {
    expect(url).toBe("/api/workspace/drafts");
    const body = JSON.parse(init!.body as string);
    active.set(body.draft.field, body.draft);
    return new Response(JSON.stringify({ revision: body.draft.revision }));
  }));
  dispose = installReportDraftCapture(vi.fn());
  const headingCommit = vi.fn(); const quoteCommit = vi.fn(); const personChoose = vi.fn();
  const group: CodebookGroupResponse = { id: 10, name: "Research", subtitle: "", colour_set: "ux", order: 0,
    tags: [], total_quotes: 0, is_default: false, framework_id: null };
  function Codes() {
    const authoring = useCodebookAuthoring({ groups: [group], onChanged: noop });
    return <CodebookGroupColumn group={group} allTagNames={[]} {...authoring.groupProps} />;
  }
  const slot: PersonPickerSlot = { code: "m1", role: "moderator", name: "Before person", confirmed: true, person: "person-before" };
  const quote: QuoteResponse = { dom_id: "q-p1-99", text: "one two three", verbatim_excerpt: "one two", participant_id: "p1",
    session_id: "s1", speaker_name: "Before person", start_timecode: 0, end_timecode: 3, sentiment: null, intensity: 1,
    researcher_context: null, quote_type: "section", topic_label: "Topic", is_starred: false, is_hidden: false, edited_text: null,
    tags: [], deleted_badges: [], proposed_tags: [], segment_index: 0 };
  const view = render(<>
    <EditableText value="Before heading" isEditing onCommit={headingCommit} onCancel={noop}
      data-edit-key="section:title" data-testid="heading" />
    <Codes />
    <QuoteCard quote={quote} displayText={quote.text} isStarred={false} isHidden={false}
      userTags={[]} allTagNames={[]} deletedBadges={[]} isEdited={false} tagVocabulary={[]} sessionId="s1"
      hasMedia={false} hasModerator={false} proposedTags={[]} flashingTags={new Set()} moderatorQuestion={null}
      isQuestionOpen={false} isPillVisible={false} onToggleStar={noop} onToggleHide={noop} onEditCommit={quoteCommit}
      onTagAdd={noop} onTagRemove={noop} onBadgeDelete={noop} onBadgeRestore={noop} onProposedAccept={noop}
      onProposedDeny={noop} onToggleQuestion={noop} onQuoteHoverEnter={noop} onQuoteHoverLeave={noop}
      onPillHoverEnter={noop} onPillHoverLeave={noop} />
    {createPortal(<PersonPicker slot={slot} known={[{ code: "m1", name: slot.name, person: slot.person }]}
      labels={personPickerLabels(slot, i18n.t)} recoveryBase="picker:opening" onChoose={personChoose} onClose={noop} />, document.body)}
  </>);
  fireEvent.click(view.container.querySelector<HTMLElement>('.tag-add-row[role="button"]')!);
  fireEvent.click(view.getByTestId("bn-quote-q-p1-99-text"));
  const heading = view.getByTestId("heading");
  const quoteEditor = view.container.querySelector<HTMLElement>(".crop-editable")!;
  const tag = view.container.querySelector<HTMLInputElement>(".tag-input")!;
  const rename = document.querySelector<HTMLInputElement>('[data-edit-key="picker:opening:rename"]')!;
  expect(quoteEditor).not.toBeNull(); expect(tag).not.toBeNull(); expect(rename).not.toBeNull();
  heading.textContent = "Last heading DOM"; quoteEditor.textContent = "Last quote DOM";
  tag.value = "Last new code DOM"; rename.value = "Last person DOM"; // Deliberately no input events.
  const tagField = tag.dataset.editKey!;
  fireEvent.blur(quoteEditor); // Queue the real 150ms quote blur commit before stopping.
  let receipt: Awaited<ReturnType<typeof stopAndFlushReportEditors>>;
  await act(async () => { receipt = await stopAndFlushReportEditors(view.container); });
  expect(active.get("section:title")?.text).toBe("Last heading DOM");
  expect(active.get("q-p1-99:text")?.text).toBe("Last quote DOM");
  expect(active.get(tagField)?.text).toBe("Last new code DOM");
  expect(active.get("picker:opening:rename")?.text).toBe("Last person DOM");
  expect(isReportEditorFlushCurrent(receipt!)).toBe(true);
  for (const element of [heading, quoteEditor, tag, rename]) {
    fireEvent.blur(element); fireEvent.keyDown(element, { key: "Enter" }); fireEvent.keyDown(element, { key: "Escape" });
  }
  await act(async () => { await new Promise((resolve) => setTimeout(resolve, 170)); }); // Prior TagInput blur timer.
  expect(headingCommit).not.toHaveBeenCalled(); expect(quoteCommit).not.toHaveBeenCalled(); expect(personChoose).not.toHaveBeenCalled();
  expect(isReportEditorFlushCurrent(receipt!)).toBe(true);
  view.unmount(); // QuoteCard's real layout cleanup must not commit either.
  expect(quoteCommit).not.toHaveBeenCalled();
  expect(active.get("q-p1-99:text")?.text).toBe("Last quote DOM");
  expect(isReportEditorFlushCurrent(receipt!)).toBe(false);
});
