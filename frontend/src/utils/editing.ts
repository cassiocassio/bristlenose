/**
 * Editing state detection — true when the user is actively editing text.
 *
 * Used by keyboard shortcuts (to suppress bare-key shortcuts) and the
 * native bridge (to notify the macOS shell when Cmd+[ / Cmd+] should
 * be rerouted during inline editing).
 */

/**
 * Check if the user is currently editing (input, textarea, contenteditable,
 * or tag suggest active).  Keyboard shortcuts should not fire while editing.
 */
export function isEditing(): boolean {
  const el = document.activeElement;
  if (!el) return false;
  const tag = el.tagName;
  if (tag === "INPUT" || tag === "TEXTAREA") return true;
  if ((el as HTMLElement).isContentEditable) return true;
  if (el.closest(".tag-suggest")) return true;
  return false;
}

/**
 * Marks an editable region that takes a caret but refuses typing: the
 * transcript's paragraphs, where Return splits and Backspace joins and nothing
 * else edits (`TranscriptPage`). Nothing typed there can be lost, and WebKit's
 * text undo has nothing to undo, so the Mac app must not treat it as an edit.
 */
export const CARET_ONLY_ATTR = "data-caret-only";

/**
 * What the Mac app is told is an edit (`editing-started` / `editing-ended`):
 * `isEditing()` less a caret-only region. While it is true the app takes
 * Edit ▸ Undo and Redo out of the menu and leaves ⌘Z to WebKit's text undo,
 * holds a reload and drops the report's right-click items; none of that is
 * wanted in the transcript, where ⌘Z must reach the report's history through
 * the menu like everywhere else (design-undo.md G3).
 */
export function isEditingForShell(): boolean {
  if (!isEditing()) return false;
  return !document.activeElement?.hasAttribute(CARET_ONLY_ATTR);
}
