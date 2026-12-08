/**
 * A notebook block's own version of a generated card (owner, 8 Dec 2026;
 * docs/design-notebook-editing-generated.md §0): the researcher's words in
 * place of generated ones, by piece id, and the pieces they removed. This
 * notebook's only; nothing goes back to the lens the card came from.
 *
 * Generic: a card kind names its own piece ids (a signal card: `finding`,
 * `claim`, `b:<assertion>`, `q:<quote>`, `chip`, `headline`, `footer`), so a
 * new kind (a discussion item) reuses all of this. The server stores the same
 * shape (`notebook.normalise_card`); `null` is "as generated".
 */

export interface CardVersion {
  text?: Record<string, string>;
  hidden?: string[];
}

/** `v` with nothing empty in it, or null when it says nothing (as generated). */
export function tidy(v: CardVersion | null | undefined): CardVersion | null {
  if (!v) return null;
  const out: CardVersion = {};
  if (v.text && Object.keys(v.text).length) out.text = { ...v.text };
  if (v.hidden && v.hidden.length) out.hidden = [...new Set(v.hidden)].sort();
  return out.text || out.hidden ? out : null;
}

/** The words a piece shows: the researcher's, else the generated ones. */
export function textOf(v: CardVersion | null | undefined, id: string, generated: string): string {
  return v?.text?.[id] ?? generated;
}

export function isEdited(v: CardVersion | null | undefined, id: string): boolean {
  return v?.text?.[id] !== undefined;
}

export function isHidden(v: CardVersion | null | undefined, id: string): boolean {
  return v?.hidden?.includes(id) ?? false;
}

/** `v` with a piece's words set. Words equal to the generated ones (spacing
 *  aside, as a quote edit) or empty are no edit: the piece reads as generated. */
export function withText(
  v: CardVersion | null | undefined,
  id: string,
  words: string,
  generated: string,
): CardVersion | null {
  const text = { ...(v?.text ?? {}) };
  const norm = (s: string) => s.replace(/\s+/g, " ").trim();
  if (!norm(words) || norm(words) === norm(generated)) delete text[id];
  else text[id] = words.trim();
  return tidy({ ...v, text });
}

/** `v` with a piece removed (or put back). */
export function withHidden(v: CardVersion | null | undefined, id: string, hidden: boolean): CardVersion | null {
  const now = new Set(v?.hidden ?? []);
  if (hidden) now.add(id);
  else now.delete(id);
  return tidy({ ...v, hidden: [...now] });
}

export function sameVersion(a: CardVersion | null | undefined, b: CardVersion | null | undefined): boolean {
  return JSON.stringify(tidy(a)) === JSON.stringify(tidy(b));
}
