/**
 * Person and tag chips in the page, drawn live (docs/design-notebook.md §5.2,
 * §9.3): the document stores a speaker's code and a tag's id, never a name, so
 * a renamed person or tag reads right everywhere at once. The names come from
 * the report's people and codebook, loaded by the lens; until they arrive a
 * person shows their code and a tag nothing.
 */

import { Mention, TagChip } from "./schema";

export interface ChipNames {
  /** Speaker code → the name to show. */
  people: Map<string, string>;
  /** Tag id → its name. */
  tags: Map<number, string>;
  /** Tag id → its group's tint, as the shipped badge draws it (getTagBg). */
  tints?: Map<number, string>;
}

let names: ChipNames = { people: new Map(), tags: new Map() };
const listeners = new Set<() => void>();

export function setChipNames(next: ChipNames): void {
  names = next;
  listeners.forEach((l) => l());
}

export function chipNames(): ChipNames {
  return names;
}

function watch(draw: () => void): () => void {
  listeners.add(draw);
  return () => {
    listeners.delete(draw);
  };
}

/** A plain DOM node view whose text follows the names as they arrive or change. */
function liveChip(className: string, text: () => string, label: () => string, tint?: () => string | undefined) {
  const dom = document.createElement("span");
  dom.className = className;
  dom.contentEditable = "false";
  const draw = () => {
    dom.textContent = text();
    dom.setAttribute("aria-label", label());
    if (tint) dom.style.background = tint() ?? "";
  };
  draw();
  const stop = watch(draw);
  return { dom, destroy: stop, ignoreMutation: () => true };
}

/** The schema's chips, drawn live in the editor (the schema itself stays the
 *  server's: these add only how they look). */
export const LiveMention = Mention.extend({
  // Plain text (a copy, getText) reads the name the page shows.
  renderText: ({ node }) => {
    const code = String(node.attrs.code ?? "");
    return `@${names.people.get(code) ?? code}`;
  },
  addNodeView() {
    return ({ node }) => {
      const code = String(node.attrs.code ?? "");
      const name = () => names.people.get(code);
      return liveChip("bn-nb-chip bn-nb-mention", () => (name() ? `@${name()}` : `@${code}`), () => name() ?? code);
    };
  },
});

export const LiveTag = TagChip.extend({
  renderText: ({ node }) => `#${names.tags.get(Number(node.attrs.tagId)) ?? ""}`,
  addNodeView() {
    return ({ node }) => {
      const id = Number(node.attrs.tagId);
      const name = () => names.tags.get(id) ?? "";
      // The shipped tag badge, in its group's tint (the mockup's chipTag). A
      // tag not (or no longer) in the codebook still shows it is one: "#".
      return liveChip("bn-nb-tag badge badge-user", () => name() || "#", name, () => names.tints?.get(id));
    };
  },
});
