/**
 * Add to Notebook / Remove from Notebook, on a quote card (docs/design-notebook.md
 * §1 ruling 5, §13): a toggle like the star. A quote is in the notebook at most
 * once; removing it needs no confirmation and the notebook's own undo brings it
 * back with its title and note (the server reuses the removed block).
 *
 * Lazy, with its icons, its little store and its server calls, so the quote card
 * (first paint) pays only for the import stub, and nothing at all while
 * `featureFlags.notebook` is off.
 */

import { useSyncExternalStore } from "react";
import { useTranslation } from "react-i18next";
import { BookCheck, BookPlus } from "lucide-react";
import { getNotebook, newClientId, NotebookRequestError, postQuoteBlock, removeQuoteBlock } from "./notebookApi";
import { ensureNotebookStrings } from "./notebookStrings";
import "./notebook-toggle.css";

// ── Membership: what a click made true, over what the quotes load said ──────

const overrides = new Map<string, boolean>();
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

/** Whether `domId` is in the notebook, given what the quotes load said. */
export function isInNotebook(domId: string, fromServer: boolean): boolean {
  return overrides.has(domId) ? (overrides.get(domId) as boolean) : fromServer;
}

/** Put the quotes in the notebook, or take them out (the card's button, `n`). */
export async function setInNotebook(domIds: string[], on: boolean): Promise<void> {
  await Promise.all(
    domIds.map(async (id) => {
      if (pending.has(id)) return;
      const before = overrides.get(id);
      overrides.set(id, on);
      pending.add(id);
      emit();
      try {
        if (on) await postQuoteBlock(id, "end", await gen());
        else await removeQuoteBlock(id);
      } catch (e) {
        const reason = e instanceof NotebookRequestError ? e.refusal.reason : "";
        // Already where the click wanted it: not a failure.
        if (on && reason === "already_in_notebook") return;
        if (!on && reason === "not_in_notebook") return;
        if (before === undefined) overrides.delete(id);
        else overrides.set(id, before);
      } finally {
        pending.delete(id);
        emit();
      }
    }),
  );
}

// ── The button ──────────────────────────────────────────────────────────────

void ensureNotebookStrings();

export function NotebookToggle({ domId, inNotebook }: { domId: string; inNotebook: boolean }) {
  const { t } = useTranslation("notebook");
  useSyncExternalStore(subscribe, () => version);
  const on = isInNotebook(domId, inNotebook);
  const label = on ? t("removeFromNotebook") : t("addToNotebook");
  return (
    <button
      type="button"
      className={`action-btn notebook-btn${on ? " in-notebook" : ""}`}
      aria-pressed={on}
      aria-label={label}
      title={label}
      disabled={pending.has(domId)}
      onClick={(e) => {
        e.stopPropagation();
        void setInNotebook([domId], !on);
      }}
      data-testid={`bn-quote-${domId}-notebook`}
    >
      {on ? <BookCheck aria-hidden="true" size={15} /> : <BookPlus aria-hidden="true" size={15} />}
    </button>
  );
}
