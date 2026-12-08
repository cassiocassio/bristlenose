/**
 * Add to Notebook / Remove from Notebook, on a quote card (docs/design-notebook.md
 * §1 ruling 5, §13): a toggle like the star. A quote is in the notebook at most
 * once. Removing it needs no confirmation: Edit ▸ Undo puts it back, and the
 * server reuses the removed block, so its title and note come back with it (at
 * the end of the notebook, not where it was).
 *
 * Lazy, with its small store and its server calls, so the quote card (first
 * paint) pays only for the import stub, and nothing at all while
 * `featureFlags.notebook` is off.
 */

import { useEffect, useSyncExternalStore } from "react";
import { useTranslation } from "react-i18next";
import i18n from "../../i18n";
import { Icon } from "../../components/Icon";
import { pushUndo } from "../../contexts/UndoStore";
import { toast } from "../../utils/toast";
import { getNotebook, newClientId, NotebookRequestError, postQuoteBlock, removeQuoteBlock } from "./notebookApi";
import { ensureNotebookStrings, NOTEBOOK_STRINGS } from "./notebookStrings";
import { useQuotesStore } from "../../contexts/QuotesContext";
import { postNotebookActionState, postNotebookAdded } from "./notebookBridge";
import { pulseNotebook } from "../../utils/notebookPulse";
import "./notebook-toggle.css";

// ── Membership: what a click made true, over what the quotes load said ──────

/** A write's answer, kept until the quotes load says something new (`serverWas`
 *  is what it said when the write was made; null when the editor made it). */
const overrides = new Map<string, { on: boolean; serverWas: boolean | null }>();
const pending = new Set<string>();
const listeners = new Set<() => void>();
let version = 0;
let analysisGen: Promise<string | null> | null = null;

function emit(): void {
  version += 1;
  listeners.forEach((l) => l());
}

function subscribe(l: () => void): () => void {
  listeners.add(l);
  return () => {
    listeners.delete(l);
  };
}

function gen(): Promise<string | null> {
  if (!analysisGen) {
    analysisGen = getNotebook(newClientId())
      .then((nb) => nb.analysisGen)
      .catch((e: unknown) => {
        analysisGen = null;
        throw e;
      });
  }
  return analysisGen;
}

/** Whether `domId` is in the notebook. A click's answer stands until the
 *  quotes load reports something other than what it said when the click was made. */
export function isInNotebook(domId: string, fromServer: boolean): boolean {
  const o = overrides.get(domId);
  if (!o) return fromServer;
  if (o.serverWas !== null && fromServer !== o.serverWas && !pending.has(domId)) {
    overrides.delete(domId); // the server has news since: it wins
    return fromServer;
  }
  return o.on;
}

/** The notebook editor put a quote in or took it out: the cards follow at once. */
export function noteMembership(domIds: string[], on: boolean): void {
  if (!domIds.length) return;
  for (const id of domIds) overrides.set(id, { on, serverWas: null });
  emit();
}

function refusalMessage(on: boolean, reason: string): string {
  if (on && reason === "hidden") return i18n.t("notebook:hiddenNotAdded");
  if (reason === "run_in_progress") return i18n.t("sync.runInProgressTitle");
  return i18n.t(on ? "notebook:notAdded" : "notebook:notRemoved");
}

/** True when this click changed the notebook, "already" when it was already so
 *  (not a failure, but nothing for Undo to take back), false when refused. */
async function writeOne(id: string, on: boolean): Promise<boolean | "already"> {
  try {
    if (on) {
      try {
        await postQuoteBlock(id, "end", await gen());
      } catch (e) {
        // Re-analysed since the id was read: read it again, once. Every answer
        // kept from before the new analysis is about quotes that may be others now.
        if (!(e instanceof NotebookRequestError) || e.refusal.reason !== "stale_reference") throw e;
        analysisGen = null;
        for (const [k, v] of overrides) if (!pending.has(k) && v.serverWas !== null) overrides.delete(k);
        await postQuoteBlock(id, "end", await gen());
      }
    } else {
      await removeQuoteBlock(id);
    }
    return true;
  } catch (e) {
    const reason = e instanceof NotebookRequestError ? e.refusal.reason : "";
    // Already where the click wanted it: not a failure.
    if (on && reason === "already_in_notebook") return "already";
    if (!on && reason === "not_in_notebook") return "already";
    toast(refusalMessage(on, reason), undefined, "warning");
    return false;
  }
}

/**
 * Put the quotes in the notebook, or take them out (the card's button, `n`).
 * One at a time, in the order given, so a selection lands in the notebook in
 * its order. Recorded for Edit ▸ Undo unless `record` is false.
 */
export async function setInNotebook(
  domIds: string[],
  on: boolean,
  fromServer: (id: string) => boolean = () => !on,
  record = true,
): Promise<void> {
  const targets = domIds.filter((id) => !pending.has(id));
  if (!targets.length) return;
  const before = new Map(targets.map((id) => [id, overrides.get(id)]));
  for (const id of targets) {
    overrides.set(id, { on, serverWas: fromServer(id) });
    pending.add(id);
  }
  emit();
  const landed: string[] = [];
  for (const id of targets) {
    const ok = await writeOne(id, on);
    pending.delete(id);
    // Only what this click changed goes on the undo stack: a quote already in
    // the notebook keeps its place in the writing when the add is undone
    // (review, 6 Dec: undo took it out too).
    if (ok === true) {
      landed.push(id);
      // The Notebook row gulps once per add, when the first quote lands, so a
      // selection of five is one gulp (owner, 8 Dec 2026). Every trigger comes
      // through here: the card's button, `n`, the menus, Undo of a remove.
      if (on && landed.length === 1) {
        pulseNotebook();
        postNotebookAdded();
      }
    } else if (ok === false) {
      const was = before.get(id);
      if (was === undefined) overrides.delete(id);
      else overrides.set(id, was);
    }
    emit();
  }
  if (record && landed.length) {
    pushUndo({
      action: on ? "addToNotebook" : "removeFromNotebook",
      undo: () => setInNotebook(landed, !on, () => on, false),
      redo: () => setInNotebook(landed, on, () => !on, false),
    });
  }
}

/** Are all these quotes in the notebook? (None given: no.) */
export function allInNotebook(domIds: string[], fromServer: (id: string) => boolean): boolean {
  return domIds.length > 0 && domIds.every((id) => isInNotebook(id, fromServer(id)));
}

/** `n`, and Quotes ▸ Add to / Remove from Notebook: one rule, as the star's.
 *  If every target is in, take them out; else put them in. */
export function toggleInNotebook(domIds: string[], fromServer: (id: string) => boolean): Promise<void> {
  return setInNotebook(domIds, !allInNotebook(domIds, fromServer), fromServer);
}

/**
 * For the Mac's Quotes menu (§13): whether its notebook item would take the
 * targets out (so it reads Remove from Notebook) and whether the focused quote
 * is in the notebook (so Show in Notebook can act). Lazy, in this chunk, so
 * first paint pays nothing for it; it draws nothing.
 */
export function NotebookMenuState({ focusedId, selectedIds }: { focusedId: string | null; selectedIds: Set<string> }) {
  useSyncExternalStore(subscribe, () => version);
  const { quotes } = useQuotesStore();
  const fromServer = (id: string) => !!quotes.find((q) => q.dom_id === id)?.in_notebook;
  const targets = selectedIds.size > 0 ? Array.from(selectedIds) : focusedId ? [focusedId] : [];
  const remove = allInNotebook(targets, fromServer);
  const focusedIn = focusedId !== null && isInNotebook(focusedId, fromServer(focusedId));
  useEffect(() => postNotebookActionState(remove, focusedIn), [remove, focusedIn]);
  return null;
}

// ── The button ──────────────────────────────────────────────────────────────

void ensureNotebookStrings();

export function NotebookToggle({ domId, inNotebook }: { domId: string; inNotebook: boolean }) {
  const { t } = useTranslation("notebook", NOTEBOOK_STRINGS);
  useSyncExternalStore(subscribe, () => version);
  const on = isInNotebook(domId, inNotebook);
  const busy = pending.has(domId);
  // The label says what a press does; the state is in the label, so the button
  // is not also a pressed toggle ("Remove from Notebook, pressed" reads twice).
  const label = on ? t("removeFromNotebook") : t("addToNotebook");
  return (
    <button
      type="button"
      className={`action-btn notebook-btn${on ? " in-notebook" : ""}`}
      aria-label={label}
      title={label}
      // Not `disabled`: WebKit drops focus from a button that disables under it.
      aria-disabled={busy || undefined}
      aria-busy={busy || undefined}
      onClick={(e) => {
        e.stopPropagation();
        if (busy) return;
        void setInNotebook([domId], !on, () => inNotebook);
      }}
      data-testid={`bn-quote-${domId}-notebook`}
    >
      <Icon name={on ? "inNotebook" : "notebookAdd"} px={15} decorative />
    </button>
  );
}
