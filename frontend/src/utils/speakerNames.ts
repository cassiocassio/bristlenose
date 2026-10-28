/**
 * Naming a speaker, undoably (docs/design-people.md §B10).
 *
 * Every way a researcher names a speaker slot — a pick or a confirm in the
 * person picker (web or native), a typed new name, the Sessions grid's inline
 * rename — goes through `nameSpeaker`, which writes the slot and records one
 * entry on the report's undo stack. Undo puts the slot back to exactly what it
 * held: both stored names and the confirmed state, so undoing a confirm
 * returns the name to proposed.
 *
 * Two write paths, because the server has two:
 * - a moderator or observer is named per session, and one
 *   `PUT …/sessions/{sid}/speakers/{code}` carries the whole state;
 * - a participant is named through `PUT /people`, which is written through to
 *   `people.yaml` so a re-run keeps the name. That route can only confirm, so
 *   the flag follows on the per-session route.
 *
 * Writes go through one queue, so an undo pressed while the act it reverses is
 * still in flight lands after it rather than racing it.
 */

import { getPeople, isSessionScopedCode, sendPut, sendPutAcknowledged, toastSaveFailed } from "./api";
import { preserveFieldDraft } from "./reportDrafts";
import { isExportMode } from "./exportData";
import { dropUndo, pushUndo } from "../contexts/UndoStore";
import { postProjectAction } from "../shims/bridge";
import {
  PEOPLE_CHANGED_EVENT,
  type PeopleChangedDetail,
  type SpeakerNameState,
} from "./peopleChanged";

export { PEOPLE_CHANGED_EVENT, type PeopleChangedDetail, type SpeakerNameState };

/** The act, as Edit ▸ Undo names it (`undo.undo.<action>`). */
export function actionFor(code: string, before: SpeakerNameState, after: SpeakerNameState): string {
  if (isSessionScopedCode(code) && before.person && !after.person) return "clearName";
  if (before.kind && after.kind && before.kind !== after.kind) return "changeRole";
  const renamed =
    before.full_name !== after.full_name || before.short_name !== after.short_name;
  if (!renamed) return "confirmName";
  if (code.startsWith("m")) return "renameModerator";
  if (code.startsWith("o")) return "renameObserver";
  return "renameParticipant";
}

function sameState(a: SpeakerNameState, b: SpeakerNameState): boolean {
  return (
    a.full_name === b.full_name &&
    a.short_name === b.short_name &&
    a.confirmed === b.confirmed &&
    a.person === b.person &&
    a.kind === b.kind
  );
}

let queue: Promise<void> = Promise.resolve();

function enqueue(write: () => Promise<void>): Promise<void> {
  const next = queue.then(write);
  // A failed write has already told the researcher (sendPut toasts); the
  // queue must outlive it or every later write would be skipped.
  queue = next.catch(() => undefined);
  return next;
}

function slotPath(sessionId: string, code: string): string {
  return `/sessions/${encodeURIComponent(sessionId)}/speakers/${encodeURIComponent(code)}`;
}

/** Whether a write goes through the slot's own route: every moderator or
 *  observer, every speaker whose role a recode changes or changed (§J7), and
 *  never a plain participant, whose name is written through to people.yaml. */
function viaSlot(code: string, state: SpeakerNameState, other: SpeakerNameState): boolean {
  return (
    isSessionScopedCode(code) ||
    (state.kind !== undefined && state.kind !== "participant") ||
    state.kind !== other.kind
  );
}

async function writeSlot(
  sessionId: string,
  code: string,
  state: SpeakerNameState,
  other: SpeakerNameState,
  requireAcknowledgement = false,
): Promise<void> {
  const put = requireAcknowledgement ? sendPutAcknowledged : sendPut;
  if (viaSlot(code, state, other)) {
    // One request carries the whole state: the person, their names (a
    // spelling fix wherever they appear) and the flag; nobody is `clear`.
    // A participant carries no uuid, so back to participant names the role
    // alone, and the server points the slot at the participant it held.
    const kind = state.kind ? { kind: state.kind } : {};
    await put(
      slotPath(sessionId, code),
      state.person
        ? {
            person: state.person,
            ...(state.create ? { create: true } : {}),
            ...kind,
            full_name: state.full_name,
            short_name: state.short_name,
            confirmed: state.confirmed,
          }
        : state.kind === "participant"
          ? { kind: "participant", full_name: state.full_name, short_name: state.short_name, confirmed: state.confirmed }
          : { clear: true, ...kind },
    );
    if (state.kind !== other.kind) recoded(sessionId);
    return;
  }
  // Fresh, not the caller's copy: by the time an undo runs, other
  // participants may have been renamed, and only this one is going back.
  // A read says nothing when it fails (sendPut toasts, apiGet does not).
  const people = await (requireAcknowledgement ? getPeople(10000) : getPeople()).catch((err: unknown) => {
    toastSaveFailed(err);
    throw err;
  });
  const entry = people[code] ?? { full_name: "", short_name: "", role: "" };
  const full_name = state.full_name ?? entry.full_name;
  if (entry.full_name !== full_name || entry.short_name !== state.short_name) {
    await put("/people", {
      ...people,
      [code]: { ...entry, full_name, short_name: state.short_name },
    });
    // The name has changed on the server whatever the flag's write does.
    await put(slotPath(sessionId, code), { confirmed: state.confirmed }).catch(
      (err: unknown) => {
        throw new PartlyWritten(err);
      },
    );
    return;
  }
  await put(slotPath(sessionId, code), { confirmed: state.confirmed });
}

/** A participant's write whose name landed and whose flag did not. */
class PartlyWritten extends Error {
  constructor(readonly cause: unknown) {
    super("the name was written, the flag was not");
  }
}

/** Bumped by every act and every undo or redo on a slot, so a failed write
 *  puts back only a screen nothing has moved since. */
const slotMoves = new Map<string, number>();

const slotKey = (sessionId: string, code: string) => `${sessionId}\u0000${code}`;

function moved(sessionId: string, code: string): number {
  const n = (slotMoves.get(slotKey(sessionId, code)) ?? 0) + 1;
  slotMoves.set(slotKey(sessionId, code), n);
  return n;
}

function announce(sessionId: string, code: string, state: SpeakerNameState): void {
  window.dispatchEvent(
    new CustomEvent<PeopleChangedDetail>(PEOPLE_CHANGED_EVENT, {
      detail: { sessionId, code, state },
    }),
  );
}

/** A write that failed puts the screen back to `from`, as a quote's does (R7),
 *  unless a later act or step has moved the slot since (`at` is the move the
 *  write belongs to). A participant's write is two requests, and the first may
 *  have landed: views read the slot again rather than trust the guess. */
function putBack(sessionId: string, code: string, at: number, from: SpeakerNameState): void {
  if (slotMoves.get(slotKey(sessionId, code)) !== at) return;
  announce(sessionId, code, from);
  written();
}

export interface NameSpeakerArgs {
  sessionId: string;
  code: string;
  before: SpeakerNameState;
  after: SpeakerNameState;
  recovery?: { field: string; text: string; saveToken: string };
}

/** Stable address in this document; recovery never replays it onto another view. */
export function speakerNameDraftField(sessionId: string, code: string): string {
  return `speaker:${encodeURIComponent(sessionId)}:${encodeURIComponent(code)}:short_name`;
}

/**
 * Write a speaker slot and make the write undoable. A no-op when nothing
 * changes. Resolves when the forward write has landed; rejects when it failed,
 * which the write has already said, so a caller may catch and ignore it.
 */
export function nameSpeaker({ sessionId, code, before, after, recovery }: NameSpeakerArgs): Promise<void> {
  if (isExportMode() || sameState(before, after)) return Promise.resolve();
  // The caller has drawn `after` already (the Sessions grid does); a write
  // that fails puts it back.
  const acted = moved(sessionId, code);
  // Reserve queue order synchronously, but reserve the recovery intent NOW,
  // not after an unrelated speaker write finishes. Later cancel cannot erase it.
  let operation: Promise<void>;
  if (!recovery) {
    operation = enqueue(() => writeSlot(sessionId, code, after, before));
  } else {
    let allow!: () => void;
    let refuse!: (error: unknown) => void;
    let writing = false;
    const prepared = new Promise<void>((resolve, reject) => { allow = resolve; refuse = reject; });
    // Preflight may refuse while an older job still owns the queue. Observe
    // that rejection now; the reserved job must still receive it when reached.
    void prepared.catch(() => undefined);
    const queued = enqueue(async () => {
      await prepared;
      writing = true;
      await writeSlot(sessionId, code, after, before, true);
    });
    operation = preserveFieldDraft(recovery.field, recovery.text, () => {
      allow();
      return queued;
    }, recovery.saveToken).catch((err: unknown) => {
      refuse(err); // Releases the reserved queue position if protection refused.
      if (!writing) toastSaveFailed(err);
      throw err;
    });
  }
  const done = operation.catch((err: unknown) => {
    putBack(sessionId, code, acted, before);
    throw err;
  });
  // An undo or redo moves the screen at once, and puts it back the same way.
  const step = (to: SpeakerNameState, from: SpeakerNameState) => {
    announce(sessionId, code, to);
    const at = moved(sessionId, code);
    return enqueue(() => writeSlot(sessionId, code, to, from)).catch((err: unknown) => {
      putBack(sessionId, code, at, from);
      throw err;
    });
  };
  const undoEntry = {
    action: actionFor(code, before, after),
    undo: () => step(before, after),
    redo: () => step(after, before),
  };
  // Recorded at once, so an undo pressed while the write is in flight waits
  // for it; withdrawn if the rename did not happen at all (decisions #15, #32).
  pushUndo(undoEntry);
  done.catch((err: unknown) => {
    if (!(err instanceof PartlyWritten)) dropUndo(undoEntry);
  });
  return done;
}

/**
 * Swap two of one session's speakers (§J7 call 4): their roles and people
 * change places in one write, and the undo is the same write again. Views
 * re-read afterwards (`bn:speakers-written`): two slots changed, and only the
 * server knows the codes they now show.
 */
export function swapSpeakers(sessionId: string, code: string, other: string): Promise<void> {
  if (isExportMode()) return Promise.resolve();
  const write = () =>
    enqueue(() => sendPut(slotPath(sessionId, code), { swap_with: other })).then(() => {
      written();
      recoded(sessionId);
    });
  // Recorded once the swap has landed: its undo is the same write, so an
  // entry for a refused swap would perform it on ⌘Z.
  return write().then(() => pushUndo({ action: "swapRoles", undo: write, redo: write }));
}

function written(): void {
  window.dispatchEvent(new CustomEvent("bn:speakers-written"));
}

/** A role changed. One into or out of participant leaves the session owed a
 *  re-analysis, which the Mac offers as Analyse (§J7 R3); serve wrote the pins
 *  with the recode. This only tells the Mac to read the database again, which
 *  its folder watcher cannot see change, so it is sent for any role change
 *  (moderator ↔ observer reads nothing new, and costs one read). A no-op in a
 *  browser. */
function recoded(sessionId: string): void {
  postProjectAction("speakers-recoded", { sessionId });
}

/** Resolves when every queued write has landed (or failed), so a view can
 *  re-read what the server renumbered. */
export function speakerWritesSettled(): Promise<void> {
  return queue;
}

/** Test seam: drop any queued writes' ordering. */
export function resetSpeakerNameQueue(): void {
  queue = Promise.resolve();
  slotMoves.clear();
}
