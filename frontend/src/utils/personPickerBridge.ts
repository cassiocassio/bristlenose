/**
 * The person picker across the Mac bridge (docs/design-people.md § UX
 * iteration 3). In the Mac app a click on a speaker in the Sessions grid does
 * not open the web picker: it sends `person-picker` with everything the native
 * popover draws — the slot, the rows (`personPickerRows`, so both pickers offer
 * the same names), where the badge is, and every string already localised —
 * and the native side sends back `personPickerChoose`. Native holds no locale
 * key and no rule about what a choice means; the shapes are pinned on both
 * sides by tests/fixtures/person-picker-bridge-contract.json.
 */

import type { TFunction } from "i18next";

import {
  personPickerCanClear,
  personPickerChoice,
  personPickerLabels,
  personPickerNameTaken,
  personPickerNewCode,
  personPickerRenamed,
  personPickerRolesOpen,
  personPickerRows,
  personPickerRowsForRole,
  personPickerTyped,
  type PersonPickerChoice,
  type PersonPickerLabels,
  type PersonPickerRow,
  type PersonPickerSlot,
  type PersonPickerSwap,
  type PickerRole,
  type ParagraphTarget,
  type PickerSessionSpeaker,
} from "./personPicker";

/** One other role's rows, for browsing it to recode the speaker (§J7 R1). */
export interface WireRoleRows {
  names: string[];
  codes: string[];
  newCode: string;
}

export interface WirePersonPicker {
  sessionId: string;
  slot: PersonPickerSlot;
  /** The rows' names, in order — the slot's own name among them when it has
   *  one. Unique within a role (§J8.11), so a name names one person. */
  names: string[];
  /** Each row's own code, parallel to `names` (§J8.8). */
  codes: string[];
  /** The code someone new would get. */
  newCode: string;
  /** The other roles the speaker can be recoded to, each with its rows; absent
   *  when there are none (a participant, until R2). */
  roles?: Partial<Record<PickerRole, WireRoleRows>>;
  /** The badge, in CSS pixels from the web view's top-left. */
  anchor: { x: number; y: number; width: number; height: number };
  /** The code of the speaker this one would swap with (§J7 call 4); absent
   *  when the session offers no swap. */
  swap?: string;
  /** From a transcript paragraph's badge only (design-people.md §K): the
   *  Session | Paragraph switch, where it opens, and this session's speakers —
   *  who the paragraph can be credited to. `newModerator: false` (sent only
   *  then; absent means offered) leaves out Paragraph's New moderator row,
   *  where it would change nothing (design-people.md §L4 P4). */
  scope?: { paragraph: boolean; speakers: PickerSessionSpeaker[]; newModerator?: false };
  labels: PersonPickerLabels;
}

/** What native picked: a listed row, a typed name, That's Me, the ✕, or the
 *  current row renamed in place. */
export type WireNativeChoice =
  | { kind: "confirm" }
  | { kind: "swap" }
  | { kind: "clear" }
  | { kind: "paragraph"; slot: string }
  | { kind: "paragraph"; new: "moderator" }
  | { kind: "name" | "new" | "me" | "rename"; name: string; role?: PickerRole };

/** What `personPickerChoose` carries back. */
export interface WirePersonPickerReply {
  sessionId: string;
  code: string;
  choice: WireNativeChoice;
}

/** A reply as the grid applies it: a choice, or a typed name another person
 *  already goes by, which the grid refuses aloud (§J8.11). */
export type ResolvedPersonPick =
  | { sessionId: string; code: string; choice: PersonPickerChoice }
  | { sessionId: string; code: string; taken: string }
  | { sessionId: string; code: string; paragraph: ParagraphTarget };

export function buildPersonPickerMessage(
  sessionId: string,
  slot: PersonPickerSlot,
  known: PersonPickerRow[],
  anchor: { x: number; y: number; width: number; height: number },
  t: TFunction,
  knownByRole?: Partial<Record<PickerRole, PersonPickerRow[]>>,
  swap?: PersonPickerSwap,
  scope?: { paragraph: boolean; speakers: PickerSessionSpeaker[]; newModerator?: boolean },
): WirePersonPicker {
  const rows = personPickerRows(slot, known);
  const roles: Partial<Record<PickerRole, WireRoleRows>> = {};
  if (knownByRole) {
    for (const role of personPickerRolesOpen(slot)) {
      if (role === slot.role) continue;
      const theirs = knownByRole[role] ?? [];
      const other = personPickerRowsForRole(slot, role, theirs);
      roles[role] = {
        names: other.map((r) => r.name),
        codes: other.map((r) => r.code),
        newCode: personPickerNewCode({ ...slot, role, code: "p?" }, other, theirs),
      };
    }
  }
  return {
    sessionId,
    slot,
    names: rows.map((r) => r.name),
    codes: rows.map((r) => r.code),
    newCode: personPickerNewCode(slot, rows),
    ...(Object.keys(roles).length ? { roles } : {}),
    ...(swap ? { swap: swap.code } : {}),
    ...(scope
      ? { scope: {
          paragraph: scope.paragraph, speakers: scope.speakers,
          ...(scope.newModerator === false ? { newModerator: false as const } : {}),
        } }
      : {}),
    anchor: {
      x: Math.round(anchor.x),
      y: Math.round(anchor.y),
      width: Math.round(anchor.width),
      height: Math.round(anchor.height),
    },
    labels: wireLabels(personPickerLabels(slot, t), roles.participant?.newCode),
  };
}

/** The labels as native draws them: the participant prompt's number filled,
 *  since native has no `{{code}}` of its own to put there (§J7 R2). */
function wireLabels(labels: PersonPickerLabels, participantCode: string | undefined): PersonPickerLabels {
  const { participant, ...rest } = labels.newPromptFor ?? {};
  return {
    ...labels,
    newPromptFor: {
      ...rest,
      ...(participant && participantCode ? { participant: participant.replace("{{code}}", participantCode) } : {}),
    },
  };
}

/** Read a `personPickerChoose` payload; anything malformed is null. */
export function parsePersonPickerChoice(payload: unknown): WirePersonPickerReply | null {
  if (!payload || typeof payload !== "object") return null;
  const p = payload as Record<string, unknown>;
  const choice = p.choice as Record<string, unknown> | undefined;
  if (typeof p.sessionId !== "string" || typeof p.code !== "string" || !choice) return null;
  if (choice.kind === "confirm") return { sessionId: p.sessionId, code: p.code, choice: { kind: "confirm" } };
  if (choice.kind === "clear") return { sessionId: p.sessionId, code: p.code, choice: { kind: "clear" } };
  if (choice.kind === "swap") return { sessionId: p.sessionId, code: p.code, choice: { kind: "swap" } };
  if (choice.kind === "paragraph" && choice.new === "moderator") {
    return { sessionId: p.sessionId, code: p.code, choice: { kind: "paragraph", new: "moderator" } };
  }
  if (choice.kind === "paragraph" && typeof choice.slot === "string" && choice.slot) {
    return { sessionId: p.sessionId, code: p.code, choice: { kind: "paragraph", slot: choice.slot } };
  }
  const kind = choice.kind;
  if (
    (kind === "name" || kind === "new" || kind === "me" || kind === "rename") &&
    typeof choice.name === "string" &&
    choice.name.trim()
  ) {
    const role =
      choice.role === "moderator" || choice.role === "observer" || choice.role === "participant"
        ? choice.role
        : undefined;
    return {
      sessionId: p.sessionId,
      code: p.code,
      choice: { kind, name: choice.name.trim(), ...(role ? { role } : {}) },
    };
  }
  return null;
}

/**
 * Native's pick as the grid applies it. Native sends a name and which row it
 * came from; what it means is decided here, by the web picker's own rules,
 * against the slot and rows as the grid holds them now:
 * - `name`: the listed person by that name (a yes, if it is the slot's own);
 * - `new`: someone new — refused if another person already goes by it;
 * - `me`: the listed person by the account's name, else someone new;
 * - `clear`: not this person, where the slot has someone to refuse;
 * - `rename`: a new spelling for the current person, refused if taken.
 */
export function resolvePersonPickerChoice(
  payload: unknown,
  slotFor: (
    sessionId: string,
    code: string,
  ) => {
    slot: PersonPickerSlot;
    known: PersonPickerRow[];
    knownByRole?: Partial<Record<PickerRole, PersonPickerRow[]>>;
    swap?: PersonPickerSwap;
    /** This session's speakers, where the picker offered the Paragraph scope. */
    speakers?: PickerSessionSpeaker[];
  } | null,
): ResolvedPersonPick | null {
  const pick = parsePersonPickerChoice(payload);
  if (!pick) return null;
  const { sessionId, code } = pick;
  if (pick.choice.kind === "confirm") return { sessionId, code, choice: { kind: "confirm" } };
  const found = slotFor(sessionId, code);
  if (!found) return null;
  const { slot } = found;
  if (pick.choice.kind === "clear") {
    return personPickerCanClear(slot) ? { sessionId, code, choice: { kind: "clear" } } : null;
  }
  if (pick.choice.kind === "swap") {
    // Only the swap the picker was offered: the session may have changed.
    return found.swap ? { sessionId, code, choice: { kind: "swap", slot: found.swap.slot } } : null;
  }
  if (pick.choice.kind === "paragraph") {
    // Only where the picker offered the Paragraph scope (§K): to a speaker
    // this session has, by slot, or to a new moderator.
    if (!found.speakers) return null;
    if ("new" in pick.choice) return { sessionId, code, paragraph: { new: "moderator" } };
    const target = pick.choice.slot;
    return found.speakers.some((s) => s.slot === target) ? { sessionId, code, paragraph: { slot: target } } : null;
  }
  const rows = personPickerRows(slot, found.known);
  const { kind, name } = pick.choice;
  // Under another role: a recode (§J7 R1). A listed name is that person in
  // that role; a typed one someone new there, unless anyone already has it.
  const role = pick.choice.role;
  if (role && role !== slot.role) {
    // A role this speaker cannot move to (a participant, until R2) is dropped,
    // never read as a pick in the role it has.
    if (!personPickerRolesOpen(slot).includes(role) || !found.knownByRole) return null;
    const other = personPickerRowsForRole(slot, role, found.knownByRole[role] ?? []);
    const row = other.find((r) => r.name === name);
    if (kind === "name" || (kind === "me" && row)) {
      const choice = row ? personPickerChoice(slot, row, role) : null;
      return choice ? { sessionId, code, choice } : null;
    }
    if (kind === "new" || kind === "me") {
      const everyone = [...(found.knownByRole.moderator ?? []), ...(found.knownByRole.observer ?? [])];
      const clash = personPickerNameTaken(slot, everyone, name, role);
      if (clash) return { sessionId, code, taken: clash };
      const choice = personPickerTyped(slot, name, role);
      return choice ? { sessionId, code, choice } : null;
    }
    return null;
  }
  if (kind === "rename") {
    const clash = personPickerNameTaken(slot, found.known, name);
    if (clash) return { sessionId, code, taken: clash };
    const choice = personPickerRenamed(slot, name);
    return choice ? { sessionId, code, choice } : null;
  }
  const listed = rows.find((r) => r.name === name);
  if (kind === "name" || (kind === "me" && listed)) {
    const choice = listed ? personPickerChoice(slot, listed) : null;
    return choice ? { sessionId, code, choice } : null;
  }
  const clash = personPickerNameTaken(slot, found.known, name);
  if (clash) return { sessionId, code, taken: clash };
  const choice = personPickerTyped(slot, name);
  return choice ? { sessionId, code, choice } : null;
}
